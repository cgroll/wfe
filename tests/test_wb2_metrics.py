"""Tests for wfe/wb2_metrics.py — ticket T-003 (WB2-compatible metric semantics).

Pins the equivalence between the fast numpy path (RegionAverager) and the
xarray reference path (spatial_average, verbatim WB2 _spatial_average), the
MSE/RMSE aggregation order (sqrt AFTER time averaging), and the per-init
streaming computation incl. loud availability masking.

Run: uv run pytest tests/test_wb2_metrics.py -v
"""

from __future__ import annotations

import numpy as np
import pytest
import xarray as xr

from wfe.regions import CombinedRegion, LandRegion, SliceRegion, latitude_weights
from wfe.wb2_metrics import (
    RegionAverager,
    build_region_averager,
    build_region_averagers,
    compute_per_init_spatial_mse,
    mse_chunk,
    rmse_from_mse,
    spatial_average,
)

LAT = np.arange(-90.0, 90.0 + 1.5, 1.5)
LON = np.arange(0.0, 360.0, 1.5)


def _grid_da(data, lat=LAT, lon=LON):
    return xr.DataArray(
        data, dims=("latitude", "longitude"), coords={"latitude": lat, "longitude": lon}
    )


def _lsm(fill=1.0):
    return xr.DataArray(
        np.full((LAT.size, LON.size), fill, dtype="float32"),
        dims=("latitude", "longitude"),
        coords={"latitude": LAT, "longitude": LON},
    )


# --------------------------------------------------------------------------- #
# spatial_average (xarray reference path)                                      #
# --------------------------------------------------------------------------- #


def test_spatial_average_global_matches_manual_weighted_mean():
    rng = np.random.default_rng(42)
    data = _grid_da(rng.standard_normal((LAT.size, LON.size)))
    w = latitude_weights(LAT)
    result = spatial_average(data, w)
    manual = (w.values[:, None] * data.values).sum() / w.values.sum() / LON.size * LON.size
    # weighted mean over lat+lon: sum(w*x)/sum(w) with w broadcast over lon
    w2d = np.broadcast_to(w.values[:, None], data.shape)
    manual = (w2d * data.values).sum() / w2d.sum()
    assert np.isclose(float(result), manual)


def test_spatial_average_region_slices_and_renormalizes():
    rng = np.random.default_rng(1)
    data = _grid_da(rng.standard_normal((LAT.size, LON.size)))
    w = latitude_weights(LAT)
    region = SliceRegion(lat_slice=slice(35, 75), lon_slice=[slice(347.5, None), slice(0, 42.5)])
    result = spatial_average(data, w, region=region)
    sliced, sw = region.apply(data, w)
    manual = float(sliced.weighted(sw).mean(["latitude", "longitude"]))
    assert np.isclose(float(result), manual)
    # and the region really selected 37 longitudes x 27 latitudes
    assert sliced.longitude.size == 37 and sliced.latitude.size == 27


def test_spatial_average_zero_weight_points_do_not_poison_with_nan():
    """WB2 sets data to 0 where weight == 0 before averaging (0*NaN must not propagate)."""
    data = _grid_da(np.full((LAT.size, LON.size), np.nan))
    data.values[:, :5] = 1.0  # only the first 5 lon columns are finite
    w = latitude_weights(LAT)
    lsm = _lsm(0.0)
    lsm.values[:, :5] = 1.0
    region = LandRegion(land_sea_mask=lsm)
    result = spatial_average(data, w, region=region)
    assert np.isfinite(float(result))
    assert np.isclose(float(result), 1.0)


def test_mse_chunk_and_rmse_sqrt_after_averaging():
    rng = np.random.default_rng(7)
    fc = _grid_da(rng.standard_normal((LAT.size, LON.size)) + 280.0)
    tr = _grid_da(rng.standard_normal((LAT.size, LON.size)) + 280.0)
    w = latitude_weights(LAT)
    mse = mse_chunk(fc, tr, w)
    manual = float((((fc - tr) ** 2).weighted(w.broadcast_like(fc)).mean(["latitude", "longitude"])))
    assert np.isclose(float(mse), manual)
    assert np.isclose(float(rmse_from_mse(mse)), np.sqrt(manual))


# --------------------------------------------------------------------------- #
# RegionAverager fast path == xarray reference path                            #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "region",
    [
        SliceRegion(),  # global
        SliceRegion(lat_slice=slice(-20, 20)),  # tropics
        SliceRegion(lat_slice=slice(35, 75), lon_slice=[slice(347.5, None), slice(0, 42.5)]),  # europe
        SliceRegion(lat_slice=slice(25, 60), lon_slice=slice(145, 230)),  # north-pacific
        CombinedRegion(regions=[SliceRegion(lat_slice=slice(35, 75)), LandRegion(_lsm(0.3))]),
        LandRegion(_lsm(0.0)),  # all-zero weights must raise
    ],
)
def test_region_averager_matches_xarray_path(region):
    rng = np.random.default_rng(123)
    err2 = rng.standard_normal((4, LAT.size, LON.size)).astype("float32") ** 2  # (lead, lat, lon)
    w = latitude_weights(LAT)
    data = _grid_da(err2[0])
    if isinstance(region, LandRegion) and float(region.land_sea_mask.mean()) == 0.0:
        with pytest.raises(ValueError, match="weight sum"):
            build_region_averager("zero", region, LAT, LON)
        return
    avg = build_region_averager("test", region, LAT, LON)
    fast = avg.average(err2)  # (4,)
    for l in range(4):
        ref = float(spatial_average(_grid_da(err2[l]), w, region=region))
        assert np.isclose(fast[l], ref, rtol=1e-12, atol=1e-12), f"lead {l}"


def test_region_averager_handles_nan_like_wb2():
    """NaN at positive-weight points propagates; NaN at zero-weight points does not."""
    err2 = np.ones((2, LAT.size, LON.size), dtype="float32")
    err2[:, 60, 100] = np.nan  # equator, some longitude — positive weight
    lsm = _lsm(1.0)
    lsm.values[60, 100] = 0.0  # zero weight there
    region = CombinedRegion(regions=[SliceRegion(), LandRegion(lsm)])
    avg = build_region_averager("t", region, LAT, LON)
    out = avg.average(err2)
    assert np.isfinite(out).all()  # zero-weight NaN did not poison
    # now NaN at a positive-weight point must propagate
    err2[:, 60, 101] = np.nan
    out2 = avg.average(err2)
    assert np.isnan(out2).all()


def test_build_region_averagers_fails_loudly_on_empty_region():
    region = SliceRegion(lat_slice=slice(200, 300))  # no grid points
    with pytest.raises(ValueError, match="no grid points"):
        build_region_averager("nowhere", region, LAT, LON)


# --------------------------------------------------------------------------- #
# compute_per_init_spatial_mse                                                 #
# --------------------------------------------------------------------------- #


def _tiny_datasets():
    """2 inits x 3 leads (0, 6, 12 h) on a small grid; truth ends before the
    last valid time of init 2 -> availability masking must kick in loudly."""
    lat = np.array([-1.5, 0.0, 1.5])
    lon = np.array([0.0, 1.5, 3.0, 4.5])
    inits = np.array(["2022-01-01T00:00", "2022-01-01T12:00"], dtype="datetime64[ns]")
    leads_h = np.array([0, 6, 12], dtype="timedelta64[h]")
    rng = np.random.default_rng(5)
    fc_vals = 280.0 + rng.standard_normal((2, 3, lat.size, lon.size)).astype("float32")
    forecast = xr.DataArray(
        fc_vals,
        dims=("time", "prediction_timedelta", "latitude", "longitude"),
        coords={
            "time": inits,
            "prediction_timedelta": leads_h,
            "latitude": lat,
            "longitude": lon,
        },
        name="t2m",
    )
    # truth times: 2022-01-01 00, 06, 12, 18 — init2+12h = 2022-01-02 00:00 missing
    truth_times = np.array(
        ["2022-01-01T00:00", "2022-01-01T06:00", "2022-01-01T12:00", "2022-01-01T18:00"],
        dtype="datetime64[ns]",
    )
    tr_vals = 280.0 + rng.standard_normal((4, lat.size, lon.size)).astype("float32")
    truth = xr.DataArray(
        tr_vals,
        dims=("time", "latitude", "longitude"),
        coords={"time": truth_times, "latitude": lat, "longitude": lon},
        name="t2m",
    )
    return forecast, truth, lat, lon, inits, leads_h, fc_vals, tr_vals, truth_times


def test_compute_per_init_spatial_mse_alignment_and_availability():
    forecast, truth, lat, lon, inits, leads_h, fc_vals, tr_vals, truth_times = _tiny_datasets()
    w = latitude_weights(lat)
    region = SliceRegion()
    avg = build_region_averager("global", region, lat, lon)
    result = compute_per_init_spatial_mse(
        forecast, truth, {"global": avg},
        lead_time_dim="prediction_timedelta", init_time_dim="time", truth_time_dim="time",
        progress_every=0,
    )
    assert result.mse.shape == (2, 3, 1)
    # init 1 (00:00): valid times 00, 06, 12 — all available
    assert result.available[0].all()
    # init 2 (12:00): valid times 12, 18, 00(+1d) — last one missing
    assert result.available[1].tolist() == [True, True, False]
    assert np.isnan(result.mse[1, 2, 0]) and not np.isnan(result.mse[1, 0, 0])
    # manual check for init 1, lead 0: valid time 2022-01-01 00:00 -> truth index 0
    err2 = (fc_vals[0, 0] - tr_vals[0]) ** 2
    w2d = np.broadcast_to(w.values[:, None], err2.shape)
    manual = (w2d * err2).sum() / w2d.sum()
    assert np.isclose(result.mse[0, 0, 0], manual, rtol=1e-6)
    # init 2, lead 1: valid 18:00 -> truth index 3
    err2b = (fc_vals[1, 1] - tr_vals[3]) ** 2
    manualb = (w2d * err2b).sum() / w2d.sum()
    assert np.isclose(result.mse[1, 1, 0], manualb, rtol=1e-6)
    assert result.lead_hours.tolist() == [0, 6, 12]


def test_compute_per_init_spatial_mse_region_subset():
    forecast, truth, lat, lon, *_ = _tiny_datasets()
    regions = {
        "all": SliceRegion(),
        "west": SliceRegion(lon_slice=slice(0, 1.5)),
    }
    avgs = build_region_averagers(regions, lat, lon)
    result = compute_per_init_spatial_mse(
        forecast, truth, avgs, progress_every=0,
    )
    assert result.region_names == ["all", "west"]
    # west region mean must differ from global (different data)
    assert not np.isclose(result.mse[0, 0, 0], result.mse[0, 0, 1])
