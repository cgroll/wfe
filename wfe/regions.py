"""WB2 region definitions and latitude weights (ticket T-003).

Adopts Google WeatherBench 2's evaluation regions so our curves are comparable
with the published benchmark results (working assumption in PROJECT.md:
"adopt WB2 regions (weatherbench2.regions) for comparability").

Sources (all Apache-2.0, (c) Google LLC):
- Region *semantics* (SliceRegion / LandRegion / CombinedRegion, ``apply``):
  ``weatherbench2/regions.py`` and the spatial averaging in
  ``weatherbench2/metrics.py`` (_spatial_average, get_lat_weights) of
  https://github.com/google-research/weatherbench2 (main, commit 87a0abd,
  fetched 2026-12-23).
- The 12 publicly documented region *bounding boxes*: ``scripts/evaluate.py``
  (``predefined_regions`` dict) of the same repo/commit.
- Latitude weight formula: WB2 paper (Raster et al. 2023, arXiv:2308.15560),
  eq. for w(i) = (sin(theta_upper) - sin(theta_lower)) / mean_i(...).

**Deviation, documented (acceptance criterion "WB2 region definitions used
(or deviation documented)"):** the published reference files
(``gs://weatherbench2/benchmark_results/*.nc``) contain 34 regions — 17 boxes
plus ``_land`` variants — but the public repo defines only 13 boxes (incl.
``extra-tropics``, which the reference files do NOT contain) and 3 land
variants. Two properties of the published 34-region set are not public
anywhere in the WB2 repo history (checked: all commits of
``scripts/evaluate.py`` and ``weatherbench2/regions.py``, all branches, the
WB2 paper, readthedocs) and were therefore **calibrated empirically** against
the published reference curves (experiments/EXP-003-wb2-protocol-calibration/,
match quality ~1e-14..1e-15 relative, i.e. float noise):

1. **Bounding boxes of 5 regions** (``northern-africa``, ``southern-africa``,
   ``south-america``, ``west-asia``, ``south-east-asia``) — identified by
   exhaustive grid-index box search matching all 61 reference lead times;
   stored in :data:`EMPIRICAL_BOX_SLICES`.
2. **Land-mask semantics of the ``_land`` variants**: the published curves
   match a **boolean** land mask ``land_sea_mask > 0`` (any grid cell with
   nonzero land fraction counts as land; WB2 ``LandRegion(threshold=0.0)``)
   at ~1e-15 relative deviation, while the public script's default
   (``threshold=None`` → fractional mask weights) deviates ~10–20%.
   :func:`wb2_regions` therefore defaults to ``land_threshold=0.0``.

**Applicability guard:** the calibrated constants above — and the eval
stage's ``INIT_TIME_RANGE`` — are valid only for :data:`REFERENCE_DATASET`
(``ens_mean_vs_era5_240x121_2022``). :func:`check_calibrated_constants_applicable`
raises :class:`ApplicabilityError` for any other reference; the evaluation
stage calls it before computing metrics (review follow-up 2026-12-23).

Semantics notes (faithful to WB2, verified by tests/test_regions.py):
- Selections use xarray label slices on the store's own coordinate
  (longitude 0..360 for WB2 stores), **inclusive** of both ends; boxes
  crossing the 0-degree meridian are lists of slices, concatenated in order
  (WB2 ``SliceRegion.apply``). For a weighted *mean* the concatenation order
  is irrelevant; duplicate points would double-count exactly as in WB2.
- Latitude weights are computed on the **full** grid and normalized to
  mean 1, then sliced by the region (WB2 ``get_lat_weights`` +
  ``_spatial_average``); the weighted mean renormalizes by the weight sum
  over the selected points, so the global normalization cancels.
- ``_land`` variants multiply the weights with the land-sea mask of the ERA5
  store. **Calibrated semantics (EXP-003):** the published reference curves
  match a boolean mask ``land_sea_mask > land_threshold`` with
  ``land_threshold=0.0`` at ~1e-15 relative deviation (float noise); the
  public script's default (fractional mask, ``threshold=None``) deviates
  ~10–20% and is NOT what the published files used.
- Points with zero weight get data value 0 before averaging (WB2:
  ``dataset.where(weights > 0, 0)``) so 0 * NaN cannot poison the mean.
"""

from __future__ import annotations

import dataclasses
from typing import Any, Iterable

import numpy as np
import xarray as xr

from wfe.data_access import normalize_longitude

# --------------------------------------------------------------------------- #
# Latitude weights (WB2 metrics.get_lat_weights)                               #
# --------------------------------------------------------------------------- #


def _latitude_cell_bounds(x_rad: np.ndarray) -> np.ndarray:
    """Cell bounds: midpoints between adjacent latitudes, extended to the poles."""
    pi_over_2 = np.array([np.pi / 2], dtype=x_rad.dtype)
    return np.concatenate([-pi_over_2, (x_rad[:-1] + x_rad[1:]) / 2, pi_over_2])


def _cell_area_from_latitude(points_rad: np.ndarray) -> np.ndarray:
    """Normalized cell area per latitude: sin(upper) - sin(lower)."""
    bounds = _latitude_cell_bounds(points_rad)
    if not (np.diff(bounds) > 0).all():
        raise ValueError(f"latitude bounds are not increasing: {bounds}")
    return np.sin(bounds[1:]) - np.sin(bounds[:-1])


def latitude_weights(latitude: Iterable[float]) -> xr.DataArray:
    """WB2 latitude/area weights for a latitude coordinate (degrees, increasing).

    Returns a DataArray over ``latitude`` with mean weight 1 (WB2 normalizes
    by the mean of the cell areas). Raises loudly on non-increasing input —
    WB2's ``make_latitude_increasing`` precondition must hold before metrics.
    """
    lat = np.asarray(list(latitude), dtype="float64")
    if lat.size == 0:
        raise ValueError("empty latitude coordinate")
    if not (np.diff(lat) > 0).all():
        raise ValueError(
            f"latitude coordinate is not strictly increasing (WB2 requires "
            f"make_latitude_increasing first): {lat[:5]} ... {lat[-5:]}"
        )
    w = _cell_area_from_latitude(np.deg2rad(lat))
    w = w / np.mean(w)
    return xr.DataArray(w, dims="latitude", coords={"latitude": lat}, name="latitude_weights")


# --------------------------------------------------------------------------- #
# Region classes (semantics adopted from weatherbench2/regions.py)            #
# --------------------------------------------------------------------------- #


@dataclasses.dataclass
class Region:
    """Region selector for spatially averaged metrics (WB2 ``Region``).

    ``apply(dataset, weights)`` is called before spatial averaging; it may
    slice the dataset and/or modify the weights (e.g. multiply in a land-sea
    mask). Both must be used together in the spatial average.
    """

    def apply(
        self, dataset: xr.Dataset | xr.DataArray, weights: xr.DataArray
    ) -> tuple[xr.Dataset | xr.DataArray, xr.DataArray]:
        raise NotImplementedError


@dataclasses.dataclass
class SliceRegion(Region):
    """Latitude-longitude box selection (WB2 ``SliceRegion``).

    ``lat_slice``/``lon_slice`` are xarray label slices (inclusive) or lists
    of slices (concatenated in order, e.g. boxes crossing the 0-degree
    meridian on a 0..360 longitude grid).
    """

    lat_slice: Any = dataclasses.field(default_factory=lambda: slice(None, None))
    lon_slice: Any = dataclasses.field(default_factory=lambda: slice(None, None))

    def apply(
        self, dataset: xr.Dataset | xr.DataArray, weights: xr.DataArray
    ) -> tuple[xr.Dataset | xr.DataArray, xr.DataArray]:
        lats = self.lat_slice if isinstance(self.lat_slice, list) else [self.lat_slice]
        lons = self.lon_slice if isinstance(self.lon_slice, list) else [self.lon_slice]

        lats = xr.concat([dataset.latitude.sel(latitude=s) for s in lats], dim="latitude")
        lons = xr.concat([dataset.longitude.sel(longitude=s) for s in lons], dim="longitude")

        weight_indexers: dict[str, Any] = {}
        if "latitude" in weights.dims:
            weight_indexers["latitude"] = lats
        if "longitude" in weights.dims:
            weight_indexers["longitude"] = lons

        return (
            dataset.sel(latitude=lats, longitude=lons),
            weights.sel(weight_indexers),
        )


@dataclasses.dataclass
class LandRegion(Region):
    """Selects land grid points via a land-sea mask (WB2 ``LandRegion``).

    With ``threshold=None`` (WB2 default in scripts/evaluate.py) the
    *fractional* mask values (0..1) multiply the weights; with a threshold
    the mask becomes boolean.
    """

    land_sea_mask: xr.DataArray
    threshold: float | None = None

    def apply(
        self, dataset: xr.Dataset | xr.DataArray, weights: xr.DataArray
    ) -> tuple[xr.Dataset | xr.DataArray, xr.DataArray]:
        land_weights = self.land_sea_mask
        # Make sure lsm has same dtype for lat/lon (float-exact coord alignment,
        # cf. learning L-001 — WB2 does the same astype guard).
        land_weights = land_weights.assign_coords(
            latitude=land_weights.latitude.astype(dataset.latitude.dtype),
            longitude=land_weights.longitude.astype(dataset.longitude.dtype),
        )
        if self.threshold is not None:
            land_weights = (land_weights > self.threshold).astype(float)
        return dataset, weights * land_weights


@dataclasses.dataclass
class CombinedRegion(Region):
    """Sequentially applies region selections (WB2 ``CombinedRegion``)."""

    regions: list[Region] = dataclasses.field(default_factory=list)

    def apply(
        self, dataset: xr.Dataset | xr.DataArray, weights: xr.DataArray
    ) -> tuple[xr.Dataset | xr.DataArray, xr.DataArray]:
        for region in self.regions:
            dataset, weights = region.apply(dataset, weights)
        return dataset, weights


# --------------------------------------------------------------------------- #
# Region box registry                                                          #
# --------------------------------------------------------------------------- #


def _s(start: float | None, stop: float | None) -> slice:
    return slice(start, stop)


# The 13 publicly documented boxes from scripts/evaluate.py @ 87a0abd
# (longitude values in the WB2 stores' own 0..360 convention; 360 - x == -x).
# 'extra-tropics' is public but NOT part of the published 34-region reference
# set (see module docstring) — kept here for completeness, not registered by
# default.
PUBLIC_BOX_SLICES: dict[str, dict[str, Any]] = {
    "global": {"lat": _s(None, None), "lon": _s(None, None)},
    "tropics": {"lat": _s(-20, 20), "lon": _s(None, None)},
    "extra-tropics": {"lat": [_s(None, -20), _s(20, None)], "lon": _s(None, None)},
    "northern-hemisphere": {"lat": _s(20, None), "lon": _s(None, None)},
    "southern-hemisphere": {"lat": _s(None, -20), "lon": _s(None, None)},
    "europe": {"lat": _s(35, 75), "lon": [_s(360 - 12.5, None), _s(0, 42.5)]},
    "north-america": {"lat": _s(25, 60), "lon": _s(360 - 120, 360 - 75)},
    "north-atlantic": {"lat": _s(25, 65), "lon": _s(360 - 70, 360 - 10)},
    "north-pacific": {"lat": _s(25, 60), "lon": _s(145, 360 - 130)},
    "east-asia": {"lat": _s(25, 60), "lon": _s(102.5, 150)},
    "ausnz": {"lat": _s(-45, -12.5), "lon": _s(120, 175)},
    "arctic": {"lat": _s(60, 90), "lon": _s(None, None)},
    "antarctic": {"lat": _s(-90, -60), "lon": _s(None, None)},
}

# Nominal wrapped bounds of the public 'europe' box, derived from
# PUBLIC_BOX_SLICES below: lon slices 347.5..360 (= -12.5..0 wrapped) + 0..42.5
# -> lon [-12.5, 42.5]; lat slice 35..75. Used as the ``region=`` argument of
# wfe.data_access.check_grid for the T-004 europe-subset stores (domain
# truncation detector, L-001): a store cut to fewer points than the box fails
# the coverage check loudly. Pinned by tests/test_regional_subset.py.
EUROPE_BOX_BOUNDS: tuple[float, float, float, float] = (-12.5, 42.5, 35.0, 75.0)

# The 5 boxes of the published 34-region set whose bounds are NOT public
# (see module docstring). Identified by experiments/EXP-003-wb2-protocol-
# calibration/02_identify_regions.py: exhaustive grid-index box search over
# the per-gridpoint MSE map (698 inits, 2022-01-01 00:00 .. 2022-12-15 12:00),
# scored against all 61 published reference lead times. Each box was the
# UNIQUE filter candidate and matches at float-noise level; the `_land`
# cross-check (boolean mask lsm > 0) matches too. Bounds are the canonical
# half-grid-step cell boundaries of the selected grid points (0.75 deg margins
# >> the ~1e-14 float noise of the store coordinates, so the selection is
# exact); geographically they are plausible (N-Africa/Sahara, S-Africa,
# S-America, W/Central-Asia, SE-Asia).
EMPIRICAL_BOX_SLICES: dict[str, dict[str, Any]] = {
    "northern-africa": {
        "lat": _s(5.25, 32.25),                      # grid points 6.0 .. 31.5
        "lon": [_s(347.25, None), _s(0, 38.25)],     # 348..358.5 (= -12..-1.5) + 0..37.5
        "match": {"max_rel_dev_rmse": 5.651e-16, "land_max_rel_dev": 5.433e-16},
    },
    "southern-africa": {
        "lat": _s(-29.25, 5.25),                     # grid points -28.5 .. 4.5
        "lon": _s(12.75, 38.25),                     # grid points 13.5 .. 37.5
        "match": {"max_rel_dev_rmse": 3.799e-16, "land_max_rel_dev": 3.751e-16},
    },
    "south-america": {
        "lat": _s(-39.75, 5.25),                     # grid points -39.0 .. 4.5
        "lon": _s(284.25, 315.75),                   # grid points 285..315 (= -75..-45)
        "match": {"max_rel_dev_rmse": 8.002e-16, "land_max_rel_dev": 6.231e-16},
    },
    "west-asia": {
        "lat": _s(15.75, 60.75),                     # grid points 16.5 .. 60.0
        "lon": _s(42.75, 102.75),                    # grid points 43.5 .. 102.0
        "match": {"max_rel_dev_rmse": 3.931e-16, "land_max_rel_dev": 4.826e-16},
    },
    "south-east-asia": {
        "lat": _s(-12.75, 24.75),                    # grid points -12.0 .. 24.0
        "lon": _s(95.25, 125.25),                    # grid points 96.0 .. 124.5
        "match": {"max_rel_dev_rmse": 5.763e-16, "land_max_rel_dev": 3.904e-16},
    },
}

# --------------------------------------------------------------------------- #
# Applicability guard for the calibrated constants                            #
# --------------------------------------------------------------------------- #

# The calibrated constants in this module (:data:`EMPIRICAL_BOX_SLICES`, the
# ``land_threshold=0.0`` default of :func:`wb2_regions`) and the
# ``INIT_TIME_RANGE`` constant of ``pipeline/01_evaluate_wb2_replication.py``
# were calibrated exclusively against this published reference file
# (EXP-003, 2026-12-23; match ~1e-14..1e-15). Applying them to a different
# dataset, year or grid would silently produce wrong comparisons, so the eval
# stage checks the reference before computing any metric.
REFERENCE_DATASET = "ens_mean_vs_era5_240x121_2022"


class ApplicabilityError(ValueError):
    """Raised when calibrated constants are applied to a different reference."""


def check_calibrated_constants_applicable(reference_stem: str) -> None:
    """Raise :class:`ApplicabilityError` unless ``reference_stem`` is :data:`REFERENCE_DATASET`.

    ``reference_stem`` is the published reference file name without extension,
    e.g. ``"ens_mean_vs_era5_240x121_2022"`` from
    ``gs://weatherbench2/benchmark_results/ens_mean_vs_era5_240x121_2022.nc``.
    The evaluation stage calls this before any metric so that a different
    dataset/year/grid fails loudly instead of silently applying constants
    calibrated for the 2022 ens_mean_vs_era5 240x121 reference.
    """
    if reference_stem != REFERENCE_DATASET:
        raise ApplicabilityError(
            f"calibrated constants (EMPIRICAL_BOX_SLICES, the land_threshold=0.0 "
            f"default, and the eval stage's INIT_TIME_RANGE) are only valid for "
            f"the published reference {REFERENCE_DATASET!r}, not {reference_stem!r}. "
            f"Recalibrate first via experiments/EXP-003-wb2-protocol-calibration/ "
            f"(init-range scan + region box search) before evaluating "
            f"{reference_stem!r}."
        )

# The 17 box names of the published reference files (region coordinate of
# gs://weatherbench2/benchmark_results/ens_mean_vs_era5_240x121_2022.nc,
# verified 2026-12-23) — each also exists as a '<name>_land' variant.
REFERENCE_BOX_NAMES: tuple[str, ...] = (
    "global",
    "tropics",
    "northern-hemisphere",
    "southern-hemisphere",
    "europe",
    "north-america",
    "north-atlantic",
    "north-pacific",
    "east-asia",
    "ausnz",
    "arctic",
    "antarctic",
    "northern-africa",
    "southern-africa",
    "south-america",
    "west-asia",
    "south-east-asia",
)


def _box_source(name: str) -> str:
    if name in EMPIRICAL_BOX_SLICES:
        return "empirical"
    if name in PUBLIC_BOX_SLICES:
        return "public"
    raise KeyError(f"no box definition for region {name!r}")


def box_slices(name: str) -> dict[str, Any]:
    """The lat/lon slices of a registered box (public or empirical)."""
    if name in EMPIRICAL_BOX_SLICES:
        return EMPIRICAL_BOX_SLICES[name]
    if name in PUBLIC_BOX_SLICES:
        return PUBLIC_BOX_SLICES[name]
    raise KeyError(
        f"no box definition for region {name!r} — public boxes: "
        f"{sorted(PUBLIC_BOX_SLICES)}; empirical: {sorted(EMPIRICAL_BOX_SLICES)}"
    )


def make_box_region(name: str) -> SliceRegion:
    """Build the SliceRegion for a registered box name."""
    spec = box_slices(name)
    return SliceRegion(lat_slice=spec["lat"], lon_slice=spec["lon"])


def wb2_regions(
    land_sea_mask: xr.DataArray | None = None,
    *,
    box_names: Iterable[str] = REFERENCE_BOX_NAMES,
    include_land: bool = True,
    land_threshold: float | None = 0.0,
) -> dict[str, Region]:
    """The WB2 evaluation regions as ``{name: Region}``.

    Default: the 17 boxes of the published reference set plus their ``_land``
    variants (34 regions, matching the reference NetCDFs exactly). Land
    variants multiply the latitude weights with the land-sea mask thresholded
    at ``land_threshold`` (WB2 ``LandRegion`` semantics). **Default
    ``land_threshold=0.0`` (boolean mask ``lsm > 0``) is empirically
    calibrated against the published reference curves (EXP-003, match
    ~1e-15); pass ``land_threshold=None`` for the public script's fractional
    mask semantics (deviates ~10–20% from the published ``_land`` curves).
    Land variants require the mask and raise loudly without it.
    """
    regions: dict[str, Region] = {}
    for name in box_names:
        box = make_box_region(name)
        regions[name] = box
        if include_land:
            if land_sea_mask is None:
                raise ValueError(
                    f"land variant {name + '_land'!r} requested but no land_sea_mask "
                    "given — pass the ERA5 land_sea_mask DataArray"
                )
            regions[f"{name}_land"] = CombinedRegion(
                regions=[
                    box,
                    LandRegion(land_sea_mask=land_sea_mask, threshold=land_threshold),
                ]
            )
    return regions


def region_box_bounds(
    name: str, longitude: Iterable[float], latitude: Iterable[float]
) -> tuple[float, float, float, float]:
    """Actual selected domain of a box on a given grid: (lon_min, lon_max, lat_min, lat_max).

    Longitudes are returned wrapped to -180..180 (the convention
    ``wfe.data_access.check_grid(region=...)`` expects). Evaluated on the real
    grid values, so the bounds describe the points actually selected.
    """
    lon = np.asarray(list(longitude), dtype="float64")
    lat = np.asarray(list(latitude), dtype="float64")
    spec = box_slices(name)
    region = SliceRegion(lat_slice=spec["lat"], lon_slice=spec["lon"])
    coord_da = xr.DataArray(
        np.zeros((lat.size, lon.size)),
        dims=("latitude", "longitude"),
        coords={"latitude": lat, "longitude": lon},
    )
    weights = latitude_weights(lat)
    sliced, _ = region.apply(coord_da, weights)
    sel_lon = np.asarray(sliced.longitude.values, dtype="float64")
    sel_lat = np.asarray(sliced.latitude.values, dtype="float64")
    if sel_lon.size == 0 or sel_lat.size == 0:
        raise ValueError(f"region {name!r} selects no grid points on this grid")
    lon_w = (sel_lon + 180.0) % 360.0 - 180.0
    return (float(lon_w.min()), float(lon_w.max()), float(sel_lat.min()), float(sel_lat.max()))


def region_source_summary() -> dict[str, str]:
    """{region name: 'public' | 'empirical' | 'undefined'} for all reference boxes + land variants.

    'undefined' marks reference regions without a box definition yet — reported
    loudly in reports, never silently dropped (selection itself still raises).
    """
    out: dict[str, str] = {}
    for name in REFERENCE_BOX_NAMES:
        src = _box_source(name) if has_box(name) else "undefined"
        out[name] = src
        out[f"{name}_land"] = src
    return out


def has_box(name: str) -> bool:
    """True when a box definition (public or empirical) exists for ``name``."""
    return name in PUBLIC_BOX_SLICES or name in EMPIRICAL_BOX_SLICES


def missing_box_names(names: Iterable[str] = REFERENCE_BOX_NAMES) -> list[str]:
    """Reference box names without any definition yet (loud, never silent)."""
    return [n for n in names if not has_box(n)]


# --------------------------------------------------------------------------- #
# Regional subset cutting for local stores (ticket T-004 download stage)       #
# --------------------------------------------------------------------------- #


def cut_box_subset(
    ds: xr.Dataset,
    box_name: str,
    variables: Iterable[str],
    *,
    round_decimals: int = 9,
    lon_target: str = "-180..180",
) -> xr.Dataset:
    """Cut ``ds`` to a registered box and prepare it for local storage.

    Used by the T-004 download stage for every WB2 subset store (member
    forecast, ERA5 truth, ERA5 climatology). All steps are lazy — no data is
    loaded; the returned Dataset still reads through to the remote store.

    Steps:
    1. Slice to the box with WB2 ``SliceRegion`` semantics (label slices on the
       store's own coordinates, inclusive; boxes crossing the 0° meridian are
       concatenated in slice order).
    2. Compute the latitude weights on the **full** grid
       (:func:`latitude_weights`) and slice them with the same region — WB2
       semantics (weights are computed on the full grid, then sliced; the
       weighted mean renormalizes by the weight sum over the selected points,
       so the full-grid normalization cancels). Computing them on the already
       cut grid would be WRONG: :func:`latitude_weights` extends the edge cell
       bounds to the poles, which on a cut grid would give the box's edge rows
       polar-sized weights.
    3. Normalize longitudes (wrap to ``lon_target``, sort, de-noise — L-001
       causes 1+2) and de-noise the latitude coordinate (round to
       ``round_decimals``; the WB2 stores carry ~1e-14 float noise, e.g.
       74.99999999999997 for 75.0).
    4. Attach the boxed weights as a ``latitude_weights`` data variable
       **by position, never by coordinate alignment**: xarray aligns on
       coordinates with an inner float-exact join, so assigning a DataArray
       whose coordinates carry float noise would silently drop rows (L-001).

    Returns the subset Dataset (dimension order preserved, longitude sorted in
    ``lon_target`` convention, ``latitude_weights`` attached on ``latitude``).
    Raises loudly on unknown boxes, missing variables/coordinates, or an empty
    selection.
    """
    spec = box_slices(box_name)  # raises KeyError loudly for unknown boxes
    region = SliceRegion(lat_slice=spec["lat"], lon_slice=spec["lon"])
    variables = list(variables)
    missing = [v for v in variables if v not in ds]
    if missing:
        raise KeyError(f"variables {missing} not present in the dataset (have {sorted(ds.data_vars)})")
    sub = ds[variables]
    for coord in ("latitude", "longitude"):
        if coord not in sub.coords:
            raise KeyError(f"dataset has no {coord!r} coordinate — cannot cut box {box_name!r}")
    w_full = latitude_weights(sub.latitude.values)
    sub, w_box = region.apply(sub, w_full)
    if sub.latitude.size == 0 or sub.longitude.size == 0:
        raise ValueError(f"box {box_name!r} selects no grid points on this grid")
    box_lat = sub.latitude.values.copy()
    sub = normalize_longitude(sub, target=lon_target, round_decimals=round_decimals)
    sub = sub.assign_coords(latitude=np.round(sub.latitude.values, decimals=round_decimals))
    # attach the boxed weights by POSITION (L-001: never by coordinate alignment)
    if w_box.latitude.size != sub.latitude.size or not np.allclose(
        w_box.latitude.values, box_lat, atol=1e-6, rtol=0
    ):
        raise ValueError(
            f"boxed latitude weights (n={w_box.latitude.size}) do not align with the "
            f"subset latitude coordinate (n={sub.latitude.size}) — refusing to attach "
            "them by coordinate alignment (L-001)"
        )
    sub = sub.assign(latitude_weights=("latitude", np.asarray(w_box.values, dtype="float64")))
    return sub
