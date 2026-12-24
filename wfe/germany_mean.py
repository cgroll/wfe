"""Germany-mean T2M aggregation + day-of-year p10 climatology helpers (T-005).

T-005 asks for the p10 of the **spatially aggregated Germany-mean daily T2M** —
a different quantity than T-004's grid-point-wise p10 (D-001): here the
area-weighted spatial mean over the Germany box is computed FIRST (6-hourly),
then averaged to daily means (00–24 UTC), and the p10 climatology is computed
per canonical day-of-year over that 1D daily series.

Conventions (pinned by ``tests/test_germany_mean.py``):

- **Units**: inputs are converted to kelvin loudly via :func:`to_kelvin` —
  the two local holdings differ (WB2 subset ``wb2_t2m_de_6h.nc`` in K,
  ERA5-DE ``era5_de_6h.nc`` in degC). Unknown or missing units raise; the
  unit is never guessed.
- **Area weights**: cell-area weights per :func:`regional_cell_area_weights`
  — **full-grid-equivalent** weights (review F1, T-005): cell bounds are
  midpoints between adjacent latitudes, extended at the edges by half the
  grid step, which for a regular grid is exactly "compute weights on the
  full source grid, then slice" (the T-003 practice prescribed by
  :func:`wfe.regions.cut_box_subset`). :func:`wfe.regions.latitude_weights`
  must NOT be applied to a cut grid: it extends edge bounds to the poles,
  giving the edge rows polar-sized weights (~87% of the total weight on the
  southernmost row of the WB2 Germany cut) — that was the F1 bug.
- **Daily means**: exactly the four synoptic steps {0, 6, 12, 18} UTC per
  day (00–24 UTC mean); a day with missing or extra steps raises loudly — no
  silent partial days.
- **Day-of-year groups**: leap-aligned canonical day-of-year from
  :func:`wfe.climatology.canonical_dayofyear` (Feb 29 = 60, Mar 1 = 61 in
  every year); quantile = numpy linear interpolation over the yearly samples
  of each day-of-year group (same method as T-004's
  :func:`wfe.climatology.compute_quantile_climatology`, but on the 1D
  Germany-mean daily series — no synoptic-hour dimension, daily means only).
- Grid safety when COMBINING datasets stays with ``wfe.data_access``
  (L-001 rule); this module aggregates each dataset on its own grid only.
"""

from __future__ import annotations

from typing import Iterable

import numpy as np
import xarray as xr

from wfe.climatology import N_DAYOFYEAR, canonical_dayofyear

ALLOWED_HOURS: tuple[int, ...] = (0, 6, 12, 18)
_STEPS_PER_DAY = len(ALLOWED_HOURS)

_CELSIUS_UNITS = {"degc", "celsius", "°c", "degrees_celsius", "deg_c", "degree_celsius"}
_KELVIN_UNITS = {"k", "kelvin", "degrees_k", "degk", "degrees_kelvin"}


# --------------------------------------------------------------------------- #
# Coordinate hygiene (L-001)                                                    #
# --------------------------------------------------------------------------- #


def denoise_spatial_coordinates(
    ds: xr.Dataset | xr.DataArray,
    *,
    decimals: int = 9,
    lat_name: str = "latitude",
    lon_name: str = "longitude",
) -> xr.Dataset | xr.DataArray:
    """De-noise lat/lon coordinates (round to ``decimals``) and sort latitude ascending.

    The WB2 Germany subset carries L-001 float noise (~1e-14) on BOTH
    coordinates (e.g. longitude 7.499999999999999, latitude 47.99999999999999):
    exact inner joins and label-based selections against a clean grid (the
    ERA5-DE 0.25 deg holding) silently drop such points. Rounding to 9
    decimals removes the noise while staying far below any weather grid
    resolution (>= 0.01 deg) — the same de-noising precision as
    :func:`wfe.data_access.normalize_longitude`. Latitude is sorted ascending
    explicitly (the ERA5-DE holding is stored descending). Always re-run the
    exact-join check after de-noising (L-002 rule); never join raw coordinates.
    """
    if lat_name not in ds.coords or lon_name not in ds.coords:
        raise KeyError(f"dataset has no {lat_name!r}/{lon_name!r} coordinates")
    out = ds.sortby(lat_name)
    out = out.assign_coords(
        {
            lat_name: np.round(out[lat_name].values.astype("float64"), decimals),
            lon_name: np.round(out[lon_name].values.astype("float64"), decimals),
        }
    )
    return out


# --------------------------------------------------------------------------- #
# Units                                                                         #
# --------------------------------------------------------------------------- #


def to_kelvin(da: xr.DataArray) -> xr.DataArray:
    """Return ``da`` in kelvin (float64), converting loudly from degC if needed.

    The ``units`` attribute decides: ``K``/``kelvin`` passes through,
    ``degC``/``celsius`` adds 273.15. A missing or unrecognized unit raises
    loudly — the two T-005 holdings use different units (K vs degC), so an
    unchecked assumption here would shift every downstream number by 273.15.
    """
    units = da.attrs.get("units")
    if units is None:
        raise ValueError(
            f"variable {da.name!r} has no 'units' attribute — cannot decide between "
            "K and degC; refusing to guess (the T-005 holdings differ: K vs degC)"
        )
    u = str(units).strip().lower()
    if u in _KELVIN_UNITS:
        out = da.astype("float64")
    elif u in _CELSIUS_UNITS:
        out = da.astype("float64") + 273.15
    else:
        raise ValueError(f"unrecognized units {units!r} for variable {da.name!r} — expected K or degC")
    out.attrs = dict(da.attrs)
    out.attrs["units"] = "K"
    if u in _CELSIUS_UNITS:
        out.attrs["unit_conversion"] = f"converted from {units!r} by adding 273.15 (to_kelvin)"
    return out


# --------------------------------------------------------------------------- #
# Spatial aggregation                                                           #
# --------------------------------------------------------------------------- #


def regional_cell_area_weights(latitude: Iterable[float]) -> np.ndarray:
    """Cell-area weights for a (possibly cut) REGULAR latitude grid, increasing.

    **Full-grid-equivalent weights (review F1, T-005):** cell bounds are the
    midpoints between adjacent latitudes, extended at the two edges by half
    the grid step — for a regular grid this is exactly "compute the weights
    on the full source grid, then slice them to the region", the T-003
    practice prescribed by :func:`wfe.regions.cut_box_subset` (its docstring
    warns explicitly that computing :func:`wfe.regions.latitude_weights` on
    an already cut grid is WRONG: that function extends the edge cell bounds
    to the poles, which on a cut grid gives the edge rows polar-sized
    weights — ~87% of the total weight on the southernmost row of the WB2
    Germany 6-row cut). The weights returned here are NOT normalized (the
    caller normalizes over the selected points, as WB2 does).

    Raises loudly on fewer than 2 latitudes (cell bounds cannot be inferred),
    non-increasing input, or irregular spacing (the full-grid equivalence
    holds only for regular grids).
    """
    lat = np.asarray(list(latitude), dtype="float64")
    if lat.size < 2:
        raise ValueError("need at least 2 latitudes to infer cell bounds (full-grid-equivalent weights)")
    d = np.diff(lat)
    if not (d > 0).all():
        raise ValueError(f"latitude coordinate is not strictly increasing: {lat[:5]} ... (sort first, explicitly)")
    step = float(np.median(d))
    if not np.allclose(d, step, rtol=1e-6, atol=1e-9):
        raise ValueError(
            f"latitude grid is irregular (steps {np.unique(np.round(d, 9)).tolist()}) — full-grid-equivalent "
            "weights are only defined for regular grids; refusing to guess (loud)"
        )
    bounds = np.concatenate([[lat[0] - step / 2.0], (lat[:-1] + lat[1:]) / 2.0, [lat[-1] + step / 2.0]])
    bounds_rad = np.deg2rad(bounds)
    return np.sin(bounds_rad[1:]) - np.sin(bounds_rad[:-1])


def area_weighted_spatial_mean(
    da: xr.DataArray,
    *,
    time_dim: str = "time",
    lat_name: str = "latitude",
    lon_name: str = "longitude",
) -> xr.DataArray:
    """Area-weighted spatial mean of ``da`` over (latitude, longitude) → 1D time series.

    Cell-area weights from :func:`regional_cell_area_weights` (full-grid-
    equivalent, review F1: NOT pole-extended), applied as an explicit numpy
    einsum over the transposed (time, lat, lon) block — no implicit xarray
    coordinate joins (L-001 culture). The latitude coordinate is sorted
    ascending first (the ERA5-DE holding is stored descending) — explicitly
    via ``sortby``. Weights are normalized over the grid of the input
    (WB2 semantics: the weighted mean renormalizes by the weight sum over
    the selected points).

    Raises loudly on wrong dims, NaN/inf in the data, a non-increasing
    longitude coordinate, or an irregular latitude grid.
    """
    dims = set(da.dims)
    expected = {time_dim, lat_name, lon_name}
    if dims != expected:
        raise ValueError(f"expected dims {sorted(expected)}, got {sorted(dims)}")
    out = da.sortby(lat_name)  # explicit: ascending latitude for the weights
    lat = out[lat_name].values.astype("float64")
    lon = out[lon_name].values.astype("float64")
    if lon.size > 1 and not (np.diff(lon) > 0).all():
        raise ValueError(f"longitude coordinate is not strictly increasing: {lon[:5]} ...")
    data = np.asarray(out.transpose(time_dim, lat_name, lon_name).values, dtype="float64")
    if not np.isfinite(data).all():
        n_bad = int((~np.isfinite(data)).sum())
        raise ValueError(f"input data contains {n_bad} NaN/inf values — refusing to aggregate (loud)")
    w1d = regional_cell_area_weights(lat)                            # (n_lat,)
    w2d = np.repeat(w1d[:, None], lon.size, axis=1)                   # (n_lat, n_lon)
    w2d /= w2d.sum()
    mean = np.einsum("tij,ij->t", data, w2d)
    result = xr.DataArray(
        mean,
        dims=(time_dim,),
        coords={time_dim: out[time_dim].values},
        name=f"{da.name or 'var'}_area_mean",
        attrs={
            **da.attrs,
            "aggregation": (
                "area-weighted spatial mean over the full grid of the input file; "
                "full-grid-equivalent cell-area weights (midpoint bounds, half-step edge "
                "extension — wfe/germany_mean.regional_cell_area_weights, review F1)"
            ),
        },
    )
    return result


# --------------------------------------------------------------------------- #
# Daily means (00-24 UTC)                                                       #
# --------------------------------------------------------------------------- #


def daily_means(series: xr.DataArray, *, time_dim: str = "time") -> xr.DataArray:
    """Daily means (00–24 UTC) of a strictly 6-hourly 1D time series.

    Every day must contain exactly the four synoptic steps {0, 6, 12, 18} UTC;
    a day with missing or extra steps raises loudly (no silent partial days).
    The returned time coordinate is the date at 00:00 UTC.
    """
    if series.dims != (time_dim,):
        raise ValueError(f"expected a 1D series over {time_dim!r}, got dims {series.dims}")
    t = np.asarray(series[time_dim].values).astype("datetime64[ns]")
    if t.size == 0:
        raise ValueError("empty time coordinate")
    if not (np.diff(t) > np.timedelta64(0, "ns")).all():
        raise ValueError("time coordinate is not strictly increasing")
    steps_h = np.diff(t).astype("timedelta64[h]").astype(int)
    if not (steps_h == 6).all():
        bad = np.unique(steps_h[steps_h != 6])
        raise ValueError(f"series is not strictly 6-hourly (step hours {bad.tolist()}) — loud stop")
    hours = (t.astype("datetime64[h]") - t.astype("datetime64[D]")).astype(int)
    if not set(np.unique(hours).tolist()) <= set(ALLOWED_HOURS):
        raise ValueError(f"unexpected hours of day {np.unique(hours).tolist()} — expected {ALLOWED_HOURS}")
    dates = t.astype("datetime64[D]")
    unique_dates, inverse, counts = np.unique(dates, return_inverse=True, return_counts=True)
    if not (counts == _STEPS_PER_DAY).all():
        bad = unique_dates[counts != _STEPS_PER_DAY][:5]
        raise ValueError(f"{int((counts != _STEPS_PER_DAY).sum())} days without exactly {_STEPS_PER_DAY} steps, e.g. {bad.tolist()} — loud stop")
    # per-day hour sets must be exactly {0, 6, 12, 18} (completeness, loud)
    order = np.argsort(inverse, kind="stable")
    grouped_hours = hours[order].reshape(unique_dates.size, _STEPS_PER_DAY)
    if not (grouped_hours == np.asarray(ALLOWED_HOURS)).all():
        raise ValueError("a day does not contain exactly the synoptic hours {0, 6, 12, 18} — loud stop")
    values = np.asarray(series.values, dtype="float64")
    if not np.isfinite(values).all():
        raise ValueError("series contains NaN/inf — refusing to average (loud)")
    sums = np.zeros(unique_dates.size, dtype="float64")
    np.add.at(sums, inverse, values)
    daily = sums / _STEPS_PER_DAY
    return xr.DataArray(
        daily,
        dims=(time_dim,),
        coords={time_dim: unique_dates.astype("datetime64[ns]")},
        name=f"{series.name or 'var'}_daily_mean",
        attrs={**series.attrs, "aggregation": "daily mean (00-24 UTC) of the 4 synoptic 6-hourly steps {0,6,12,18}"},
    )


# --------------------------------------------------------------------------- #
# Day-of-year quantile climatology of the 1D daily series                       #
# --------------------------------------------------------------------------- #


def quantile_climatology_by_dayofyear(
    daily: xr.DataArray,
    quantile: float,
    *,
    window: tuple[str, str] | None = None,
    time_dim: str = "time",
) -> xr.Dataset:
    """Quantile climatology of a 1D daily series per canonical day-of-year.

    Parameters
    ----------
    daily:
        1D daily-mean series (e.g. from :func:`daily_means`).
    quantile:
        Quantile in [0, 1] (0.10 = p10).
    window:
        Optional ``(start_date, end_date)`` reference window, inclusive on
        both ends (e.g. ``("1991-01-01", "2020-12-31")``). ``None`` uses the
        full record. The window is stated in the returned attrs.
    time_dim:
        Name of the time dimension.

    Returns
    -------
    xr.Dataset with ``quantile`` (dayofyear=366,) float64 — numpy linear
    interpolation over the yearly samples of each canonical day-of-year group
    (n = number of window years; Feb 29 has only the leap years) — plus
    ``mean`` (dayofyear,) and ``n_samples`` (dayofyear,). Groups without
    samples stay NaN; looking them up raises loudly
    (:func:`lookup_dayofyear_thresholds`).
    """
    if not 0.0 <= quantile <= 1.0:
        raise ValueError(f"quantile must be in [0, 1], got {quantile}")
    if daily.dims != (time_dim,):
        raise ValueError(f"expected a 1D daily series over {time_dim!r}, got dims {daily.dims}")
    t = np.asarray(daily[time_dim].values).astype("datetime64[ns]")
    dates = t.astype("datetime64[D]")
    if not (np.diff(dates) == np.timedelta64(1, "D")).all():
        raise ValueError("series is not strictly daily (gap or duplicate dates) — loud stop")
    values = np.asarray(daily.values, dtype="float64")
    if not np.isfinite(values).all():
        raise ValueError("series contains NaN/inf — refusing to compute quantiles (loud)")
    if window is not None:
        start = np.datetime64(window[0], "D")
        end = np.datetime64(window[1], "D")
        if end < start:
            raise ValueError(f"window end {window[1]} before start {window[0]}")
        sel = (dates >= start) & (dates <= end)
        if not sel.any():
            raise ValueError(f"window {window} selects no data from the series range {dates[0]}..{dates[-1]}")
        dates_w, values_w = dates[sel], values[sel]
        window_str = f"{window[0]}..{window[1]} (inclusive)"
    else:
        dates_w, values_w = dates, values
        window_str = f"full record {dates[0]}..{dates[-1]}"
    doy = canonical_dayofyear(dates_w)
    out_q = np.full(N_DAYOFYEAR, np.nan, dtype="float64")
    out_m = np.full(N_DAYOFYEAR, np.nan, dtype="float64")
    n_samples = np.zeros(N_DAYOFYEAR, dtype="int64")
    for d in np.unique(doy):
        idx = np.flatnonzero(doy == d)
        out_q[d - 1] = np.quantile(values_w[idx], quantile)
        out_m[d - 1] = values_w[idx].mean()
        n_samples[d - 1] = idx.size
    return xr.Dataset(
        {
            "quantile": (("dayofyear",), out_q),
            "mean": (("dayofyear",), out_m),
            "n_samples": (("dayofyear",), n_samples),
        },
        coords={"dayofyear": np.arange(1, N_DAYOFYEAR + 1)},
        attrs={
            "quantile": float(quantile),
            "window": window_str,
            "method": "numpy linear interpolation over the yearly samples per canonical (leap-aligned) day-of-year group",
            "dayofyear_convention": "leap-aligned (month/day mapped to year 2000): Feb 29 = 60, Mar 1 = 61 in every year",
        },
    )


def _validate_dayofyear_field(field: xr.DataArray) -> None:
    """Loud validation of a (dayofyear,) climatology field: exact dim and
    canonical coordinate 1..366 in order — otherwise a flat gather would
    silently misalign."""
    if field.dims != ("dayofyear",):
        raise ValueError(f"field must have dims ('dayofyear',), got {field.dims}")
    if not np.array_equal(field["dayofyear"].values, np.arange(1, N_DAYOFYEAR + 1)):
        raise ValueError("field dayofyear coordinate is not 1..366 in order — refusing to gather (loud)")


def lookup_dayofyear_thresholds(clim_quantile: xr.DataArray, times: Iterable) -> np.ndarray:
    """Gather day-of-year climatology thresholds at arbitrary daily timestamps.

    Returns an array of shape ``times.shape`` with the threshold of each
    timestamp's canonical day-of-year group. Raises loudly when the field
    coordinates are not canonical or a looked-up group has no samples (NaN).
    """
    _validate_dayofyear_field(clim_quantile)
    tt = np.asarray(times)
    doy = canonical_dayofyear(tt)
    flat = np.asarray(clim_quantile.values, dtype="float64")
    out = flat[(doy - 1).reshape(-1)].reshape(tt.shape)
    if np.isnan(out).any():
        raise ValueError(
            f"{int(np.isnan(out).sum())} timestamps look up day-of-year groups without samples (NaN) — "
            "the climatology window does not cover them; refusing to continue silently"
        )
    return out


def below_threshold_mask(daily: xr.DataArray, clim_quantile: xr.DataArray, *, time_dim: str = "time") -> xr.DataArray:
    """Boolean mask: daily value strictly below its day-of-year threshold."""
    thr = lookup_dayofyear_thresholds(clim_quantile, daily[time_dim].values)
    return xr.DataArray(
        np.asarray(daily.values, dtype="float64") < thr,
        dims=(time_dim,),
        coords={time_dim: daily[time_dim].values},
        name="below_threshold",
    )


# --------------------------------------------------------------------------- #
# Below-threshold statistics                                                    #
# --------------------------------------------------------------------------- #


def _daily_times(series: xr.DataArray, time_dim: str) -> np.ndarray:
    t = np.asarray(series[time_dim].values).astype("datetime64[ns]")
    dates = t.astype("datetime64[D]")
    if not (np.diff(dates) == np.timedelta64(1, "D")).all():
        raise ValueError("series is not strictly daily — counts/spells require a gapless daily series (loud)")
    return t


def counts_per_year(mask: xr.DataArray, *, time_dim: str = "time") -> xr.Dataset:
    """Below-threshold day counts per calendar year, plus total days per year
    (partial years are visible via ``total_days`` < 365/366)."""
    t = _daily_times(mask, time_dim)
    m = np.asarray(mask.values, dtype=bool)
    years = (t.astype("datetime64[Y]").astype(int) + 1970)
    unique_years = np.unique(years)
    counts = np.zeros(unique_years.size, dtype="int64")
    totals = np.zeros(unique_years.size, dtype="int64")
    np.add.at(totals, np.searchsorted(unique_years, years), 1)
    np.add.at(counts, np.searchsorted(unique_years, years), m.astype("int64"))
    return xr.Dataset(
        {"below_days": (("year",), counts), "total_days": (("year",), totals)},
        coords={"year": unique_years},
    )


def counts_per_month(mask: xr.DataArray, *, time_dim: str = "time") -> xr.Dataset:
    """Below-threshold day counts per calendar month (1..12), pooled over all
    years, plus total days per month."""
    t = _daily_times(mask, time_dim)
    m = np.asarray(mask.values, dtype=bool)
    months = (t.astype("datetime64[M]").astype(int) % 12) + 1
    counts = np.zeros(12, dtype="int64")
    totals = np.zeros(12, dtype="int64")
    np.add.at(totals, months - 1, 1)
    np.add.at(counts, months - 1, m.astype("int64"))
    return xr.Dataset(
        {"below_days": (("month",), counts), "total_days": (("month",), totals)},
        coords={"month": np.arange(1, 13)},
    )


def find_spells(mask: xr.DataArray, *, time_dim: str = "time") -> xr.Dataset:
    """Consecutive below-threshold spells (runs of True days).

    Returns a dataset over dim ``spell`` (sorted by length descending) with
    ``spell_start``/``spell_end`` (datetime64[D], inclusive) and
    ``spell_length_days``. Spells may cross year boundaries. An empty mask
    yields zero spells.
    """
    t = _daily_times(mask, time_dim)
    dates = t.astype("datetime64[D]")
    m = np.asarray(mask.values, dtype=bool)
    # run boundaries: True run starts where m & ~shifted(m)
    padded = np.concatenate(([False], m, [False]))
    starts = np.flatnonzero(~padded[:-1] & padded[1:])
    ends = np.flatnonzero(padded[:-1] & ~padded[1:]) - 1  # inclusive
    lengths = ends - starts + 1
    order = np.argsort(-lengths, kind="stable")
    return xr.Dataset(
        {
            "spell_start": (("spell",), dates[starts[order]]),
            "spell_end": (("spell",), dates[ends[order]]),
            "spell_length_days": (("spell",), lengths[order].astype("int64")),
        },
        coords={"spell": np.arange(starts.size)},
    )
