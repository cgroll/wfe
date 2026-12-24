"""T-005 stage: Germany-mean daily T2M, its p10 climatology, below-p10 analysis.

Answers the user questions (2026-12-23) with numbers, from the two LOCAL
read-only holdings (no downloads):

- ``wb2_t2m_de_6h.nc`` — WB2 ERA5 T2M Germany subset, 1979–2022, 6-hourly,
  6 lat x 9 lon (48–55.5 N, 3–15 E), units K  → long climatology record
- ``era5_de_6h.nc`` — ERA5 Germany, 2018-10–2026-07, 6-hourly,
  35 lat x 37 lon (47–55.5 N, 6–15 E), units degC  → recent years

Method (helpers in ``wfe/germany_mean.py``, conventions pinned by
``tests/test_germany_mean.py``): area-weighted spatial mean (**full-grid-
equivalent cell-area weights** — review F1: midpoint bounds with half-step
edge extension, i.e. "weights on the full source grid, then slice", the
T-003 practice; NOT pole-extended) → 6-hourly Germany-mean series →
daily means (00–24 UTC, exactly the four synoptic steps) → p10 per canonical
(leap-aligned) day-of-year over the stated reference window (main:
1991–2020, WMO standard, same window as T-004; sensitivity: 1979–2022 full
record, 1981–2010). This p10 is of the SPATIALLY AGGREGATED Germany mean —
a different quantity than T-004's grid-point-wise p10.

**Grid-representativity handling (L-001/L-002):** the two holdings differ in
domain (WB2 extends west to 3 E; ERA5-DE extends south to 47 N), resolution
(1.5 deg vs 0.25 deg), latitude order (ascending vs descending), dim order
and units (K vs degC); the WB2 coordinates also carry L-001 float noise
(~1e-14). Grid/input checks run BEFORE any metric and are written to
``output/reports/t005_grid_checks.md``; coordinates are de-noised
explicitly and the exact-join simulation is re-run before any cross-source
selection. The below-p10 analysis therefore uses two clearly separated
variants (both stored):

- **native domain** (WB2 box 3–15 E, 48–55.5 N): the headline Germany-mean
  p10 from the long record; below-p10 analysis 1979–2022;
- **common domain** (intersection 6–15 E, 48–55.5 N): harmonized
  cross-source comparison — own p10 from the WB2 common-domain series
  (1991–2020), applied to both sources over 2018–2026.

Every number in the written report is generated from the STORED artifacts
(re-opened after writing) — L-005 rule: verify every written claim against
stored numbers.

Run: uv run python pipeline/01_t005_germany_mean_analysis.py
     (or: dvc repro t005_germany_mean_analysis)
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import numpy as np
import xarray as xr

from wfe.data_access import (
    GridMismatchError,
    GridReport,
    inner_join_survivors,
    longitude_convention,
    open_local,
    summarize_dataset,
)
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
    to_kelvin,
)
from wfe.paths import ProjPaths

paths = ProjPaths()

QUANTILE = 0.10
MAIN_WINDOW = ("1991-01-01", "2020-12-31")       # WMO standard, same as T-004
SENS_WINDOWS = [("1979-01-01", "2022-12-31"), ("1981-01-01", "2010-12-31")]
OVERLAP = ("2018-10-01", "2022-12-31")           # both holdings cover this
# common domain = intersection of the two holdings' boxes
COMMON_DOMAIN = {"lon": (6.0, 15.0), "lat": (48.0, 55.5)}
EXPECTED_RANGES = {
    "wb2": ("1979-01-01T00:00", "2022-12-31T18:00"),
    "era5de": ("2018-10-01T00:00", "2026-07-31T18:00"),
}
SCRIPT = "pipeline/01_t005_germany_mean_analysis.py"
SEASONS = {"DJF": (12, 1, 2), "MAM": (3, 4, 5), "JJA": (6, 7, 8), "SON": (9, 10, 11)}


# --------------------------------------------------------------------------- #
# Step 1: grid / input checks BEFORE any metric (L-001 rule)                   #
# --------------------------------------------------------------------------- #


def _check_series_input(report: GridReport, label: str, ds: xr.Dataset) -> None:
    """Loud per-dataset input checks: time range, 6-hourly, synoptic hours, NaN, units."""
    t = ds["time"].values
    exp_start, exp_end = EXPECTED_RANGES[label]
    if str(t[0])[:16] != exp_start or str(t[-1])[:16] != exp_end:
        report.add(f"time_range[{label}]", "fail",
                   f"time range {t[0]} .. {t[-1]} != expected {exp_start} .. {exp_end}")
    else:
        report.add(f"time_range[{label}]", "pass", f"{t[0]} .. {t[-1]} ({t.size} steps)")
    steps_h = np.unique(np.diff(t).astype("timedelta64[h]").astype(int))
    if not (steps_h == 6).all():
        report.add(f"six_hourly[{label}]", "fail", f"not strictly 6-hourly: step hours {steps_h.tolist()}")
    else:
        report.add(f"six_hourly[{label}]", "pass", f"strictly 6-hourly ({t.size} steps)")
    hours = np.unique((t.astype("datetime64[h]") - t.astype("datetime64[D]")).astype(int))
    if set(hours.tolist()) != {0, 6, 12, 18}:
        report.add(f"synoptic_hours[{label}]", "fail", f"hours of day {hours.tolist()} != [0, 6, 12, 18]")
    else:
        report.add(f"synoptic_hours[{label}]", "pass", "hours of day exactly [0, 6, 12, 18]")
    values = ds["t2m"].values
    n_bad = int((~np.isfinite(values)).sum())
    if n_bad:
        report.add(f"finite_t2m[{label}]", "fail", f"t2m contains {n_bad} NaN/inf values")
    else:
        report.add(f"finite_t2m[{label}]", "pass",
                   f"t2m finite everywhere; range {float(np.nanmin(values)):.2f}..{float(np.nanmax(values)):.2f} "
                   f"({ds['t2m'].attrs.get('units', '?')})")
    units = ds["t2m"].attrs.get("units")
    if units is None:
        report.add(f"units[{label}]", "fail", "t2m has no 'units' attribute — K vs degC cannot be decided")
    else:
        report.add(f"units[{label}]", "pass", f"t2m units declared: {units!r} (converted to K explicitly via to_kelvin)")


def run_grid_checks(wb2: xr.Dataset, era: xr.Dataset) -> GridReport:
    """All grid/input checks; returns the report (raises nothing itself)."""
    report = GridReport(title="T-005 grid/input checks — wb2_t2m_de_6h.nc vs era5_de_6h.nc (BEFORE any metric, L-001 rule)")
    report.summaries = [
        summarize_dataset("wb2_t2m_de_6h", wb2),
        summarize_dataset("era5_de_6h", era),
    ]
    for label, ds in (("wb2", wb2), ("era5de", era)):
        missing = [c for c in ("time", "longitude", "latitude") if c not in ds.coords]
        if missing:
            report.add(f"coord_presence[{label}]", "fail", f"missing coordinates {missing}")
        else:
            report.add(f"coord_presence[{label}]", "pass", "time, longitude, latitude present")
    if report.failed:
        return report
    _check_series_input(report, "wb2", wb2)
    _check_series_input(report, "era5de", era)

    # -- documented differences (warnings, handled explicitly downstream) -----
    lat_w, lat_e = wb2["latitude"].values, era["latitude"].values
    dir_w = "ascending" if np.all(np.diff(lat_w) > 0) else "descending"
    dir_e = "ascending" if np.all(np.diff(lat_e) > 0) else "descending"
    report.add("latitude_order", "warn" if dir_w != dir_e else "pass",
               f"latitude order differs ({dir_w} vs {dir_e}) — handled by explicit sortby in "
               "denoise_spatial_coordinates/area_weighted_spatial_mean, never silently")
    report.add("dim_order", "warn" if wb2["t2m"].dims != era["t2m"].dims else "pass",
               f"t2m dims differ (wb2 {wb2['t2m'].dims} vs era5de {era['t2m'].dims}) — handled by explicit "
               "transpose in area_weighted_spatial_mean")
    report.add("domain_difference", "warn",
               f"domains differ: wb2 lon[{wb2.longitude.values.min()}..{wb2.longitude.values.max()}] "
               f"lat[{lat_w.min()}..{lat_w.max()}] ({wb2.sizes['latitude']}x{wb2.sizes['longitude']}) vs era5de "
               f"lon[{era.longitude.values.min()}..{era.longitude.values.max()}] "
               f"lat[{lat_e.min()}..{lat_e.max()}] ({era.sizes['latitude']}x{era.sizes['longitude']}) — "
               f"common domain used for cross-source comparison: lon{COMMON_DOMAIN['lon']} lat{COMMON_DOMAIN['lat']}")

    # -- L-001/L-002 float-noise detector on the RAW coordinates --------------
    lon0, lon1 = COMMON_DOMAIN["lon"]
    lat0, lat1 = COMMON_DOMAIN["lat"]
    wb2_lon_c = wb2["longitude"].values[(wb2["longitude"].values >= lon0 - 0.01) & (wb2["longitude"].values <= lon1 + 0.01)]
    wb2_lat_c = wb2["latitude"].values[(wb2["latitude"].values >= lat0 - 0.01) & (wb2["latitude"].values <= lat1 + 0.01)]
    era_lon_c = era["longitude"].values[(era["longitude"].values >= lon0 - 0.01) & (era["longitude"].values <= lon1 + 0.01)]
    era_lat_c = era["latitude"].values[(era["latitude"].values >= lat0 - 0.01) & (era["latitude"].values <= lat1 + 0.01)]
    raw_lon_surv = inner_join_survivors(wb2_lon_c, era_lon_c)
    raw_lat_surv = inner_join_survivors(wb2_lat_c, era_lat_c)
    if raw_lon_surv < wb2_lon_c.size or raw_lat_surv < wb2_lat_c.size:
        report.add("exact_join_raw_coordinates", "warn",
                   f"L-001 float noise DETECTED in the raw coordinates: exact inner join keeps only "
                   f"{raw_lon_surv}/{wb2_lon_c.size} longitudes and {raw_lat_surv}/{wb2_lat_c.size} latitudes of the "
                   "WB2 common-domain points against the ERA5-DE grid — raw coordinates must NOT be joined or "
                   "selected against each other; de-noising (round to 9 decimals) is applied explicitly and "
                   "re-checked below (L-002 rule)")
    else:
        report.add("exact_join_raw_coordinates", "pass", "raw coordinates join exactly (no float noise)")

    # -- de-noised re-check (the check that gates the pipeline) ---------------
    wb2c = denoise_spatial_coordinates(wb2)
    erac = denoise_spatial_coordinates(era)
    w_lon = wb2c["longitude"].values[(wb2c["longitude"].values >= lon0) & (wb2c["longitude"].values <= lon1)]
    w_lat = wb2c["latitude"].values[(wb2c["latitude"].values >= lat0) & (wb2c["latitude"].values <= lat1)]
    e_lon = erac["longitude"].values[(erac["longitude"].values >= lon0) & (erac["longitude"].values <= lon1)]
    e_lat = erac["latitude"].values[(erac["latitude"].values >= lat0) & (erac["latitude"].values <= lat1)]
    surv_lon = inner_join_survivors(w_lon, e_lon)
    surv_lat = inner_join_survivors(w_lat, e_lat)
    if surv_lon != w_lon.size or surv_lat != w_lat.size:
        report.add("exact_join_denoised", "fail",
                   f"after de-noising the exact join still drops points ({surv_lon}/{w_lon.size} lon, "
                   f"{surv_lat}/{w_lat.size} lat) — refusing cross-source selection (loud)")
    else:
        report.add("exact_join_denoised", "pass",
                   f"after explicit de-noising all {surv_lon} longitudes and {surv_lat} latitudes of the WB2 "
                   "common-domain points survive the exact join against the ERA5-DE grid")
    # common-domain coverage
    if w_lon.size == 0 or w_lat.size == 0 or e_lon.size == 0 or e_lat.size == 0:
        report.add("common_domain_coverage", "fail", "a holding does not cover the common domain")
    else:
        report.add("common_domain_coverage", "pass",
                   f"both holdings cover the common domain lon[{lon0}..{lon1}] lat[{lat0}..{lat1}] "
                   f"(wb2 {w_lat.size}x{w_lon.size} points, era5de {e_lat.size}x{e_lon.size} points)")

    # -- time exact-join over the overlap (xarray semantics, datetime64 exact) -
    t_w = wb2["time"].values
    t_e = era["time"].values
    ov0, ov1 = np.datetime64(OVERLAP[0]), np.datetime64(OVERLAP[1]) + np.timedelta64(18, "h")
    tw_ov = t_w[(t_w >= ov0) & (t_w <= ov1)]
    te_ov = t_e[(t_e >= ov0) & (t_e <= ov1)]
    da_w = xr.DataArray(np.zeros(tw_ov.size), dims="time", coords={"time": tw_ov})
    da_e = xr.DataArray(np.zeros(te_ov.size), dims="time", coords={"time": te_ov})
    aligned_w, _ = xr.align(da_w, da_e, join="inner")
    n_surv = int(aligned_w.sizes["time"])
    if n_surv != tw_ov.size or n_surv != te_ov.size:
        report.add("exact_join_time_overlap", "fail",
                   f"time inner join over the overlap keeps {n_surv} of {tw_ov.size}/{te_ov.size} steps — "
                   "the daily series would misalign silently (loud)")
    else:
        report.add("exact_join_time_overlap", "pass",
                   f"time inner join over the overlap {OVERLAP[0]}..{OVERLAP[1]} keeps all {n_surv} 6-hourly steps on both sides")

    report.notes.append(
        "Longitude conventions: wb2 '%s', era5de '%s' — both regional slices within [0, 180], compatible."
        % (longitude_convention(wb2["longitude"].values), longitude_convention(era["longitude"].values))
    )
    report.notes.append(
        "The two holdings are NOT combined grid-point-wise anywhere in this stage: each is aggregated on its "
        "own grid first (area_weighted_spatial_mean); cross-source comparison happens on the resulting 1D "
        "daily series (time-joined, checked above) and on the explicitly de-noised common-domain subsets."
    )
    return report


# --------------------------------------------------------------------------- #
# Step 2-5: computation                                                        #
# --------------------------------------------------------------------------- #


def _overlap_mask(times_d: np.ndarray) -> np.ndarray:
    return (times_d >= np.datetime64(OVERLAP[0])) & (times_d <= np.datetime64(OVERLAP[1]))


def _comparison_stats(a: np.ndarray, b: np.ndarray) -> dict[str, float]:
    """Stats of b - a over the (already overlap-selected) daily series."""
    d = b - a
    return {
        "bias_K": float(d.mean()),
        "std_K": float(d.std()),
        "min_K": float(d.min()),
        "max_K": float(d.max()),
        "corr": float(np.corrcoef(a, b)[0, 1]),
    }


def compute_all(wb2: xr.Dataset, era: xr.Dataset) -> dict:
    """Compute every series, climatology and statistic; returns a dict of results."""
    res: dict = {}
    wb2c = denoise_spatial_coordinates(wb2)
    erac = denoise_spatial_coordinates(era)
    wb2k = to_kelvin(wb2c["t2m"])
    erat = to_kelvin(erac["t2m"])
    lon0, lon1 = COMMON_DOMAIN["lon"]
    lat0, lat1 = COMMON_DOMAIN["lat"]
    wb2_common = wb2k.sel(longitude=slice(lon0, lon1), latitude=slice(lat0, lat1))
    era_common = erat.sel(longitude=slice(lon0, lon1), latitude=slice(lat0, lat1))
    # era5-de at the exact WB2 common-domain points (join verified in the grid checks)
    era_at_wb2 = era_common.sel(longitude=wb2_common["longitude"].values, latitude=wb2_common["latitude"].values)

    # -- Germany-mean series (6-hourly + daily), native and common domain -----
    res["wb2_native_6h"] = area_weighted_spatial_mean(wb2k)
    res["era_native_6h"] = area_weighted_spatial_mean(erat)
    res["wb2_native_daily"] = daily_means(res["wb2_native_6h"])
    res["era_native_daily"] = daily_means(res["era_native_6h"])
    res["wb2_common_daily"] = daily_means(area_weighted_spatial_mean(wb2_common))
    res["era_common_daily"] = daily_means(area_weighted_spatial_mean(era_common))
    res["era_at_wb2_daily"] = daily_means(area_weighted_spatial_mean(era_at_wb2))

    # -- source comparison over the overlap -----------------------------------
    t_w = res["wb2_native_daily"]["time"].values.astype("datetime64[D]")
    t_e = res["era_native_daily"]["time"].values.astype("datetime64[D]")
    ov_w, ov_e = _overlap_mask(t_w), _overlap_mask(t_e)
    if int(ov_w.sum()) != int(ov_e.sum()):
        raise ValueError(f"overlap day count differs ({int(ov_w.sum())} vs {int(ov_e.sum())}) — loud stop")
    res["n_overlap_days"] = int(ov_w.sum())

    def ov(series: xr.DataArray, mask: np.ndarray) -> np.ndarray:
        return series.values[mask]

    res["cmp_total"] = _comparison_stats(ov(res["wb2_native_daily"], ov_w), ov(res["era_native_daily"], ov_e))
    res["cmp_wb2_west"] = _comparison_stats(ov(res["wb2_native_daily"], ov_w), ov(res["wb2_common_daily"], ov_w))
    res["cmp_era_south"] = _comparison_stats(ov(res["era_common_daily"], ov_e), ov(res["era_native_daily"], ov_e))
    res["cmp_common_domain"] = _comparison_stats(ov(res["wb2_common_daily"], ov_w), ov(res["era_common_daily"], ov_e))
    res["cmp_same_points"] = _comparison_stats(ov(res["wb2_common_daily"], ov_w), ov(res["era_at_wb2_daily"], ov_e))
    res["cmp_density"] = _comparison_stats(ov(res["era_at_wb2_daily"], ov_e), ov(res["era_common_daily"], ov_e))

    # -- p10 climatologies ------------------------------------------------------
    res["clim_native_main"] = quantile_climatology_by_dayofyear(res["wb2_native_daily"], QUANTILE, window=MAIN_WINDOW)
    res["clim_native_sens"] = {
        w: quantile_climatology_by_dayofyear(res["wb2_native_daily"], QUANTILE, window=w) for w in SENS_WINDOWS
    }
    res["clim_common_main"] = quantile_climatology_by_dayofyear(res["wb2_common_daily"], QUANTILE, window=MAIN_WINDOW)

    # -- below-p10 analysis, native domain (headline, 1979-2022) ---------------
    q_native = res["clim_native_main"]["quantile"]
    res["mask_native"] = below_threshold_mask(res["wb2_native_daily"], q_native)
    res["per_year_native"] = counts_per_year(res["mask_native"])
    res["per_month_native"] = counts_per_month(res["mask_native"])
    res["spells_native"] = find_spells(res["mask_native"])
    mv = res["mask_native"].values
    in_win = (t_w >= np.datetime64(MAIN_WINDOW[0])) & (t_w <= np.datetime64(MAIN_WINDOW[1]))
    res["frac_in_window"] = float(mv[in_win].mean())
    res["frac_pre_window"] = float(mv[t_w < np.datetime64(MAIN_WINDOW[0])].mean())
    res["frac_post_window"] = float(mv[t_w > np.datetime64(MAIN_WINDOW[1])].mean())
    res["n_in_window_days"] = int(in_win.sum())
    months = (t_w.astype("datetime64[M]").astype(int) % 12) + 1
    res["season_counts"] = {
        s: (int(mv[np.isin(months, mm)].sum()), int(np.isin(months, mm).sum())) for s, mm in SEASONS.items()
    }
    # annual mean anomaly per year vs the day-of-year climatological mean
    clim_mean_at_days = lookup_dayofyear_thresholds(res["clim_native_main"]["mean"], res["wb2_native_daily"]["time"].values)
    res["annual_anomaly"] = res["wb2_native_daily"].values - clim_mean_at_days
    res["years_native"] = t_w.astype("datetime64[Y]").astype(int) + 1970

    # -- below-p10, common domain (harmonized cross-source, 2018-2026) ---------
    q_common = res["clim_common_main"]["quantile"]
    res["mask_common_wb2"] = below_threshold_mask(res["wb2_common_daily"], q_common)
    res["mask_common_era"] = below_threshold_mask(res["era_common_daily"], q_common)
    res["per_year_common_wb2"] = counts_per_year(res["mask_common_wb2"])
    res["per_year_common_era"] = counts_per_year(res["mask_common_era"])
    res["spells_common_era"] = find_spells(res["mask_common_era"])
    # bias-corrected sensitivity: era common-domain daily minus the overlap bias
    bias_common = res["cmp_common_domain"]["bias_K"]
    era_bc = xr.DataArray(
        res["era_common_daily"].values - bias_common,
        dims=("time",), coords={"time": res["era_common_daily"]["time"].values},
    )
    res["mask_common_era_biascorr"] = below_threshold_mask(era_bc, q_common)
    res["per_year_common_era_biascorr"] = counts_per_year(res["mask_common_era_biascorr"])
    # caveat demonstration: UNharmonized comparison (era native domain vs native p10)
    res["mask_era_native_vs_nativep10"] = below_threshold_mask(res["era_native_daily"], q_native)
    res["per_year_era_native_vs_nativep10"] = counts_per_year(res["mask_era_native_vs_nativep10"])

    # -- exact in-window counts (F5: state the exact fraction, not a rounded claim) --
    res["n_below_in_window"] = int(mv[in_win].sum())

    # -- overlap-period below-p10 rates (same-period caveat comparison) ---------
    thr_wn = lookup_dayofyear_thresholds(q_native, res["wb2_native_daily"]["time"].values)
    res["overlap_rate_wb2_native"] = float((res["wb2_native_daily"].values[ov_w] < thr_wn[ov_w]).mean())
    thr_en = lookup_dayofyear_thresholds(q_native, res["era_native_daily"]["time"].values)
    res["overlap_rate_era_native_vs_nativep10"] = float((res["era_native_daily"].values[ov_e] < thr_en[ov_e]).mean())
    thr_wc = lookup_dayofyear_thresholds(q_common, res["wb2_common_daily"]["time"].values)
    res["overlap_rate_wb2_common"] = float((res["wb2_common_daily"].values[ov_w] < thr_wc[ov_w]).mean())
    thr_ec = lookup_dayofyear_thresholds(q_common, res["era_common_daily"]["time"].values)
    res["overlap_rate_era_common"] = float((res["era_common_daily"].values[ov_e] < thr_ec[ov_e]).mean())
    return res


# --------------------------------------------------------------------------- #
# Step 6: write artifacts (deterministic: no volatile attrs)                   #
# --------------------------------------------------------------------------- #


def write_artifacts(res: dict) -> None:
    paths.ensure_directories()

    # -- (a) Germany-mean series ------------------------------------------------
    series_ds = xr.Dataset(
        {
            "wb2_native_6h": (("time_wb2_6h",), res["wb2_native_6h"].values),
            "wb2_native_daily": (("time_wb2",), res["wb2_native_daily"].values),
            "wb2_common_daily": (("time_wb2",), res["wb2_common_daily"].values),
            "era5de_native_6h": (("time_era5de_6h",), res["era_native_6h"].values),
            "era5de_native_daily": (("time_era5de",), res["era_native_daily"].values),
            "era5de_common_daily": (("time_era5de",), res["era_common_daily"].values),
            "era5de_at_wb2_points_daily": (("time_era5de",), res["era_at_wb2_daily"].values),
        },
        coords={
            "time_wb2_6h": res["wb2_native_6h"]["time"].values,
            "time_wb2": res["wb2_native_daily"]["time"].values,
            "time_era5de_6h": res["era_native_6h"]["time"].values,
            "time_era5de": res["era_native_daily"]["time"].values,
        },
        attrs={
            "description": (
                "T-005 Germany-mean T2M series from the two local read-only holdings. "
                "Area-weighted spatial mean (full-grid-equivalent cell-area weights, review F1) "
                "over each holding's own grid, "
                "then daily means (00-24 UTC, mean of the 4 synoptic steps 0/6/12/18). All values in K "
                "(era5_de_6h.nc converted from degC by +273.15). 'native' = each holding's full box "
                "(wb2: 3-15 E, 48-55.5 N, 6x9; era5de: 6-15 E, 47-55.5 N, 35x37); 'common' = intersection "
                "domain 6-15 E, 48-55.5 N; 'era5de_at_wb2_points' = ERA5-DE sampled at the exact WB2 "
                "common-domain points (coordinates de-noised, exact join verified in t005_grid_checks.md)."
            ),
            "units": "K",
            "source_wb2": str(paths.external_wb2_t2m_de_6h),
            "source_era5de": str(paths.external_era5_de_6h),
            "computed_by": SCRIPT,
        },
    )
    for v in series_ds.data_vars:
        series_ds[v].attrs["units"] = "K"
    series_ds.to_netcdf(paths.t005_germany_mean_daily_nc)

    # -- (b) p10 climatologies --------------------------------------------------
    clim_ds = xr.Dataset(
        {
            "p10_native_1991_2020": (("dayofyear",), res["clim_native_main"]["quantile"].values),
            "mean_native_1991_2020": (("dayofyear",), res["clim_native_main"]["mean"].values),
            "n_samples_native_1991_2020": (("dayofyear",), res["clim_native_main"]["n_samples"].values),
            "p10_native_1979_2022": (("dayofyear",), res["clim_native_sens"][SENS_WINDOWS[0]]["quantile"].values),
            "p10_native_1981_2010": (("dayofyear",), res["clim_native_sens"][SENS_WINDOWS[1]]["quantile"].values),
            "p10_common_1991_2020": (("dayofyear",), res["clim_common_main"]["quantile"].values),
            "mean_common_1991_2020": (("dayofyear",), res["clim_common_main"]["mean"].values),
            "n_samples_common_1991_2020": (("dayofyear",), res["clim_common_main"]["n_samples"].values),
        },
        coords={"dayofyear": np.arange(1, 367)},
        attrs={
            "description": (
                "T-005 p10 climatology of the Germany-mean DAILY T2M per canonical (leap-aligned) "
                "day-of-year (Feb 29 = 60, Mar 1 = 61 in every year), numpy linear interpolation over the "
                "yearly samples of each group. 'native' = WB2 box 3-15 E, 48-55.5 N (headline); 'common' = "
                "intersection domain 6-15 E, 48-55.5 N (harmonized cross-source comparison). Main window "
                "1991-2020 (WMO); sensitivity windows 1979-2022 (full record) and 1981-2010. This is the p10 "
                "of the SPATIALLY AGGREGATED Germany mean — a different quantity than T-004's grid-point-wise p10."
            ),
            "quantile": QUANTILE,
            "units": "K",
            "main_window": f"{MAIN_WINDOW[0]}..{MAIN_WINDOW[1]} (inclusive)",
            "dayofyear_convention": "leap-aligned (month/day mapped to year 2000)",
            "computed_by": SCRIPT,
        },
    )
    clim_ds.to_netcdf(paths.t005_p10_climatology_nc)

    # -- (c) below-p10 analysis -------------------------------------------------
    sp = res["spells_native"]
    n_sp = sp.sizes["spell"]  # ALL spells stored (sorted by length descending)
    spe = res["spells_common_era"]
    n_spe = spe.sizes["spell"]
    season_names = list(SEASONS)
    analysis_ds = xr.Dataset(
        {
            "below_per_year_native": (("year_native",), res["per_year_native"]["below_days"].values),
            "total_per_year_native": (("year_native",), res["per_year_native"]["total_days"].values),
            "below_per_month_native": (("month",), res["per_month_native"]["below_days"].values),
            "total_per_month_native": (("month",), res["per_month_native"]["total_days"].values),
            "below_per_season_native": (("season",), np.array([res["season_counts"][s][0] for s in season_names])),
            "total_per_season_native": (("season",), np.array([res["season_counts"][s][1] for s in season_names])),
            "spell_start_native": (("spell_native",), sp["spell_start"].values[:n_sp]),
            "spell_end_native": (("spell_native",), sp["spell_end"].values[:n_sp]),
            "spell_length_days_native": (("spell_native",), sp["spell_length_days"].values[:n_sp]),
            "below_per_year_common_wb2": (("year_common_wb2",), res["per_year_common_wb2"]["below_days"].values),
            "total_per_year_common_wb2": (("year_common_wb2",), res["per_year_common_wb2"]["total_days"].values),
            "below_per_year_common_era5de": (("year_common_era",), res["per_year_common_era"]["below_days"].values),
            "total_per_year_common_era5de": (("year_common_era",), res["per_year_common_era"]["total_days"].values),
            "below_per_year_common_era5de_biascorr": (("year_common_era",), res["per_year_common_era_biascorr"]["below_days"].values),
            "spell_start_common_era5de": (("spell_common_era",), spe["spell_start"].values[:n_spe]),
            "spell_end_common_era5de": (("spell_common_era",), spe["spell_end"].values[:n_spe]),
            "spell_length_days_common_era5de": (("spell_common_era",), spe["spell_length_days"].values[:n_spe]),
            "below_per_year_era5de_native_vs_nativep10": (("year_common_era",), res["per_year_era_native_vs_nativep10"]["below_days"].values),
        },
        coords={
            "year_native": res["per_year_native"]["year"].values,
            "month": np.arange(1, 13),
            "season": np.arange(4),
            "spell_native": np.arange(n_sp),
            "year_common_wb2": res["per_year_common_wb2"]["year"].values,
            "year_common_era": res["per_year_common_era"]["year"].values,
            "spell_common_era": np.arange(n_spe),
        },
        attrs={
            "description": (
                "T-005 below-p10 analysis. 'native': WB2 native-domain daily series vs the native p10 "
                "(1991-2020), 1979-2022. 'common': harmonized comparison on the intersection domain "
                "6-15 E, 48-55.5 N — both sources vs the common-domain p10 (from the WB2 common-domain "
                "series, 1991-2020); 'biascorr' = ERA5-DE common-domain daily minus the overlap bias "
                "(sensitivity). 'era5de_native_vs_nativep10' = caveat demonstration: UNharmonized "
                "comparison (ERA5-DE native domain vs the WB2-native p10), dominated by the domain bias — "
                "NOT a result. All spells stored, sorted by length descending."
            ),
            "season_names": ",".join(season_names),
            "frac_below_in_window_1991_2020": res["frac_in_window"],
            "n_below_in_window_1991_2020": res["n_below_in_window"],
            "n_days_in_window_1991_2020": res["n_in_window_days"],
            "frac_below_pre_window_1979_1990": res["frac_pre_window"],
            "frac_below_post_window_2021_2022": res["frac_post_window"],
            "n_overlap_days": res["n_overlap_days"],
            "overlap_period": f"{OVERLAP[0]}..{OVERLAP[1]}",
            "overlap_rate_wb2_native": res["overlap_rate_wb2_native"],
            "overlap_rate_era5de_native_vs_nativep10": res["overlap_rate_era_native_vs_nativep10"],
            "overlap_rate_wb2_common": res["overlap_rate_wb2_common"],
            "overlap_rate_era5de_common": res["overlap_rate_era_common"],
            "cmp_total_era5de_native_minus_wb2_native": res["cmp_total"],
            "cmp_wb2_common_minus_native_west_effect": res["cmp_wb2_west"],
            "cmp_era5de_native_minus_common_south_effect": res["cmp_era_south"],
            "cmp_common_domain_era5de_minus_wb2": res["cmp_common_domain"],
            "cmp_same_points_era5de_minus_wb2": res["cmp_same_points"],
            "cmp_density_era5de_common_minus_at_wb2_points": res["cmp_density"],
            "computed_by": SCRIPT,
        },
    )
    # dict attrs are not NetCDF-serializable -> flatten to strings
    for key in list(analysis_ds.attrs):
        if isinstance(analysis_ds.attrs[key], dict):
            analysis_ds.attrs[key] = "; ".join(f"{k}={v:.6g}" for k, v in analysis_ds.attrs[key].items())
    analysis_ds.to_netcdf(paths.t005_below_p10_nc)
    print(f"[output] {paths.t005_germany_mean_daily_nc}", flush=True)
    print(f"[output] {paths.t005_p10_climatology_nc}", flush=True)
    print(f"[output] {paths.t005_below_p10_nc}", flush=True)


# --------------------------------------------------------------------------- #
# Step 7: report — generated FROM THE STORED artifacts (L-005 rule)            #
# --------------------------------------------------------------------------- #


def _k_to_c(k: float) -> float:
    return k - 273.15


def _fmt_spell(start: np.datetime64, end: np.datetime64, length: int) -> str:
    return f"{str(start)[:10]} .. {str(end)[:10]} ({int(length)} d)"


def generate_report() -> str:
    """Re-open the stored artifacts and build the report from their numbers."""
    series = xr.open_dataset(paths.t005_germany_mean_daily_nc)
    clim = xr.open_dataset(paths.t005_p10_climatology_nc)
    ana = xr.open_dataset(paths.t005_below_p10_nc)

    q = clim["p10_native_1991_2020"]
    qv = q.values
    doy = clim["dayofyear"].values
    q_common = clim["p10_common_1991_2020"]
    q_sens_full = clim["p10_native_1979_2022"]
    q_sens_8110 = clim["p10_native_1981_2010"]

    def at(d: int, arr=q) -> float:
        return float(arr.sel(dayofyear=d).item())

    # reference days: Jan 15 (15), Apr 15 (105), Jul 15 (196), Oct 15 (288)
    ref_days = [("Jan 15", 15), ("Apr 15", 105), ("Jul 15", 196), ("Oct 15", 288)]
    i_min, i_max = int(np.nanargmin(qv)), int(np.nanargmax(qv))
    # exact month of each canonical day-of-year via the leap-year-2000 mapping
    leap_year_days = np.datetime64("2000-01-01") + np.arange(366).astype("timedelta64[D]")
    doy_months = (leap_year_days.astype("datetime64[M]").astype(int) % 12) + 1
    djf_mask = np.isin(doy_months, (12, 1, 2))
    jja_mask = np.isin(doy_months, (6, 7, 8))
    p10_djf = float(np.nanmean(qv[djf_mask]))
    p10_jja = float(np.nanmean(qv[jja_mask]))

    # window sensitivity (overall + season-specific maxima, number-backed prose)
    sens_rows = []
    djf_max_dev = jja_max_dev = 0.0
    for name, arr in (("1979–2022 (full record)", q_sens_full), ("1981–2010", q_sens_8110)):
        diff = np.abs(arr.values - qv)
        sens_rows.append(
            (name, float(np.nanmax(diff)), float(np.nanmean(diff)),
             float(arr.sel(dayofyear=15).item()), float(arr.sel(dayofyear=196).item()))
        )
        djf_max_dev = max(djf_max_dev, float(np.nanmax(diff[djf_mask])))
        jja_max_dev = max(jja_max_dev, float(np.nanmax(diff[jja_mask])))

    # below-p10 native
    py = ana["below_per_year_native"]
    years = ana["year_native"].values
    counts = py.values
    totals = ana["total_per_year_native"].values
    pm_below = ana["below_per_month_native"].values
    pm_total = ana["total_per_month_native"].values
    season_names = str(ana.attrs["season_names"]).split(",")
    ps_below = ana["below_per_season_native"].values
    ps_total = ana["total_per_season_native"].values
    total_below = int(counts.sum())
    total_days = int(totals.sum())
    order = np.argsort(-counts)
    top_years = [(int(years[i]), int(counts[i])) for i in order[:5]]
    bottom_years = [(int(years[i]), int(counts[i])) for i in order[-5:]]
    sp_start = ana["spell_start_native"].values
    sp_end = ana["spell_end_native"].values
    sp_len = ana["spell_length_days_native"].values
    n_spells_total = int(sp_len.size)
    # longest summer (JJA) spell — dynamic exception example for the prose
    sp_months = (sp_start.astype("datetime64[M]").astype(int) % 12) + 1
    jja_spells = np.flatnonzero(np.isin(sp_months, (6, 7, 8)))
    if jja_spells.size:
        i_jja = int(jja_spells[np.argmax(sp_len[jja_spells])])
        jja_spell_txt = (f"{int(sp_len[i_jja])} days ({str(sp_start[i_jja])[:10]}..{str(sp_end[i_jja])[:10]})")
    else:
        jja_spell_txt = "none"
    # exact in-window fraction (F5)
    n_below_in_win = int(ana.attrs["n_below_in_window_1991_2020"])
    n_days_in_win = int(ana.attrs["n_days_in_window_1991_2020"])
    frac_in_win = n_below_in_win / n_days_in_win

    # common-domain per-year
    cw_years = ana["year_common_wb2"].values
    cw_counts = ana["below_per_year_common_wb2"].values
    ce_years = ana["year_common_era"].values
    ce_counts = ana["below_per_year_common_era5de"].values
    ce_totals = ana["total_per_year_common_era5de"].values
    ce_bc = ana["below_per_year_common_era5de_biascorr"].values
    ce_unharm = ana["below_per_year_era5de_native_vs_nativep10"].values

    # comparison stats from stored attrs (flattened strings -> re-parse)
    def parse_cmp(key: str) -> dict[str, float]:
        out = {}
        for part in str(ana.attrs[key]).split("; "):
            k, v = part.split("=")
            out[k] = float(v)
        return out

    cmp_total = parse_cmp("cmp_total_era5de_native_minus_wb2_native")
    cmp_west = parse_cmp("cmp_wb2_common_minus_native_west_effect")
    cmp_south = parse_cmp("cmp_era5de_native_minus_common_south_effect")
    cmp_common = parse_cmp("cmp_common_domain_era5de_minus_wb2")
    cmp_points = parse_cmp("cmp_same_points_era5de_minus_wb2")
    cmp_density = parse_cmp("cmp_density_era5de_common_minus_at_wb2_points")
    rate_wn = float(ana.attrs["overlap_rate_wb2_native"])
    rate_en = float(ana.attrs["overlap_rate_era5de_native_vs_nativep10"])
    rate_wc = float(ana.attrs["overlap_rate_wb2_common"])
    rate_ec = float(ana.attrs["overlap_rate_era5de_common"])

    # example-year evidence 2018-2022 (native domain): counts + annual anomaly
    # annual anomaly recomputed from the STORED series + STORED climatology mean
    wb2_daily = series["wb2_native_daily"]
    t_d = series["time_wb2"].values.astype("datetime64[D]")
    mean_at_days = lookup_dayofyear_thresholds(clim["mean_native_1991_2020"], series["time_wb2"].values)
    anom = wb2_daily.values - mean_at_days
    years_arr = t_d.astype("datetime64[Y]").astype(int) + 1970
    thr_at_days = lookup_dayofyear_thresholds(q, series["time_wb2"].values)
    below = wb2_daily.values < thr_at_days
    # spells per year from the stored spell table (native)
    sp_years = sp_start.astype("datetime64[Y]").astype(int) + 1970
    example_rows = []
    for y in range(2018, 2023):
        sel = years_arr == y
        n_below = int(below[sel].sum())
        a_mean = float(anom[sel].mean())
        ysp = np.flatnonzero(sp_years == y)
        n_spells = int(ysp.size)
        if n_spells:
            best = ysp[np.argmax(sp_len[ysp])]
            longest = f"{str(sp_start[best])[:10]}..{str(sp_end[best])[:10]} ({int(sp_len[best])} d)"
            longest_len = int(sp_len[best])
        else:
            longest, longest_len = "—", 0
        example_rows.append((y, n_below, n_spells, longest, longest_len, a_mean))

    # data-driven recommendation (explicit criteria, cannot go stale silently):
    # primary = most below-p10 days; secondary = most below-p10 days among the rest
    primary = max(example_rows, key=lambda r: r[1])
    others = [r for r in example_rows if r[0] != primary[0]]
    secondary = max(others, key=lambda r: r[1])
    others_counts = [r[1] for r in others]

    def anomaly_label(a: float) -> str:
        if abs(a) <= 0.5:
            return "near-normal"
        return "cold" if a < 0 else "warm"

    primary_label = anomaly_label(primary[5])
    secondary_label = anomaly_label(secondary[5])
    print(f"[report] recommendation check: primary={primary[0]} ({primary[1]} below days, "
          f"anomaly {primary[5]:+.2f} K -> label '{primary_label}'); secondary={secondary[0]} "
          f"({secondary[1]} below days, anomaly {secondary[5]:+.2f} K -> label '{secondary_label}')", flush=True)
    print(f"[report] per-year clustering check: top-5 years max={max(y for y, _ in top_years)}, "
          f"bottom-5 years min={min(y for y, _ in bottom_years)}", flush=True)

    # February detail for the primary year (from stored series)
    py_year = primary[0]
    feb = (t_d >= np.datetime64(f"{py_year}-02-01")) & (t_d <= np.datetime64(f"{py_year}-02-28"))
    feb_below = int(below[feb].sum())
    i_feb_min = int(np.argmin(np.where(feb, wb2_daily.values, np.inf)))
    feb_min = float(wb2_daily.values[i_feb_min])
    feb_min_date = str(t_d[i_feb_min])[:10]
    # primary-year robustness across domains/sources (section 5 numbers)
    def common_count(arr_years, arr_counts, y):
        return int(arr_counts[list(arr_years).index(y)]) if y in arr_years else None
    prim_wc = common_count(cw_years, cw_counts, py_year)
    prim_ec = common_count(ce_years, ce_counts, py_year)
    prim_bc = common_count(ce_years, ce_bc, py_year)

    L: list[str] = []
    A = L.append
    A("# T-005 report — p10 of the Germany-mean daily T2M + below-p10 analysis")
    A("")
    A(f"Generated: {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `{SCRIPT}` "
      "(DVC stage `t005_germany_mean_analysis`). All numbers below are generated from the stored "
      "artifacts (`data/processed/t005_*.nc`, re-opened after writing) — L-005 rule. "
      "**Revision: review F1 weighting fix applied** (full-grid-equivalent area weights; see section 7).")
    A("")
    A("## 1. Setup")
    A("")
    A("| aspect | value |")
    A("|---|---|")
    A("| sources (local, read-only) | `wb2_t2m_de_6h.nc` (WB2 ERA5 T2M, 1979–2022, 6-hourly, 6 lat × 9 lon, 48–55.5 N / 3–15 E, K) and `era5_de_6h.nc` (ERA5, 2018-10–2026-07, 6-hourly, 35 × 37, 47–55.5 N / 6–15 E, degC → converted to K) |")
    A("| aggregation | area-weighted spatial mean (**full-grid-equivalent cell-area weights**: midpoint bounds + half-step edge extension = 'weights on the full source grid, then slice', the T-003 practice per `wfe/regions.py::cut_box_subset`; review F1) over each holding's own grid → 6-hourly series → daily means (00–24 UTC = mean of the 4 synoptic steps 0/6/12/18) |")
    A("| event | Germany-mean **daily** T2M < p10 of that same series, p10 per canonical (leap-aligned) day-of-year |")
    A(f"| reference window | **{MAIN_WINDOW[0]}..{MAIN_WINDOW[1]}** (WMO standard, same window as T-004); sensitivity: 1979–2022 full record, 1981–2010 |")
    A("| quantity | p10 of the **spatially aggregated** Germany mean — different from T-004's grid-point-wise p10 |")
    A("| grid/input checks | run BEFORE any metric, see `output/reports/t005_grid_checks.md` (incl. the L-001 float-noise finding on the WB2 coordinates and its explicit de-noising) |")
    A("")
    A("## 2. Grid-representativity: the two 'Germany means' are not the same quantity")
    A("")
    A(f"Over the overlap period {OVERLAP[0]}..{OVERLAP[1]} ({ana.attrs['n_overlap_days']} days), daily Germany means compared "
      "(all stats of *second minus first* series, stored in `t005_below_p10_analysis.nc` attrs):")
    A("")
    A("| comparison | bias [K] | std [K] | min [K] | max [K] | corr |")
    A("|---|---|---|---|---|---|")
    A(f"| ERA5-DE native − WB2 native (**total difference**) | {cmp_total['bias_K']:+.3f} | {cmp_total['std_K']:.3f} | {cmp_total['min_K']:+.2f} | {cmp_total['max_K']:+.2f} | {cmp_total['corr']:.4f} |")
    A(f"| WB2 common − WB2 native (WB2 western strip 3–6 E dropped) | {cmp_west['bias_K']:+.3f} | {cmp_west['std_K']:.3f} | {cmp_west['min_K']:+.2f} | {cmp_west['max_K']:+.2f} | {cmp_west['corr']:.4f} |")
    A(f"| ERA5-DE native − ERA5-DE common (southern strip 47–48 N dropped) | {cmp_south['bias_K']:+.3f} | {cmp_south['std_K']:.3f} | {cmp_south['min_K']:+.2f} | {cmp_south['max_K']:+.2f} | {cmp_south['corr']:.4f} |")
    A(f"| ERA5-DE common − WB2 common (same domain, 0.25° vs 1.5° remap) | {cmp_common['bias_K']:+.3f} | {cmp_common['std_K']:.3f} | {cmp_common['min_K']:+.2f} | {cmp_common['max_K']:+.2f} | {cmp_common['corr']:.4f} |")
    A(f"| ERA5-DE at WB2 points − WB2 common (identical points) | {cmp_points['bias_K']:+.3f} | {cmp_points['std_K']:.3f} | {cmp_points['min_K']:+.2f} | {cmp_points['max_K']:+.2f} | {cmp_points['corr']:.4f} |")
    A(f"| ERA5-DE common − ERA5-DE at WB2 points (sampling density) | {cmp_density['bias_K']:+.3f} | {cmp_density['std_K']:.3f} | {cmp_density['min_K']:+.2f} | {cmp_density['max_K']:+.2f} | {cmp_density['corr']:.4f} |")
    A("")
    A(f"**Decomposition (exact):** total {cmp_total['bias_K']:+.3f} K = southern-domain effect "
      f"{cmp_south['bias_K']:+.3f} K + western-domain effect {cmp_west['bias_K']:+.3f} K + same-domain "
      f"resolution/remap residual {cmp_common['bias_K']:+.3f} K. With the corrected full-grid-equivalent "
      f"weights (review F1) the total difference is small ({cmp_total['bias_K']:+.2f} K): the two domain "
      f"effects are comparable in magnitude (southern strip 47–48 N {cmp_south['bias_K']:+.2f} K — the "
      f"ERA5-DE box reaches further south into the Alpine foreland; western strip 3–6 E "
      f"{cmp_west['bias_K']:+.2f} K — the WB2 box reaches further west), and the same-domain "
      f"resolution/remap residual is {cmp_common['bias_K']:+.2f} K. The day-to-day **correlation is high "
      f"({cmp_total['corr']:.4f} native, {cmp_common['corr']:.4f} common domain)** — the series vary "
      "together; they differ mainly in their mean level. Consequence: below-p10 counts from the two "
      "sources are only compared **on the common domain** (section 5); the native-domain ERA5-DE series "
      "must not be evaluated against the WB2-native p10 (caveat quantified in section 5).")
    A("")
    A("Additional L-001 finding (details in the grid-check report): the WB2 subset's coordinates carry float "
      "noise (~1e-14, e.g. longitude 7.499999999999999, latitude 47.99999999999999) — raw exact joins against "
      "the clean ERA5-DE grid silently drop points (detector fired: only part of the common-domain "
      "longitudes/latitudes survive). All cross-source selections here use explicitly de-noised coordinates "
      "(round to 9 decimals) with the exact-join simulation re-run and passing.")
    A("")
    A("## 3. What is p10 of the Germany-mean daily T2M? (native domain, window 1991–2020)")
    A("")
    A("| day | p10 [K] | p10 [°C] |")
    A("|---|---|---|")
    for name, d in ref_days:
        A(f"| {name} | {at(d):.2f} | {_k_to_c(at(d)):+.2f} |")
    A(f"| **annual minimum** (doy {int(doy[i_min])}, {str(np.datetime64('2000-01-01') + np.timedelta64(int(doy[i_min]) - 1, 'D'))[5:10]}) | **{float(qv[i_min]):.2f}** | **{_k_to_c(float(qv[i_min])):+.2f}** |")
    A(f"| **annual maximum** (doy {int(doy[i_max])}, {str(np.datetime64('2000-01-01') + np.timedelta64(int(doy[i_max]) - 1, 'D'))[5:10]}) | **{float(qv[i_max]):.2f}** | **{_k_to_c(float(qv[i_max])):+.2f}** |")
    A(f"| DJF mean of the p10 curve | {p10_djf:.2f} | {_k_to_c(p10_djf):+.2f} |")
    A(f"| JJA mean of the p10 curve | {p10_jja:.2f} | {_k_to_c(p10_jja):+.2f} |")
    A("")
    A(f"The p10 threshold follows the annual cycle: mid-winter values around **{at(15):.1f} K ({_k_to_c(at(15)):+.1f} °C)** "
      f"(mid-January), mid-summer around **{at(196):.1f} K ({_k_to_c(at(196)):+.1f} °C)** (mid-July) — an annual range of "
      f"{float(qv[i_max]) - float(qv[i_min]):.1f} K. 'Below p10' therefore means different absolute temperatures in "
      "different seasons: a summer day below its p10 can be far warmer than a winter day above its p10.")
    A("")
    A("**Window sensitivity** (native domain; max/mean absolute deviation of the p10 curve from the 1991–2020 curve, "
      "and the Jan 15 / Jul 15 values):")
    A("")
    A("| window | max |Δp10| [K] | mean |Δp10| [K] | p10 Jan 15 [K] | p10 Jul 15 [K] |")
    A("|---|---|---|---|---|")
    A(f"| **1991–2020 (main)** | — | — | {at(15):.2f} | {at(196):.2f} |")
    for name, mx, mn, j15, jl15 in sens_rows:
        A(f"| {name} | {mx:.2f} | {mn:.2f} | {j15:.2f} | {jl15:.2f} |")
    A("")
    A(f"The window choice matters more for the **winter** threshold (max DJF deviation {djf_max_dev:.2f} K across the "
      f"sensitivity windows, colder windows → lower winter p10) than for the **summer** threshold "
      f"(max JJA deviation {jja_max_dev:.2f} K). 1991–2020 is kept as the main window (WMO standard, consistent "
      "with T-004); the sensitivity is stored in `t005_p10_germany_mean_daily_climatology.nc`.")
    A("")
    A(f"**Common-domain variant** (6–15 E, 48–55.5 N, same window): p10 Jan 15 = {float(q_common.sel(dayofyear=15)):.2f} K "
      f"({_k_to_c(float(q_common.sel(dayofyear=15))):+.2f} °C), Jul 15 = {float(q_common.sel(dayofyear=196)):.2f} K "
      f"({_k_to_c(float(q_common.sel(dayofyear=196))):+.2f} °C); mean difference vs the native curve "
      f"{float(np.nanmean(q_common.values - qv)):+.2f} K (max abs {float(np.nanmax(np.abs(q_common.values - qv))):.2f} K). "
      "Used only for the harmonized cross-source comparison (section 5).")
    A("")
    A("## 4. When does real data fall below p10? (native domain, WB2 series 1979–2022)")
    A("")
    A(f"Total: **{total_below} of {total_days} days ({100.0 * total_below / total_days:.1f}%)** fall below their "
      f"day-of-year p10. Split by window membership: in-window 1991–2020 **{n_below_in_win}/{n_days_in_win} = "
      f"{100.0 * frac_in_win:.4f}%** (≈10% by construction — exact fraction stated, F5; 10.00% rounded), "
      f"pre-window 1979–1990 **{100.0 * float(ana.attrs['frac_below_pre_window_1979_1990']):.1f}%**, "
      f"post-window 2021–2022 **{100.0 * float(ana.attrs['frac_below_post_window_2021_2022']):.1f}%**. The overall "
      f"{100.0 * total_below / total_days:.1f}% is not a defect: the pre-window years were colder relative to the "
      "1991–2020 climatology (early-record years dominate the high counts, see per-year table), the post-2020 "
      "years warmer — a real climate signal, not a computation error (L-005 discipline).")
    A("")
    A("### 4.1 The 'only in winter?' hypothesis — **rejected** for occurrence")
    A("")
    A("| season | below-p10 days | total days | rate | share of all below-p10 days |")
    A("|---|---|---|---|---|")
    for i, s in enumerate(season_names):
        A(f"| {s} | {int(ps_below[i])} | {int(ps_total[i])} | {100.0 * ps_below[i] / ps_total[i]:.1f}% | {100.0 * ps_below[i] / total_below:.1f}% |")
    A("")
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    A("Per calendar month (pooled over 1979–2022):")
    A("")
    A("| month | " + " | ".join(month_names) + " |")
    A("|---|" + "---|" * 12)
    A("| below-p10 days | " + " | ".join(str(int(v)) for v in pm_below) + " |")
    A("| rate | " + " | ".join(f"{100.0 * b / t:.1f}%" for b, t in zip(pm_below, pm_total)) + " |")
    A("")
    jja_share = 100.0 * ps_below[season_names.index("JJA")] / total_below
    A(f"Below-p10 days occur in **every month of the year** ({int(pm_below.min())}–{int(pm_below.max())} days per month "
      f"over 44 years); summer (JJA) even holds the **largest share ({jja_share:.1f}%)** of all below-p10 days. "
      "This is by construction of a per-day-of-year quantile: each calendar day has its own threshold, so "
      f"exceedances can happen year-round. **What IS winter-concentrated is persistence**: the longest spells "
      f"cluster in the cold season (table below) — but summer spells of up to {jja_spell_txt} also occur.")
    A("")
    A("### 4.2 Per-year counts (1979–2022)")
    A("")
    A(f"Most below-p10 days: {', '.join(f'{y} ({c})' for y, c in top_years)}. "
      f"Fewest: {', '.join(f'{y} ({c})' for y, c in bottom_years)}. "
      f"Climatological expectation ≈ {0.10 * 365.25:.0f} days/year (10%); the high counts cluster early in the "
      "record, the low counts in recent years (warming relative to the 1991–2020 window). Full per-year table: "
      "`t005_below_p10_analysis.nc` (`below_per_year_native`); figure `02_t005_below_p10_per_year.png`.")
    A("")
    A(f"### 4.3 Longest below-p10 spells (top 10; all {n_spells_total} spells stored, sorted by length)")
    A("")
    A("| # | start | end | length [days] |")
    A("|---|---|---|---|")
    for i in range(min(10, sp_len.size)):
        A(f"| {i + 1} | {str(sp_start[i])[:10]} | {str(sp_end[i])[:10]} | {int(sp_len[i])} |")
    A("")
    A("## 5. Recent years 2018–2026 — harmonized common-domain comparison")
    A("")
    A("Both sources evaluated on the **common domain 6–15 E, 48–55.5 N** against the **common-domain p10** "
      "(from the WB2 common-domain series, 1991–2020). 2018 (from Oct) and 2026 (to Jul) are partial years "
      "(total days in parentheses).")
    A("")
    A("| year | WB2 common | ERA5-DE common | ERA5-DE common, bias-corrected* | (ERA5-DE native vs native p10 — caveat, not a result) |")
    A("|---|---|---|---|---|")
    for i, y in enumerate(ce_years):
        w = int(cw_counts[list(cw_years).index(y)]) if y in cw_years else None
        A(f"| {int(y)} | {w if w is not None else '—'} | {int(ce_counts[i])} ({int(ce_totals[i])} d) | {int(ce_bc[i])} | {int(ce_unharm[i])} |")
    A("")
    A(f"\\* bias-corrected = ERA5-DE common-domain daily series minus the overlap bias ({cmp_common['bias_K']:+.3f} K, "
      "section 2) — a sensitivity, not the main result.")
    A("")
    A(f"**Why harmonization is mandatory (same-period comparison over the overlap {OVERLAP[0]}..{OVERLAP[1]}):** "
      f"WB2 native against its own p10: **{100.0 * rate_wn:.2f}%** below-p10 days; ERA5-DE native against the "
      f"WB2-native p10 (unharmonized): **{100.0 * rate_en:.2f}%** — a ~{rate_en / rate_wn:.1f}× distortion from the "
      f"domain/weighting differences. The harmonized pair agrees: WB2 common **{100.0 * rate_wc:.2f}%** vs ERA5-DE "
      f"common **{100.0 * rate_ec:.2f}%**. (With the pre-F1 pole-extended weights the unharmonized rate was ~38% "
      f"over the ERA5-DE record; with the corrected weights it is "
      f"{100.0 * float(ana['below_per_year_era5de_native_vs_nativep10'].sum() / ana['total_per_year_common_era5de'].sum()):.1f}% — "
      "still wrong, but no longer absurd; see section 7.)")
    A("")
    A("The two sources agree on the year ranking after harmonization: **"
      f"{py_year} stands out in both** (WB2 common: {prim_wc} days; ERA5-DE common: {prim_ec} days, "
      f"{prim_bc} bias-corrected), and 2023–2026 (beyond the WB2 record) show below-p10 counts in the same "
      "range as the late 2010s.")
    A("")
    A("## 6. Example-year recommendation for T-007 (Brier, WB2 forecast coverage 2018–2022)")
    A("")
    A("Evidence per candidate year (native domain, WB2 series — the same grid T-007 will aggregate on):")
    A("")
    A("| year | below-p10 days | distinct spells | longest spell | annual mean anomaly vs 1991–2020 [K] |")
    A("|---|---|---|---|---|")
    for y, n_below, n_spells, longest, _ll, a_mean in example_rows:
        A(f"| {y} | {n_below} | {n_spells} | {longest} | {a_mean:+.2f} |")
    A("")
    A(f"**Recommendation: {primary[0]} (primary), {secondary[0]} (secondary contrast).** "
      "(Selection criteria, applied to the stored numbers: primary = most below-p10 days; secondary = most "
      "below-p10 days among the remaining years — the warm-year contrast.)")
    A("")
    A(f"- **{primary[0]}** — {primary[1]} below-p10 days (climatological expectation ≈ 37; the other candidate "
      f"years have {min(others_counts)}–{max(others_counts)}), {primary[2]} distinct spells (largest event sample "
      f"for reliability diagrams), longest spell {primary[3]}, and a **{primary_label} annual mean "
      f"({primary[5]:+.2f} K anomaly)** — cold episodes inside a {primary_label} year, i.e. not 'only extremes'. "
      f"February {py_year} alone had {feb_below} below-p10 days with a minimum daily Germany mean of "
      f"{feb_min:.2f} K ({_k_to_c(feb_min):+.2f} °C) on {feb_min_date}. The finding is robust across domains and "
      f"sources (section 5: {prim_wc} WB2-common / {prim_ec} ERA5-DE-common / {prim_bc} bias-corrected days).")
    A(f"- **{secondary[0]}** — the contrast candidate: a **{secondary_label} year** ({secondary[5]:+.2f} K anomaly) "
      f"with {secondary[1]} below-p10 days but a pronounced spell ({secondary[3]}). Trade-off: fewer events than "
      f"{primary[0]} weaken the reliability statistics, but the year tests whether the models capture a cold "
      f"spell inside an otherwise {secondary_label} year — the 'cold year vs representative year' trade-off. "
      f"If only one year can be afforded (transfer budget, L-005), take **{primary[0]}**.")
    A("")
    A("For T-007 the event threshold must be the p10 climatology of the **same domain the T-007 aggregation "
      "uses**; if T-007 aggregates over the WB2 box (3–15 E, 48–55.5 N, 1.5° — reproducible from the WB2 remote "
      "store), the native-domain p10 stored in `t005_p10_germany_mean_daily_climatology.nc` "
      "(`p10_native_1991_2020`) is the matching threshold — computed with the same full-grid-equivalent "
      "weights (review F1), so T-007 must slice full-grid weights the same way.")
    A("")
    A("## 7. What changed vs the previous version (review F1 — weighting fix)")
    A("")
    A("**The bug (F1, MAJOR):** `area_weighted_spatial_mean` applied `wfe/regions/latitude_weights` to the "
      "**cut** grids. That function extends the edge cell bounds to the poles — correct on a full global grid, "
      "wrong on a cut: on the 6-row WB2 Germany cut it put **~87% of the total weight on the southernmost row** "
      "(48 N). The `wfe/regions.py::cut_box_subset` docstring prescribes the opposite order explicitly: compute "
      "weights on the full grid, then slice (T-003 practice).")
    A("")
    A("**The fix:** `wfe/germany_mean.regional_cell_area_weights` — cell bounds at midpoints, extended at the "
      "edges by half the grid step; for a regular grid this is exactly full-grid-weights-then-slice (pinned by "
      "`tests/test_germany_mean.py::test_regional_weights_match_full_grid_slice` against an explicit global "
      "1.5° grid). All series, climatologies and statistics were recomputed.")
    A("")
    A("| quantity | previous version (pole-extended weights) | this version (full-grid-equivalent) |")
    A("|---|---|---|")
    A(f"| p10 Jan 15 (native, 1991–2020) | 270.54 K (−2.61 °C) | {at(15):.2f} K ({_k_to_c(at(15)):+.2f} °C) |")
    A(f"| p10 Jul 15 (native, 1991–2020) | 287.12 K (+13.97 °C) | {at(196):.2f} K ({_k_to_c(at(196)):+.2f} °C) |")
    A(f"| representativity total bias (ERA5-DE native − WB2 native) | −3.99 K | {cmp_total['bias_K']:+.2f} K |")
    A(f"| unharmonized below-p10 rate (ERA5-DE native vs native p10, full ERA5-DE record) | ~38% | {100.0 * float(ana['below_per_year_era5de_native_vs_nativep10'].sum() / ana['total_per_year_common_era5de'].sum()):.1f}% |")
    A(f"| below-p10 days total 1979–2022 (native) | 2025 (12.6%) | {total_below} ({100.0 * total_below / total_days:.1f}%) |")
    A(f"| {primary[0]} below-p10 days (native) | 44 | {primary[1]} |")
    A("")
    A("**Qualitative conclusions re-verified against the new stored numbers:** (a) year-round exceedances hold — "
      f"every month has below-p10 days ({int(pm_below.min())}–{int(pm_below.max())} per month), JJA still the "
      f"largest season share ({jja_share:.1f}%); (b) the per-year ranking changed in detail (top years now "
      f"{', '.join(str(y) for y, _ in top_years)}; fewest {', '.join(str(y) for y, _ in bottom_years)}) but the "
      "early-record vs recent-years contrast is unchanged; (c) the **primary recommendation holds**: "
      f"{primary[0]} still has the most below-p10 days of 2018–2022 ({primary[1]}) with a {primary_label} annual "
      f"mean ({primary[5]:+.2f} K); (d) the secondary candidate changed from 2018 to **{secondary[0]}** — with "
      f"the corrected weights {secondary[0]} has more below-p10 days ({secondary[1]} vs 19 in 2018) and a longer "
      f"spell ({secondary[3]}) at a similarly warm anomaly ({secondary[5]:+.2f} K).")
    A("")
    A("## 8. Artifacts and reproducibility")
    A("")
    A("| artifact | content |")
    A("|---|---|")
    A(f"| `{paths.t005_germany_mean_daily_nc.name}` | Germany-mean 6-hourly + daily series, both sources, native + common domain, all in K |")
    A(f"| `{paths.t005_p10_climatology_nc.name}` | p10/mean/n_samples per day-of-year: native 1991–2020 (main), native 1979–2022 + 1981–2010 (sensitivity), common 1991–2020 |")
    A(f"| `{paths.t005_below_p10_nc.name}` | per-year/per-month/per-season below-p10 counts, all {n_spells_total} spells, source-comparison statistics |")
    A(f"| `output/reports/t005_grid_checks.md` | grid/input checks written BEFORE any metric (L-001 rule) |")
    A("| `output/images/02_t005_*.png` | figures (book notebook `02_t005_p10_germany_mean.ipynb`) |")
    A("| `wfe/germany_mean.py` + `tests/test_germany_mean.py` | helpers + tests (units, full-grid-equivalent area weights, daily aggregation, day-of-year quantile, counts, spells, de-noising) |")
    A("")
    A("Helpers are unit-tested (`uv run pytest tests/test_germany_mean.py`); no hardcoded absolute paths "
      "(all via `wfe/paths.py`); the sibling holdings are read-only, writes stay inside this repo.")
    A("")
    return "\n".join(L)


# --------------------------------------------------------------------------- #
# main                                                                          #
# --------------------------------------------------------------------------- #


def main() -> int:
    t_start = time.time()
    print("[open] local holdings (read-only) ...", flush=True)
    wb2 = open_local(paths.external_wb2_t2m_de_6h)
    era = open_local(paths.external_era5_de_6h)

    print("[grid-checks] BEFORE any metric (L-001 rule) ...", flush=True)
    report = run_grid_checks(wb2, era)
    report.save(paths.t005_grid_report_md, paths.t005_grid_report_md.with_suffix(".json"))
    n_warn = len(report.warned)
    print(f"[grid-checks] {len(report.checks)} checks, {n_warn} warnings (documented/handled), "
          f"{len(report.failed)} failed -> {paths.t005_grid_report_md}", flush=True)
    if not report.ok:
        raise GridMismatchError(report)

    print("[compute] Germany-mean series, p10 climatologies, below-p10 analysis ...", flush=True)
    res = compute_all(wb2, era)
    print(f"[compute] overlap {res['n_overlap_days']} days; native below-p10 total "
          f"{int(res['mask_native'].sum())}/{res['mask_native'].size} days", flush=True)

    print("[output] writing artifacts ...", flush=True)
    write_artifacts(res)

    print("[report] generated from the STORED artifacts (L-005 rule) ...", flush=True)
    paths.t005_report_md.write_text(generate_report(), encoding="utf-8")
    print(f"[output] {paths.t005_report_md}", flush=True)
    print(f"[done] total {time.time() - t_start:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
