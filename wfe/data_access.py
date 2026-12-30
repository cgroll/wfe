"""Data access layer with grid consistency checks (ticket T-001).

One checked access path for every evaluation dataset — learning L-001 showed
what happens without it: in the predecessor prototype (sibling-project-a) a
missing longitude normalization plus float-exact inner joins left the ACC on
19 of 37 longitudes, silently. xarray arithmetic aligns on shared coordinates
with an **inner, float-exact** join; coordinates that are not bitwise equal
disappear without any warning. ``numpy.allclose`` alone does NOT protect
against this (noisy floats pass allclose but fail the exact join), so the
checks below simulate the actual xarray inner join, not just a tolerance
comparison.

Contents:
- openers: :func:`open_wb2` (anonymous GCS, ``gs://weatherbench2``) and
  :func:`open_local` (local zarr / NetCDF holdings via :mod:`wfe.paths`)
- longitude convention handling: :func:`longitude_convention`,
  :func:`normalize_longitude`
- ensemble / lead-time conventions: :func:`detect_ensemble_dim`,
  :func:`convert_prediction_timedelta`
- checks: :func:`check_grid`, :func:`assert_grid`, :func:`summarize_dataset`
  producing a :class:`GridReport` that fails loudly on mismatch

All paths come from :class:`wfe.paths.ProjPaths`; nothing is hardcoded.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import xarray as xr

from wfe.paths import display_path

# --------------------------------------------------------------------------- #
# WB2 dataset registry (anonymous reads; verified 2026-12-23 via gcsfs ls +   #
# open_zarr — coordinates only, no data download).                            #
# --------------------------------------------------------------------------- #

WB2_DATASETS: dict[str, str] = {
    "era5_6h_240x121": (
        "gs://weatherbench2/datasets/era5/"
        "1959-2023_01_10-6h-240x121_equiangular_with_poles_conservative.zarr"
    ),
    "era5_hourly_climatology_240x121": (
        "gs://weatherbench2/datasets/era5-hourly-climatology/"
        "1990-2019_6h_240x121_equiangular_with_poles_conservative.zarr"
    ),
    "ifs_ens_240x121": (
        "gs://weatherbench2/datasets/ifs_ens/"
        "2018-2022-240x121_equiangular_with_poles_conservative.zarr"
    ),
    "pangu_240x121": (
        "gs://weatherbench2/datasets/pangu/"
        "2018-2022_0012_240x121_equiangular_with_poles_conservative.zarr"
    ),
    "gencast_240x121": (
        "gs://weatherbench2/datasets/gencast/"
        "2020-240x121_equiangular_with_poles_conservative.zarr"
    ),
}

# Ensemble dimension names seen in the wild (WB2 + local holdings).
ENSEMBLE_DIM_NAMES = ("number", "sample", "member", "ensemble", "realization")

# Lead-time dimension/coordinate names seen in the wild.
LEAD_TIME_NAMES = ("prediction_timedelta", "lead_hours", "lead_time", "step")

# Default tolerance for allclose grid comparisons. The L-001 float noise is
# ~1e-14, far below this; the tolerance decides "same nominal grid", the
# exact-join simulation decides "survives xarray arithmetic".
DEFAULT_ATOL = 1e-6

# De-noising precision for normalize_longitude: rounds away float noise
# (~1e-14) while staying far below any weather grid resolution (>= 0.01 deg).
DEFAULT_ROUND_DECIMALS = 9


# --------------------------------------------------------------------------- #
# Openers                                                                     #
# --------------------------------------------------------------------------- #


def open_wb2(dataset: str, *, chunks: Any = None) -> xr.Dataset:
    """Open a WB2 GCS dataset anonymously (read-only).

    Parameters
    ----------
    dataset:
        Key of :data:`WB2_DATASETS` or a full ``gs://weatherbench2/...`` URL.
    chunks:
        Passed to ``xr.open_zarr`` (default None = eager coordinate reads,
        lazy data via dask when available).
    """
    url = WB2_DATASETS.get(dataset, dataset)
    if not url.startswith("gs://"):
        raise ValueError(
            f"unknown WB2 dataset {dataset!r}; use one of {sorted(WB2_DATASETS)} "
            "or a full gs:// URL"
        )
    import gcsfs  # local import: only needed for remote opens

    fs = gcsfs.GCSFileSystem(token="anon")
    store = fs.get_mapper(url)
    ds = xr.open_zarr(store, consolidated=True, chunks=chunks)
    ds.attrs["wfe_source"] = url
    return ds


def _netcdf_engine(path: Path) -> str:
    """Pick the xarray engine for a local NetCDF file from its magic bytes.

    HDF5-based files (NetCDF-4) start with the HDF5 signature and are opened
    with h5netcdf; classic files (NetCDF-3 64-bit offset / 64-bit data, magic
    ``CDF\\x01`/`CDF\\x02`/`CDF\\x05``) — e.g. the published WB2 benchmark
    result NetCDFs — need the netcdf4 engine (h5netcdf cannot open them:
    "file signature not found"). Fails loudly on unknown signatures instead
    of guessing.
    """
    with open(path, "rb") as f:
        magic = f.read(8)
    if magic.startswith(b"\x89HDF\r\n\x1a\n"):
        return "h5netcdf"
    if magic[:3] == b"CDF" and magic[3:4] in (b"\x01", b"\x02", b"\x05"):
        return "netcdf4"
    raise ValueError(
        f"unrecognized NetCDF file signature {magic!r} in {path} — neither "
        "HDF5 (NetCDF-4) nor classic CDF (NetCDF-3)"
    )


def open_local(path: str | Path, *, chunks: Any = None) -> xr.Dataset:
    """Open a local holding (zarr store or NetCDF file), read-only.

    Dispatches on the suffix: ``.zarr`` -> :func:`xr.open_zarr`,
    ``.nc`` -> :func:`xr.open_dataset` with the engine chosen from the file
    magic bytes (:func:`_netcdf_engine`: h5netcdf for NetCDF-4/HDF5, netcdf4
    for classic NetCDF-3 files such as the WB2 benchmark results).
    """
    path = Path(path)
    if path.suffix == ".zarr" or (path / ".zgroup").exists():
        ds = xr.open_zarr(str(path), consolidated=True, chunks=chunks)
    elif path.suffix in (".nc", ".nc4", ".netcdf"):
        ds = xr.open_dataset(str(path), engine=_netcdf_engine(path), chunks=chunks)
    else:
        raise ValueError(f"unsupported local data path: {path}")
    ds.attrs["wfe_source"] = str(path)
    return ds


# --------------------------------------------------------------------------- #
# Longitude convention                                                        #
# --------------------------------------------------------------------------- #


def longitude_convention(values: Iterable[float]) -> str:
    """Classify a longitude coordinate.

    Returns ``"0..360"`` if any value exceeds 180, ``"-180..180"`` if any
    value is negative, ``"mixed"`` if both occur (broken coordinate), and
    ``"ambiguous"`` when all values lie in [0, 180] — such a slice (e.g. a
    regional 6..15 deg or 0..42 deg cut) is numerically compatible with both
    conventions, so convention checks treat it as compatible with either;
    truncation of such a slice is caught by the length/coverage/join checks.
    """
    v = np.asarray(list(values), dtype="float64")
    if v.size == 0:
        return "empty"
    has_neg = bool((v < 0).any())
    has_gt180 = bool((v > 180).any())
    if has_neg and has_gt180:
        return "mixed"
    if has_gt180:
        return "0..360"
    if has_neg:
        return "-180..180"
    return "ambiguous"  # within [0, 180]: compatible with both conventions


def wrap_longitude(values: Iterable[float], target: str = "-180..180") -> np.ndarray:
    """Wrap longitudes into the target convention (no de-noising)."""
    v = np.asarray(list(values), dtype="float64")
    if target == "-180..180":
        return (v + 180.0) % 360.0 - 180.0
    if target == "0..360":
        return v % 360.0
    raise ValueError(f"unknown longitude convention target: {target!r}")


def normalize_longitude(
    ds: xr.Dataset,
    target: str = "-180..180",
    *,
    round_decimals: int | None = DEFAULT_ROUND_DECIMALS,
    lon_name: str = "longitude",
) -> xr.Dataset:
    """Return ``ds`` with longitude wrapped to ``target`` convention, sorted,
    and float noise removed.

    Two independent L-001 causes are fixed here explicitly (never silently):

    1. **Convention**: values are wrapped into ``target`` (e.g. 0..360 ->
       -180..180) so regional selections crossing the 0 deg meridian keep
       their western longitudes.
    2. **Float noise**: coordinates are rounded to ``round_decimals``
       decimals. The WB2 GCS stores carry noise like ``7.499999999999999``;
       xarray's float-exact inner join drops such points silently even when
       ``allclose`` passes. Rounding makes joins bitwise-clean. Set
       ``round_decimals=None`` to disable (not recommended).

    Note: wrapping alone incidentally cleans *some* noise (observed on the WB2
    1.5 deg grid) — that is luck, not a guarantee; the explicit rounding is
    what makes the join safe.
    """
    if lon_name not in ds.coords:
        raise KeyError(f"dataset has no {lon_name!r} coordinate")
    lon = wrap_longitude(ds[lon_name].values, target)
    if round_decimals is not None:
        lon = np.round(lon, decimals=round_decimals)
    out = ds.assign_coords({lon_name: lon})
    return out.sortby(lon_name)


# --------------------------------------------------------------------------- #
# Ensemble and lead-time conventions                                          #
# --------------------------------------------------------------------------- #


def detect_ensemble_dim(ds: xr.Dataset) -> str | None:
    """Return the ensemble dimension name of ``ds`` (e.g. ``number``/``sample``), or None."""
    for name in ENSEMBLE_DIM_NAMES:
        if name in ds.dims:
            return name
    return None


def detect_lead_time(ds: xr.Dataset) -> str | None:
    """Return the lead-time dimension/coordinate name, or None."""
    for name in LEAD_TIME_NAMES:
        if name in ds.dims or name in ds.coords:
            return name
    return None


def lead_time_info(ds: xr.Dataset) -> dict[str, Any] | None:
    """Describe the lead-time coordinate: name, dtype, unit, first values."""
    name = detect_lead_time(ds)
    if name is None:
        return None
    coord = ds[name]
    values = np.atleast_1d(coord.values)
    unit = coord.attrs.get("units")
    if np.issubdtype(coord.dtype, np.timedelta64):
        unit = unit or "timedelta64"
    return {
        "name": name,
        "dtype": str(coord.dtype),
        "unit": unit,
        "size": int(values.size),
        "first_values": [str(v) for v in values[:4]],
    }


def convert_prediction_timedelta(
    ds: xr.Dataset,
    *,
    dim: str = "prediction_timedelta",
    unit: str | None = None,
) -> xr.Dataset:
    """Convert an integer ``prediction_timedelta`` to ``timedelta64``.

    WB2 GCS stores keep ``prediction_timedelta`` as int64 with a ``units``
    attribute — **hours** for ``ifs_ens``/``pangu``/``gencast``, **days** for
    ``ifs_extended_range`` (book/markdown/data-requirements.md). The unit must
    be checked per dataset; guessing wrong shifts every valid time.
    """
    if dim not in ds.coords:
        raise KeyError(f"dataset has no {dim!r} coordinate")
    coord = ds[dim]
    if np.issubdtype(coord.dtype, np.timedelta64):
        return ds  # already converted
    unit = unit or coord.attrs.get("units")
    if unit is None:
        raise ValueError(
            f"{dim} is integer but has no 'units' attribute; pass unit= explicitly "
            "(hours for ifs_ens, days for ifs_extended_range — check per dataset)"
        )
    unit = unit.lower()
    if unit.startswith("hour"):
        delta = coord.values.astype("timedelta64[h]")
    elif unit.startswith("day"):
        delta = coord.values.astype("timedelta64[D]")
    elif unit.startswith("second"):
        delta = coord.values.astype("timedelta64[s]")
    else:
        raise ValueError(f"unsupported prediction_timedelta unit: {unit!r}")
    return ds.assign_coords({dim: delta})


# --------------------------------------------------------------------------- #
# Inner-join simulation (the L-001 detector)                                  #
# --------------------------------------------------------------------------- #


def inner_join_survivors(
    values_a: Iterable[float], values_b: Iterable[float], dim: str = "longitude"
) -> int:
    """How many coordinate values survive an xarray **inner, exact** join.

    Uses ``xr.align(join="inner")`` on coordinate-only arrays — i.e. exactly
    the alignment xarray arithmetic performs. This is the check that catches
    what ``allclose`` misses: noisy floats pass allclose but are dropped here.
    """
    a = np.asarray(list(values_a), dtype="float64")
    b = np.asarray(list(values_b), dtype="float64")
    da = xr.DataArray(np.zeros(a.size), dims=dim, coords={dim: a})
    db = xr.DataArray(np.zeros(b.size), dims=dim, coords={dim: b})
    aligned_a, _ = xr.align(da, db, join="inner")
    return int(aligned_a.sizes[dim])


# --------------------------------------------------------------------------- #
# Dataset summary                                                             #
# --------------------------------------------------------------------------- #


@dataclass
class DatasetSummary:
    """Grid-relevant description of one dataset."""

    name: str
    source: str
    sizes: dict[str, int]
    coords: list[str]
    data_vars: list[str]
    longitude_convention: str | None
    longitude_range: tuple[float, float] | None
    latitude_range: tuple[float, float] | None
    ensemble_dim: str | None
    lead_time: dict[str, Any] | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "source": self.source,
            "sizes": self.sizes,
            "coords": self.coords,
            "data_vars": self.data_vars,
            "longitude_convention": self.longitude_convention,
            "longitude_range": self.longitude_range,
            "latitude_range": self.latitude_range,
            "ensemble_dim": self.ensemble_dim,
            "lead_time": self.lead_time,
        }


def summarize_dataset(name: str, ds: xr.Dataset) -> DatasetSummary:
    """Summarize the grid-relevant properties of one dataset.

    The ``source`` is stored in report-safe display form (:func:`wfe.paths.display_path`:
    repo-relative inside the project, ``external://<key>`` for configured
    external holdings) — never an absolute local path, so generated reports
    stay clean for a public push.
    """
    lon = ds["longitude"].values if "longitude" in ds.coords else None
    lat = ds["latitude"].values if "latitude" in ds.coords else None
    return DatasetSummary(
        name=name,
        source=display_path(ds.attrs.get("wfe_source", "unknown")),
        sizes={k: int(v) for k, v in ds.sizes.items()},
        coords=list(ds.coords),
        data_vars=list(ds.data_vars),
        longitude_convention=longitude_convention(lon) if lon is not None else None,
        longitude_range=(float(lon.min()), float(lon.max())) if lon is not None and lon.size else None,
        latitude_range=(float(lat.min()), float(lat.max())) if lat is not None and lat.size else None,
        ensemble_dim=detect_ensemble_dim(ds),
        lead_time=lead_time_info(ds),
    )


# --------------------------------------------------------------------------- #
# Check report                                                                #
# --------------------------------------------------------------------------- #


@dataclass
class CheckResult:
    """One individual check."""

    name: str
    status: str  # "pass" | "warn" | "fail"
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "status": self.status, "message": self.message}


@dataclass
class GridReport:
    """Result of :func:`check_grid` (or a collection of dataset summaries)."""

    title: str
    summaries: list[DatasetSummary] = field(default_factory=list)
    checks: list[CheckResult] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def failed(self) -> list[CheckResult]:
        return [c for c in self.checks if c.status == "fail"]

    @property
    def warned(self) -> list[CheckResult]:
        return [c for c in self.checks if c.status == "warn"]

    @property
    def ok(self) -> bool:
        """True when no check failed."""
        return not self.failed

    def add(self, name: str, status: str, message: str) -> None:
        self.checks.append(CheckResult(name=name, status=status, message=message))

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "ok": self.ok,
            "summaries": [s.to_dict() for s in self.summaries],
            "checks": [c.to_dict() for c in self.checks],
            "notes": self.notes,
        }

    def to_markdown(self) -> str:
        lines = [f"### {self.title}", ""]
        for s in self.summaries:
            lines.append(f"- **{s.name}** (`{s.source}`)")
            lines.append(f"  - sizes: `{s.sizes}`")
            lines.append(f"  - longitude: convention **{s.longitude_convention}**, range {s.longitude_range}")
            lines.append(f"  - latitude range: {s.latitude_range}")
            lines.append(f"  - ensemble dim: `{s.ensemble_dim}` | lead time: `{s.lead_time}`")
        if self.summaries:
            lines.append("")
        if self.checks:
            lines.append("| check | status | message |")
            lines.append("|---|---|---|")
            for c in self.checks:
                icon = {"pass": "PASS", "warn": "WARN", "fail": "**FAIL**"}[c.status]
                lines.append(f"| {c.name} | {icon} | {c.message} |")
            lines.append("")
        for n in self.notes:
            lines.append(f"> {n}")
        if self.notes:
            lines.append("")
        lines.append(f"**Verdict: {'OK' if self.ok else 'FAILED — do not combine these datasets without explicit harmonization.'}**")
        lines.append("")
        return "\n".join(lines)

    def save(self, md_path: str | Path, json_path: str | Path | None = None) -> None:
        md_path = Path(md_path)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(self.to_markdown(), encoding="utf-8")
        if json_path is not None:
            Path(json_path).write_text(
                json.dumps(self.to_dict(), indent=2, default=str), encoding="utf-8"
            )


class GridMismatchError(AssertionError):
    """Raised by :func:`assert_grid` when a grid check fails (fail loudly)."""

    def __init__(self, report: GridReport):
        self.report = report
        super().__init__(
            f"grid check FAILED ({len(report.failed)} failed checks):\n"
            + report.to_markdown()
        )


# --------------------------------------------------------------------------- #
# The check function                                                          #
# --------------------------------------------------------------------------- #


def check_grid(
    ref_name: str,
    ref: xr.Dataset,
    other_name: str,
    other: xr.Dataset,
    *,
    expect: str = "same",
    atol: float = DEFAULT_ATOL,
    region: tuple[float, float, float, float] | None = None,
    check_ensemble: bool = True,
    check_lead_time: bool = True,
) -> GridReport:
    """Check whether ``ref`` and ``other`` can be combined without silent data loss.

    Parameters
    ----------
    expect:
        ``"same"`` — both datasets must share the identical grid (coordinate
        lengths equal, all values join-safe). ``"subset"`` — ``other``'s grid
        must be contained in ``ref``'s grid (lengths may differ).
    atol:
        Tolerance for the ``allclose`` comparison (nominal grid equality).
        The exact-join simulation runs independently of this tolerance.
    region:
        Optional ``(lon_min, lon_max, lat_min, lat_max)`` the datasets are
        expected to cover; a dataset that does not cover it fails loudly
        (this catches the L-001 domain truncation, e.g. Europe cut to 0..42 E).
    check_ensemble / check_lead_time:
        Toggle the ensemble-dimension and lead-time convention checks.

    Checks performed (each reported individually, failures are loud):
    coordinate presence, longitude convention compatibility, coordinate
    lengths, ``allclose`` with tolerance, **exact inner-join simulation**
    (the L-001 detector), ensemble dimension name, lead-time unit, and
    optional region coverage.
    """
    if expect not in ("same", "subset"):
        raise ValueError("expect must be 'same' or 'subset'")
    report = GridReport(title=f"check_grid: {ref_name}  vs  {other_name}  (expect={expect})")
    report.summaries = [summarize_dataset(ref_name, ref), summarize_dataset(other_name, other)]

    # -- coordinate presence -------------------------------------------------
    for label, ds in ((ref_name, ref), (other_name, other)):
        missing = [c for c in ("longitude", "latitude") if c not in ds.coords]
        if missing:
            report.add(
                f"coord_presence[{label}]", "fail",
                f"missing coordinate(s) {missing} — cannot check grid",
            )
    if report.failed:
        return report
    report.add("coord_presence", "pass", "both datasets have longitude and latitude")

    ref_lon = ref["longitude"].values.astype("float64")
    ref_lat = ref["latitude"].values.astype("float64")
    oth_lon = other["longitude"].values.astype("float64")
    oth_lat = other["latitude"].values.astype("float64")

    # -- longitude convention -------------------------------------------------
    conv_ref = longitude_convention(ref_lon)
    conv_oth = longitude_convention(oth_lon)
    compatible = (
        conv_ref == conv_oth
        or "ambiguous" in (conv_ref, conv_oth)
    )
    if compatible:
        report.add(
            "longitude_convention", "pass",
            f"conventions compatible ({ref_name}: {conv_ref}, {other_name}: {conv_oth})",
        )
    else:
        report.add(
            "longitude_convention", "fail",
            f"convention mismatch: {ref_name} uses {conv_ref}, {other_name} uses {conv_oth}. "
            "xarray joins inner+exact: combining them now silently drops longitudes "
            "(L-001 cause 1). Call normalize_longitude() on both first, then re-check.",
        )

    # -- coordinate lengths ---------------------------------------------------
    if expect == "same":
        if ref_lon.size != oth_lon.size or ref_lat.size != oth_lat.size:
            report.add(
                "coordinate_lengths", "fail",
                f"length mismatch: longitude {ref_lon.size} vs {oth_lon.size}, "
                f"latitude {ref_lat.size} vs {oth_lat.size} — an inner join silently "
                "truncates to the smaller grid (L-001 domain truncation).",
            )
        else:
            report.add(
                "coordinate_lengths", "pass",
                f"longitude n={ref_lon.size}, latitude n={ref_lat.size} on both sides",
            )
    else:  # subset
        lon_ok = oth_lon.size <= ref_lon.size
        lat_ok = oth_lat.size <= ref_lat.size
        report.add(
            "coordinate_lengths", "pass" if (lon_ok and lat_ok) else "fail",
            f"subset mode: other longitude n={oth_lon.size} (ref {ref_lon.size}), "
            f"latitude n={oth_lat.size} (ref {ref_lat.size})",
        )

    # -- allclose with tolerance (nominal grid equality) ----------------------
    def _is_subset(small: np.ndarray, big: np.ndarray, tol: float) -> bool:
        """True when every value of ``small`` has a close match in ``big``."""
        return bool(all(np.any(np.isclose(big, v, atol=tol, rtol=0)) for v in small))

    def _allclose_report(coord: str, ref_vals: np.ndarray, oth_vals: np.ndarray) -> None:
        if ref_vals.size == oth_vals.size and np.allclose(
            np.sort(ref_vals), np.sort(oth_vals), atol=atol, rtol=0
        ):
            report.add(f"allclose[{coord}]", "pass",
                       f"nominal {coord} values equal within atol={atol}")
        elif expect == "subset" and _is_subset(oth_vals, ref_vals, atol):
            report.add(f"allclose[{coord}]", "pass",
                       f"{other_name}'s {coord} values are contained in {ref_name}'s "
                       f"within atol={atol}")
        else:
            report.add(f"allclose[{coord}]", "fail",
                       f"{coord} values differ beyond atol={atol} — genuinely different grids")

    # compare in a common convention for the allclose test only; the exact-join
    # simulation below always uses the raw values (that is what xarray sees).
    ref_lon_w = wrap_longitude(ref_lon, "-180..180")
    oth_lon_w = wrap_longitude(oth_lon, "-180..180")
    _allclose_report("longitude", ref_lon_w, oth_lon_w)
    _allclose_report("latitude", ref_lat, oth_lat)

    # -- exact inner-join simulation (L-001 detector) -------------------------
    for coord, a, b in (
        ("longitude", ref_lon, oth_lon),
        ("latitude", ref_lat, oth_lat),
    ):
        survivors = inner_join_survivors(a, b, dim=coord)
        # "same": the reference grid is the expectation (L-001: ACC ran on
        # 19 of the forecast's 37 longitudes). "subset": all of other's points
        # must survive inside ref.
        expected = a.size if expect == "same" else b.size
        if survivors == expected:
            report.add(
                f"exact_join[{coord}]", "pass",
                f"xarray inner join keeps all {survivors} expected {coord} values",
            )
        else:
            report.add(
                f"exact_join[{coord}]", "fail",
                f"xarray inner+exact join keeps only {survivors} of {expected} expected "
                f"{coord} values ( {ref_name} n={a.size}, {other_name} n={b.size} ) — "
                "silent data loss (L-001 failure mode). allclose may still pass; the "
                "join is float-exact. Normalize + de-noise both sides "
                "(normalize_longitude) and re-check.",
            )

    # -- ensemble dimension name ----------------------------------------------
    if check_ensemble:
        ens_ref = detect_ensemble_dim(ref)
        ens_oth = detect_ensemble_dim(other)
        if ens_ref and ens_oth and ens_ref != ens_oth:
            report.add(
                "ensemble_dimension", "fail",
                f"ensemble dim mismatch: {ref_name} uses {ens_ref!r}, {other_name} uses "
                f"{ens_oth!r} — rename explicitly before combining (WB2: 'number' for "
                "IFS ENS, 'sample' for GenCast)",
            )
        elif ens_ref and ens_oth:
            if ref.sizes[ens_ref] != other.sizes[ens_oth]:
                report.add(
                    "ensemble_dimension", "fail",
                    f"both use {ens_ref!r} but sizes differ: {ref.sizes[ens_ref]} vs "
                    f"{other.sizes[ens_oth]}",
                )
            else:
                report.add("ensemble_dimension", "pass",
                           f"both use ensemble dim {ens_ref!r} (n={ref.sizes[ens_ref]})")
        elif ens_ref or ens_oth:
            report.add(
                "ensemble_dimension", "warn",
                f"only one side has an ensemble dim ({ref_name}: {ens_ref}, "
                f"{other_name}: {ens_oth}) — aggregation/broadcasting must be explicit",
            )
        else:
            report.add("ensemble_dimension", "pass", "neither dataset has an ensemble dim")

    # -- lead-time (prediction_timedelta) unit --------------------------------
    if check_lead_time:
        info_ref = lead_time_info(ref)
        info_oth = lead_time_info(other)
        for label, info in ((ref_name, info_ref), (other_name, info_oth)):
            if info is None:
                continue
            if info["dtype"].startswith("int") and info["unit"] is None:
                report.add(
                    f"lead_time_unit[{label}]", "warn",
                    f"lead time {info['name']!r} is {info['dtype']} without a 'units' "
                    "attribute — unit must be confirmed per dataset before conversion "
                    "(hours for ifs_ens, days for ifs_extended_range)",
                )
        if info_ref and info_oth:
            u_ref, u_oth = info_ref["unit"], info_oth["unit"]
            if u_ref and u_oth and u_ref != u_oth:
                report.add(
                    "lead_time_unit", "fail",
                    f"lead-time units differ: {ref_name} {info_ref['name']!r}={u_ref}, "
                    f"{other_name} {info_oth['name']!r}={u_oth} — convert both to "
                    "timedelta64 explicitly (convert_prediction_timedelta)",
                )
            else:
                report.add(
                    "lead_time_unit", "pass",
                    f"lead time: {ref_name} {info_ref['name']!r} ({info_ref['dtype']}, "
                    f"unit={u_ref}); {other_name} {info_oth['name']!r} "
                    f"({info_oth['dtype']}, unit={u_oth})",
                )

    # -- region coverage (domain truncation detector) -------------------------
    if region is not None:
        lon_min, lon_max, lat_min, lat_max = region

        def _covers(values: np.ndarray, lo: float, hi: float) -> bool:
            """True when no grid point inside [lo, hi] is missing.

            The dataset's own grid is extrapolated one step beyond each edge:
            if that extrapolated point still falls inside the region, the
            edge point(s) of the region are missing (L-001 domain truncation).
            This tolerates region bounds that fall between grid points
            (e.g. region -12.5..42.5 on a 1.5 deg grid -> points -12..42).
            """
            v = np.sort(np.unique(values))
            if v.size == 0:
                return False
            diffs = np.diff(v)
            step = float(np.median(diffs)) if diffs.size else 0.0
            return (v[0] - step) < lo - atol and (v[-1] + step) > hi + atol

        for label, lon, lat in (
            (ref_name, ref_lon, ref_lat),
            (other_name, oth_lon, oth_lat),
        ):
            lon_w = wrap_longitude(lon, "-180..180")
            covers_lon = _covers(lon_w, lon_min, lon_max)
            covers_lat = _covers(lat, lat_min, lat_max)
            if covers_lon and covers_lat:
                report.add(
                    f"region_coverage[{label}]", "pass",
                    f"covers region lon[{lon_min}, {lon_max}] lat[{lat_min}, {lat_max}]",
                )
            else:
                report.add(
                    f"region_coverage[{label}]", "fail",
                    f"does NOT cover region lon[{lon_min}, {lon_max}] lat[{lat_min}, "
                    f"{lat_max}]: has lon[{lon_w.min()}, {lon_w.max()}] "
                    f"lat[{lat.min()}, {lat.max()}] — domain truncated (L-001 cause 1)",
                )

    return report


def assert_grid(*args: Any, **kwargs: Any) -> GridReport:
    """Like :func:`check_grid` but raises :class:`GridMismatchError` on any failure.

    Use this directly in evaluation stages: a grid mismatch must stop the
    pipeline loudly instead of corrupting metrics silently (L-001).
    """
    report = check_grid(*args, **kwargs)
    if not report.ok:
        raise GridMismatchError(report)
    return report
