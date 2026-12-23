"""Tests for wfe/regions.py — ticket T-003 (WB2 region definitions + latitude weights).

Pins the adopted WB2 semantics: the latitude weight formula (WB2 paper /
metrics.get_lat_weights), xarray label-slice region selection (inclusive,
list-of-slices for boxes crossing 0 degrees), fractional land-sea-mask
weights for `_land` variants, and the public box definitions from
scripts/evaluate.py @ 87a0abd.

Run: uv run pytest tests/test_regions.py -v
"""

from __future__ import annotations

import numpy as np
import pytest
import xarray as xr

from wfe.regions import (
    CombinedRegion,
    LandRegion,
    PUBLIC_BOX_SLICES,
    REFERENCE_BOX_NAMES,
    SliceRegion,
    box_slices,
    latitude_weights,
    make_box_region,
    missing_box_names,
    region_box_bounds,
    region_source_summary,
    wb2_regions,
)

# WB2 240x121 grid coordinates (1.5 degree, longitude 0..360, latitude -90..90)
LON = np.arange(0.0, 360.0, 1.5)
LAT = np.arange(-90.0, 90.0 + 1.5, 1.5)


def _coord_da(lat=LAT, lon=LON):
    return xr.DataArray(
        np.zeros((lat.size, lon.size)),
        dims=("latitude", "longitude"),
        coords={"latitude": lat, "longitude": lon},
    )


# --------------------------------------------------------------------------- #
# latitude weights                                                             #
# --------------------------------------------------------------------------- #


def test_latitude_weights_formula():
    """WB2 formula: w(i) = (sin(upper) - sin(lower)) / mean_i(...), cell bounds
    at midpoints extended to the poles."""
    w = latitude_weights(LAT)
    assert w.dims == ("latitude",)
    assert np.isclose(w.values.mean(), 1.0)
    # equator cell has the largest weight, pole cells the smallest
    assert w.values[60] == w.values.max()  # latitude 0
    assert w.values[0] < 0.01 and w.values[-1] < 0.01  # +-90
    # exact check for the equator cell: bounds -0.75..0.75 deg
    bounds = np.concatenate([[-90.0], (LAT[:-1] + LAT[1:]) / 2, [90.0]])
    raw = np.diff(np.sin(np.deg2rad(bounds)))
    expected_equator = np.sin(np.deg2rad(0.75)) - np.sin(np.deg2rad(-0.75))
    assert np.isclose(raw[60], expected_equator)
    assert np.isclose(w.values[60], expected_equator / raw.mean())


def test_latitude_weights_rejects_non_increasing():
    with pytest.raises(ValueError, match="increasing"):
        latitude_weights([90.0, 0.0, -90.0])
    with pytest.raises(ValueError):
        latitude_weights([])


def test_latitude_weights_symmetry():
    w = latitude_weights(LAT)
    assert np.allclose(w.values, w.values[::-1])


# --------------------------------------------------------------------------- #
# SliceRegion semantics (xarray label slices, inclusive, list concat)          #
# --------------------------------------------------------------------------- #


def test_slice_region_inclusive_bounds():
    da = _coord_da()
    w = latitude_weights(LAT)
    region = SliceRegion(lat_slice=slice(35, 75), lon_slice=slice(0, 42.5))
    sliced, sw = region.apply(da, w)
    # 35 is not on the grid -> first selected latitude is 36; 75 is on the grid
    assert sliced.latitude.values[0] == 36.0
    assert sliced.latitude.values[-1] == 75.0
    assert sliced.longitude.values[0] == 0.0
    assert sliced.longitude.values[-1] == 42.0
    assert sw.latitude.values[0] == 36.0


def test_slice_region_list_concatenates_in_order():
    """WB2 europe box: lon slices [347.5.., 0..42.5] concatenated (not sorted)."""
    da = _coord_da()
    w = latitude_weights(LAT)
    region = make_box_region("europe")
    sliced, _ = region.apply(da, w)
    lons = sliced.longitude.values
    assert lons.size == 37  # 29 (0..42) + 8 (348..358.5)
    assert lons[0] == 348.0 and lons[7] == 358.5  # first slice first
    assert lons[8] == 0.0 and lons[-1] == 42.0
    assert sliced.latitude.values[0] == 36.0 and sliced.latitude.values[-1] == 75.0


def test_public_box_definitions_match_wb2_source():
    """The 12 reference boxes with public definitions match scripts/evaluate.py."""
    expected = {
        "global": (slice(None, None), slice(None, None)),
        "tropics": (slice(-20, 20), slice(None, None)),
        "northern-hemisphere": (slice(20, None), slice(None, None)),
        "southern-hemisphere": (slice(None, -20), slice(None, None)),
        "europe": (slice(35, 75), [slice(347.5, None), slice(0, 42.5)]),
        "north-america": (slice(25, 60), slice(240, 285)),
        "north-atlantic": (slice(25, 65), slice(290, 350)),
        "north-pacific": (slice(25, 60), slice(145, 230)),
        "east-asia": (slice(25, 60), slice(102.5, 150)),
        "ausnz": (slice(-45, -12.5), slice(120, 175)),
        "arctic": (slice(60, 90), slice(None, None)),
        "antarctic": (slice(-90, -60), slice(None, None)),
    }

    def norm(s):
        if isinstance(s, list):
            return [(x.start, x.stop) for x in s]
        return (s.start, s.stop)

    for name, (lat_s, lon_s) in expected.items():
        spec = box_slices(name)
        assert norm(spec["lat"]) == norm(lat_s), name
        assert norm(spec["lon"]) == norm(lon_s), name
    # extra-tropics is public but not part of the reference set
    assert "extra-tropics" in PUBLIC_BOX_SLICES
    assert "extra-tropics" not in REFERENCE_BOX_NAMES


def test_tropics_selects_grid_points_within_minus20_to_20():
    """slice(-20, 20) is inclusive but -20/20 are not on the 1.5-degree grid
    (-90 + 1.5k), so the selected points are -19.5 .. 19.5."""
    da = _coord_da()
    sliced, _ = make_box_region("tropics").apply(da, latitude_weights(LAT))
    assert sliced.latitude.values[0] == -19.5
    assert sliced.latitude.values[-1] == 19.5
    assert sliced.latitude.size == 27


# --------------------------------------------------------------------------- #
# LandRegion / CombinedRegion                                                  #
# --------------------------------------------------------------------------- #


def test_land_region_multiplies_fractional_mask():
    da = _coord_da()
    w = latitude_weights(LAT)
    lsm = xr.DataArray(
        np.linspace(0, 1, LON.size * LAT.size).reshape(LAT.size, LON.size).astype("float32"),
        dims=("latitude", "longitude"),
        coords={"latitude": LAT.astype("float32"), "longitude": LON.astype("float32")},
    )
    region = LandRegion(land_sea_mask=lsm)
    _, w2 = region.apply(da, w)
    assert w2.dims == ("latitude", "longitude")
    # fractional mask multiplies the weights (threshold=None)
    assert np.isclose(w2.values[0, 0], w.values[0] * float(lsm.values[0, 0]))
    # coordinate dtype guard: lsm float32 coords cast to dataset float64
    assert w2.latitude.dtype == np.float64


def test_land_region_threshold_makes_boolean():
    da = _coord_da()
    w = latitude_weights(LAT)
    rng = np.random.default_rng(0)
    lsm = xr.DataArray(
        rng.random((LAT.size, LON.size)).astype("float32"),
        dims=("latitude", "longitude"),
        coords={"latitude": LAT, "longitude": LON},
    )
    _, w2 = LandRegion(land_sea_mask=lsm, threshold=0.5).apply(da, w)
    ratio = w2.values / w.values[:, None]
    assert set(np.unique(ratio)) <= {0.0, 1.0}  # boolean mask, not fractions


def test_combined_region_applies_sequentially():
    da = _coord_da()
    w = latitude_weights(LAT)
    lsm = xr.DataArray(
        np.ones((LAT.size, LON.size), dtype="float32"),
        dims=("latitude", "longitude"),
        coords={"latitude": LAT, "longitude": LON},
    )
    lsm.values[:, :10] = 0.0
    combined = CombinedRegion(regions=[SliceRegion(lat_slice=slice(35, 75)), LandRegion(lsm)])
    sliced, w2 = combined.apply(da, w)
    assert sliced.latitude.values[0] == 36.0
    assert w2.values.shape == (sliced.latitude.size, sliced.longitude.size)
    assert (w2.values[:, :10] == 0).all()


# --------------------------------------------------------------------------- #
# registry                                                                     #
# --------------------------------------------------------------------------- #


def test_wb2_regions_requires_lsm_for_land_variants():
    with pytest.raises(ValueError, match="land_sea_mask"):
        wb2_regions(None, box_names=["global"])


def test_wb2_regions_builds_box_and_land_variant():
    lsm = xr.DataArray(
        np.ones((LAT.size, LON.size), dtype="float32"),
        dims=("latitude", "longitude"),
        coords={"latitude": LAT, "longitude": LON},
    )
    regions = wb2_regions(lsm, box_names=["global", "europe"])
    assert set(regions) == {"global", "global_land", "europe", "europe_land"}
    assert isinstance(regions["europe"], SliceRegion)
    assert isinstance(regions["europe_land"], CombinedRegion)


def test_wb2_regions_default_land_threshold_is_boolean_gt_zero():
    """Calibrated against the published reference curves (EXP-003): the `_land`
    variants use a boolean mask `lsm > 0` (default land_threshold=0.0), not the
    public script's fractional mask — a cell with land fraction 0.3 counts as
    fully land."""
    lsm = xr.DataArray(
        np.full((LAT.size, LON.size), 0.3, dtype="float32"),
        dims=("latitude", "longitude"),
        coords={"latitude": LAT, "longitude": LON},
    )
    regions = wb2_regions(lsm, box_names=["global"])
    da = _coord_da()
    w = latitude_weights(LAT)
    _, w2 = regions["global_land"].apply(da, w)
    assert np.allclose(w2.values, np.broadcast_to(w.values[:, None], w2.shape))  # boolean 1.0
    # explicit fractional semantics still available via land_threshold=None
    regions_frac = wb2_regions(lsm, box_names=["global"], land_threshold=None)
    _, w2f = regions_frac["global_land"].apply(da, w)
    assert np.allclose(w2f.values, 0.3 * np.broadcast_to(w.values[:, None], w2f.shape))


def test_missing_box_names_lists_undefined_reference_regions():
    """The 5 non-public boxes must be reported loudly until identified (EXP-003)."""
    from wfe.regions import EMPIRICAL_BOX_SLICES

    missing = missing_box_names()
    for name in REFERENCE_BOX_NAMES:
        defined = name in PUBLIC_BOX_SLICES or name in EMPIRICAL_BOX_SLICES
        assert (name in missing) == (not defined)


def test_region_source_summary_covers_all_reference_regions():
    summary = region_source_summary()
    assert len(summary) == 2 * len(REFERENCE_BOX_NAMES)
    for name in REFERENCE_BOX_NAMES:
        assert summary[name] in ("public", "empirical", "undefined")
        assert summary[f"{name}_land"] == summary[name]
    # until EXP-003 identifies them, the 5 non-public boxes are 'undefined'
    from wfe.regions import EMPIRICAL_BOX_SLICES

    for name in ("northern-africa", "southern-africa", "south-america", "west-asia", "south-east-asia"):
        expected = "empirical" if name in EMPIRICAL_BOX_SLICES else "undefined"
        assert summary[name] == expected


def test_region_box_bounds_europe_on_wb2_grid():
    bounds = region_box_bounds("europe", LON, LAT)
    lon_min, lon_max, lat_min, lat_max = bounds
    assert (lon_min, lon_max) == (-12.0, 42.0)  # 348..358.5 wrapped + 0..42
    assert (lat_min, lat_max) == (36.0, 75.0)


def test_region_box_bounds_global():
    lon_min, lon_max, lat_min, lat_max = region_box_bounds("global", LON, LAT)
    assert (lon_min, lon_max) == (-180.0, 178.5)
    assert (lat_min, lat_max) == (-90.0, 90.0)


def test_make_box_region_unknown_name_raises_loudly():
    with pytest.raises(KeyError):
        make_box_region("atlantis")


# --------------------------------------------------------------------------- #
# Applicability guard for the calibrated constants (review follow-up T-003)   #
# --------------------------------------------------------------------------- #


def test_calibrated_constants_guard_accepts_the_calibrated_reference():
    from wfe.regions import REFERENCE_DATASET, check_calibrated_constants_applicable

    assert REFERENCE_DATASET == "ens_mean_vs_era5_240x121_2022"
    check_calibrated_constants_applicable(REFERENCE_DATASET)  # must not raise
    check_calibrated_constants_applicable("ens_mean_vs_era5_240x121_2022")


def test_calibrated_constants_guard_raises_on_other_reference():
    from wfe.regions import ApplicabilityError, check_calibrated_constants_applicable

    for other in ("ens_mean_vs_era5_240x121_2020", "pangu_vs_era5_240x121_2022",
                  "ens_mean_vs_era5_64x32_2022", "ens_mean_vs_hres_t0_240x121_2022"):
        with pytest.raises(ApplicabilityError, match="only valid for"):
            check_calibrated_constants_applicable(other)
