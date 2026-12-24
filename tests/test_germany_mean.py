"""Tests for wfe/germany_mean.py — ticket T-005 (Germany-mean daily T2M p10).

Pins the loud unit handling (K vs degC — the two local holdings differ), the
area-weighted spatial mean (latitude cell-area weights, explicit ascending-
latitude sort, loud NaN/dim failures), the daily aggregation (exactly the four
synoptic steps per day, loud on partial days), the day-of-year quantile
climatology (leap-aligned groups, window selection, numpy linear quantile),
the threshold lookup (loud on NaN groups) and the below-threshold statistics
(per-year/per-month counts, spells incl. year-boundary crossing).

Run: uv run pytest tests/test_germany_mean.py -v
"""

from __future__ import annotations

import numpy as np
import pytest
import xarray as xr

from wfe.germany_mean import (
    area_weighted_spatial_mean,
    below_threshold_mask,
    counts_per_month,
    counts_per_year,
    daily_means,
    denoise_spatial_coordinates,
    find_spells,
    lookup_dayofyear_thresholds,
    quantile_climatology_by_dayofyear,
    regional_cell_area_weights,
    to_kelvin,
)


# --------------------------------------------------------------------------- #
# denoise_spatial_coordinates (L-001 float noise)                               #
# --------------------------------------------------------------------------- #


def test_denoise_removes_float_noise_and_sorts_latitude():
    """The WB2 subset's noisy coordinates (7.499999999999999, 47.99999999999999)
    must become exact grid values; descending latitude must become ascending."""
    ds = xr.Dataset(
        {"t2m": (("time", "latitude", "longitude"), np.zeros((1, 2, 2)))},
        coords={
            "time": np.array(["2020-01-01"], dtype="datetime64[ns]"),
            "latitude": np.array([51.00000000000001, 47.99999999999999]),  # descending + noisy
            "longitude": np.array([7.499999999999999, 14.999999999999998]),
        },
    )
    out = denoise_spatial_coordinates(ds)
    assert out.latitude.values.tolist() == [48.0, 51.0]
    assert out.longitude.values.tolist() == [7.5, 15.0]


def test_denoise_makes_exact_join_survive():
    """After de-noising, all WB2 common-domain points survive the exact inner
    join against the clean ERA5-DE 0.25 deg grid (L-002: simulate the join)."""
    from wfe.data_access import inner_join_survivors

    wb2_lon = np.array([6.0, 7.499999999999999, 9.0, 10.499999999999998, 12.0, 13.5, 14.999999999999998])
    wb2_lat = np.array([47.99999999999999, 49.5, 50.999999999999986, 52.49999999999999, 54.00000000000001, 55.499999999999986])
    era_lon = np.round(np.arange(6.0, 15.0 + 0.25, 0.25), 9)
    era_lat = np.round(np.arange(48.0, 55.5 + 0.25, 0.25), 9)
    # raw: the L-001 detector fires (silent data loss)
    assert inner_join_survivors(wb2_lon, era_lon) < wb2_lon.size
    assert inner_join_survivors(wb2_lat, era_lat) < wb2_lat.size
    # de-noised: everything survives
    ds = xr.Dataset(coords={"latitude": wb2_lat, "longitude": wb2_lon})
    clean = denoise_spatial_coordinates(ds)
    assert inner_join_survivors(clean.longitude.values, era_lon) == wb2_lon.size
    assert inner_join_survivors(clean.latitude.values, era_lat) == wb2_lat.size


def test_denoise_raises_on_missing_coords():
    ds = xr.Dataset(coords={"time": np.array(["2020-01-01"], dtype="datetime64[ns]")})
    with pytest.raises(KeyError):
        denoise_spatial_coordinates(ds)


# --------------------------------------------------------------------------- #
# to_kelvin                                                                      #
# --------------------------------------------------------------------------- #


def test_to_kelvin_passthrough_kelvin():
    da = xr.DataArray([280.0, 290.0], dims="time", coords={"time": [0, 1]}, name="t2m", attrs={"units": "K"})
    out = to_kelvin(da)
    assert out.values.tolist() == [280.0, 290.0]
    assert out.attrs["units"] == "K"
    assert out.dtype == np.float64


def test_to_kelvin_converts_degc():
    da = xr.DataArray([0.0, 10.0, -10.0], dims="time", coords={"time": [0, 1, 2]}, name="t2m", attrs={"units": "degC"})
    out = to_kelvin(da)
    assert out.values.tolist() == pytest.approx([273.15, 283.15, 263.15])
    assert out.attrs["units"] == "K"
    assert "unit_conversion" in out.attrs


def test_to_kelvin_raises_on_missing_units():
    da = xr.DataArray([280.0], dims="time", coords={"time": [0]}, name="t2m")
    with pytest.raises(ValueError, match="no 'units' attribute"):
        to_kelvin(da)


def test_to_kelvin_raises_on_unknown_units():
    da = xr.DataArray([280.0], dims="time", coords={"time": [0]}, name="t2m", attrs={"units": "furlongs"})
    with pytest.raises(ValueError, match="unrecognized units"):
        to_kelvin(da)


# --------------------------------------------------------------------------- #
# regional_cell_area_weights (F1: full-grid-equivalent, NOT pole-extended)      #
# --------------------------------------------------------------------------- #


def test_regional_weights_hand_computed():
    """Hand-computed cell areas for lats [48.0, 49.5, 51.0] (step 1.5 deg):
    bounds [47.25, 48.75, 50.25, 51.75] deg, w = sin differences."""
    w = regional_cell_area_weights([48.0, 49.5, 51.0])
    bounds_deg = np.array([47.25, 48.75, 50.25, 51.75])
    expected = np.sin(np.deg2rad(bounds_deg[1:])) - np.sin(np.deg2rad(bounds_deg[:-1]))
    assert w == pytest.approx(expected, rel=1e-12)


def test_regional_weights_match_full_grid_slice():
    """F1 core property: weights on a cut grid must equal the weights computed
    on the FULL source grid and then sliced (T-003 practice). Verified here
    against an explicit full global 1.5 deg grid (-90..90)."""
    full_lat = np.arange(-90.0, 90.0 + 1.5, 1.5)  # WB2 240x121 latitude grid
    # full-grid weights: midpoint bounds, pole extension ONLY at the true poles
    fb = np.deg2rad(np.concatenate([[-90.0], (full_lat[:-1] + full_lat[1:]) / 2, [90.0]]))
    w_full = np.sin(fb[1:]) - np.sin(fb[:-1])
    cut = np.array([48.0, 49.5, 51.0, 52.5, 54.0, 55.5])  # the WB2 Germany cut
    idx = [int(np.flatnonzero(full_lat == v)[0]) for v in cut]
    w_cut = regional_cell_area_weights(cut)
    assert w_cut == pytest.approx(w_full[idx], rel=1e-9)


def test_regional_weights_no_pole_extension_on_cut():
    """The F1 bug in numbers: on the WB2 Germany cut the southernmost row must
    NOT carry ~87% of the weight (pole extension); it carries ~18%."""
    cut = np.array([48.0, 49.5, 51.0, 52.5, 54.0, 55.5])
    w = regional_cell_area_weights(cut)
    shares = w / w.sum()
    assert shares[0] < 0.25          # pole-extended would be ~0.876
    assert shares[-1] < 0.25         # pole-extended would be ~0.092 (ok) but edge must stay sane
    assert shares.max() / shares.min() < 1.5  # near-equal rows at these latitudes


def test_regional_weights_raise_loudly():
    with pytest.raises(ValueError, match="at least 2 latitudes"):
        regional_cell_area_weights([48.0])
    with pytest.raises(ValueError, match="not strictly increasing"):
        regional_cell_area_weights([51.0, 48.0])
    with pytest.raises(ValueError, match="irregular"):
        regional_cell_area_weights([48.0, 49.5, 52.0])  # steps 1.5 and 2.5


# --------------------------------------------------------------------------- #
# area_weighted_spatial_mean                                                    #
# --------------------------------------------------------------------------- #


def _field(values, lats, lons, units="K"):
    """Build a (time, latitude, longitude) DataArray from a (lat, lon) block."""
    da = xr.DataArray(
        np.asarray(values, dtype="float32")[None, :, :].repeat(2, axis=0),
        dims=("time", "latitude", "longitude"),
        coords={
            "time": np.array(["2020-01-01T00:00", "2020-01-01T06:00"], dtype="datetime64[ns]"),
            "latitude": np.asarray(lats, dtype="float64"),
            "longitude": np.asarray(lons, dtype="float64"),
        },
        name="t2m",
        attrs={"units": units},
    )
    return da


def test_area_mean_constant_field_returns_constant():
    da = _field(np.full((2, 3), 285.0), [48.0, 51.0], [6.0, 9.0, 12.0])
    out = area_weighted_spatial_mean(da)
    assert out.dims == ("time",)
    assert out.values.tolist() == pytest.approx([285.0, 285.0])


def test_area_mean_latitude_weighting():
    """F1 regression test: weights must be FULL-GRID-EQUIVALENT cell areas
    (midpoint bounds, half-step edge extension — the T-003 practice), NOT
    pole-extended. Hand-computed expectation for lats [48.0, 49.5, 51.0]
    (regular step 1.5 deg):

        cell bounds = [47.25, 48.75, 50.25, 51.75] deg
        w_i = sin(bounds[i+1]) - sin(bounds[i])   (bounds in radians)

    With the old pole-extended weights the southernmost row would carry
    ~87% of the total weight (bounds extended to -90 deg); the test asserts
    the result is far from that wrong value.
    """
    lats = np.array([48.0, 49.5, 51.0])
    bounds_deg = np.array([47.25, 48.75, 50.25, 51.75])  # hand-computed
    w = np.sin(np.deg2rad(bounds_deg[1:])) - np.sin(np.deg2rad(bounds_deg[:-1]))
    w = w / w.sum()
    values = np.array([[280.0], [300.0], [320.0]])  # (lat, lon=1)
    expected = float((values[:, 0] * w).sum())
    da = _field(values, lats, [6.0])
    out = area_weighted_spatial_mean(da)
    assert out.values[0] == pytest.approx(expected, rel=1e-6)
    # contrast: the WRONG pole-extended weights (bounds to the poles) would give
    pole_bounds = np.deg2rad(np.concatenate([[-90.0], [48.75, 50.25], [90.0]]))
    w_pole = np.sin(pole_bounds[1:]) - np.sin(pole_bounds[:-1])
    w_pole = w_pole / w_pole.sum()
    wrong = float((values[:, 0] * w_pole).sum())
    assert w_pole[0] / w_pole.sum() > 0.8  # sanity: pole extension really is extreme here
    assert out.values[0] != pytest.approx(wrong, abs=1.0)
    # and it must differ from the unweighted mean (weights are not equal)
    assert out.values[0] != pytest.approx(300.0, abs=1e-3)


def test_area_mean_sorts_descending_latitude_explicitly():
    """The ERA5-DE holding stores latitude descending; the result must be
    identical to the ascending-latitude input (explicit sortby, not silent)."""
    values = np.array([[280.0, 282.0], [290.0, 292.0], [300.0, 302.0]])  # (lat, lon)
    lats_asc = [48.0, 51.0, 54.0]
    lons = [6.0, 9.0]
    asc = area_weighted_spatial_mean(_field(values, lats_asc, lons))
    desc = area_weighted_spatial_mean(_field(values[::-1], lats_asc[::-1], lons))
    assert desc.values.tolist() == pytest.approx(asc.values.tolist())


def test_area_mean_accepts_lon_lat_dim_order():
    """The WB2 holding stores dims (time, longitude, latitude)."""
    values = np.array([[280.0, 290.0], [282.0, 292.0], [284.0, 294.0]])  # (lon, lat)
    da = xr.DataArray(
        values[None, :, :].repeat(2, axis=0),
        dims=("time", "longitude", "latitude"),
        coords={
            "time": np.array(["2020-01-01T00:00", "2020-01-01T06:00"], dtype="datetime64[ns]"),
            "longitude": np.array([6.0, 9.0, 12.0]),
            "latitude": np.array([48.0, 51.0]),
        },
        name="t2m",
        attrs={"units": "K"},
    )
    out = area_weighted_spatial_mean(da)
    ref = area_weighted_spatial_mean(_field(values.T, [48.0, 51.0], [6.0, 9.0, 12.0]))
    assert out.values.tolist() == pytest.approx(ref.values.tolist())


def test_area_mean_raises_on_nan():
    values = np.array([[280.0, np.nan], [290.0, 292.0]])
    da = _field(values, [48.0, 51.0], [6.0, 9.0])
    with pytest.raises(ValueError, match="NaN/inf"):
        area_weighted_spatial_mean(da)


def test_area_mean_raises_on_wrong_dims():
    da = xr.DataArray(np.zeros((2, 2)), dims=("time", "latitude"), coords={"time": [0, 1], "latitude": [48.0, 51.0]})
    with pytest.raises(ValueError, match="expected dims"):
        area_weighted_spatial_mean(da)


# --------------------------------------------------------------------------- #
# daily_means                                                                   #
# --------------------------------------------------------------------------- #


def _series_6h(values, start="2020-01-01T00:00"):
    t0 = np.datetime64(start, "ns")
    times = t0 + np.arange(len(values)).astype("timedelta64[h]") * 6
    return xr.DataArray(np.asarray(values, dtype="float64"), dims=("time",), coords={"time": times}, name="t2m")


def test_daily_means_average_of_four_synoptic_steps():
    s = _series_6h([280.0, 282.0, 284.0, 286.0, 290.0, 292.0, 294.0, 296.0])
    out = daily_means(s)
    assert out.values.tolist() == pytest.approx([283.0, 293.0])
    assert (out.time.values == np.array(["2020-01-01T00:00", "2020-01-02T00:00"], dtype="datetime64[ns]")).all()


def test_daily_means_raises_on_partial_day():
    s = _series_6h([280.0, 282.0, 284.0])  # only 3 steps
    with pytest.raises(ValueError, match="without exactly 4 steps"):
        daily_means(s)


def test_daily_means_raises_on_non_6hourly():
    times = np.array(["2020-01-01T00:00", "2020-01-01T03:00", "2020-01-01T06:00", "2020-01-01T09:00",
                      "2020-01-01T12:00", "2020-01-01T15:00", "2020-01-01T18:00", "2020-01-01T21:00"],
                     dtype="datetime64[ns]")
    s = xr.DataArray(np.zeros(8), dims=("time",), coords={"time": times})
    with pytest.raises(ValueError, match="not strictly 6-hourly"):
        daily_means(s)


def test_daily_means_raises_on_non_synoptic_hours():
    times = np.array(["2020-01-01T01:00", "2020-01-01T07:00", "2020-01-01T13:00", "2020-01-01T19:00"],
                     dtype="datetime64[ns]")
    s = xr.DataArray(np.zeros(4), dims=("time",), coords={"time": times})
    with pytest.raises(ValueError, match="unexpected hours"):
        daily_means(s)


def test_daily_means_raises_on_nan():
    s = _series_6h([280.0, np.nan, 284.0, 286.0])
    with pytest.raises(ValueError, match="NaN/inf"):
        daily_means(s)


# --------------------------------------------------------------------------- #
# quantile_climatology_by_dayofyear + lookup                                    #
# --------------------------------------------------------------------------- #


def _daily_series(values, start="2020-01-01"):
    t0 = np.datetime64(start, "D")
    times = (t0 + np.arange(len(values)).astype("timedelta64[D]")).astype("datetime64[ns]")
    return xr.DataArray(np.asarray(values, dtype="float64"), dims=("time",), coords={"time": times}, name="t2m")


def test_quantile_climatology_hand_computed():
    """Two years of daily data; p10 per day-of-year = numpy linear quantile
    over the 2 yearly samples of each group."""
    # year 2020 (leap): days 1..60 -> values 100..159; 2021: same days -> 200..259
    v2020 = np.arange(100.0, 100.0 + 366)
    v2021 = np.arange(200.0, 200.0 + 365)
    daily = _daily_series(np.concatenate([v2020, v2021]), start="2020-01-01")
    clim = quantile_climatology_by_dayofyear(daily, 0.10)
    # doy 1 (Jan 1): samples {100, 200} -> linear p10 = 100 + 0.1*(200-100) = 110
    assert clim["quantile"].sel(dayofyear=1).item() == pytest.approx(110.0)
    # doy 60 (Feb 29): only the leap year 2020 contributes -> single sample 159
    assert clim["quantile"].sel(dayofyear=60).item() == pytest.approx(159.0)
    assert clim.n_samples.sel(dayofyear=60).item() == 1
    assert clim.n_samples.sel(dayofyear=1).item() == 2
    # doy 61 (Mar 1): 2020 value 160, 2021 value 259 (2021 Mar 1 = day 60 of 2021)
    assert clim["quantile"].sel(dayofyear=61).item() == pytest.approx(160.0 + 0.1 * (259.0 - 160.0))


def test_quantile_climatology_window_selection():
    """The window selects inclusively; samples outside it are excluded."""
    # 3 years, Jan 1 values 100 (2019), 200 (2020), 300 (2021)
    values = np.concatenate([
        np.full(365, 100.0),  # 2019
        np.full(366, 200.0),  # 2020
        np.full(365, 300.0),  # 2021
    ])
    daily = _daily_series(values, start="2019-01-01")
    clim = quantile_climatology_by_dayofyear(daily, 0.10, window=("2020-01-01", "2020-12-31"))
    assert clim["quantile"].sel(dayofyear=1).item() == pytest.approx(200.0)
    assert clim.n_samples.sel(dayofyear=1).item() == 1
    assert clim.attrs["window"] == "2020-01-01..2020-12-31 (inclusive)"
    # full record: Jan 1 samples {100, 200, 300} -> p10 = 100 + 0.1*... numpy linear
    full = quantile_climatology_by_dayofyear(daily, 0.10)
    expected = np.quantile([100.0, 200.0, 300.0], 0.10)
    assert full["quantile"].sel(dayofyear=1).item() == pytest.approx(expected)
    assert full.n_samples.sel(dayofyear=1).item() == 3


def test_quantile_climatology_raises_on_gap():
    daily = _daily_series([1.0, 2.0, 3.0], start="2020-01-01")
    daily = daily.isel(time=[0, 2])  # gap
    with pytest.raises(ValueError, match="not strictly daily"):
        quantile_climatology_by_dayofyear(daily, 0.10)


def test_quantile_climatology_raises_on_empty_window():
    daily = _daily_series(np.zeros(10), start="2020-01-01")
    with pytest.raises(ValueError, match="selects no data"):
        quantile_climatology_by_dayofyear(daily, 0.10, window=("1990-01-01", "1990-12-31"))


def test_lookup_dayofyear_thresholds_gather_and_loud_nan():
    clim = xr.Dataset(
        {"quantile": (("dayofyear",), np.arange(1.0, 367.0))},
        coords={"dayofyear": np.arange(1, 367)},
    )
    out = lookup_dayofyear_thresholds(clim["quantile"], np.array(["2021-01-01", "2021-03-01", "2020-02-29"], dtype="datetime64[D]"))
    # Jan 1 -> doy 1 -> 1.0; Mar 1 -> doy 61 -> 61.0; Feb 29 -> doy 60 -> 60.0
    assert out.tolist() == [1.0, 61.0, 60.0]
    # NaN group raises loudly
    clim_nan = clim.copy()
    clim_nan["quantile"][60] = np.nan  # doy 61
    with pytest.raises(ValueError, match="without samples"):
        lookup_dayofyear_thresholds(clim_nan["quantile"], np.array(["2021-03-01"], dtype="datetime64[D]"))


def test_lookup_raises_on_noncanonical_coordinate():
    clim = xr.DataArray(np.zeros(366), dims=("dayofyear",), coords={"dayofyear": np.arange(366)})  # 0..365
    with pytest.raises(ValueError, match="not 1..366"):
        lookup_dayofyear_thresholds(clim, np.array(["2021-01-01"], dtype="datetime64[D]"))


def test_below_threshold_mask_strictly_below():
    daily = _daily_series([100.0, 200.0, 300.0], start="2021-01-01")
    clim = xr.Dataset(
        {"quantile": (("dayofyear",), np.full(366, 200.0))},
        coords={"dayofyear": np.arange(1, 367)},
    )
    mask = below_threshold_mask(daily, clim["quantile"])
    # strictly below: 100 < 200 True; 200 < 200 False; 300 < 200 False
    assert mask.values.tolist() == [True, False, False]


# --------------------------------------------------------------------------- #
# counts + spells                                                               #
# --------------------------------------------------------------------------- #


def test_counts_per_year_and_month():
    # 2020-12-30 .. 2021-01-03 (5 days): mask True on Dec 31 + Jan 1 + Jan 2
    times = np.arange(np.datetime64("2020-12-30"), np.datetime64("2021-01-04")).astype("datetime64[ns]")
    mask = xr.DataArray([False, True, True, True, False], dims=("time",), coords={"time": times})
    per_year = counts_per_year(mask)
    assert per_year.year.values.tolist() == [2020, 2021]
    assert per_year.below_days.values.tolist() == [1, 2]
    assert per_year.total_days.values.tolist() == [2, 3]
    per_month = counts_per_month(mask)
    assert per_month.below_days.sel(month=12).item() == 1
    assert per_month.below_days.sel(month=1).item() == 2
    assert per_month.total_days.sel(month=12).item() == 2
    assert per_month.total_days.sel(month=1).item() == 3


def test_find_spells_including_year_boundary():
    times = np.arange(np.datetime64("2020-12-30"), np.datetime64("2021-01-04")).astype("datetime64[ns]")
    mask = xr.DataArray([False, True, True, True, False], dims=("time",), coords={"time": times})
    spells = find_spells(mask)
    assert spells.sizes["spell"] == 1
    assert spells.spell_length_days.values.tolist() == [3]
    assert spells.spell_start.values[0] == np.datetime64("2020-12-31")
    assert spells.spell_end.values[0] == np.datetime64("2021-01-02")


def test_find_spells_sorted_by_length_and_empty():
    times = np.arange(np.datetime64("2021-01-01"), np.datetime64("2021-01-11")).astype("datetime64[ns]")
    mask = xr.DataArray([True, True, False, True, False, False, True, True, True, False], dims=("time",), coords={"time": times})
    spells = find_spells(mask)
    assert spells.spell_length_days.values.tolist() == [3, 2, 1]
    empty = find_spells(xr.DataArray(np.zeros(10, dtype=bool), dims=("time",), coords={"time": times}))
    assert empty.sizes["spell"] == 0


def test_counts_raise_on_gap():
    times = np.array(["2021-01-01", "2021-01-03"], dtype="datetime64[ns]")
    mask = xr.DataArray([True, False], dims=("time",), coords={"time": times})
    with pytest.raises(ValueError, match="not strictly daily"):
        counts_per_year(mask)
    with pytest.raises(ValueError, match="not strictly daily"):
        find_spells(mask)
