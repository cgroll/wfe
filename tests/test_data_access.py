"""Tests for wfe/data_access.py — ticket T-001.

The longitude normalization test cases (0-360 vs -180/180) reproduce the
L-001 failure mode loudly: the ACC in the predecessor prototype
(sibling-project-a) ran on 19 of 37 longitudes because of (1) a missing
0..360 -> -180..180 normalization and (2) float noise that passes allclose
but fails xarray's float-exact inner join. These tests pin both causes — on
synthetic grids and on the real old predecessor-prototype artifacts — so the
check can never pass silently again.

Run: uv run pytest tests/ -v
"""

from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from wfe.data_access import (
    GridMismatchError,
    WB2_DATASETS,
    assert_grid,
    check_grid,
    convert_prediction_timedelta,
    detect_ensemble_dim,
    inner_join_survivors,
    longitude_convention,
    normalize_longitude,
    open_local,
    open_wb2,
    wrap_longitude,
)
from wfe.paths import ExternalPathsError, ProjPaths

paths = ProjPaths()

# Europe region of the old predecessor-prototype config europe_2022_v1.yaml
# (sibling-project-a; the evaluation that silently ran on 19/37 longitudes).
EUROPE_REGION = (-12.5, 42.5, 35.0, 75.0)  # lon_min, lon_max, lat_min, lat_max


def _prototype_artifacts_available() -> bool:
    """True when the old predecessor-prototype artifacts are configured and
    present locally (gitignored local config + holding); False otherwise —
    the requiring tests skip instead of erroring on a fresh checkout."""
    try:
        return paths.external_prototype_climatology_europe.exists()
    except ExternalPathsError:
        return False


PROTOTYPE_ARTIFACTS_AVAILABLE = _prototype_artifacts_available()


def _gcs_reachable() -> bool:
    try:
        import gcsfs

        fs = gcsfs.GCSFileSystem(token="anon")
        fs.ls("gs://weatherbench2/datasets/era5/")
        return True
    except Exception:
        return False


requires_prototype = pytest.mark.skipif(
    not PROTOTYPE_ARTIFACTS_AVAILABLE,
    reason="old predecessor-prototype artifacts not available (external holding; "
           "needs the gitignored wfe/external_paths.local.yaml)",
)
requires_network = pytest.mark.skipif(
    not _gcs_reachable(), reason="gs://weatherbench2 not reachable"
)


# --------------------------------------------------------------------------- #
# helpers                                                                     #
# --------------------------------------------------------------------------- #


def make_ds(lon, lat=(30.0, 45.0), *, ensemble_dim=None, n_ensemble=2, lead=None):
    """Minimal dataset on a lon/lat grid for check_grid tests."""
    lon = np.asarray(lon, dtype="float64")
    lat = np.asarray(lat, dtype="float64")
    dims = {"longitude": lon.size, "latitude": lat.size}
    coords = {"longitude": lon, "latitude": lat}
    shape = (lon.size, lat.size)
    if ensemble_dim:
        dims[ensemble_dim] = n_ensemble
        coords[ensemble_dim] = np.arange(n_ensemble)
        shape = (n_ensemble,) + shape
    if lead is not None:
        dims["prediction_timedelta"] = len(lead)
        coords["prediction_timedelta"] = np.asarray(lead)
        shape = shape + (len(lead),)
    data = np.zeros(shape, dtype="float32")
    dim_names = ([ensemble_dim] if ensemble_dim else []) + ["longitude", "latitude"] + (
        ["prediction_timedelta"] if lead is not None else []
    )
    return xr.Dataset({"var": (dim_names, data)}, coords=coords)


# --------------------------------------------------------------------------- #
# longitude convention classification                                           #
# --------------------------------------------------------------------------- #


def test_longitude_convention_classification():
    assert longitude_convention([0, 90, 180, 270, 358.5]) == "0..360"
    assert longitude_convention([-180, -90, 0, 90, 179.5]) == "-180..180"
    assert longitude_convention([6.0, 7.5, 9.0, 15.0]) == "ambiguous"  # fits both
    assert longitude_convention([-10.0, 0.0, 190.0]) == "mixed"


def test_wrap_longitude():
    np.testing.assert_array_equal(
        wrap_longitude([0, 90, 180, 270, 358.5], "-180..180"),
        [0, 90, -180, -90, -1.5],
    )
    np.testing.assert_array_equal(
        wrap_longitude([-12, -1.5, 0, 42], "0..360"), [348, 358.5, 0, 42]
    )


# --------------------------------------------------------------------------- #
# L-001 synthetic reproduction: convention mismatch (0-360 vs -180/180)         #
# --------------------------------------------------------------------------- #


def test_convention_mismatch_fails_loudly():
    """Same nominal grid, different conventions -> check must FAIL, not pass."""
    lon_360 = np.arange(0, 360, 1.5)  # 0..358.5 (WB2 GCS convention)
    lon_180 = np.arange(-180, 180, 1.5)  # -180..178.5
    ref = make_ds(lon_360)
    other = make_ds(lon_180)

    report = check_grid("wb2_style", ref, "normalized", other, expect="same")

    assert not report.ok
    failed_names = {c.name for c in report.failed}
    assert "longitude_convention" in failed_names
    assert "exact_join[longitude]" in failed_names
    # the exact join keeps only the overlap that happens to match bitwise
    survivors = inner_join_survivors(lon_360, lon_180)
    assert survivors < lon_360.size
    with pytest.raises(GridMismatchError):
        assert_grid("wb2_style", ref, "normalized", other, expect="same")


def test_convention_mismatch_fixed_by_explicit_normalization():
    """After normalize_longitude on both sides the same pair must pass."""
    lon_360 = np.arange(0, 360, 1.5)
    lon_180 = np.arange(-180, 180, 1.5)
    ref = normalize_longitude(make_ds(lon_360), "-180..180")
    other = normalize_longitude(make_ds(lon_180), "-180..180")

    report = check_grid("wb2_norm", ref, "normalized", other, expect="same")
    assert report.ok, report.to_markdown()


def test_regional_convention_mismatch_same_domain_fails_loudly():
    """Explicit 0-360 vs -180/180 case at regional scale (the L-001 setup):
    the SAME Europe domain stored once in 0..360 (347.5..360 + 0..42) and once
    normalized (-12..42). Numerically different values -> the convention check
    and the exact join must fail loudly, even though the domain is identical.
    Only explicit normalization makes the pair join-safe."""
    lon_360 = np.concatenate([np.arange(348, 360, 1.5), np.arange(0, 43.5, 1.5)])
    lon_180 = np.arange(-12, 43.5, 1.5)
    assert lon_360.size == lon_180.size == 37

    ds_360 = make_ds(lon_360)
    ds_180 = make_ds(lon_180)
    assert longitude_convention(lon_360) == "0..360"
    assert longitude_convention(lon_180) == "-180..180"

    report = check_grid("europe_0_360", ds_360, "europe_neg180_180", ds_180, expect="same")
    assert not report.ok
    failed = {c.name for c in report.failed}
    assert "longitude_convention" in failed
    assert "exact_join[longitude]" in failed
    # raw inner join keeps only the bitwise overlap (0..42), not the domain
    assert inner_join_survivors(lon_360, lon_180) == 29

    # after explicit normalization both represent the identical clean grid
    fixed = check_grid(
        "europe_0_360_norm", normalize_longitude(ds_360),
        "europe_neg180_180", ds_180, expect="same",
    )
    assert fixed.ok, fixed.to_markdown()


# --------------------------------------------------------------------------- #
# L-001 synthetic reproduction: float noise passes allclose, fails the join     #
# --------------------------------------------------------------------------- #


def test_float_noise_passes_allclose_but_fails_exact_join():
    """The core L-001 trap: 7.5 vs 7.499999999999999.

    allclose says 'same grid', but xarray's inner+exact join silently drops
    the noisy points. The check must catch this via the join simulation.
    """
    clean = np.arange(0, 43.5, 1.5)  # 0, 1.5, ..., 42 (29 values)
    noisy = clean.copy()
    noisy[5] = 7.499999999999999  # WB2 GCS float noise (observed bitwise)
    noisy[7] = 10.499999999999998
    noisy[10] = 14.999999999999998

    ref = make_ds(clean)
    other = make_ds(noisy)

    # precondition: allclose really does pass (this is what makes it silent)
    assert np.allclose(np.sort(clean), np.sort(noisy), atol=1e-6, rtol=0)
    # precondition: the exact join really does drop points
    assert inner_join_survivors(clean, noisy) < clean.size

    report = check_grid("clean", ref, "noisy", other, expect="same")

    assert not report.ok
    statuses = {c.name: c.status for c in report.checks}
    assert statuses["allclose[longitude]"] == "pass"  # tolerance comparison passes
    assert statuses["exact_join[longitude]"] == "fail"  # but the join drops points
    with pytest.raises(GridMismatchError):
        assert_grid("clean", ref, "noisy", other, expect="same")


def test_normalize_longitude_denoises_floats():
    """normalize_longitude must remove the float noise, not just wrap."""
    noisy = np.array([0.0, 1.5, 7.499999999999999, 10.499999999999998, 41.99999999999999])
    ds = make_ds(noisy)
    out = normalize_longitude(ds, "-180..180")
    result = out["longitude"].values
    np.testing.assert_array_equal(result, [0.0, 1.5, 7.5, 10.5, 42.0])
    # and the de-noised grid joins bitwise-cleanly with a clean grid
    clean = make_ds([0.0, 1.5, 7.5, 10.5, 42.0])
    assert inner_join_survivors(result, clean["longitude"].values) == 5


# --------------------------------------------------------------------------- #
# further grid checks                                                           #
# --------------------------------------------------------------------------- #


def test_coordinate_length_mismatch_fails():
    ref = make_ds(np.arange(-12, 43.5, 1.5))  # 37 longitudes
    other = make_ds(np.arange(0, 43.5, 1.5))  # 29 longitudes (truncated domain)
    report = check_grid("full", ref, "truncated", other, expect="same")
    assert not report.ok
    assert "coordinate_lengths" in {c.name for c in report.failed}


def test_region_coverage_detects_domain_truncation():
    """L-001 cause 1: Europe cut to 0..42 E instead of -12.5..42.5 E."""
    full = make_ds(np.arange(-12, 43.5, 1.5), lat=np.arange(36, 75.5, 1.5))
    truncated = make_ds(np.arange(0, 43.5, 1.5), lat=np.arange(36, 75.5, 1.5))
    report = check_grid(
        "full", full, "truncated", truncated, expect="same", region=EUROPE_REGION
    )
    assert not report.ok
    coverage = {c.name: c.status for c in report.checks if c.name.startswith("region_coverage")}
    assert coverage["region_coverage[full]"] == "pass"
    assert coverage["region_coverage[truncated]"] == "fail"


def test_subset_mode_accepts_contained_grid():
    ref = make_ds(np.arange(-180, 180, 1.5))  # global
    other = make_ds(np.arange(-12, 43.5, 1.5))  # regional subset
    report = check_grid("global", ref, "regional", other, expect="subset")
    assert report.ok, report.to_markdown()


def test_ensemble_dimension_name_mismatch_fails():
    """WB2 naming trap: 'number' (IFS ENS) vs 'sample' (GenCast)."""
    a = make_ds(np.arange(0, 43.5, 1.5), ensemble_dim="number", n_ensemble=50)
    b = make_ds(np.arange(0, 43.5, 1.5), ensemble_dim="sample", n_ensemble=50)
    assert detect_ensemble_dim(a) == "number"
    assert detect_ensemble_dim(b) == "sample"
    report = check_grid("ifs_ens", a, "gencast", b, expect="same")
    assert not report.ok
    assert "ensemble_dimension" in {c.name for c in report.failed}


def test_ensemble_dimension_same_name_passes_and_one_sided_warns():
    a = make_ds(np.arange(0, 43.5, 1.5), ensemble_dim="number", n_ensemble=50)
    b = make_ds(np.arange(0, 43.5, 1.5), ensemble_dim="number", n_ensemble=50)
    assert check_grid("a", a, "b", b, expect="same").ok

    c = make_ds(np.arange(0, 43.5, 1.5))  # no ensemble dim
    report = check_grid("a", a, "c", c, expect="same")
    statuses = {c.name: c.status for c in report.checks}
    assert statuses["ensemble_dimension"] == "warn"


def test_prediction_timedelta_unit_checks():
    hours = make_ds(np.arange(0, 43.5, 1.5), lead=[0, 6, 12])
    hours["prediction_timedelta"].attrs["units"] = "hours"
    days = make_ds(np.arange(0, 43.5, 1.5), lead=[0, 1, 2])
    days["prediction_timedelta"].attrs["units"] = "days"

    report = check_grid("hours_ds", hours, "days_ds", days, expect="same")
    assert not report.ok
    assert "lead_time_unit" in {c.name for c in report.failed}

    # integer lead time without units attribute -> warn (unit must be confirmed)
    bare = make_ds(np.arange(0, 43.5, 1.5), lead=[0, 6, 12])
    report2 = check_grid("hours_ds", hours, "bare", bare, expect="same")
    statuses = {c.name: c.status for c in report2.checks}
    assert statuses["lead_time_unit[bare]"] == "warn"


def test_convert_prediction_timedelta():
    ds = make_ds(np.arange(0, 43.5, 1.5), lead=[0, 6, 12, 24])
    ds["prediction_timedelta"].attrs["units"] = "hours"
    out = convert_prediction_timedelta(ds)
    assert np.issubdtype(out["prediction_timedelta"].dtype, np.timedelta64)
    assert out["prediction_timedelta"].values[1] == np.timedelta64(6, "h")

    ds_days = make_ds(np.arange(0, 43.5, 1.5), lead=[0, 1, 2])
    ds_days["prediction_timedelta"].attrs["units"] = "days"
    out_days = convert_prediction_timedelta(ds_days)
    assert out_days["prediction_timedelta"].values[1] == np.timedelta64(1, "D")

    # no units attribute and no explicit unit -> must raise, not guess
    bare = make_ds(np.arange(0, 43.5, 1.5), lead=[0, 6, 12])
    with pytest.raises(ValueError):
        convert_prediction_timedelta(bare)


def test_inner_join_survivors_uses_xarray_semantics():
    a = np.array([0.0, 1.5, 7.5])
    b = np.array([0.0, 1.5, 7.499999999999999])
    assert inner_join_survivors(a, b) == 2  # the noisy 7.5... is dropped
    assert inner_join_survivors(a, a) == 3


# --------------------------------------------------------------------------- #
# L-001 reproduction on the REAL old predecessor-prototype artifacts          #
# --------------------------------------------------------------------------- #


@requires_prototype
def test_l001_old_climatology_artifact_fails_loudly():
    """Acceptance criterion: the check must fail loudly on the old climatology
    artifact and reproduce the ACC-on-19/37-longitudes failure mode."""
    forecast = open_local(paths.external_prototype_forecast_pangu_europe)
    climatology = open_local(paths.external_prototype_climatology_europe)

    # preconditions from L-001 (verified bitwise on 2026-12-23)
    assert forecast.sizes["longitude"] == 37
    assert climatology.sizes["longitude"] == 29
    assert longitude_convention(forecast["longitude"].values) == "-180..180"
    # 0..42 fits both conventions numerically -> "ambiguous"; the missing
    # normalization shows up as truncation (lengths/coverage) + join loss,
    # which is what the checks below must catch loudly.
    assert longitude_convention(climatology["longitude"].values) == "ambiguous"

    report = check_grid(
        "old_forecast", forecast, "old_climatology", climatology,
        expect="same", region=EUROPE_REGION,
    )

    # the check must FAIL — not pass silently
    assert not report.ok
    failed = {c.name for c in report.failed}
    assert "coordinate_lengths" in failed
    assert "exact_join[longitude]" in failed
    assert "region_coverage[old_climatology]" in failed
    assert "region_coverage[old_forecast]" not in failed

    # the exact-join simulation reproduces the L-001 number: 19 of 37
    survivors = inner_join_survivors(
        forecast["longitude"].values, climatology["longitude"].values
    )
    assert survivors == 19

    # and the real xarray subtraction (what ACC.compute_chunk does) keeps 19
    a = forecast["2m_temperature"].isel(time=0, prediction_timedelta=0)
    b = climatology["2m_temperature"].isel(hour=0, dayofyear=0)
    diff = a - b
    assert diff.sizes["longitude"] == 19

    with pytest.raises(GridMismatchError):
        assert_grid(
            "old_forecast", forecast, "old_climatology", climatology,
            expect="same", region=EUROPE_REGION,
        )


@requires_prototype
def test_l001_normalization_fixes_noise_but_not_domain_truncation():
    """Both L-001 causes are independent: de-noising raises the join from 19
    to 29 survivors, but the missing western longitudes (domain truncation)
    remain — region coverage must still fail."""
    forecast = open_local(paths.external_prototype_forecast_pangu_europe)
    climatology = open_local(paths.external_prototype_climatology_europe)

    fc_norm = normalize_longitude(forecast, "-180..180")
    cl_norm = normalize_longitude(climatology, "-180..180")

    survivors_before = inner_join_survivors(
        forecast["longitude"].values, climatology["longitude"].values
    )
    survivors_after = inner_join_survivors(
        fc_norm["longitude"].values, cl_norm["longitude"].values
    )
    assert survivors_before == 19
    assert survivors_after == 29  # float noise fixed...
    assert survivors_after < forecast.sizes["longitude"]  # ...but domain still cut

    report = check_grid(
        "old_forecast_norm", fc_norm, "old_climatology_norm", cl_norm,
        expect="same", region=EUROPE_REGION,
    )
    assert not report.ok
    statuses = {c.name: c.status for c in report.checks}
    # convention is fixed by the explicit normalization...
    assert statuses["longitude_convention"] == "pass"
    # ...but the domain truncation remains and must still fail loudly
    assert "coordinate_lengths" in {c.name for c in report.failed}
    assert "region_coverage[old_climatology_norm]" in {c.name for c in report.failed}


@requires_prototype
def test_old_forecast_vs_observations_pass_positive_control():
    """Positive control: the two normalized old artifacts join cleanly."""
    forecast = open_local(paths.external_prototype_forecast_pangu_europe)
    observations = open_local(paths.external_prototype_observations_europe)
    report = check_grid(
        "old_forecast", forecast, "old_observations", observations,
        expect="same", region=EUROPE_REGION,
    )
    assert report.ok, report.to_markdown()


# --------------------------------------------------------------------------- #
# real WB2 GCS + local holding (network)                                        #
# --------------------------------------------------------------------------- #


@requires_network
def test_wb2_era5_vs_wb2_climatology_positive_control():
    """Two real WB2 GCS stores on the same 240x121 grid must pass (L-001
    verified them bitwise identical)."""
    era5 = open_wb2("era5_6h_240x121")
    clim = open_wb2("era5_hourly_climatology_240x121")
    report = check_grid("wb2_era5", era5, "wb2_climatology", clim, expect="same")
    assert report.ok, report.to_markdown()


@requires_network
def test_wb2_vs_local_holding_subset_after_normalization():
    """One WB2 dataset vs one local holding: convention mismatch must fail
    loudly first; after explicit normalization the local grid must be
    verified as a safe subset of the WB2 grid."""
    try:
        zarr_files = sorted(paths.external_era5_z500_6h.glob("*.zarr"))
    except ExternalPathsError as e:
        pytest.skip(f"local ERA5 Z500 holding not configured: {e}")
    if not zarr_files:
        pytest.skip("local ERA5 Z500 holding not available")
    era5 = open_wb2("era5_6h_240x121")
    local = open_local(zarr_files[-1])

    # raw: convention mismatch (WB2 0..360 vs local -180..180) -> loud failure
    raw = check_grid("wb2_era5", era5, "local_z500", local, expect="subset")
    assert not raw.ok
    assert "longitude_convention" in {c.name for c in raw.failed}

    # after explicit normalization on both sides -> safe subset
    era5_norm = normalize_longitude(era5, "-180..180")
    local_norm = normalize_longitude(local, "-180..180")
    report = check_grid(
        "wb2_era5_norm", era5_norm, "local_z500_norm", local_norm, expect="subset"
    )
    assert report.ok, report.to_markdown()


@requires_network
def test_wb2_ifs_ens_conventions_detected():
    """The WB2 ifs_ens store must expose ensemble dim 'number' and integer
    prediction_timedelta with units=hours (convertible to timedelta64)."""
    ds = open_wb2("ifs_ens_240x121")
    assert detect_ensemble_dim(ds) == "number"
    info = ds["prediction_timedelta"]
    assert np.issubdtype(info.dtype, np.integer)
    assert info.attrs.get("units") == "hours"
    converted = convert_prediction_timedelta(ds)
    assert np.issubdtype(converted["prediction_timedelta"].dtype, np.timedelta64)


# --------------------------------------------------------------------------- #
# repo hygiene                                                                  #
# --------------------------------------------------------------------------- #


def test_no_hardcoded_absolute_paths():
    """Acceptance criterion: paths only via wfe/paths.py."""
    # constructed from parts so this file itself matches no absolute-path scan
    home_prefix = "/" + "home" + "/"
    repo = paths.project_path
    offenders = []
    for folder in ("wfe", "pipeline", "tests", "tools"):
        for py in (repo / folder).rglob("*.py"):
            text = py.read_text(encoding="utf-8")
            for lineno, line in enumerate(text.splitlines(), start=1):
                if home_prefix in line and "RESEARCH_ROOT" not in line:
                    offenders.append(f"{py.relative_to(repo)}:{lineno}: {line.strip()}")
    assert not offenders, "hardcoded absolute paths found:\n" + "\n".join(offenders)


def test_report_paths_are_inside_project():
    assert paths.grid_check_report_md.is_relative_to(paths.project_path)
    assert paths.grid_check_report_json.is_relative_to(paths.project_path)
    assert str(paths.grid_check_report_md).startswith(str(paths.reports_path))


def test_wb2_registry_urls_are_anonymous_gcs():
    for name, url in WB2_DATASETS.items():
        assert url.startswith("gs://weatherbench2/"), name


# --------------------------------------------------------------------------- #
# T-003: open_local must read classic NetCDF-3 files (WB2 benchmark results)   #
# --------------------------------------------------------------------------- #


def _write_netcdf(path: Path, fmt: str) -> None:
    ds = xr.Dataset(
        {"t2m": (("x",), np.array([1.0, 2.0, 3.0], dtype="float32"))},
        coords={"x": np.array([10, 20, 30], dtype="int32")},
    )
    ds.to_netcdf(path, engine="netcdf4", format=fmt)


def test_open_local_reads_netcdf3_classic_and_netcdf4(tmp_path: Path):
    """The published WB2 benchmark results are NetCDF-3 64-bit offset files,
    which h5netcdf cannot open ('file signature not found') — open_local must
    dispatch on the magic bytes (T-003 added the netcdf4 engine path)."""
    nc3 = tmp_path / "classic.nc"
    nc4 = tmp_path / "hdf5.nc"
    _write_netcdf(nc3, "NETCDF3_64BIT_OFFSET")
    _write_netcdf(nc4, "NETCDF4")
    assert nc3.read_bytes()[:3] == b"CDF"
    assert nc4.read_bytes()[:8] == b"\x89HDF\r\n\x1a\n"

    ds3 = open_local(nc3)
    ds4 = open_local(nc4)
    assert ds3["t2m"].values.tolist() == [1.0, 2.0, 3.0]
    assert ds4["t2m"].values.tolist() == [1.0, 2.0, 3.0]
    assert ds3.attrs["wfe_source"] == str(nc3)


def test_netcdf_engine_rejects_unknown_signature(tmp_path: Path):
    from wfe.data_access import _netcdf_engine

    bad = tmp_path / "bad.nc"
    bad.write_bytes(b"NOTANCDF file content")
    with pytest.raises(ValueError, match="signature"):
        _netcdf_engine(bad)


def test_open_local_reads_real_wb2_reference_if_downloaded():
    """Positive control on the real T-003 reference file (skipped if absent)."""
    ref = paths.wb2_reference_nc
    if not ref.exists():
        pytest.skip("T-003 reference NetCDF not downloaded")
    ds = open_local(ref)
    assert "rmse.2m_temperature" in ds.data_vars
    assert ds.sizes["region"] == 34 and ds.sizes["lead_time"] == 61
