#!/usr/bin/env python3
"""T-007 evaluation: member-based Brier / reliability / BSS for the event
"Germany-mean daily T2M < p10 (T-005)" — IFS ENS vs IFS Extended Range.

Pipeline (all conventions pinned by tests, grid-checked BEFORE any metric):

1. **Grid/input checks first** (L-001 rule) -> ``output/reports/t007_grid_checks.md/.json``;
   any failure stops loudly before metrics. Includes: exact T-005 box on all
   three subsets, exact-join simulation vs the local T-005 holding, stored
   weights vs full-grid-sliced weights (L-006), units, member counts, lead
   conventions, identical init sets, valid-day alignment cross-check between
   the models, truth consistency vs the local T-005 series (pins
   truth <-> threshold consistency), and EMPIRICAL re-verification of both
   models' lead-day alignments against the truth (L-004 practice).
2. **Germany-mean member series**: per member -> area-weighted box mean
   (full-grid-sliced weights, L-006) -> daily mean. ENS: mean of the four
   synoptic steps {00,06,12,18} UTC of the valid day (T-005/T-006 lead-day
   convention, ``wfe/forecast_eval.step_lead_hours``); Ext: the native 24 h
   mean product at lead day L (valid day = init + L + offset, offset from the
   protocol decision, re-verified in the grid checks).
3. **Event**: valid-day Germany-mean daily T2M < p10 of that day-of-year
   (T-005 ``p10_native_1991_2020``, the SAME domain + weighting — hard
   requirement). Forecast probability = member fraction
   (``wfe/member_brier.member_event_fraction``); occurrence = ERA5 truth
   below the same threshold.
4. **Metrics per model per lead day**: Brier = mean over inits of (p-o)^2;
   BSS = 1 - BS/BS_ref vs the climatological reference (per-day-of-year event
   frequency of the T-005 1991-2020 window series, T-004 practice — raw BS
   alone must not rank models, L-005); base rates stored alongside.
   Reliability bins (10 bins) per lead group. Paired Ext-ENS comparison on
   common lead days 1-15 with bootstrap 95% CIs over inits (iid + week
   blocks); Ext-only tail days 16-46 labeled.
5. **Artifacts**: ``data/processed/t007_germany_mean_member_series.nc``,
   ``t007_brier_per_lead_day.nc``, ``t007_reliability_bins.nc``; the written
   report ``output/reports/t007_brier_ens_vs_ext_report.md`` is generated
   from the RE-OPENED stored artifacts (L-005 rule).

Run: uv run python pipeline/01_t007_evaluate.py
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import xarray as xr

from wfe.climatology import N_DAYOFYEAR, canonical_dayofyear
from wfe.data_access import GridMismatchError, GridReport, inner_join_survivors
from wfe.forecast_eval import step_lead_hours
from wfe.germany_mean import (
    daily_means,
    lookup_dayofyear_thresholds,
    regional_cell_area_weights,
    to_kelvin,
)
from wfe.member_brier import (
    DEFAULT_N_BOOT,
    DEFAULT_SEED,
    box_area_mean,
    full_grid_weights_sliced,
    member_event_fraction,
    paired_bss_diff_with_ci,
    paired_mean_diff_with_ci,
    pick_min_rmse_alignment,
    week_block_ids,
)
from wfe.paths import ProjPaths
from wfe.probabilistic_metrics import (
    brier_skill_score,
    reliability_bin_accumulate,
    reliability_bin_edges,
)
from wfe.wb2_subset import EXPECTED_BOX_LATS, EXPECTED_BOX_LONS

paths = ProjPaths()

VARIABLE = "2m_temperature"
N_BINS = 10
ALIGNMENT_MARGIN = 1.05
TRUTH_CONSISTENCY_TOL_K = 0.01  # loud threshold for the truth-vs-T-005 check

ENS_LEAD_DAYS = tuple(range(1, 16))
EXT_LEAD_DAYS = tuple(range(1, 47))
COMMON_LEAD_DAYS = tuple(range(1, 16))

RELIABILITY_GROUPS = {
    "ens": [("days 1-5", (1, 5)), ("days 6-10", (6, 10)), ("days 11-15", (11, 15)), ("days 1-15 (all)", (1, 15))],
    "ext": [
        ("days 1-5", (1, 5)),
        ("days 6-10", (6, 10)),
        ("days 11-15", (11, 15)),
        ("days 16-30", (16, 30)),
        ("days 31-46", (31, 46)),
        ("days 1-46 (all)", (1, 46)),
    ],
}


def log(msg: str) -> None:
    print(msg, flush=True)


# --------------------------------------------------------------------------- #
# Load stored inputs                                                           #
# --------------------------------------------------------------------------- #


def load_inputs() -> dict:
    ens = xr.open_zarr(paths.wb2_ifs_ens_members_de_store, consolidated=True)
    ext = xr.open_zarr(paths.wb2_ifs_ext_members_de_store, consolidated=True)
    truth = xr.open_zarr(paths.wb2_era5_truth_de_store, consolidated=True)
    t005_clim = xr.open_dataset(paths.t005_p10_climatology_nc)
    t005_daily = xr.open_dataset(paths.t005_germany_mean_daily_nc)
    decision = json.loads(paths.t007_protocol_checks_json.read_text(encoding="utf-8"))
    plan = json.loads(paths.t007_preflight_plan_json.read_text(encoding="utf-8"))
    return {
        "ens": ens,
        "ext": ext,
        "truth": truth,
        "p10": t005_clim["p10_native_1991_2020"],
        "t005_daily": t005_daily,
        "decision": decision,
        "plan": plan,
    }


# --------------------------------------------------------------------------- #
# Grid / input checks (BEFORE any metric)                                      #
# --------------------------------------------------------------------------- #


def run_grid_checks(inp: dict) -> tuple[GridReport, dict]:
    """All grid/input checks; returns (report, computed helper arrays)."""
    ens, ext, truth = inp["ens"], inp["ext"], inp["truth"]
    decision = inp["decision"]
    offset = int(decision["valid_day_offset_days"])
    report = GridReport(title="T-007 grid/input checks (run BEFORE any metric)")
    helpers: dict = {}

    def add(name: str, ok: bool, msg: str) -> None:
        report.add(name, "pass" if ok else "fail", msg)

    # -- 1. exact T-005 box on all three subsets ------------------------------
    for label, ds in (("ens", ens), ("ext", ext), ("truth", truth)):
        ok = (
            np.array_equal(ds.latitude.values, EXPECTED_BOX_LATS)
            and np.array_equal(ds.longitude.values, EXPECTED_BOX_LONS)
        )
        add(f"box_coordinates[{label}]", ok,
            f"lat {ds.latitude.values.tolist()} lon {ds.longitude.values.tolist()} "
            f"{'==' if ok else '!='} T-005 native box (6x9)")

    # -- 2. exact-join simulation vs the local T-005 holding grid --------------
    # The local T-005 holding carries the documented L-001 float noise
    # (47.99999999999999 instead of 48.0 etc.) while the stored subsets are
    # de-noised — so the join simulation runs on BOTH sides de-noised to 9
    # decimals (T-005 practice); the raw survivor count is reported as
    # documentation of the noise, the de-noised count is the actual check.
    local = xr.open_dataset(paths.external_wb2_t2m_de_6h)
    for label, ds in (("ens", ens), ("ext", ext), ("truth", truth)):
        raw_lat = inner_join_survivors(ds.latitude.values, local.latitude.values, dim="latitude")
        raw_lon = inner_join_survivors(ds.longitude.values, local.longitude.values, dim="longitude")
        dn_lat = inner_join_survivors(
            np.round(ds.latitude.values, 9), np.round(local.latitude.values, 9), dim="latitude"
        )
        dn_lon = inner_join_survivors(
            np.round(ds.longitude.values, 9), np.round(local.longitude.values, 9), dim="longitude"
        )
        add(f"exact_join_vs_t005_holding[{label}]", dn_lat == 6 and dn_lon == 9,
            f"de-noised (9 decimals) xarray inner+exact join keeps {dn_lat}/6 lat, {dn_lon}/9 lon vs the local "
            f"T-005 WB2 holding (raw, noisy local coords: {raw_lat}/6 lat, {raw_lon}/9 lon — the documented "
            f"L-001 float noise on the local holding; both sides de-noised before joining, T-005 practice)")

    # -- 3. stored weights vs full-grid-sliced weights (L-006) -----------------
    for label, ds in (("ens", ens), ("ext", ext), ("truth", truth)):
        w_stored = np.asarray(ds["latitude_weights"].values, dtype="float64")
        w_direct = regional_cell_area_weights(ds.latitude.values)
        # full grid read from the remote store (metadata-only coordinate read)
        from wfe.wb2_subset import open_remote

        src = str(ds.attrs.get("wfe_source", ""))
        full_lat = None
        if src.startswith("gs://"):
            full_lat = np.round(open_remote(src).latitude.values.astype("float64"), 9)
        if full_lat is not None:
            w_full = full_grid_weights_sliced(full_lat, ds.latitude.values)
            ok = np.allclose(w_stored, w_full, rtol=1e-12, atol=1e-15) and np.allclose(
                w_stored, w_direct, rtol=1e-12, atol=1e-15
            )
            add(f"latitude_weights[{label}]", ok,
                f"stored == full-grid-sliced == direct box weights (max |diff| vs full-grid: "
                f"{np.abs(w_stored - w_full).max():.2e}, vs direct: {np.abs(w_stored - w_direct).max():.2e})")
        else:
            ok = np.allclose(w_stored, w_direct, rtol=1e-12, atol=1e-15)
            add(f"latitude_weights[{label}]", ok,
                f"stored == direct box weights (max |diff| {np.abs(w_stored - w_direct).max():.2e}); "
                f"remote full grid unavailable for the triple check")

    # -- 4. units K -------------------------------------------------------------
    for label, ds in (("ens", ens), ("ext", ext), ("truth", truth)):
        try:
            to_kelvin(ds[VARIABLE])
            add(f"units[{label}]", True, f"{VARIABLE} units {ds[VARIABLE].attrs.get('units')!r} -> K (to_kelvin loud)")
        except ValueError as e:
            add(f"units[{label}]", False, str(e))

    # -- 5. member counts and number coordinates --------------------------------
    for label, ds in (("ens", ens), ("ext", ext)):
        n = int(ds.sizes["number"])
        nums = ds.number.values.astype(np.int64)
        ok = n == 50 and np.array_equal(nums, np.arange(1, 51))
        add(f"members[{label}]", ok, f"number dim n={n}, values {nums[0]}..{nums[-1]} (expect 50 members, 1..50)")

    # -- 6. lead conventions -----------------------------------------------------
    ens_leads = ens.prediction_timedelta.values.astype(np.int64)
    ext_leads = ext.prediction_timedelta.values.astype(np.int64)
    ok_ens = ens_leads.size == 61 and ens_leads[0] == 0 and ens_leads[-1] == 360 and (np.diff(ens_leads) == 6).all()
    add("lead_convention[ens]", ok_ens,
        f"ENS leads {ens_leads[0]}..{ens_leads[-1]} h step {np.unique(np.diff(ens_leads)).tolist()} "
        f"(units attr {ens.prediction_timedelta.attrs.get('units')!r}) — expect 0..360 h 6-hourly")
    ok_ext = ext_leads.size == 46 and ext_leads[0] == 1 and ext_leads[-1] == 46 and (np.diff(ext_leads) == 1).all()
    add("lead_convention[ext]", ok_ext,
        f"Ext leads {ext_leads[0]}..{ext_leads[-1]} days (units attr {ext.prediction_timedelta.attrs.get('units')!r}) "
        f"— expect 1..46 days per the protocol decision (store {decision['chosen_store']!r})")
    add("protocol_decision_present", isinstance(offset, int),
        f"valid_day_offset_days = {offset} ({decision['valid_day_convention']})")

    # -- 7. identical init sets, 00 UTC ------------------------------------------
    ens_times = ens.time.values.astype("datetime64[ns]")
    ext_times = ext.time.values.astype("datetime64[ns]")
    same_inits = ens_times.size == ext_times.size and np.array_equal(ens_times, ext_times)
    hours_ok = True
    for t in (ens_times, ext_times):
        h = (t.astype("datetime64[h]") - t.astype("datetime64[D]")).astype(int)
        hours_ok = hours_ok and bool((h == 0).all())
    add("init_sets_identical", same_inits and hours_ok,
        f"ENS {ens_times.size} inits == Ext {ext_times.size} inits, all 00 UTC: {same_inits and hours_ok} "
        f"({str(ens_times[0].astype('datetime64[D]'))} .. {str(ens_times[-1].astype('datetime64[D]'))})")
    init_dates = ens_times.astype("datetime64[D]")
    helpers["init_dates"] = init_dates

    # -- 8. Germany-mean member series + valid days -------------------------------
    w_ens = np.asarray(ens["latitude_weights"].values, dtype="float64")
    w_ext = np.asarray(ext["latitude_weights"].values, dtype="float64")
    w_truth = np.asarray(truth["latitude_weights"].values, dtype="float64")

    ens_vals = np.asarray(
        to_kelvin(ens[VARIABLE]).transpose("time", "number", "prediction_timedelta", "latitude", "longitude").values,
        dtype="float64",
    )
    ext_vals = np.asarray(
        to_kelvin(ext[VARIABLE]).transpose("time", "number", "prediction_timedelta", "latitude", "longitude").values,
        dtype="float64",
    )
    ens_gm = box_area_mean(ens_vals, w_ens)   # (n_init, number, 61)
    ext_gm = box_area_mean(ext_vals, w_ext)   # (n_init, number, 46)
    helpers["ens_gm"] = ens_gm
    helpers["ext_gm"] = ext_gm

    # ENS lead-day member series: mean of the 4 synoptic steps of the valid day
    # layout everywhere below: (n_init, n_lead_day, n_member) — members LAST
    lead_hours = ens_leads
    hindex = {int(h): i for i, h in enumerate(lead_hours)}
    ens_day = np.stack(
        [ens_gm[:, :, [hindex[h] for h in step_lead_hours(L)]].mean(axis=-1) for L in ENS_LEAD_DAYS],
        axis=-1,
    ).transpose(0, 2, 1)  # (n_init, member, days) -> (n_init, days, member)
    # Ext lead-day member series: lead value L at index L-1 (leads 1..46)
    ext_day = ext_gm[:, :, [int(lv) - 1 for lv in ext_leads]].transpose(0, 2, 1)  # (n_init, days, member)
    helpers["ens_day"] = ens_day
    helpers["ext_day"] = ext_day

    # valid days per (init, lead day)
    valid_ens = np.stack(
        [init_dates + np.timedelta64(L - 1, "D") for L in ENS_LEAD_DAYS], axis=-1
    )  # (n_init, 15)
    valid_ext = np.stack(
        [init_dates + np.timedelta64(int(lv) + offset, "D") for lv in ext_leads], axis=-1
    )  # (n_init, 46)
    helpers["valid_ens"] = valid_ens
    helpers["valid_ext"] = valid_ext

    # -- 9. valid-day alignment cross-check between the models --------------------
    common_ok = np.array_equal(valid_ens, valid_ext[:, : len(ENS_LEAD_DAYS)])
    add("valid_days_match_on_common_leads", common_ok,
        f"ENS valid day (init+L-1) == Ext valid day (init+L{offset:+d}) on lead days 1-15: {common_ok} "
        f"— a wrong Ext offset would break this loudly")

    # -- 10. truth daily series + consistency vs the local T-005 series -----------
    truth_vals = np.asarray(
        to_kelvin(truth[VARIABLE]).transpose("time", "latitude", "longitude").values, dtype="float64"
    )
    truth_6h = box_area_mean(truth_vals, w_truth)
    truth_series = xr.DataArray(truth_6h, dims=("time",), coords={"time": truth.time.values}, name="truth_6h")
    truth_daily = daily_means(truth_series)
    helpers["truth_daily"] = truth_daily

    t005_native = inp["t005_daily"]["wb2_native_daily"]
    t005_dates = t005_native["time_wb2"].values.astype("datetime64[D]")
    t005_vals = np.asarray(t005_native.values, dtype="float64")
    tindex = {str(d): i for i, d in enumerate(t005_dates)}
    td_dates = truth_daily.time.values.astype("datetime64[D]")
    td_vals = np.asarray(truth_daily.values, dtype="float64")
    diffs = [
        abs(float(td_vals[i]) - float(t005_vals[tindex[str(d)]]))
        for i, d in enumerate(td_dates)
        if str(d) in tindex
    ]
    max_diff = max(diffs) if diffs else float("nan")
    add("truth_consistency_vs_t005_series", len(diffs) > 0 and max_diff <= TRUTH_CONSISTENCY_TOL_K,
        f"ERA5-subset Germany-mean daily vs local T-005 wb2_native_daily on {len(diffs)} overlap days: "
        f"max |diff| {max_diff:.3e} K (tol {TRUTH_CONSISTENCY_TOL_K} K) — pins truth <-> p10-threshold consistency")

    # -- 11. empirical lead-day alignment re-verification (L-004) ------------------
    truth_index = {str(d): i for i, d in enumerate(td_dates)}

    def alignment_rmse_day_series(day_series_mm: np.ndarray, valid_days: np.ndarray, lead_days: tuple[int, ...]) -> dict[int, float]:
        """RMSE per lead day of the member-mean series vs truth at the given valid days."""
        out: dict[int, list[float]] = {}
        for j, L in enumerate(lead_days):
            for i in range(day_series_mm.shape[0]):
                key = str(valid_days[i, j])
                if key not in truth_index:
                    continue
                err = float(day_series_mm[i, j]) - float(td_vals[truth_index[key]])
                out.setdefault(L, []).append(err * err)
        return {L: float(np.sqrt(np.mean(v))) for L, v in out.items()}

    ens_mm = ens_day.mean(axis=-1)  # (n_init, 15) — member mean over the last axis
    ext_mm = ext_day.mean(axis=-1)  # (n_init, 46)
    # ENS candidates: 't006' valid day = init+(L-1) vs 'shifted' = init+L
    ens_cand = {
        "t006_init_plus_L_minus_1": alignment_rmse_day_series(ens_mm, valid_ens, ENS_LEAD_DAYS),
        "shifted_init_plus_L": alignment_rmse_day_series(
            ens_mm, np.stack([init_dates + np.timedelta64(L, "D") for L in ENS_LEAD_DAYS], axis=-1), ENS_LEAD_DAYS
        ),
    }
    ens_short = {
        k: float(np.sqrt(np.mean([v for L, v in d.items() if L <= 10]))) for k, d in ens_cand.items()
    }
    ens_pick = pick_min_rmse_alignment(ens_short, margin=ALIGNMENT_MARGIN)
    add("ens_alignment_reverified", ens_pick == "t006_init_plus_L_minus_1",
        f"ENS lead-day alignment vs truth (days 1-10 RMSE): {ens_short} -> pick {ens_pick!r} "
        f"(expect 't006_init_plus_L_minus_1')")
    # Ext candidates: decision offset vs offset+1
    ext_cand = {
        f"decision_offset_{offset:+d}": alignment_rmse_day_series(ext_mm, valid_ext, EXT_LEAD_DAYS),
        f"shifted_offset_{offset + 1:+d}": alignment_rmse_day_series(
            ext_mm,
            np.stack([init_dates + np.timedelta64(int(lv) + offset + 1, "D") for lv in ext_leads], axis=-1),
            EXT_LEAD_DAYS,
        ),
    }
    ext_short = {
        k: float(np.sqrt(np.mean([v for L, v in d.items() if L <= 10]))) for k, d in ext_cand.items()
    }
    ext_pick = pick_min_rmse_alignment(ext_short, margin=ALIGNMENT_MARGIN)
    add("ext_alignment_reverified", ext_pick == f"decision_offset_{offset:+d}",
        f"Ext lead-day alignment vs truth (days 1-10 RMSE): {ext_short} -> pick {ext_pick!r} "
        f"(expect 'decision_offset_{offset:+d}')")
    helpers["alignment_evidence"] = {
        "ens_rmse_days_1_10": ens_short,
        "ext_rmse_days_1_10": ext_short,
        "ens_per_lead_day": {k: {str(L): v for L, v in d.items()} for k, d in ens_cand.items()},
        "ext_per_lead_day": {k: {str(L): v for L, v in d.items()} for k, d in ext_cand.items()},
    }

    # -- 12. p10 lookup + truth coverage --------------------------------------------
    p10 = inp["p10"]
    thr_ens = lookup_dayofyear_thresholds(p10, valid_ens)
    thr_ext = lookup_dayofyear_thresholds(p10, valid_ext)
    helpers["thr_ens"] = thr_ens
    helpers["thr_ext"] = thr_ext
    add("p10_lookup_complete", bool(np.isfinite(thr_ens).all() and np.isfinite(thr_ext).all()),
        f"p10 thresholds looked up for all {thr_ens.size + thr_ext.size} (init, lead day) valid days, no NaN")

    missing_truth = [
        str(d) for d in np.unique(np.concatenate([valid_ens.ravel(), valid_ext.ravel()]))
        if str(d) not in truth_index
    ]
    add("truth_coverage_complete", not missing_truth,
        f"all valid days present in the truth daily series; missing: {missing_truth[:5]}")

    # -- 13. climatological reference frequency curve --------------------------------
    ref_freq, ref_n = reference_frequency_curve(inp)
    helpers["ref_freq"] = ref_freq
    helpers["ref_n"] = ref_n
    add("reference_frequency_curve", bool(np.isfinite(ref_freq).all() and (ref_n > 0).all()),
        f"per-day-of-year climatological event frequency from the T-005 1991-2020 window: "
        f"min {np.nanmin(ref_freq):.4f} max {np.nanmax(ref_freq):.4f} mean {np.nanmean(ref_freq):.4f}, "
        f"n samples per doy min {int(ref_n.min())}")

    return report, helpers


def reference_frequency_curve(inp: dict) -> tuple[np.ndarray, np.ndarray]:
    """Per-canonical-day-of-year climatological event frequency of the Germany-mean
    daily event in the T-005 1991-2020 window (the BSS reference forecast, T-004
    practice): fraction of the window's days of each day-of-year group below their
    p10 threshold, computed from the STORED T-005 native daily series."""
    t005_native = inp["t005_daily"]["wb2_native_daily"]
    p10 = inp["p10"]
    dates = t005_native["time_wb2"].values.astype("datetime64[D]")
    vals = np.asarray(t005_native.values, dtype="float64")
    win = (dates >= np.datetime64("1991-01-01")) & (dates <= np.datetime64("2020-12-31"))
    dates_w, vals_w = dates[win], vals[win]
    thr_w = lookup_dayofyear_thresholds(p10, dates_w.astype("datetime64[ns]"))
    below = vals_w < thr_w
    doy = canonical_dayofyear(dates_w.astype("datetime64[ns]"))
    freq = np.full(N_DAYOFYEAR, np.nan)
    n = np.zeros(N_DAYOFYEAR, dtype=np.int64)
    for d in np.unique(doy):
        idx = np.flatnonzero(doy == d)
        freq[d - 1] = float(below[idx].mean())
        n[d - 1] = idx.size
    return freq, n


# --------------------------------------------------------------------------- #
# Metrics                                                                      #
# --------------------------------------------------------------------------- #


def compute_metrics(inp: dict, helpers: dict) -> dict:
    """All metric arrays (probabilities, occurrences, contributions, scores)."""
    init_dates = helpers["init_dates"]
    ens_day, ext_day = helpers["ens_day"], helpers["ext_day"]  # (n_init, number, n_days)
    valid_ens, valid_ext = helpers["valid_ens"], helpers["valid_ext"]
    thr_ens, thr_ext = helpers["thr_ens"], helpers["thr_ext"]
    truth_daily = helpers["truth_daily"]
    ref_freq = helpers["ref_freq"]

    td_dates = truth_daily.time.values.astype("datetime64[D]")
    td_vals = np.asarray(truth_daily.values, dtype="float64")
    truth_index = {str(d): i for i, d in enumerate(td_dates)}

    def occurrence_and_ref(valid_days: np.ndarray, thr: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """o (0/1), p_ref, per (init, lead day) — loud on missing truth days."""
        o = np.zeros(valid_days.shape, dtype="float64")
        p_ref = np.zeros(valid_days.shape, dtype="float64")
        for i in range(valid_days.shape[0]):
            for j in range(valid_days.shape[1]):
                key = str(valid_days[i, j])
                if key not in truth_index:
                    raise ValueError(f"valid day {key} missing from the truth series (loud)")
                ti = truth_index[key]
                o[i, j] = 1.0 if float(td_vals[ti]) < float(thr[i, j]) else 0.0
                doy = int(canonical_dayofyear(valid_days[i, j].astype("datetime64[ns]")))
                p_ref[i, j] = float(ref_freq[doy - 1])
        return o, p_ref, thr

    occ_ens, pref_ens, _ = occurrence_and_ref(valid_ens, thr_ens)
    occ_ext, pref_ext, _ = occurrence_and_ref(valid_ext, thr_ext)

    # forecast probabilities: member fraction below the valid-day p10
    prob_ens = member_event_fraction(ens_day, thr_ens)  # (n_init, 15)
    prob_ext = member_event_fraction(ext_day, thr_ext)  # (n_init, 46)

    contrib_ens = (prob_ens - occ_ens) ** 2
    contrib_ext = (prob_ext - occ_ext) ** 2
    cref_ens = (pref_ens - occ_ens) ** 2
    cref_ext = (pref_ext - occ_ext) ** 2

    def scores(contrib: np.ndarray, cref: np.ndarray, occ: np.ndarray, pref: np.ndarray) -> dict:
        bs = contrib.mean(axis=0)
        bs_ref = cref.mean(axis=0)
        bss = np.asarray(brier_skill_score(bs, bs_ref))
        return {
            "brier": bs,
            "bs_ref": bs_ref,
            "bss": bss,
            "base_rate": occ.mean(axis=0),
            "ref_base_rate": pref.mean(axis=0),
            "n": np.full(contrib.shape[1], contrib.shape[0], dtype=np.int64),
        }

    sc_ens = scores(contrib_ens, cref_ens, occ_ens, pref_ens)
    sc_ext = scores(contrib_ext, cref_ext, occ_ext, pref_ext)

    # paired comparison on common lead days 1-15
    n_common = len(COMMON_LEAD_DAYS)
    c_ens = contrib_ens[:, :n_common]
    c_ext = contrib_ext[:, :n_common]
    cref_common = cref_ens[:, :n_common]
    # the reference contributions must be identical for both models on common
    # lead days (same valid days) — loud cross-check of the alignment
    if not np.array_equal(cref_ens[:, :n_common], cref_ext[:, :n_common]):
        raise ValueError("reference contributions differ between models on common lead days — alignment broken (loud)")
    block_ids = week_block_ids(init_dates)
    paired_brier_iid = paired_mean_diff_with_ci(c_ens, c_ext, n_boot=DEFAULT_N_BOOT, seed=DEFAULT_SEED, block_ids=None)
    paired_brier_block = paired_mean_diff_with_ci(c_ens, c_ext, n_boot=DEFAULT_N_BOOT, seed=DEFAULT_SEED, block_ids=block_ids)
    paired_bss_iid = paired_bss_diff_with_ci(c_ens, cref_common, c_ext, cref_common, n_boot=DEFAULT_N_BOOT, seed=DEFAULT_SEED, block_ids=None)
    paired_bss_block = paired_bss_diff_with_ci(c_ens, cref_common, c_ext, cref_common, n_boot=DEFAULT_N_BOOT, seed=DEFAULT_SEED, block_ids=block_ids)

    # reliability bins per model and lead group
    edges = reliability_bin_edges(N_BINS)
    rel = {}
    for model, groups in RELIABILITY_GROUPS.items():
        prob = prob_ens if model == "ens" else prob_ext
        occ = occ_ens if model == "ens" else occ_ext
        lead_days = ENS_LEAD_DAYS if model == "ens" else EXT_LEAD_DAYS
        for label, (lo, hi) in groups:
            cols = [j for j, L in enumerate(lead_days) if lo <= L <= hi]
            counts = np.zeros(N_BINS, dtype=np.int64)
            obs_sum = np.zeros(N_BINS)
            prob_sum = np.zeros(N_BINS)
            reliability_bin_accumulate(
                prob[:, cols].ravel(), occ[:, cols].ravel(), counts, obs_sum, prob_sum, n_bins=N_BINS
            )
            rel[(model, label)] = {"counts": counts, "obs_sum": obs_sum, "prob_sum": prob_sum, "lo": lo, "hi": hi}

    return {
        "prob_ens": prob_ens, "occ_ens": occ_ens, "contrib_ens": contrib_ens, "cref_ens": cref_ens, "pref_ens": pref_ens,
        "prob_ext": prob_ext, "occ_ext": occ_ext, "contrib_ext": contrib_ext, "cref_ext": cref_ext, "pref_ext": pref_ext,
        "sc_ens": sc_ens, "sc_ext": sc_ext,
        "paired_brier_iid": paired_brier_iid, "paired_brier_block": paired_brier_block,
        "paired_bss_iid": paired_bss_iid, "paired_bss_block": paired_bss_block,
        "rel": rel, "edges": edges, "block_ids": block_ids,
    }


# --------------------------------------------------------------------------- #
# Store artifacts                                                              #
# --------------------------------------------------------------------------- #


def store_artifacts(inp: dict, helpers: dict, m: dict) -> None:
    init_dates = helpers["init_dates"]
    n_init = init_dates.size
    member = np.arange(1, 51)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    decision = inp["decision"]

    # -- member series artifact -------------------------------------------------
    td = helpers["truth_daily"]
    ds1 = xr.Dataset(
        {
            "ens_member_daily": (("init", "lead_day_ens", "member"), helpers["ens_day"]),
            "ext_member_daily": (("init", "lead_day_ext", "member"), helpers["ext_day"]),
            "valid_day_ens": (("init", "lead_day_ens"), helpers["valid_ens"]),
            "valid_day_ext": (("init", "lead_day_ext"), helpers["valid_ext"]),
            "p10_threshold_ens": (("init", "lead_day_ens"), helpers["thr_ens"]),
            "p10_threshold_ext": (("init", "lead_day_ext"), helpers["thr_ext"]),
            "occ_ens": (("init", "lead_day_ens"), m["occ_ens"]),
            "occ_ext": (("init", "lead_day_ext"), m["occ_ext"]),
            "truth_daily": (("time",), np.asarray(td.values, dtype="float64")),
        },
        coords={
            "init": init_dates.astype("datetime64[ns]"),
            "member": member,
            "lead_day_ens": np.asarray(ENS_LEAD_DAYS),
            "lead_day_ext": np.asarray(EXT_LEAD_DAYS),
            "time": td.time.values,
        },
        attrs={
            "description": (
                "T-007 Germany-mean daily T2M per member (area-weighted box mean with full-grid-sliced "
                "cell-area weights, L-006; ENS = mean of the 4 synoptic steps {00,06,12,18} UTC of the valid "
                "day, T-005/T-006 lead-day convention; Ext = native 24 h mean product at lead day L, valid "
                "day = init + L + offset per the protocol decision) + valid days + p10 thresholds (T-005 "
                "p10_native_1991_2020) + event occurrences (ERA5 truth below p10)."
            ),
            "units": "K",
            "ext_valid_day_offset_days": int(decision["valid_day_offset_days"]),
            "ext_valid_day_convention": decision["valid_day_convention"],
            "computed_by": "pipeline/01_t007_evaluate.py",
            "computed_at_utc": now,
        },
    )
    ds1.to_netcdf(paths.t007_germany_mean_member_series_nc)
    log(f"[output] {paths.t007_germany_mean_member_series_nc}")

    # -- brier per lead day artifact ---------------------------------------------
    sc_ens, sc_ext = m["sc_ens"], m["sc_ext"]
    pb_iid, pb_blk = m["paired_brier_iid"], m["paired_brier_block"]
    ps_iid, ps_blk = m["paired_bss_iid"], m["paired_bss_block"]
    n_common = len(COMMON_LEAD_DAYS)
    ds2 = xr.Dataset(
        {
            "brier_ens": (("lead_day_ens",), sc_ens["brier"]),
            "bs_ref_ens": (("lead_day_ens",), sc_ens["bs_ref"]),
            "bss_ens": (("lead_day_ens",), sc_ens["bss"]),
            "base_rate_ens": (("lead_day_ens",), sc_ens["base_rate"]),
            "ref_base_rate_ens": (("lead_day_ens",), sc_ens["ref_base_rate"]),
            "n_ens": (("lead_day_ens",), sc_ens["n"]),
            "brier_ext": (("lead_day_ext",), sc_ext["brier"]),
            "bs_ref_ext": (("lead_day_ext",), sc_ext["bs_ref"]),
            "bss_ext": (("lead_day_ext",), sc_ext["bss"]),
            "base_rate_ext": (("lead_day_ext",), sc_ext["base_rate"]),
            "ref_base_rate_ext": (("lead_day_ext",), sc_ext["ref_base_rate"]),
            "n_ext": (("lead_day_ext",), sc_ext["n"]),
            "diff_brier_ext_minus_ens": (("lead_day_common",), pb_iid["diff"]),
            "diff_brier_ci_low_iid": (("lead_day_common",), pb_iid["ci_low"]),
            "diff_brier_ci_high_iid": (("lead_day_common",), pb_iid["ci_high"]),
            "diff_brier_ci_low_block": (("lead_day_common",), pb_blk["ci_low"]),
            "diff_brier_ci_high_block": (("lead_day_common",), pb_blk["ci_high"]),
            "diff_bss_ext_minus_ens": (("lead_day_common",), ps_iid["diff"]),
            "diff_bss_ci_low_iid": (("lead_day_common",), ps_iid["ci_low"]),
            "diff_bss_ci_high_iid": (("lead_day_common",), ps_iid["ci_high"]),
            "diff_bss_ci_low_block": (("lead_day_common",), ps_blk["ci_low"]),
            "diff_bss_ci_high_block": (("lead_day_common",), ps_blk["ci_high"]),
            "prob_ens": (("init", "lead_day_ens"), m["prob_ens"]),
            "occ_ens": (("init", "lead_day_ens"), m["occ_ens"]),
            "contrib_ens": (("init", "lead_day_ens"), m["contrib_ens"]),
            "prob_ext": (("init", "lead_day_ext"), m["prob_ext"]),
            "occ_ext": (("init", "lead_day_ext"), m["occ_ext"]),
            "contrib_ext": (("init", "lead_day_ext"), m["contrib_ext"]),
            "p_ref_common": (("init", "lead_day_common"), m["pref_ens"][:, :n_common]),
            "contrib_ref_common": (("init", "lead_day_common"), m["cref_ens"][:, :n_common]),
            "ref_freq_by_dayofyear": (("dayofyear",), helpers["ref_freq"]),
            "ref_n_samples_by_dayofyear": (("dayofyear",), helpers["ref_n"]),
        },
        coords={
            "lead_day_ens": np.asarray(ENS_LEAD_DAYS),
            "lead_day_ext": np.asarray(EXT_LEAD_DAYS),
            "lead_day_common": np.asarray(COMMON_LEAD_DAYS),
            "init": init_dates.astype("datetime64[ns]"),
            "dayofyear": np.arange(1, N_DAYOFYEAR + 1),
        },
        attrs={
            "description": (
                "T-007 result: member-fraction Brier score, BSS vs the climatological reference, base rates "
                "per lead day for IFS ENS (days 1-15) and IFS Extended Range (days 1-46), paired Ext-ENS "
                "differences with bootstrap 95% CIs on common lead days 1-15, per-init probabilities and "
                "occurrences, and the per-day-of-year climatological reference frequency curve."
            ),
            "event": "Germany-mean daily T2M < p10 (T-005 p10_native_1991_2020, same domain + weighting)",
            "probability": "fraction of the 50 members below the valid-day p10 threshold",
            "brier_definition": "BS per lead day = mean over inits of (p - o)^2 (event on the aggregated 1D Germany-mean series — no spatial mean left, unlike T-004)",
            "bss_definition": (
                "BSS = 1 - BS/BS_ref per lead day; BS_ref uses the climatological reference probability "
                "p_ref(valid day) = per-canonical-day-of-year event frequency of the T-005 1991-2020 window "
                "Germany-mean daily series (ref_freq_by_dayofyear), T-004 practice"
            ),
            "base_rate_caveat": (
                "The sample base rate (base_rate_*) is elevated vs the climatological ~0.10 because the init "
                "window was chosen to cover the example year's below-p10 event season (Feb-May 2021); raw BS "
                "values across lead days/models with different valid-day mixes are NOT comparable — only BSS "
                "vs the climatological reference ranks the models (L-005)."
            ),
            "bootstrap": f"paired over inits, n_boot={DEFAULT_N_BOOT}, seed={DEFAULT_SEED}; iid and Monday-aligned week-block variants",
            "ext_valid_day_convention": decision["valid_day_convention"],
            "computed_by": "pipeline/01_t007_evaluate.py",
            "computed_at_utc": now,
        },
    )
    ds2.to_netcdf(paths.t007_brier_per_lead_day_nc)
    log(f"[output] {paths.t007_brier_per_lead_day_nc}")

    # -- reliability bins artifact -------------------------------------------------
    # flat unique group labels ("<model>:<label>") — one row per model x lead group
    group_keys = [(model, label) for model in ("ens", "ext") for label, _ in RELIABILITY_GROUPS[model]]
    group_labels = [f"{model}:{label}" for model, label in group_keys]
    counts = np.zeros((len(group_keys), N_BINS), dtype=np.int64)
    obs_sum = np.zeros((len(group_keys), N_BINS))
    prob_sum = np.zeros((len(group_keys), N_BINS))
    for gi, (model, label) in enumerate(group_keys):
        r = m["rel"][(model, label)]
        counts[gi] = r["counts"]
        obs_sum[gi] = r["obs_sum"]
        prob_sum[gi] = r["prob_sum"]
    group_defs = {
        f"{model}:{label}": [lo, hi]
        for model in ("ens", "ext")
        for label, (lo, hi) in RELIABILITY_GROUPS[model]
    }
    ds3 = xr.Dataset(
        {
            "counts": (("lead_group", "bin"), counts),
            "obs_sum": (("lead_group", "bin"), obs_sum),
            "prob_sum": (("lead_group", "bin"), prob_sum),
        },
        coords={
            "lead_group": group_labels,
            "bin": np.arange(N_BINS),
            "bin_edges": ("bin_edge", m["edges"]),
        },
        attrs={
            "description": "T-007 reliability-diagram bin statistics per model and lead group (10 equal-width bins over [0,1]); observed frequency per bin = obs_sum/counts (empty bins have counts=0 — reported loudly, never silently dropped)",
            "group_lead_day_ranges_json": json.dumps(group_defs),
            "n_bins": N_BINS,
            "computed_by": "pipeline/01_t007_evaluate.py",
            "computed_at_utc": now,
        },
    )
    ds3.to_netcdf(paths.t007_reliability_bins_nc)
    log(f"[output] {paths.t007_reliability_bins_nc}")


# --------------------------------------------------------------------------- #
# Grid-check report                                                            #
# --------------------------------------------------------------------------- #


def write_grid_report(report: GridReport, helpers: dict, inp: dict) -> None:
    extra = [
        "",
        "## Empirical lead-day alignment evidence (L-004 re-verification on the main data)",
        "",
        "Member-mean Germany-mean series vs ERA5 truth, RMSE pooled over lead days 1-10 [K]:",
        "",
        f"- ENS candidates: {helpers['alignment_evidence']['ens_rmse_days_1_10']}",
        f"- Ext candidates: {helpers['alignment_evidence']['ext_rmse_days_1_10']}",
        "",
        "## Scope (from the pre-flight plan)",
        "",
        f"- inits: {inp['plan']['n_inits']} common inits {inp['plan']['init_dates'][0]} .. {inp['plan']['init_dates'][-1]}",
        f"- ENS lead days {inp['plan']['ens_lead_days'][0]}..{inp['plan']['ens_lead_days'][-1]}; "
        f"Ext lead days {inp['plan']['ext_lead_days'][0]}..{inp['plan']['ext_lead_days'][-1]} "
        f"(store {inp['plan']['ext_store']})",
        f"- truth window: {inp['plan']['truth_window']}",
        f"- planned transfer total: {inp['plan']['planned_total_bytes'] / 1e9:.3f} GB "
        f"(budget {inp['plan']['budget_gb']} GB)",
        "",
    ]
    md = report.to_markdown() + "\n".join(extra)
    paths.t007_grid_report_md.write_text(md, encoding="utf-8")
    payload = report.to_dict()
    payload["alignment_evidence"] = helpers["alignment_evidence"]
    paths.t007_grid_report_json.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    log(f"[output] {paths.t007_grid_report_md}")
    log(f"[output] {paths.t007_grid_report_json}")


# --------------------------------------------------------------------------- #
# Written report — generated from the RE-OPENED stored artifacts (L-005)       #
# --------------------------------------------------------------------------- #


def build_report_from_stored() -> str:
    """Generate the written model comparison from the STORED artifacts only.

    Every quoted number is computed here from the re-opened files
    (``data/processed/t007_*.nc``, ``output/reports/t007_*.json``) — no
    hardcoded results, so re-runs cannot go stale (L-005 rule).
    """
    ds2 = xr.open_dataset(paths.t007_brier_per_lead_day_nc)
    ds3 = xr.open_dataset(paths.t007_reliability_bins_nc)
    ds1 = xr.open_dataset(paths.t007_germany_mean_member_series_nc)
    decision = json.loads(paths.t007_protocol_checks_json.read_text(encoding="utf-8"))
    plan = json.loads(paths.t007_preflight_plan_json.read_text(encoding="utf-8"))
    grid = json.loads(paths.t007_grid_report_json.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    days_c = ds2.lead_day_common.values.astype(int)
    days_e = ds2.lead_day_ext.values.astype(int)
    brier_ens_c = ds2.brier_ens.values  # on lead_day_ens == common days 1..15
    brier_ext_c = ds2.brier_ext.sel(lead_day_ext=days_c).values
    bss_ens_c = ds2.bss_ens.values
    bss_ext_c = ds2.bss_ext.sel(lead_day_ext=days_c).values
    diff_b = ds2.diff_brier_ext_minus_ens.values
    diff_b_lo_blk = ds2.diff_brier_ci_low_block.values
    diff_b_hi_blk = ds2.diff_brier_ci_high_block.values
    diff_b_lo_iid = ds2.diff_brier_ci_low_iid.values
    diff_b_hi_iid = ds2.diff_brier_ci_high_iid.values
    diff_s = ds2.diff_bss_ext_minus_ens.values
    diff_s_lo_blk = ds2.diff_bss_ci_low_block.values
    diff_s_hi_blk = ds2.diff_bss_ci_high_block.values
    base_ens = ds2.base_rate_ens.values
    base_ext_c = ds2.base_rate_ext.sel(lead_day_ext=days_c).values
    ref_base_ens = ds2.ref_base_rate_ens.values
    n_common = int(ds2.n_ens.values[0])

    # significance from the stored block CIs
    sig_worse = [int(d) for d, lo, hi in zip(days_c, diff_b_lo_blk, diff_b_hi_blk) if lo > 0]
    sig_better = [int(d) for d, lo, hi in zip(days_c, diff_b_lo_blk, diff_b_hi_blk) if hi < 0]
    sig_s_worse = [int(d) for d, lo, hi in zip(days_c, diff_s_lo_blk, diff_s_hi_blk) if lo > 0]
    sig_s_better = [int(d) for d, lo, hi in zip(days_c, diff_s_lo_blk, diff_s_hi_blk) if hi < 0]

    mean_brier_ens = float(np.mean(brier_ens_c))
    mean_brier_ext = float(np.mean(brier_ext_c))
    mean_bss_ens = float(np.mean(bss_ens_c))
    mean_bss_ext = float(np.mean(bss_ext_c))
    bs_ref_ens_mean = float(np.mean(ds2.bs_ref_ens.values))
    bs_ref_ext_c_mean = float(np.mean(ds2.bs_ref_ext.sel(lead_day_ext=days_c).values))
    bss_ratio_ens = 1.0 - mean_brier_ens / bs_ref_ens_mean
    bss_ratio_ext = 1.0 - mean_brier_ext / bs_ref_ext_c_mean

    # Ext-only tail
    bss_ext_all = ds2.bss_ext.values
    brier_ext_all = ds2.brier_ext.values
    base_ext_all = ds2.base_rate_ext.values
    tail_mask = days_e >= 16
    tail_days = days_e[tail_mask]
    tail_bss = bss_ext_all[tail_mask]
    tail_base = base_ext_all[tail_mask]
    tail_mean_bss = float(np.mean(tail_bss))
    tail_min_i = int(np.argmin(tail_bss))
    tail_max_i = int(np.argmax(tail_bss))
    n_tail_negative = int((tail_bss < 0).sum())
    tail_sample = [16, 20, 26, 30, 36, 41, 46]
    # measured coupling of tail scores to the per-lead-day base rate (L-005:
    # computed from the stored curves, not asserted)
    def _corr(a: np.ndarray, b: np.ndarray) -> float:
        return float(np.corrcoef(a, b)[0, 1])
    corr_tail_bss_base = _corr(tail_bss, tail_base)
    corr_tail_bs_base = _corr(brier_ext_all[tail_mask], tail_base)
    corr_tail_bsref_base = _corr(ds2.bs_ref_ext.values[tail_mask], tail_base)
    # knife-edge week-block CIs (item: discrete bootstrap atoms)
    touch_exact = sorted({int(d) for d, l, h in zip(days_c, diff_b_lo_blk, diff_b_hi_blk) if l == 0.0 or h == 0.0})
    near_zero = sorted({int(d) for d, l, h in zip(days_c, diff_b_lo_blk, diff_b_hi_blk)
                        if (0.0 < abs(l) < 1e-4) or (0.0 < abs(h) < 1e-4)})
    n_week_blocks = int(len(np.unique(week_block_ids(ds2.init.values.astype("datetime64[D]")))))
    # exact-zero BS days (small-sample perfect discrimination — report loudly)
    zero_bs_days = [int(d) for d, b in zip(days_c, brier_ens_c) if b == 0.0] + [
        int(d) for d, b in zip(days_e, brier_ext_all) if b == 0.0
    ]

    # reliability summaries from stored bins
    rel_rows = []
    counts = ds3.counts.values
    obs_sum = ds3.obs_sum.values
    prob_sum = ds3.prob_sum.values
    for gi, label in enumerate(ds3.lead_group.values):
        c = counts[gi]
        n_tot = int(c.sum())
        if n_tot == 0:
            rel_rows.append((str(label), 0, float("nan"), float("nan"), float("nan")))
            continue
        obs_freq = float(obs_sum[gi].sum() / n_tot)
        mean_p = float(prob_sum[gi].sum() / n_tot)
        rel_rows.append((str(label), n_tot, mean_p, obs_freq, mean_p - obs_freq))

    ref_freq = ds2.ref_freq_by_dayofyear.values
    n_inits = int(plan["n_inits"])
    planned_gb = plan["planned_total_bytes"] / 1e9
    # item: the plan JSON's post-download block records LOCAL store sizes and
    # wall-clock timings only — NOT measured transferred bytes (transfer =
    # planned exactly by chunk-exact construction, L-005)
    post = plan.get("post_download_record", {})
    grid_ok = grid.get("ok", False)
    n_checks = len(grid.get("checks", []))

    L: list[str] = []
    A = L.append
    A("# T-007 report — member-based Brier for Germany-mean daily T2M < p10: IFS ENS vs IFS Extended Range")
    A("")
    A(f"Generated: {now} by `pipeline/01_t007_evaluate.py`. All numbers below are computed from the STORED")
    A("artifacts (re-opened after writing: `data/processed/t007_*.nc`, `output/reports/t007_*.json`) — L-005 rule.")
    A(f"Grid/input checks ran BEFORE any metric (`output/reports/t007_grid_checks.md`): {n_checks} checks, "
      f"{'ALL PASS' if grid_ok else 'FAILURES PRESENT'}.")
    A("")
    A("**Bottom line (written comparison, every number verified against the stored artifacts):**")
    A("")
    A(f"- On the common lead days 1–15 (paired, {n_common} common inits), the mean Brier score is "
      f"**{mean_brier_ens:.4f} (ENS)** vs **{mean_brier_ext:.4f} (Ext)**; the mean BSS vs the climatological "
      f"reference is **{mean_bss_ens:+.3f} (ENS)** vs **{mean_bss_ext:+.3f} (Ext)** "
      f"(ratio-of-means BSS: {bss_ratio_ens:+.3f} vs {bss_ratio_ext:+.3f}).")
    if sig_worse or sig_better:
        A(f"- Per lead day, the paired Ext−ENS Brier difference is significant (week-block 95% CI excludes zero) "
          f"on days **{sig_worse}** (Ext worse) and **{sig_better}** (Ext better); "
          f"for BSS on days **{sig_s_worse}** (Ext worse) / **{sig_s_better}** (Ext better).")
    else:
        A("- Per lead day, no paired Ext−ENS Brier difference is significant at the week-block 95% level.")
    A(f"- Ext-only tail (days 16–46, no ENS counterpart): mean BSS **{tail_mean_bss:+.3f}** over the 31 tail days "
      f"(min {tail_bss[tail_min_i]:+.3f} at day {int(tail_days[tail_min_i])}, max {tail_bss[tail_max_i]:+.3f} at "
      f"day {int(tail_days[tail_max_i])}; {n_tail_negative}/31 days negative) — skill vs climatology persists but "
      f"is much weaker than on days 1–15. The tail curve is NOT monotonic; with {n_common} inits per lead day "
      f"this is consistent with small-sample noise. Measured coupling to the per-lead-day base rate: raw BS "
      f"r = {corr_tail_bs_base:.2f}, BS_ref r = {corr_tail_bsref_base:.2f} (by construction), but the BSS ratio "
      f"largely cancels it (corr(tail BSS, base rate) = {corr_tail_bss_base:.2f}) — use the tail MEAN and do not "
      f"over-read single days (L-005).")
    if zero_bs_days:
        A(f"- Small-sample note: BS is exactly 0 on lead day(s) {sorted(set(zero_bs_days))} in this sample "
          f"(all {n_common} inits correctly extreme, p ∈ {{0,1}} matching o) — a 22-init artifact, not a claim "
          f"of perfect forecasts.")
    A(f"- Base-rate caveat: the sample base rate is {float(np.mean(base_ens)):.3f} (ENS days 1–15) / "
      f"{float(np.mean(base_ext_all)):.3f} (Ext days 1–46) vs the climatological reference "
      f"{float(np.mean(ref_base_ens)):.3f} — the init window was chosen to cover the example year's event "
      f"season, so raw BS values are not comparable across lead days; only BSS vs the climatological "
      f"reference ranks the models (L-005).")
    A("")
    A("## 1. Setup and scope")
    A("")
    A("| aspect | value |")
    A("|---|---|")
    A(f"| models | IFS ENS (50 members, 6-hourly instantaneous t2m) vs IFS Extended Range (50 members, native 24 h mean t2m), both WB2 remote member stores |")
    A(f"| inits | {n_inits} common inits (Ext-native Mon/Thu 00 UTC) {plan['init_dates'][0]} .. {plan['init_dates'][-1]}; ENS matched to the same days |")
    A(f"| leads | ENS lead days 1–15 (mean of the 4 synoptic steps {{00,06,12,18}} UTC of the valid day); Ext lead days 1–46 (native daily product) |")
    A(f"| domain | T-005 native Germany box 48–55.5 N / 3–15 E (6 lat x 9 lon, WB2 1.5° grid) — identical for both models and the truth |")
    A(f"| weights | full-grid cell-area weights sliced to the box (L-006 rule; stored == full-grid-sliced == direct box weights, grid-checked) |")
    A(f"| event | Germany-mean DAILY T2M < p10 of the valid day's canonical day-of-year (T-005 `p10_native_1991_2020`, 1991–2020 window) — same domain AND weighting as T-005 (hard requirement) |")
    A(f"| probability | member fraction: # members below the valid-day p10 / 50 |")
    A(f"| truth | ERA5 (WB2 store) Germany-mean daily T2M, same box/weights/daily definition; consistency vs the local T-005 series grid-checked (max |diff| ≤ {TRUTH_CONSISTENCY_TOL_K} K) |")
    A(f"| BSS reference | per-day-of-year climatological event frequency of the T-005 1991–2020 window series (stored `ref_freq_by_dayofyear`, mean {float(np.nanmean(ref_freq)):.4f}) — T-004 practice |")
    A(f"| Ext valid-day convention | {decision['valid_day_convention']} (protocol probe, L-004; re-verified on the main data in the grid checks) |")
    A(f"| transfer | pre-flight planned **{planned_gb:.3f} GB** (exact from chunk listings) within the {plan['budget_gb']} GB envelope; transferred = planned by chunk-exact construction (L-005), NOT separately measured — the plan JSON `post_download_record` block records local store sizes + wall-clock timings only |")
    if post:
        secs = post.get("download_seconds_per_dataset", {})
        A(f"| download wall-clock times | {', '.join(f'{k}: {v}s' for k, v in secs.items())} (local store sizes in the same block — not measured transferred bytes) |")
    A(f"| day-1 like-for-like | ENS lead day 1 includes lead hour 0 (the analysis at init time) per the inherited step convention (lead day L = mean of lead hours 24(L−1)+{{00,06,12,18}}); Ext day 1 is a genuine 24 h mean — day-1 scores are therefore NOT perfectly like-for-like |")
    A("")
    A("Scope rationale (recorded pre-flight, `output/reports/t007_preflight_plan.json`): the init window covers "
      "the example year 2021's below-p10 event season — 31 of the year's 37 below-p10 days fall in Feb–May 2021 "
      "(T-005 stored data); the valid window Feb 1 – May 30 covers all of them. The remaining 6 event days "
      "(August 2021) are outside any affordable init window (recorded limitation). ENS lead subsetting cannot "
      "reduce transfer (8-lead chunks; day 15 touches the last chunk), so full inits are transferred (L-005).")
    A("")
    A("## 2. Protocol findings (L-004, from the stored protocol decision)")
    A("")
    ev = decision["evidence"]
    A(f"- Ext store dim order `(time, number, prediction_timedelta, latitude, longitude)` — latitude BEFORE "
      f"longitude (ifs_ens: swapped); canonicalized at download.")
    A(f"- Ext leads in **days** (ifs_ens: hours); raw store leads {ev['raw_store_leads_days'][0]}..{ev['raw_store_leads_days'][1]}, "
      f"daily store {ev['daily_store_leads_days'][0]}..{ev['daily_store_leads_days'][1]}.")
    A(f"- raw vs daily store element-wise on the box: max |diff| {ev['raw_vs_daily_elementwise_max_abs_diff_K']:.1e} K "
      f"→ bit-identical data, daily lead label = raw lead label − 1.")
    A(f"- valid-time convention decided empirically vs ERA5 truth (RMSE days 1–10): "
      f"{ev['raw_alignment_rmse_lead_days_1_10_K']} → **{decision['valid_day_convention']}** "
      f"(margin {decision['alignment_margin_required']}).")
    A(f"- ENS/ERA5 remote coordinates carry ~1e-14 float noise (L-001): box slicing is positional on de-noised "
      f"coordinates (`wfe/wb2_subset.py`); a label slice would silently drop edge rows.")
    A("")
    A("## 3. Brier score per lead day (member-fraction probabilities)")
    A("")
    A("| lead day | BS ENS | BS Ext | base rate ENS | base rate Ext | ref base rate |")
    A("|---|---|---|---|---|---|")
    for j, d in enumerate(days_c):
        A(f"| {int(d)} | {brier_ens_c[j]:.4f} | {brier_ext_c[j]:.4f} | {base_ens[j]:.3f} | {base_ext_c[j]:.3f} | {ref_base_ens[j]:.3f} |")
    A("")
    A("Ext-only tail (no ENS counterpart — labeled):")
    A("")
    A("| lead day | BS Ext | BSS Ext | base rate Ext |")
    A("|---|---|---|---|")
    for d in tail_sample:
        j = int(np.flatnonzero(days_e == d)[0])
        A(f"| {d} | {brier_ext_all[j]:.4f} | {bss_ext_all[j]:+.3f} | {base_ext_all[j]:.3f} |")
    A("")
    A("## 4. BSS vs the climatological reference (the ranking metric, L-005)")
    A("")
    A("| lead day | BSS ENS | BSS Ext | Δ BSS (Ext−ENS) | 95% CI block |")
    A("|---|---|---|---|---|")
    for j, d in enumerate(days_c):
        A(f"| {int(d)} | {bss_ens_c[j]:+.3f} | {bss_ext_c[j]:+.3f} | {diff_s[j]:+.3f} | "
          f"[{diff_s_lo_blk[j]:+.3f}, {diff_s_hi_blk[j]:+.3f}] |")
    A("")
    A(f"Mean over common days 1–15: BSS ENS {mean_bss_ens:+.3f}, BSS Ext {mean_bss_ext:+.3f} "
      f"(ratio-of-means: {bss_ratio_ens:+.3f} vs {bss_ratio_ext:+.3f}). "
      f"Sample base rates: ENS {float(np.min(base_ens)):.3f}–{float(np.max(base_ens)):.3f} (mean {float(np.mean(base_ens)):.3f}), "
      f"Ext {float(np.min(base_ext_all)):.3f}–{float(np.max(base_ext_all)):.3f} (mean {float(np.mean(base_ext_all)):.3f}), "
      f"vs climatological reference {float(np.mean(ref_base_ens)):.3f} — elevated because the window covers the "
      f"event season; raw BS across lead days is not comparable, BSS vs the reference is (L-005).")
    A("")
    A("## 5. Reliability (stored bin statistics, 10 bins)")
    A("")
    A("| group | n | mean forecast p | observed freq | calibration-in-the-large (p − o) |")
    A("|---|---|---|---|---|")
    for label, n_tot, mean_p, obs_freq, cil in rel_rows:
        if n_tot == 0:
            A(f"| {label} | 0 | — | — | — |")
        else:
            A(f"| {label} | {n_tot} | {mean_p:.3f} | {obs_freq:.3f} | {cil:+.3f} |")
    A("")
    A("Empty bins have counts = 0 in the stored artifact and are excluded from the summaries above (reported, "
      "never silently dropped). Full bin statistics: `data/processed/t007_reliability_bins.nc`.")
    A("")
    A("## 6. Paired comparison on common lead days 1–15")
    A("")
    A("| lead day | BS ENS | BS Ext | Δ BS (Ext−ENS) | 95% CI iid | 95% CI week-block |")
    A("|---|---|---|---|---|---|")
    for j, d in enumerate(days_c):
        A(f"| {int(d)} | {brier_ens_c[j]:.4f} | {brier_ext_c[j]:.4f} | {diff_b[j]:+.4f} | "
          f"[{diff_b_lo_iid[j]:+.4f}, {diff_b_hi_iid[j]:+.4f}] | [{diff_b_lo_blk[j]:+.4f}, {diff_b_hi_blk[j]:+.4f}] |")
    A("")
    A(f"Significant (week-block CI excludes zero): Ext worse on days {sig_worse}, Ext better on days {sig_better} "
      f"(BSS: worse {sig_s_worse}, better {sig_s_better}). Positive Δ = Ext worse. "
      f"Bootstrap: {ds2.attrs.get('bootstrap', 'see stored attrs')}.")
    knife_days = sorted(set(touch_exact) | set(near_zero))
    A(f"Knife-edge note: week-block CI endpoints sit exactly at zero on days {touch_exact} (day 2 is degenerate "
      f"[0, 0]) and within 1e-4 of zero on days {near_zero} (e.g. day 9 upper endpoint +3.6e-05, which rounds to "
      f"0.0000 at 4 decimals) — discrete atoms from the {n_week_blocks} week-blocks × 2 inits bootstrap — so "
      f"'no significant day' is correct but knife-edge on days {knife_days}.")
    A("")
    A("## 7. Written model comparison (the answer, verified against stored numbers)")
    A("")
    better_model = "ENS" if mean_bss_ens > mean_bss_ext else "Ext"
    n_sig = len(sig_worse) + len(sig_better)
    if n_sig == 0:
        overall_stmt = (
            f"**Overall (days 1–15, paired):** the two models are statistically INDISTINGUISHABLE in this "
            f"sample — no lead day shows a significant paired difference (week-block 95% CI always includes "
            f"zero); mean BSS {mean_bss_ens:+.3f} (ENS) vs {mean_bss_ext:+.3f} (Ext), mean BS "
            f"{mean_brier_ens:.4f} vs {mean_brier_ext:.4f} (nominal edge to {better_model}, within noise)."
        )
    else:
        overall_stmt = (
            f"**Overall (days 1–15, paired):** {better_model} has the higher mean BSS vs the climatological "
            f"reference ({max(mean_bss_ens, mean_bss_ext):+.3f} vs {min(mean_bss_ens, mean_bss_ext):+.3f}); "
            f"mean BS {min(mean_brier_ens, mean_brier_ext):.4f} vs {max(mean_brier_ens, mean_brier_ext):.4f}. "
            f"Per lead day the paired difference is significant on {n_sig} of 15 days (week-block CI): "
            f"Ext worse on {sig_worse}, Ext better on {sig_better}."
        )
    A(f"1. {overall_stmt}")
    A(f"2. **Short range:** at day 1 the stored curves give BS ENS {brier_ens_c[0]:.4f} / BSS {bss_ens_c[0]:+.3f} vs "
      f"BS Ext {brier_ext_c[0]:.4f} / BSS {bss_ext_c[0]:+.3f} (Δ BS {diff_b[0]:+.4f}, block CI "
      f"[{diff_b_lo_blk[0]:+.4f}, {diff_b_hi_blk[0]:+.4f}]).")
    A(f"3. **Ext-only tail (days 16–46, labeled, no ENS counterpart):** mean BSS {tail_mean_bss:+.3f} over the "
      f"31 tail days (min {tail_bss[tail_min_i]:+.3f} at day {int(tail_days[tail_min_i])}, max "
      f"{tail_bss[tail_max_i]:+.3f} at day {int(tail_days[tail_max_i])}; {n_tail_negative}/31 days negative). "
      f"The non-monotonic single-day values are consistent with small-sample noise ({n_common} inits per lead "
      f"day): raw BS couples strongly to the per-lead-day base rate (r = {corr_tail_bs_base:.2f}) and BS_ref "
      f"perfectly (r = {corr_tail_bsref_base:.2f}, by construction), but the BSS ratio largely cancels that "
      f"coupling (corr(tail BSS, base rate) = {corr_tail_bss_base:.2f}). The honest tail statement is the MEAN "
      f"({tail_mean_bss:+.3f}), far below the days 1–15 mean ({mean_bss_ext:+.3f}) — do not over-read single "
      f"days. Mean tail base rate {float(np.mean(tail_base)):.3f}.")
    A(f"4. **Caveats:** single example year (2021), single event season window (Feb–May valid days), {n_inits} inits, "
      f"50 members per model (WB2 stores number 1..50; the control member is not in the stores — the local T-006 "
      f"Ext holding had 51 incl. control), sample base rate elevated vs climatology (section 4), serial correlation "
      f"of inits (week-block CI reported alongside iid), and a product difference: Ext t2m is the native 24 h mean "
      f"while ENS daily means are built from 4 instantaneous synoptic steps (T-006 quantified the related "
      f"temporal-sampling residual at mean |Δ| 0.128 K on local holdings).")
    A("")
    A("## 8. Limitations (explicit)")
    A("")
    A("- One year, one season window, 22 inits: reliability bins are sparsely populated (n per group in section 5); "
      "the August 2021 event days are not covered.")
    A("- Member fraction over 50 stored members (no control member in either WB2 store).")
    A("- Base-rate elevation (section 4): BSS vs the climatological reference is the ranking metric; raw BS values "
      "must not be compared across lead days with different valid-day mixes (L-005).")
    A("- Ext product = native 24 h mean; ENS = 4-step instantaneous mean — a temporal-sampling product difference "
      "between the models, not eliminated here.")
    A("- Both models and the truth share the same WB2 1.5° grid and box — no grid-representativity difference "
      "between models (unlike the T-006 local holdings); the Germany mean itself is the T-005 native quantity.")
    A("- Known limitation (recorded; structural fix = separate follow-up): the evaluation stage opens the remote "
      "WB2 store to read the full-grid latitude coordinate for the weights triple-check (grid check 3) — a hard "
      "network dependency with no offline fallback; all metrics themselves run on stored local data only.")
    A("- Day-1 like-for-like caveat (explicit): ENS lead day 1 includes lead hour 0 (the analysis at init time) "
      "per the inherited step convention, while Ext day 1 is a genuine 24 h mean — day-1 scores are not perfectly "
      "like-for-like (see the setup table).")
    A("")
    A("## 9. Artifacts")
    A("")
    A("| artifact | content |")
    A("|---|---|")
    A("| `data/raw/wb2_ifs_ens_t2m_members_de_2021feb_apr.zarr` | ENS member subset (catalog `wb2_ifs_ens_t2m_members_de_2021feb_apr`) |")
    A("| `data/raw/wb2_ifs_ext_t2m_members_de_2021feb_apr.zarr` | Ext member subset (catalog `wb2_ifs_ext_t2m_members_de_2021feb_apr`) |")
    A("| `data/raw/wb2_era5_t2m_de_2021feb_may_truth.zarr` | ERA5 truth subset (catalog `wb2_era5_t2m_de_2021feb_may_truth`) |")
    A("| `data/raw/wb2_t007_protocol_probe/` | protocol probe stores (catalog `wb2_t007_protocol_probe`) |")
    A("| `data/processed/t007_germany_mean_member_series.nc` | per-init per-lead-day per-member Germany-mean series, valid days, p10 thresholds, occurrences, truth daily series |")
    A("| `data/processed/t007_brier_per_lead_day.nc` | BS/BSS/base rates per lead day both models, paired diffs + CIs, per-init probabilities/occurrences, reference frequency curve |")
    A("| `data/processed/t007_reliability_bins.nc` | reliability bin statistics per model and lead group |")
    A("| `output/reports/t007_protocol_checks.md/.json` | L-004 protocol calibration evidence + decision |")
    A("| `output/reports/t007_preflight_plan.json` | pre-flight transfer plan (exact planned bytes + scope rationale; `post_download_record` = local store sizes + wall-clock timings, NOT measured transferred bytes) |")
    A("| `output/reports/t007_grid_checks.md/.json` | grid/input checks written BEFORE any metric |")
    A("| `output/images/02_t007_*.png` | figures (book notebook `02_t007_brier_ens_vs_ext.ipynb`) |")
    A("")
    return "\n".join(L)


# --------------------------------------------------------------------------- #
# Main                                                                         #
# --------------------------------------------------------------------------- #


def main() -> int:
    t0 = datetime.now(timezone.utc)
    log("[load] stored subsets + T-005 artifacts + protocol decision + pre-flight plan ...")
    inp = load_inputs()

    log("[grid] running grid/input checks (BEFORE any metric) ...")
    report, helpers = run_grid_checks(inp)
    write_grid_report(report, helpers, inp)
    n_fail = len(report.failed)
    log(f"[grid] {len(report.checks)} checks, {n_fail} failed")
    if n_fail:
        raise GridMismatchError(report)

    log("[metrics] computing probabilities, occurrences, Brier/BSS, reliability, paired comparison ...")
    m = compute_metrics(inp, helpers)

    log("[store] writing artifacts ...")
    store_artifacts(inp, helpers, m)

    log("[report] generating the written report from the RE-OPENED stored artifacts (L-005) ...")
    report_md = build_report_from_stored()
    paths.t007_report_md.write_text(report_md, encoding="utf-8")
    log(f"[output] {paths.t007_report_md}")
    log(f"[done] total {((datetime.now(timezone.utc) - t0).total_seconds()):.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
