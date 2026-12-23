"""Quantile climatology utilities (ticket T-004, decision D-001).

D-001 defines the Brier event as the **climatological p10 quantile of T2M**
per grid point × day-of-year × hour ("locally unusually cold"). The public
WB2 climatology store contains means only (gap noted in
``book/markdown/data-inventory.md``), so the quantile climatology is computed
here from the WB2 ERA5 store subset (catalog dataset
``wb2_era5_t2m_europe_clim_1991_2020``, window 1991–2020 per the T-004 scope
decision, WMO standard).

Conventions (pinned by ``tests/test_climatology.py``):

- **Leap-aligned day-of-year** (:func:`canonical_dayofyear`): every timestamp
  is mapped to its month/day in the leap year 2000, so Feb 29 is always day
  60 and Mar 1 always day 61. Raw ``dayofyear`` would shift every day after
  Feb 28 by one between leap and non-leap years and mix Feb 29 (leap years)
  with Mar 1 (non-leap years) into one group.
- **Synoptic hour** (:func:`synoptic_hour_index`): the WB2 ERA5 store is
  6-hourly, so the hour groups are {0, 6, 12, 18} UTC (index = position in
  that tuple). Any other hour raises loudly — the event definition must never
  silently fall back to a wrong climatology group.
- **Quantile** (:func:`compute_quantile_climatology`): numpy linear
  interpolation over the yearly samples of each (dayofyear, hour) group
  (n = number of years in the window; Feb 29 has only the leap years, e.g.
  n = 8 for 1991–2020). Groups without samples stay NaN and are reported via
  ``n_samples``; looking up a NaN threshold raises loudly.
- **Lookup** (:func:`lookup_quantile_thresholds`): gathers the threshold
  field at arbitrary valid times (init + lead) from the climatology.

Grid safety is NOT handled here: stages that combine datasets must run
``wfe.data_access.assert_grid`` BEFORE any metric (L-001 rule).
"""

from __future__ import annotations

from typing import Iterable

import numpy as np
import xarray as xr

# Synoptic hours of the 6-hourly WB2 ERA5 store, in coordinate order.
ALLOWED_SYNOPTIC_HOURS: tuple[int, ...] = (0, 6, 12, 18)
# Canonical day-of-year range (leap-aligned, year-2000 mapping): 1..366.
N_DAYOFYEAR = 366

_LEAP_REF_YEAR = 2000  # leap year used for the canonical day-of-year mapping


# --------------------------------------------------------------------------- #
# Time conventions                                                              #
# --------------------------------------------------------------------------- #


def canonical_dayofyear(times: Iterable) -> np.ndarray:
    """Leap-aligned day-of-year (1..366) for each timestamp.

    Every date is mapped to its month/day in the leap year 2000, so
    Feb 29 -> 60 and Mar 1 -> 61 in **every** year (leap or not). Time of day
    is ignored (floored to the date).
    """
    t = np.asarray(times).astype("datetime64[D]")
    flat = np.atleast_1d(t)
    months = (flat.astype("datetime64[M]").astype(int) % 12) + 1
    days = (flat - flat.astype("datetime64[M]")).astype(int) + 1
    # day-of-year of every (month, day) in the leap reference year, via a
    # sorted lookup key month*100+day (monotonic through the year)
    ref_start = np.datetime64(f"{_LEAP_REF_YEAR}-01-01", "D")
    ref_days = ref_start + np.arange(N_DAYOFYEAR).astype("timedelta64[D]")
    ref_months = (ref_days.astype("datetime64[M]").astype(int) % 12) + 1
    ref_day_of_month = (ref_days - ref_days.astype("datetime64[M]")).astype(int) + 1
    ref_key = ref_months * 100 + ref_day_of_month
    key = months * 100 + days
    pos = np.searchsorted(ref_key, key)
    pos = np.clip(pos, 0, N_DAYOFYEAR - 1)
    if not np.array_equal(ref_key[pos], key):
        bad = key[ref_key[pos] != key][:5]
        raise ValueError(f"dates outside the canonical calendar (month*100+day {bad})")
    return (pos + 1).reshape(t.shape)


def synoptic_hour_index(
    times: Iterable, *, allowed: tuple[int, ...] = ALLOWED_SYNOPTIC_HOURS
) -> np.ndarray:
    """Index into ``allowed`` for each timestamp's hour of day (0..len-1).

    Raises :class:`ValueError` listing the offending hours when a timestamp
    falls outside the allowed synoptic hours — loudly, never silently.
    """
    t = np.asarray(times)
    flat = np.atleast_1d(t)
    hours = (flat.astype("datetime64[h]") - flat.astype("datetime64[D]")).astype(int)
    allowed_arr = np.asarray(allowed)
    if not np.isin(hours, allowed_arr).all():
        bad = sorted(set(hours[~np.isin(hours, allowed_arr)].tolist()))
        raise ValueError(
            f"hours {bad} are not allowed synoptic hours {allowed} — the climatology "
            "groups are defined per synoptic hour; refusing to map them silently"
        )
    idx = np.searchsorted(allowed_arr, hours)
    return idx.reshape(t.shape)


# --------------------------------------------------------------------------- #
# Quantile climatology                                                          #
# --------------------------------------------------------------------------- #


def compute_quantile_climatology(
    da: xr.DataArray,
    quantile: float,
    *,
    time_dim: str = "time",
) -> xr.Dataset:
    """Quantile of ``da`` per grid point × canonical day-of-year × synoptic hour.

    Parameters
    ----------
    da:
        DataArray with exactly the dims ``(time, latitude, longitude)`` (any
        order; transposed internally). The data is loaded into memory — the
        T-004 climatology subset (43,832 steps × 999 europe grid points,
        float32 ≈ 175 MB) fits comfortably; larger inputs must be reduced
        before calling.
    quantile:
        Quantile in [0, 1] (0.10 = p10 for the D-001 event).
    time_dim:
        Name of the time dimension.

    Returns
    -------
    xr.Dataset with
    - ``quantile``: (dayofyear=366, hour=4, latitude, longitude) float64,
      NaN for groups without samples,
    - ``n_samples``: (dayofyear, hour) int64 — samples per group,
    coords ``dayofyear`` (1..366), ``hour`` (``ALLOWED_SYNOPTIC_HOURS``),
    ``latitude``/``longitude`` copied from ``da``.

    Raises loudly on NaN/inf in the input data, wrong dims, or a quantile
    outside [0, 1].
    """
    if not 0.0 <= quantile <= 1.0:
        raise ValueError(f"quantile must be in [0, 1], got {quantile}")
    dims = set(da.dims)
    expected = {time_dim, "latitude", "longitude"}
    if dims != expected:
        raise ValueError(f"expected dims {sorted(expected)}, got {sorted(dims)}")
    data = np.asarray(da.transpose(time_dim, "latitude", "longitude").values)
    if not np.isfinite(data).all():
        n_bad = int((~np.isfinite(data)).sum())
        raise ValueError(f"input data contains {n_bad} NaN/inf values — refusing to compute quantiles on them (loud, L-001 culture)")
    times = da[time_dim].values
    doy = canonical_dayofyear(times)
    hidx = synoptic_hour_index(times)
    n_hours = len(ALLOWED_SYNOPTIC_HOURS)
    gid = (doy - 1) * n_hours + hidx  # flat group id, 0..366*4-1

    lat = da["latitude"].values
    lon = da["longitude"].values
    out = np.full((N_DAYOFYEAR, n_hours, lat.size, lon.size), np.nan, dtype="float64")
    n_samples = np.zeros((N_DAYOFYEAR, n_hours), dtype="int64")
    for g in np.unique(gid):
        idx = np.flatnonzero(gid == g)
        d, h = divmod(int(g), n_hours)
        out[d, h] = np.quantile(data[idx], quantile, axis=0)
        n_samples[d, h] = idx.size
    return xr.Dataset(
        {
            "quantile": (("dayofyear", "hour", "latitude", "longitude"), out),
            "n_samples": (("dayofyear", "hour"), n_samples),
        },
        coords={
            "dayofyear": np.arange(1, N_DAYOFYEAR + 1),
            "hour": np.asarray(ALLOWED_SYNOPTIC_HOURS),
            "latitude": lat,
            "longitude": lon,
        },
        attrs={"quantile": float(quantile), "method": "numpy linear interpolation over yearly samples per (canonical dayofyear, synoptic hour) group"},
    )


# --------------------------------------------------------------------------- #
# Climatological event frequency (BSS reference, T-004 follow-up)              #
# --------------------------------------------------------------------------- #


def compute_event_frequency(da: xr.DataArray, threshold, *, time_dim: str = "time") -> xr.Dataset:
    """Climatological event frequency per grid point × canonical day-of-year ×
    synoptic hour — the reference forecast for the Brier Skill Score.

    Parameters
    ----------
    da:
        DataArray with exactly the dims ``(time, latitude, longitude)`` (any
        order) — the climatology subset (loaded into memory, as in
        :func:`compute_quantile_climatology`).
    threshold:
        Either a scalar (absolute threshold, e.g. 273.15 K for the frost
        event) or a DataArray with dims ``(dayofyear, hour, latitude,
        longitude)`` and canonical coordinates (e.g. the p10 quantile field) —
        the event threshold per group. Validated loudly via
        :func:`_validate_doy_hour_field`.
    time_dim:
        Name of the time dimension.

    Returns
    -------
    xr.Dataset with ``event_frequency`` (dayofyear=366, hour=4, latitude,
    longitude) float64 in [0, 1] — the fraction of each group's samples below
    the threshold — and ``n_samples`` (dayofyear, hour) int64. Groups without
    samples stay NaN.

    Raises loudly on NaN/inf input, wrong dims, or a non-canonical threshold
    field.
    """
    dims = set(da.dims)
    expected = {time_dim, "latitude", "longitude"}
    if dims != expected:
        raise ValueError(f"expected dims {sorted(expected)}, got {sorted(dims)}")
    data = np.asarray(da.transpose(time_dim, "latitude", "longitude").values)
    if not np.isfinite(data).all():
        n_bad = int((~np.isfinite(data)).sum())
        raise ValueError(f"input data contains {n_bad} NaN/inf values — refusing to compute frequencies (loud)")
    if isinstance(threshold, xr.DataArray):
        _validate_doy_hour_field(threshold)
        thr_vals = np.asarray(threshold.values, dtype="float64")
        if not np.isfinite(thr_vals).all():
            raise ValueError("threshold field contains NaN/inf — refusing to compute frequencies (loud)")
    else:
        thr_vals = None
        thr_scalar = float(threshold)
        if not np.isfinite(thr_scalar):
            raise ValueError(f"threshold {thr_scalar} is not finite")
    times = da[time_dim].values
    doy = canonical_dayofyear(times)
    hidx = synoptic_hour_index(times)
    n_hours = len(ALLOWED_SYNOPTIC_HOURS)
    gid = (doy - 1) * n_hours + hidx
    lat = da["latitude"].values
    lon = da["longitude"].values
    freq = np.full((N_DAYOFYEAR, n_hours, lat.size, lon.size), np.nan, dtype="float64")
    n_samples = np.zeros((N_DAYOFYEAR, n_hours), dtype="int64")
    for g in np.unique(gid):
        idx = np.flatnonzero(gid == g)
        d, h = divmod(int(g), n_hours)
        thr_g = thr_vals[d, h] if thr_vals is not None else thr_scalar
        freq[d, h] = (data[idx] < thr_g).mean(axis=0)
        n_samples[d, h] = idx.size
    return xr.Dataset(
        {
            "event_frequency": (("dayofyear", "hour", "latitude", "longitude"), freq),
            "n_samples": (("dayofyear", "hour"), n_samples),
        },
        coords={
            "dayofyear": np.arange(1, N_DAYOFYEAR + 1),
            "hour": np.asarray(ALLOWED_SYNOPTIC_HOURS),
            "latitude": lat,
            "longitude": lon,
        },
        attrs={"description": "climatological event frequency per (canonical dayofyear, synoptic hour, grid point): fraction of yearly samples below the event threshold"},
    )


# --------------------------------------------------------------------------- #
# Threshold lookup at valid times                                               #
# --------------------------------------------------------------------------- #


def _validate_doy_hour_field(field: xr.DataArray) -> None:
    """Loud validation of a (dayofyear, hour, latitude, longitude) climatology field:
    exact dims and canonical coordinates (dayofyear 1..366 in order, hour =
    ALLOWED_SYNOPTIC_HOURS in order) — otherwise a flat gather would silently
    misalign."""
    if field.dims != ("dayofyear", "hour", "latitude", "longitude"):
        raise ValueError(f"field must have dims (dayofyear, hour, latitude, longitude), got {field.dims}")
    if not np.array_equal(field["dayofyear"].values, np.arange(1, N_DAYOFYEAR + 1)):
        raise ValueError("field dayofyear coordinate is not 1..366 in order — refusing to gather (loud)")
    if not np.array_equal(field["hour"].values, np.asarray(ALLOWED_SYNOPTIC_HOURS)):
        raise ValueError(f"field hour coordinate is not {ALLOWED_SYNOPTIC_HOURS} in order — refusing to gather (loud)")


def lookup_quantile_thresholds(clim_quantile: xr.DataArray, valid_times: Iterable) -> np.ndarray:
    """Gather climatological threshold fields at arbitrary valid times.

    Parameters
    ----------
    clim_quantile:
        DataArray with dims ``(dayofyear, hour, latitude, longitude)`` as
        produced by :func:`compute_quantile_climatology` (coordinates are
        validated loudly — see :func:`_validate_doy_hour_field`).
    valid_times:
        Array of datetime64 valid times (e.g. init + lead), any shape.

    Returns
    -------
    np.ndarray of shape ``valid_times.shape + (n_lat, n_lon)``, float64 —
    the field of each valid time's (canonical dayofyear, synoptic hour) group.

    Raises loudly when an hour is not a synoptic hour, when the field
    coordinates are not the expected canonical ones, or when a looked-up
    group has no samples (NaN).
    """
    _validate_doy_hour_field(clim_quantile)
    vt = np.asarray(valid_times)
    doy = canonical_dayofyear(vt)
    hidx = synoptic_hour_index(vt)
    n_hours = len(ALLOWED_SYNOPTIC_HOURS)
    n_lat = clim_quantile.latitude.size
    n_lon = clim_quantile.longitude.size
    flat = np.asarray(clim_quantile.values, dtype="float64").reshape(N_DAYOFYEAR * n_hours, n_lat, n_lon)
    gid = (doy - 1) * n_hours + hidx
    out = flat[gid.reshape(-1)].reshape(vt.shape + (n_lat, n_lon))
    if np.isnan(out).any():
        n_bad = int(np.isnan(out).any(axis=(-2, -1)).sum())
        raise ValueError(
            f"{n_bad} valid times look up climatology groups without samples (NaN) — "
            "the climatology window does not cover them; refusing to continue silently"
        )
    return out


def lookup_climatology_field(field: xr.DataArray, valid_times: Iterable) -> np.ndarray:
    """Generic gather of any (dayofyear, hour, latitude, longitude) climatology
    field at valid times — same machinery as :func:`lookup_quantile_thresholds`;
    used for the BSS reference-frequency fields (T-004 follow-up)."""
    return lookup_quantile_thresholds(field, valid_times)
