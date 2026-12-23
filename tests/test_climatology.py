"""Tests for wfe/climatology.py — ticket T-004 (D-001 quantile climatology).

Pins the time conventions (leap-aligned canonical day-of-year, synoptic hour
indices with loud failures), the quantile climatology computation (group
values, sample counts, empty groups, loud NaN handling) and the threshold
lookup at valid times (gather correctness, loud failures on misaligned
climatology coordinates / missing groups / non-synoptic hours).

Run: uv run pytest tests/test_climatology.py -v
"""

from __future__ import annotations

import numpy as np
import pytest
import xarray as xr

from wfe.climatology import (
    ALLOWED_SYNOPTIC_HOURS,
    N_DAYOFYEAR,
    canonical_dayofyear,
    compute_event_frequency,
    compute_quantile_climatology,
    lookup_climatology_field,
    lookup_quantile_thresholds,
    synoptic_hour_index,
)


# --------------------------------------------------------------------------- #
# canonical_dayofyear (leap-aligned)                                           #
# --------------------------------------------------------------------------- #


def test_canonical_dayofyear_leap_alignment():
    """Feb 29 is always day 60 and Mar 1 always day 61 — in leap AND non-leap years.

    Leap-aligned convention: every (month, day) maps to a fixed group via the
    leap year 2000, so Dec 31 is always day 366 (non-leap years simply never
    produce the Feb-29 group 60)."""
    times = np.array([
        "2019-01-01", "2019-02-28", "2019-03-01", "2019-12-30", "2019-12-31",
        "2020-01-01", "2020-02-28", "2020-02-29", "2020-03-01", "2020-12-31",
        "2000-02-29",  # the reference leap year itself
    ], dtype="datetime64[D]")
    doy = canonical_dayofyear(times)
    assert doy.tolist() == [1, 59, 61, 365, 366, 1, 59, 60, 61, 366, 60]


def test_canonical_dayofyear_ignores_time_of_day():
    times = np.array(["2020-02-29T00:00", "2020-02-29T18:00", "2021-03-01T06:00"], dtype="datetime64[ns]")
    assert canonical_dayofyear(times).tolist() == [60, 60, 61]


def test_canonical_dayofyear_shape_preserved():
    times = np.array([["2020-02-29", "2020-03-01"], ["2019-03-01", "2019-12-31"]], dtype="datetime64[D]")
    doy = canonical_dayofyear(times)
    assert doy.shape == (2, 2)
    assert doy.tolist() == [[60, 61], [61, 366]]


# --------------------------------------------------------------------------- #
# synoptic_hour_index                                                          #
# --------------------------------------------------------------------------- #


def test_synoptic_hour_index_allowed_hours():
    times = np.array(["2022-01-01T00:00", "2022-01-01T06:00", "2022-01-01T12:00", "2022-01-01T18:00"],
                     dtype="datetime64[ns]")
    assert synoptic_hour_index(times).tolist() == [0, 1, 2, 3]
    assert ALLOWED_SYNOPTIC_HOURS == (0, 6, 12, 18)


def test_synoptic_hour_index_raises_loudly_on_other_hours():
    times = np.array(["2022-01-01T03:00", "2022-01-01T23:00"], dtype="datetime64[ns]")
    with pytest.raises(ValueError, match="not allowed synoptic hours"):
        synoptic_hour_index(times)


# --------------------------------------------------------------------------- #
# compute_quantile_climatology                                                 #
# --------------------------------------------------------------------------- #


def _synthetic_clim_da():
    """Small synthetic 6-hourly dataset: 2 years x 2 days x 4 hours x (2 lat x 3 lon).

    Values are constructed so each (dayofyear, hour) group has a known
    distribution: value = 100 * year_index + 10 * day_index + hour_index
    (year 2020 = index 0, 2021 = index 1; day 1 = index 0, day 2 = index 1).
    """
    times = []
    values = []
    for yi, year in enumerate((2020, 2021)):
        for di, day in enumerate((1, 2)):
            for hi, hour in enumerate(ALLOWED_SYNOPTIC_HOURS):
                times.append(np.datetime64(f"{year}-01-{day:02d}T{hour:02d}:00"))
                values.append(100.0 * yi + 10.0 * di + float(hi))
    times = np.array(times, dtype="datetime64[ns]")
    data = np.array(values, dtype="float64")[:, None, None] * np.ones((1, 2, 3))
    return xr.DataArray(
        data,
        dims=("time", "latitude", "longitude"),
        coords={
            "time": times,
            "latitude": np.array([50.0, 60.0]),
            "longitude": np.array([-10.0, 0.0, 10.0]),
        },
        name="t2m",
    )


def test_compute_quantile_climatology_group_values_and_counts():
    da = _synthetic_clim_da()
    clim = compute_quantile_climatology(da, 0.10)
    assert clim["quantile"].dims == ("dayofyear", "hour", "latitude", "longitude")
    assert clim["quantile"].shape == (N_DAYOFYEAR, 4, 2, 3)
    assert clim.dayofyear.values.tolist() == list(range(1, N_DAYOFYEAR + 1))
    assert clim.hour.values.tolist() == list(ALLOWED_SYNOPTIC_HOURS)
    # group (doy=1, hour=0): samples are year2020 day1 h0 = 0.0 and year2021 day1 h0 = 100.0
    # np.quantile([0, 100], 0.10) = 10.0 (linear interpolation)
    assert clim["quantile"].sel(dayofyear=1, hour=0).values[0, 0] == pytest.approx(10.0)
    # group (doy=2, hour=18 -> hidx 3): samples 2020 day2 h3 = 13.0, 2021 day2 h3 = 113.0 -> p10 = 23.0
    assert clim["quantile"].sel(dayofyear=2, hour=18).values[0, 0] == pytest.approx(23.0)
    # n_samples: 2 per present group
    assert clim["n_samples"].sel(dayofyear=1, hour=0).item() == 2
    assert clim["n_samples"].sel(dayofyear=2, hour=6).item() == 2
    # empty groups stay NaN with n_samples 0
    assert np.isnan(clim["quantile"].sel(dayofyear=100, hour=0).values).all()
    assert clim["n_samples"].sel(dayofyear=100, hour=0).item() == 0
    # coords copied
    assert clim.latitude.values.tolist() == [50.0, 60.0]
    assert clim.longitude.values.tolist() == [-10.0, 0.0, 10.0]


def test_compute_quantile_climatology_median():
    da = _synthetic_clim_da()
    clim = compute_quantile_climatology(da, 0.5)
    # group (doy=1, hour=0): median of [0, 100] = 50
    assert clim["quantile"].sel(dayofyear=1, hour=0).values[0, 0] == pytest.approx(50.0)


def test_compute_quantile_climatology_raises_on_nan():
    da = _synthetic_clim_da()
    da.values[0, 0, 0] = np.nan
    with pytest.raises(ValueError, match="NaN/inf"):
        compute_quantile_climatology(da, 0.10)


def test_compute_quantile_climatology_raises_on_wrong_dims():
    da = _synthetic_clim_da().isel(longitude=0)  # drops the longitude dim
    with pytest.raises(ValueError, match="expected dims"):
        compute_quantile_climatology(da, 0.10)


def test_compute_quantile_climatology_raises_on_bad_quantile():
    da = _synthetic_clim_da()
    with pytest.raises(ValueError, match="quantile must be in"):
        compute_quantile_climatology(da, 1.5)


def test_compute_quantile_climatology_raises_on_non_synoptic_hour():
    da = _synthetic_clim_da()
    da = da.assign_coords(time=da.time.values + np.timedelta64(3, "h"))  # 03:00 etc.
    with pytest.raises(ValueError, match="not allowed synoptic hours"):
        compute_quantile_climatology(da, 0.10)


# --------------------------------------------------------------------------- #
# lookup_quantile_thresholds                                                   #
# --------------------------------------------------------------------------- #


def _synthetic_clim_array():
    """Climatology DataArray (dayofyear, hour, lat, lon) with distinct values:
    value = 1000 * doy + 10 * hidx + lat_index (broadcast over lon)."""
    doy = np.arange(1, N_DAYOFYEAR + 1)
    hour = np.array(ALLOWED_SYNOPTIC_HOURS)
    lat = np.array([50.0, 60.0])
    lon = np.array([-10.0, 0.0, 10.0])
    hidx = np.arange(4)
    values = (
        1000.0 * doy[:, None, None, None]
        + 10.0 * hidx[None, :, None, None]
        + np.arange(2)[None, None, :, None]
    ) * np.ones((1, 1, 1, 3))
    return xr.DataArray(
        values,
        dims=("dayofyear", "hour", "latitude", "longitude"),
        coords={"dayofyear": doy, "hour": hour, "latitude": lat, "longitude": lon},
        name="t2m_p10",
    )


def test_lookup_quantile_thresholds_gathers_correct_groups():
    clim = _synthetic_clim_array()
    valid_times = np.array([
        "2022-01-01T00:00",  # doy 1, hidx 0 -> 1000*1 + 0 + lat_idx
        "2022-03-01T06:00",  # doy 61 (non-leap Mar 1!), hidx 1 -> 1000*61 + 10 + lat_idx
        "2020-03-01T06:00",  # doy 61 (leap Mar 1) — same group as above
        "2020-02-29T12:00",  # doy 60, hidx 2 -> 1000*60 + 20 + lat_idx
    ], dtype="datetime64[ns]")
    out = lookup_quantile_thresholds(clim, valid_times)
    assert out.shape == (4, 2, 3)
    # valid time 0: doy 1, hidx 0, lat 50 (idx 0) -> 1000; lat 60 (idx 1) -> 1001
    assert out[0, 0, 0] == pytest.approx(1000.0)
    assert out[0, 1, 0] == pytest.approx(1001.0)
    # valid times 1 and 2 (Mar 1 in non-leap and leap year) hit the SAME group doy 61 hidx 1
    assert out[1, 0, 0] == pytest.approx(61010.0)
    assert out[2, 0, 0] == pytest.approx(61010.0)
    assert out[1, 0, 0] == out[2, 0, 0]
    # valid time 3: Feb 29 2020 -> doy 60, hidx 2
    assert out[3, 0, 0] == pytest.approx(60020.0)
    # broadcast over longitude
    assert (out[0, 0] == out[0, 0, 0]).all()


def test_lookup_quantile_thresholds_2d_valid_times():
    clim = _synthetic_clim_array()
    valid_times = np.array([["2022-01-01T00:00", "2022-01-01T06:00"],
                            ["2022-01-02T00:00", "2022-01-02T06:00"]], dtype="datetime64[ns]")
    out = lookup_quantile_thresholds(clim, valid_times)
    assert out.shape == (2, 2, 2, 3)
    assert out[0, 0, 0, 0] == pytest.approx(1000.0)   # doy 1 hidx 0
    assert out[0, 1, 0, 0] == pytest.approx(1010.0)   # doy 1 hidx 1
    assert out[1, 0, 0, 0] == pytest.approx(2000.0)   # doy 2 hidx 0


def test_lookup_quantile_thresholds_raises_on_nan_group():
    clim = _synthetic_clim_array()
    clim.values[99, 0, :, :] = np.nan  # doy 100, hour 0 empty
    # 2022-04-09 -> month/day 4/9 -> leap-aligned doy 100 (Jan 31 + Feb 29 + Mar 31 + 9)
    with pytest.raises(ValueError, match="without samples"):
        lookup_quantile_thresholds(clim, np.array(["2022-04-09T00:00"], dtype="datetime64[ns]"))


def test_lookup_quantile_thresholds_raises_on_misaligned_coords():
    clim = _synthetic_clim_array()
    shifted = clim.assign_coords(dayofyear=clim.dayofyear.values + 1)
    with pytest.raises(ValueError, match="dayofyear coordinate"):
        lookup_quantile_thresholds(shifted, np.array(["2022-01-01T00:00"], dtype="datetime64[ns]"))
    wrong_hours = clim.assign_coords(hour=np.array([1, 7, 13, 19]))
    with pytest.raises(ValueError, match="hour coordinate"):
        lookup_quantile_thresholds(wrong_hours, np.array(["2022-01-01T00:00"], dtype="datetime64[ns]"))


def test_lookup_quantile_thresholds_raises_on_non_synoptic_hour():
    clim = _synthetic_clim_array()
    with pytest.raises(ValueError, match="not allowed synoptic hours"):
        lookup_quantile_thresholds(clim, np.array(["2022-01-01T03:00"], dtype="datetime64[ns]"))


def test_lookup_quantile_thresholds_raises_on_wrong_dims():
    clim = _synthetic_clim_array().isel(longitude=0)
    with pytest.raises(ValueError, match="must have dims"):
        lookup_quantile_thresholds(clim, np.array(["2022-01-01T00:00"], dtype="datetime64[ns]"))


# --------------------------------------------------------------------------- #
# compute_event_frequency (BSS reference, T-004 follow-up)                     #
# --------------------------------------------------------------------------- #


def test_compute_event_frequency_scalar_threshold():
    """Known frequencies with an absolute threshold on the synthetic climatology."""
    da = _synthetic_clim_da()  # values 100*yi + 10*di + hi per (year, day, hour)
    freq = compute_event_frequency(da, 50.0)
    assert freq["event_frequency"].dims == ("dayofyear", "hour", "latitude", "longitude")
    # group (doy=1, hour=0): samples 0.0 (2020) and 100.0 (2021) -> 1 of 2 below 50 -> 0.5
    assert freq["event_frequency"].sel(dayofyear=1, hour=0).values[0, 0] == pytest.approx(0.5)
    # group (doy=2, hour=18 -> hidx 3): samples 13.0 and 113.0 -> 1 of 2 below 50 -> 0.5
    assert freq["event_frequency"].sel(dayofyear=2, hour=18).values[0, 0] == pytest.approx(0.5)
    # threshold below all samples -> 0; above all -> 1
    assert compute_event_frequency(da, -1.0)["event_frequency"].sel(dayofyear=1, hour=0).values[0, 0] == 0.0
    assert compute_event_frequency(da, 1e6)["event_frequency"].sel(dayofyear=1, hour=0).values[0, 0] == 1.0
    # empty groups stay NaN; n_samples recorded
    assert np.isnan(freq["event_frequency"].sel(dayofyear=100, hour=0).values).all()
    assert freq["n_samples"].sel(dayofyear=1, hour=0).item() == 2


def test_compute_event_frequency_field_threshold():
    """Threshold given as a (dayofyear, hour, lat, lon) field (e.g. the p10 field)."""
    da = _synthetic_clim_da()
    # field threshold: per-group value = 50 for doy 1, 200 for all other groups
    field = xr.DataArray(
        np.where(np.arange(1, N_DAYOFYEAR + 1)[:, None, None, None] == 1, 50.0, 200.0) * np.ones((1, 4, 2, 3)),
        dims=("dayofyear", "hour", "latitude", "longitude"),
        coords={
            "dayofyear": np.arange(1, N_DAYOFYEAR + 1),
            "hour": np.array(ALLOWED_SYNOPTIC_HOURS),
            "latitude": da.latitude.values,
            "longitude": da.longitude.values,
        },
    )
    freq = compute_event_frequency(da, field)
    # doy 1 groups: threshold 50 -> samples 0/100 (doy1 h0) -> 0.5; doy 2 h0: samples 10/110 -> 0.5
    assert freq["event_frequency"].sel(dayofyear=1, hour=0).values[0, 0] == pytest.approx(0.5)
    # doy 2 groups: threshold 200 -> all samples below -> 1.0
    assert freq["event_frequency"].sel(dayofyear=2, hour=0).values[0, 0] == pytest.approx(1.0)


def test_compute_event_frequency_raises_loudly():
    da = _synthetic_clim_da()
    with pytest.raises(ValueError, match="expected dims"):
        compute_event_frequency(da.isel(longitude=0), 50.0)
    bad = da.copy(); bad.values[0, 0, 0] = np.nan
    with pytest.raises(ValueError, match="NaN/inf"):
        compute_event_frequency(bad, 50.0)
    with pytest.raises(ValueError, match="not finite"):
        compute_event_frequency(da, np.nan)
    bad_field = xr.DataArray(
        np.zeros((N_DAYOFYEAR, 4, 2, 3)),
        dims=("dayofyear", "hour", "latitude", "longitude"),
        coords={"dayofyear": np.arange(0, N_DAYOFYEAR), "hour": np.array(ALLOWED_SYNOPTIC_HOURS),
                "latitude": da.latitude.values, "longitude": da.longitude.values},
    )
    with pytest.raises(ValueError, match="dayofyear coordinate"):
        compute_event_frequency(da, bad_field)


def test_lookup_climatology_field_alias_gathers():
    """The generic gather alias behaves like lookup_quantile_thresholds."""
    clim = _synthetic_clim_array()
    valid_times = np.array(["2022-01-01T00:00", "2020-02-29T12:00"], dtype="datetime64[ns]")
    a = lookup_climatology_field(clim, valid_times)
    b = lookup_quantile_thresholds(clim, valid_times)
    assert np.array_equal(a, b)
    assert a.shape == (2, 2, 3)
