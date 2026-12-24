#!/usr/bin/env python3
"""T-009 evaluation: ROC-AUC vs Brier score (incl. Murphy decomposition) on the
STORED T-007 member-fraction probabilities — event "Germany-mean daily T2M <
p10 (T-005)", IFS ENS (lead days 1-15) vs IFS Extended Range (lead days 1-46).

Deliverables (ticket T-009):
1. ROC-AUC per lead day (22 inits — the sample-size problem stated LOUDLY)
   with bootstrap 95% CIs (iid + Monday-aligned week blocks), and pooled over
   init x lead-day pairs, both models, common leads + Ext tail.
2. Murphy decomposition of the Brier score (Reliability - Resolution +
   Uncertainty) on the same pairs, per T-007 lead group; the identity
   BS = REL - RES + UNC is verified numerically on every call (loud).
3. Head-to-head AUC vs BS vs BSS per lead day and pooled, plus a LABELED
   SYNTHETIC divergence demonstration: strictly monotone recalibrations of
   the stored probabilities with identical AUC/RES/UNC but different REL/BS
   (verified loudly, not assumed), and a constant forecast (AUC = 0.5,
   BS = UNC).
4. A clearly-labeled GRID-POINT-WISE variant (different event: grid-point
   daily T2M < the Germany-mean p10 threshold; 22 x 54 pairs per lead day)
   showing how the event definition changes what AUC means.
5. The written answer to the user hypothesis, generated from the RE-OPENED
   stored artifacts (L-005 rule).

Pipeline pattern (mirroring T-007): grid/input checks BEFORE any metric
(L-001) -> output/reports/t009_grid_checks.md/.json; any failure stops
loudly. All metrics from wfe/roc_auc.py (sklearn-free, pinned by
tests/test_t009_roc_auc.py on hand-computed tiny examples) reusing
wfe/member_brier.py, wfe/germany_mean.py and wfe/probabilistic_metrics.py
conventions. No downloads — all inputs are local stored artifacts.

Run: uv run python pipeline/01_t009_auc_vs_brier.py
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import xarray as xr

from wfe.data_access import GridMismatchError, GridReport
from wfe.forecast_eval import step_lead_hours
from wfe.germany_mean import (
    ALLOWED_HOURS,
    lookup_dayofyear_thresholds,
    regional_cell_area_weights,
    to_kelvin,
)
from wfe.member_brier import (
    DEFAULT_N_BOOT,
    DEFAULT_SEED,
    box_area_mean,
    member_event_fraction,
    week_block_ids,
)
from wfe.paths import ProjPaths
from wfe.roc_auc import (
    auc_bootstrap_ci,
    base_rate_subsampling_probe,
    monotone_recalibration_comparison,
    murphy_decomposition,
    roc_auc_score,
)
from wfe.wb2_subset import EXPECTED_BOX_LATS, EXPECTED_BOX_LONS

paths = ProjPaths()

VARIABLE = "2m_temperature"
ENS_LEAD_DAYS = tuple(range(1, 16))
EXT_LEAD_DAYS = tuple(range(1, 47))
COMMON_LEAD_DAYS = tuple(range(1, 16))
TAIL_START = 16

# Same lead groups as the stored T-007 reliability bins (cross-checked loudly
# against data/processed/t007_reliability_bins.nc in run_checks).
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

# Pooled Germany-mean samples (init x lead-day pairs)
POOLS = {
    "ens:days 1-15": ("ens", (1, 15)),
    "ext:days 1-15": ("ext", (1, 15)),
    "ext:days 16-46": ("ext", (16, 46)),
    "ext:days 1-46": ("ext", (1, 46)),
}

# Grid-point-wise variant: fewer bootstrap replicates (larger samples, slower
# sorts); the block-over-inits variant only (the honest one for pooled pairs).
GP_N_BOOT_LEAD = 2000
GP_N_BOOT_POOLED = 1000

SAMPLE_SIZE_CAVEAT = (
    "Germany-mean event: ONE (p, o) pair per init x lead day -> n = 22 pairs per "
    "lead day; events per lead day: 4-6 on the common days 1-15 (ENS and Ext, "
    "identical occurrences), 4-9 in the Ext-only tail 16-46. AUC per lead day is "
    "extremely noisy; the bootstrap 95% CIs (iid and week-block) make the noise "
    "visible. Pooled AUC over init x lead-day pairs has more pairs but they are "
    "serially correlated (shared valid days) — the week-block-over-inits CI is "
    "the honest one."
)
RANK_AGREEMENT_RULE = (
    "Per common lead day (1-15): delta = Ext - ENS for each metric; sign in "
    "{-1, 0, +1} with 0 = EXACT float tie. The two metrics agree on the model "
    "ranking iff sign(delta_AUC) == sign(delta_BSS) — a tie in one metric and a "
    "strict preference in the other is a DISAGREEMENT. Exact ties occur (AUC is "
    "a ratio of integer pair counts on identical occurrences; 7 of 15 days have "
    "exact AUC ties). Stored per day as rank_delta_*/rank_sign_*/rank_agree; "
    "rank_agree_count = number of agreeing days."
)
GRID_POINT_CAVEAT = (
    "GRID-POINT-WISE VARIANT — a DIFFERENT event, not the Germany-mean event: "
    "grid-point daily-mean T2M < the Germany-mean daily p10 threshold of the "
    "valid day (same threshold at all 54 grid points). n = 22 inits x 54 grid "
    "points = 1188 pairs per lead day, but the base rate now varies strongly "
    "by grid point, so pooled AUC mixes spatial climatological contrast into "
    "'discrimination'. Labels gp_* in the stored artifact; never compare "
    "gp_* AUC values with the Germany-mean AUC values as if they measured the "
    "same thing."
)
DEMO_CAVEAT = (
    "SYNTHETIC DEMONSTRATION (labeled): the demo_* variables apply controlled "
    "transformations to the STORED T-007 probabilities — they are not new "
    "forecasts. Strictly monotone transforms (square, shrink_to_half, "
    "pow0.8_calibrating) keep AUC, RES and UNC exactly invariant (verified "
    "loudly in wfe/roc_auc.monotone_recalibration_comparison) and move only "
    "REL, hence BS: the concrete case where AUC and Brier tell different "
    "stories — symmetric in both directions (worsening AND calibrating "
    "transforms move BS at identical AUC)."
)
BR_PROBE_CAVEAT = (
    "LABELED SYNTHETIC PROBE (br_probe_*): the stored (p, o) pairs are "
    "subsamples with ALL non-events kept and the events thinned to 100/50/25 "
    "% (seeded, 25 replicates per level) — not new forecasts. Shows the "
    "MEASURED base-rate dependence: AUC ~stable while BS follows "
    "UNC = base_rate*(1-base_rate)."
)
# Calibrating monotone transform for the symmetry demo: the stored forecasts
# slightly UNDERforecast (mean p < base rate), so p^0.8 (strictly monotone,
# raises probabilities mildly) improves calibration -> lowers REL -> lowers BS
# at identical AUC. Verified empirically on the stored pools before inclusion.
DEMO_VARIANTS = ("identity", "square", "shrink_to_half", "pow0.8_calibrating", "constant_base_rate")
BR_PROBE_FRACTIONS = (1.0, 0.5, 0.25)
BR_PROBE_REPLICATES = 25


def log(msg: str) -> None:
    print(msg, flush=True)


# --------------------------------------------------------------------------- #
# Load stored inputs                                                            #
# --------------------------------------------------------------------------- #


def load_inputs() -> dict:
    t007 = xr.open_dataset(paths.t007_brier_per_lead_day_nc)
    series = xr.open_dataset(paths.t007_germany_mean_member_series_nc)
    rel = xr.open_dataset(paths.t007_reliability_bins_nc)
    t005_clim = xr.open_dataset(paths.t005_p10_climatology_nc)
    decision = json.loads(paths.t007_protocol_checks_json.read_text(encoding="utf-8"))
    ens = xr.open_zarr(paths.wb2_ifs_ens_members_de_store, consolidated=True)
    ext = xr.open_zarr(paths.wb2_ifs_ext_members_de_store, consolidated=True)
    truth = xr.open_zarr(paths.wb2_era5_truth_de_store, consolidated=True)
    return {
        "t007": t007,
        "series": series,
        "rel": rel,
        "p10": t005_clim["p10_native_1991_2020"],
        "decision": decision,
        "ens": ens,
        "ext": ext,
        "truth": truth,
    }


# --------------------------------------------------------------------------- #
# Grid / input checks (BEFORE any metric)                                      #
# --------------------------------------------------------------------------- #


def _daily_mean_field(values: np.ndarray, times: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Daily means (00-24 UTC) of a strictly 6-hourly (time, lat, lon) field.

    Mirrors the loud checks of wfe/germany_mean.daily_means (exactly the four
    synoptic steps {0, 6, 12, 18} UTC per day, no silent partial days) but
    keeps the spatial dims. Returns (daily field (n_day, lat, lon), day dates).
    """
    t = np.asarray(times).astype("datetime64[ns]")
    if not (np.diff(t) > np.timedelta64(0, "ns")).all():
        raise ValueError("time coordinate is not strictly increasing (loud)")
    steps_h = np.diff(t).astype("timedelta64[h]").astype(int)
    if not (steps_h == 6).all():
        raise ValueError(f"series is not strictly 6-hourly (steps {np.unique(steps_h).tolist()}) — loud stop")
    hours = (t.astype("datetime64[h]") - t.astype("datetime64[D]")).astype(int)
    if not set(np.unique(hours).tolist()) <= set(ALLOWED_HOURS):
        raise ValueError(f"unexpected hours {np.unique(hours).tolist()} — expected {ALLOWED_HOURS}")
    dates = t.astype("datetime64[D]")
    unique_dates, inverse, counts = np.unique(dates, return_inverse=True, return_counts=True)
    if not (counts == len(ALLOWED_HOURS)).all():
        bad = unique_dates[counts != len(ALLOWED_HOURS)][:5]
        raise ValueError(f"days without exactly {len(ALLOWED_HOURS)} steps, e.g. {bad.tolist()} — loud stop")
    order = np.argsort(inverse, kind="stable")
    grouped_hours = hours[order].reshape(unique_dates.size, len(ALLOWED_HOURS))
    if not (grouped_hours == np.asarray(ALLOWED_HOURS)).all():
        raise ValueError("a day does not contain exactly the synoptic hours {0, 6, 12, 18} — loud stop")
    v = np.asarray(values, dtype="float64")
    daily = v[order].reshape(unique_dates.size, len(ALLOWED_HOURS), *v.shape[1:]).mean(axis=1)
    return daily, unique_dates


def run_checks(inp: dict) -> tuple[GridReport, dict]:
    """All grid/input/consistency checks; returns (report, helpers)."""
    t007, series, rel = inp["t007"], inp["series"], inp["rel"]
    ens, ext, truth = inp["ens"], inp["ext"], inp["truth"]
    decision = inp["decision"]
    offset = int(decision["valid_day_offset_days"])
    report = GridReport(title="T-009 grid/input checks (run BEFORE any metric)")
    helpers: dict = {}

    def add(name: str, ok: bool, msg: str) -> None:
        report.add(name, "pass" if ok else "fail", msg)

    # -- 1. stored T-007 artifacts are mutually consistent (the data we build on)
    prob_ens = np.asarray(t007.prob_ens.values, dtype="float64")
    occ_ens = np.asarray(t007.occ_ens.values, dtype="float64")
    prob_ext = np.asarray(t007.prob_ext.values, dtype="float64")
    occ_ext = np.asarray(t007.occ_ext.values, dtype="float64")
    add(
        "stored_shapes",
        prob_ens.shape == (22, 15) and prob_ext.shape == (22, 46) and occ_ens.shape == (22, 15) and occ_ext.shape == (22, 46),
        f"prob/occ shapes ens {prob_ens.shape}/{occ_ens.shape}, ext {prob_ext.shape}/{occ_ext.shape} (expect (22,15)/(22,46))",
    )
    # recompute probabilities/occurrences from the STORED member series artifact
    ens_members = np.asarray(series.ens_member_daily.values, dtype="float64")  # (init, lead, member)
    ext_members = np.asarray(series.ext_member_daily.values, dtype="float64")
    thr_ens = np.asarray(series.p10_threshold_ens.values, dtype="float64")
    thr_ext = np.asarray(series.p10_threshold_ext.values, dtype="float64")
    prob_ens_re = member_event_fraction(ens_members, thr_ens)
    prob_ext_re = member_event_fraction(ext_members, thr_ext)
    add(
        "stored_prob_matches_member_series",
        np.allclose(prob_ens_re, prob_ens, rtol=0, atol=1e-12) and np.allclose(prob_ext_re, prob_ext, rtol=0, atol=1e-12),
        f"member fractions recomputed from t007_germany_mean_member_series.nc match stored prob_*/prob_ext "
        f"(max |diff| ens {np.abs(prob_ens_re - prob_ens).max():.2e}, ext {np.abs(prob_ext_re - prob_ext).max():.2e})",
    )
    # occurrences from the stored truth series + valid days + thresholds
    truth_daily = np.asarray(series.truth_daily.values, dtype="float64")
    truth_dates = series.time.values.astype("datetime64[D]")
    tindex = {str(d): i for i, d in enumerate(truth_dates)}
    valid_ens = series.valid_day_ens.values.astype("datetime64[D]")
    valid_ext = series.valid_day_ext.values.astype("datetime64[D]")

    def occ_from_series(valid_days: np.ndarray, thr: np.ndarray) -> np.ndarray:
        out = np.zeros(valid_days.shape, dtype="float64")
        for i in range(valid_days.shape[0]):
            for j in range(valid_days.shape[1]):
                key = str(valid_days[i, j])
                if key not in tindex:
                    raise ValueError(f"valid day {key} missing from the stored truth series (loud)")
                out[i, j] = 1.0 if float(truth_daily[tindex[key]]) < float(thr[i, j]) else 0.0
        return out

    occ_ens_re = occ_from_series(valid_ens, thr_ens)
    occ_ext_re = occ_from_series(valid_ext, thr_ext)
    add(
        "stored_occ_matches_member_series",
        np.array_equal(occ_ens_re, occ_ens) and np.array_equal(occ_ext_re, occ_ext),
        "occurrences recomputed from the stored truth series + valid days + p10 thresholds match stored occ_* exactly",
    )
    # stored scores consistent with stored prob/occ
    bs_ens_re = ((prob_ens - occ_ens) ** 2).mean(axis=0)
    bs_ext_re = ((prob_ext - occ_ext) ** 2).mean(axis=0)
    add(
        "stored_scores_consistent",
        np.allclose(bs_ens_re, t007.brier_ens.values, rtol=1e-12, atol=1e-15)
        and np.allclose(bs_ext_re, t007.brier_ext.values, rtol=1e-12, atol=1e-15)
        and np.allclose(occ_ens.mean(axis=0), t007.base_rate_ens.values, rtol=1e-12, atol=1e-15)
        and np.allclose(occ_ext.mean(axis=0), t007.base_rate_ext.values, rtol=1e-12, atol=1e-15),
        "stored brier_*/base_rate_* equal mean (p-o)^2 / mean o recomputed from stored prob/occ",
    )
    # init coordinates identical across the stored files
    add(
        "init_coords_identical",
        np.array_equal(t007.init.values, series.init.values),
        f"init coordinate identical in t007_brier_per_lead_day.nc and t007_germany_mean_member_series.nc "
        f"({str(t007.init.values[0].astype('datetime64[D]'))} .. {str(t007.init.values[-1].astype('datetime64[D]'))}, n={t007.init.size})",
    )
    init_dates = t007.init.values.astype("datetime64[D]")
    helpers["init_dates"] = init_dates
    helpers["block_ids"] = week_block_ids(init_dates)
    # lead-group labels match the stored T-007 reliability bins
    expected_groups = [f"{m}:{label}" for m in ("ens", "ext") for label, _ in RELIABILITY_GROUPS[m]]
    stored_groups = [str(g) for g in rel.lead_group.values]
    add(
        "lead_groups_match_t007",
        expected_groups == stored_groups,
        f"T-009 lead groups {expected_groups} == stored T-007 reliability groups {stored_groups}: {expected_groups == stored_groups}",
    )
    helpers["lead_groups"] = expected_groups

    # -- 2. raw stores: grid checks before the grid-point-wise variant (L-001) ---
    for label, ds in (("ens", ens), ("ext", ext), ("truth", truth)):
        ok = np.array_equal(ds.latitude.values, EXPECTED_BOX_LATS) and np.array_equal(ds.longitude.values, EXPECTED_BOX_LONS)
        add(f"box_coordinates[{label}]", ok, f"lat/lon == T-005 native box (6x9): {ok}")
        try:
            to_kelvin(ds[VARIABLE])
            add(f"units[{label}]", True, f"{VARIABLE} units {ds[VARIABLE].attrs.get('units')!r} -> K (to_kelvin loud)")
        except ValueError as e:
            add(f"units[{label}]", False, str(e))
        w_stored = np.asarray(ds["latitude_weights"].values, dtype="float64")
        w_direct = regional_cell_area_weights(ds.latitude.values)
        add(
            f"latitude_weights[{label}]",
            np.allclose(w_stored, w_direct, rtol=1e-12, atol=1e-15),
            f"stored == direct box weights (max |diff| {np.abs(w_stored - w_direct).max():.2e})",
        )
    for label, ds in (("ens", ens), ("ext", ext)):
        n = int(ds.sizes["number"])
        nums = ds.number.values.astype(np.int64)
        add(f"members[{label}]", n == 50 and np.array_equal(nums, np.arange(1, 51)), f"number dim n={n}, values 1..50: {n == 50}")
    ens_leads = ens.prediction_timedelta.values.astype(np.int64)
    ext_leads = ext.prediction_timedelta.values.astype(np.int64)
    add(
        "lead_convention[ens]",
        ens_leads.size == 61 and ens_leads[0] == 0 and ens_leads[-1] == 360 and (np.diff(ens_leads) == 6).all(),
        f"ENS leads {ens_leads[0]}..{ens_leads[-1]} h 6-hourly (expect 0..360)",
    )
    add(
        "lead_convention[ext]",
        ext_leads.size == 46 and ext_leads[0] == 1 and ext_leads[-1] == 46 and (np.diff(ext_leads) == 1).all(),
        f"Ext leads {ext_leads[0]}..{ext_leads[-1]} days (expect 1..46)",
    )
    ens_times = ens.time.values.astype("datetime64[ns]")
    ext_times = ext.time.values.astype("datetime64[ns]")
    same_inits = np.array_equal(ens_times, ext_times) and np.array_equal(ens_times.astype("datetime64[D]"), init_dates.astype("datetime64[ns]").astype("datetime64[D]"))
    add("init_sets_match_stored", same_inits, f"raw-store inits == stored T-007 inits (n={ens_times.size}): {same_inits}")
    add(
        "ext_offset_consistent",
        int(series.attrs.get("ext_valid_day_offset_days", 999)) == offset,
        f"protocol decision offset {offset} == stored member-series attr {series.attrs.get('ext_valid_day_offset_days')}",
    )

    # -- 3. cross-check: Germany-mean probabilities recomputed from the RAW stores
    # match the stored T-007 probabilities (pins data identity + all conventions:
    # box, weights, lead-day alignment, valid-day offset, p10 lookup).
    w_ens = np.asarray(ens["latitude_weights"].values, dtype="float64")
    w_ext = np.asarray(ext["latitude_weights"].values, dtype="float64")
    ens_vals = np.asarray(
        to_kelvin(ens[VARIABLE]).transpose("time", "number", "prediction_timedelta", "latitude", "longitude").values,
        dtype="float64",
    )  # (init, member, 61, lat, lon)
    ext_vals = np.asarray(
        to_kelvin(ext[VARIABLE]).transpose("time", "number", "prediction_timedelta", "latitude", "longitude").values,
        dtype="float64",
    )  # (init, member, 46, lat, lon)
    hindex = {int(h): i for i, h in enumerate(ens_leads)}
    # ENS lead-day member fields: mean of the 4 synoptic steps of the valid day
    ens_day_gp = np.stack(
        [ens_vals[:, :, [hindex[h] for h in step_lead_hours(L)]].mean(axis=2) for L in ENS_LEAD_DAYS],
        axis=1,
    )  # (init, lead_day, member, lat, lon)
    ext_day_gp = ext_vals.transpose(0, 2, 1, 3, 4)  # (init, lead_day, member, lat, lon)
    helpers["ens_day_gp"] = ens_day_gp
    helpers["ext_day_gp"] = ext_day_gp
    # valid days per (init, lead day) — same conventions as T-007
    valid_ens_raw = np.stack([init_dates + np.timedelta64(L - 1, "D") for L in ENS_LEAD_DAYS], axis=-1)
    valid_ext_raw = np.stack([init_dates + np.timedelta64(int(lv) + offset, "D") for lv in ext_leads], axis=-1)
    add(
        "valid_days_match_stored",
        np.array_equal(valid_ens_raw, valid_ens) and np.array_equal(valid_ext_raw, valid_ext),
        "valid days recomputed from raw-store inits + conventions == stored valid_day_*/valid_day_ext",
    )
    thr_ens_raw = lookup_dayofyear_thresholds(inp["p10"], valid_ens_raw.astype("datetime64[ns]"))
    thr_ext_raw = lookup_dayofyear_thresholds(inp["p10"], valid_ext_raw.astype("datetime64[ns]"))
    add(
        "p10_thresholds_match_stored",
        np.allclose(thr_ens_raw, thr_ens, rtol=0, atol=1e-12) and np.allclose(thr_ext_raw, thr_ext, rtol=0, atol=1e-12),
        "p10 thresholds looked up from the T-005 climatology == stored p10_threshold_*",
    )
    helpers["thr_ens"] = thr_ens_raw
    helpers["thr_ext"] = thr_ext_raw
    helpers["valid_ens"] = valid_ens_raw
    helpers["valid_ext"] = valid_ext_raw
    # Germany-mean member series from the raw grid-point fields
    ens_gm = box_area_mean(ens_day_gp, w_ens)  # (init, lead_day, member)
    ext_gm = box_area_mean(ext_day_gp, w_ext)
    prob_ens_raw = member_event_fraction(ens_gm, thr_ens_raw)
    prob_ext_raw = member_event_fraction(ext_gm, thr_ext_raw)
    add(
        "raw_stores_reproduce_stored_prob",
        np.allclose(prob_ens_raw, prob_ens, rtol=0, atol=1e-12) and np.allclose(prob_ext_raw, prob_ext, rtol=0, atol=1e-12),
        f"Germany-mean member fractions from the RAW stores match stored prob_* (max |diff| ens "
        f"{np.abs(prob_ens_raw - prob_ens).max():.2e}, ext {np.abs(prob_ext_raw - prob_ext).max():.2e}) — pins box/weights/alignment/offset",
    )

    # -- 4. truth daily field per grid point + coverage ---------------------------
    truth_vals = np.asarray(
        to_kelvin(truth[VARIABLE]).transpose("time", "latitude", "longitude").values, dtype="float64"
    )
    truth_daily_gp, truth_days = _daily_mean_field(truth_vals, truth.time.values)
    helpers["truth_daily_gp"] = truth_daily_gp
    helpers["truth_days"] = truth_days
    # cross-check: area-weighted mean of the daily field == stored truth series
    w_truth = np.asarray(truth["latitude_weights"].values, dtype="float64")
    truth_gm = box_area_mean(truth_daily_gp, w_truth)  # (n_day,)
    series_days = {str(d): i for i, d in enumerate(truth_dates)}
    diffs = [
        abs(float(truth_gm[i]) - float(truth_daily[series_days[str(d)]]))
        for i, d in enumerate(truth_days)
        if str(d) in series_days
    ]
    max_diff = max(diffs) if diffs else float("nan")
    add(
        "truth_daily_field_consistent",
        len(diffs) > 0 and max_diff <= 1e-10,
        f"area-weighted mean of the grid-point daily truth field vs stored truth_daily on {len(diffs)} days: max |diff| {max_diff:.2e} K",
    )
    gp_index = {str(d): i for i, d in enumerate(truth_days)}
    missing = [
        str(d)
        for d in np.unique(np.concatenate([valid_ens_raw.ravel(), valid_ext_raw.ravel()]))
        if str(d) not in gp_index
    ]
    add("truth_coverage_complete", not missing, f"all valid days present in the grid-point truth daily field; missing: {missing[:5]}")
    helpers["truth_gp_index"] = gp_index

    return report, helpers


def write_grid_report(report: GridReport) -> None:
    paths.t009_grid_report_md.write_text(report.to_markdown(), encoding="utf-8")
    paths.t009_grid_report_json.write_text(json.dumps(report.to_dict(), indent=2, default=str), encoding="utf-8")
    log(f"[output] {paths.t009_grid_report_md}")
    log(f"[output] {paths.t009_grid_report_json}")


# --------------------------------------------------------------------------- #
# Metrics                                                                       #
# --------------------------------------------------------------------------- #


def _per_lead_day_auc(prob: np.ndarray, occ: np.ndarray, block_ids: np.ndarray, *, n_boot: int) -> dict:
    """AUC per lead day (column) with iid + week-block bootstrap CIs."""
    n_init, n_leads = prob.shape
    out = {
        "auc": np.full(n_leads, np.nan),
        "ci_low_iid": np.full(n_leads, np.nan),
        "ci_high_iid": np.full(n_leads, np.nan),
        "ci_low_block": np.full(n_leads, np.nan),
        "ci_high_block": np.full(n_leads, np.nan),
        "n_pairs": np.full(n_leads, n_init, dtype=np.int64),
        "n_events": np.zeros(n_leads, dtype=np.int64),
        "n_boot_skipped_iid": np.zeros(n_leads, dtype=np.int64),
        "n_boot_skipped_block": np.zeros(n_leads, dtype=np.int64),
    }
    for j in range(n_leads):
        p, o = prob[:, j], occ[:, j]
        out["n_events"][j] = int(o.sum())
        out["auc"][j] = roc_auc_score(p, o)
        r_iid = auc_bootstrap_ci(p, o, n_boot=n_boot, seed=DEFAULT_SEED)
        r_blk = auc_bootstrap_ci(
            p, o, n_boot=n_boot, seed=DEFAULT_SEED, group_ids=np.arange(n_init), block_ids=block_ids
        )
        out["ci_low_iid"][j], out["ci_high_iid"][j] = r_iid["ci_low"], r_iid["ci_high"]
        out["ci_low_block"][j], out["ci_high_block"][j] = r_blk["ci_low"], r_blk["ci_high"]
        out["n_boot_skipped_iid"][j] = r_iid["n_boot_skipped"]
        out["n_boot_skipped_block"][j] = r_blk["n_boot_skipped"]
    return out


def _pooled_auc(prob: np.ndarray, occ: np.ndarray, block_ids: np.ndarray, *, n_boot: int) -> dict:
    """AUC pooled over all init x lead-day pairs, with iid-over-pairs and
    week-block-over-inits bootstrap CIs (the block variant is the honest one:
    pairs of one init share valid days)."""
    n_init, n_leads = prob.shape
    p, o = prob.ravel(), occ.ravel()
    group_ids = np.repeat(np.arange(n_init), n_leads)
    r_iid = auc_bootstrap_ci(p, o, n_boot=n_boot, seed=DEFAULT_SEED)
    r_blk = auc_bootstrap_ci(p, o, n_boot=n_boot, seed=DEFAULT_SEED, group_ids=group_ids, block_ids=block_ids)
    return {
        "auc": roc_auc_score(p, o),
        "ci_low_iid": r_iid["ci_low"],
        "ci_high_iid": r_iid["ci_high"],
        "ci_low_block": r_blk["ci_low"],
        "ci_high_block": r_blk["ci_high"],
        "n_pairs": int(p.size),
        "n_events": int(o.sum()),
        "n_boot_skipped_iid": r_iid["n_boot_skipped"],
        "n_boot_skipped_block": r_blk["n_boot_skipped"],
    }


def compute_metrics(inp: dict, helpers: dict) -> dict:
    t007 = inp["t007"]
    prob_ens = np.asarray(t007.prob_ens.values, dtype="float64")
    occ_ens = np.asarray(t007.occ_ens.values, dtype="float64")
    prob_ext = np.asarray(t007.prob_ext.values, dtype="float64")
    occ_ext = np.asarray(t007.occ_ext.values, dtype="float64")
    block_ids = helpers["block_ids"]
    m: dict = {}

    # -- 1. Germany-mean AUC per lead day + pooled (both models) -----------------
    log("[metrics] Germany-mean AUC per lead day (n=22 inits — small-sample caveat) ...")
    m["lead_ens"] = _per_lead_day_auc(prob_ens, occ_ens, block_ids, n_boot=DEFAULT_N_BOOT)
    m["lead_ext"] = _per_lead_day_auc(prob_ext, occ_ext, block_ids, n_boot=DEFAULT_N_BOOT)
    log("[metrics] Germany-mean AUC pooled over init x lead-day pairs ...")
    pools = {}
    for name, (model, (lo, hi)) in POOLS.items():
        prob = prob_ens if model == "ens" else prob_ext
        occ = occ_ens if model == "ens" else occ_ext
        days = ENS_LEAD_DAYS if model == "ens" else EXT_LEAD_DAYS
        cols = [j for j, L in enumerate(days) if lo <= L <= hi]
        pools[name] = _pooled_auc(prob[:, cols], occ[:, cols], block_ids, n_boot=DEFAULT_N_BOOT)
    m["pools"] = pools

    # -- 1b. per-day model-ranking agreement AUC vs BSS (documented tie rule) ----
    # Read from the STORED per-day values (t007 BSS, t009 AUC); the rule is
    # documented in RANK_AGREEMENT_RULE and stored as an artifact attr so the
    # statistic is auditable (Teacher follow-up: an earlier inline boolean rule
    # bucketed exact ties with 'ENS better' and inflated the count 7 -> 10).
    n_common = len(COMMON_LEAD_DAYS)
    auc_ens_c = m["lead_ens"]["auc"][:n_common]
    auc_ext_c = m["lead_ext"]["auc"][:n_common]
    bss_ens_c = np.asarray(t007.bss_ens.values, dtype="float64")
    bss_ext_c = np.asarray(
        t007.bss_ext.sel(lead_day_ext=np.asarray(COMMON_LEAD_DAYS)).values, dtype="float64"
    )
    delta_auc = auc_ext_c - auc_ens_c
    delta_bss = bss_ext_c - bss_ens_c
    sign_auc = np.sign(delta_auc).astype(np.int8)
    sign_bss = np.sign(delta_bss).astype(np.int8)
    agree = (sign_auc == sign_bss).astype(np.int8)
    m["rank"] = {
        "delta_auc": delta_auc,
        "delta_bss": delta_bss,
        "sign_auc": sign_auc,
        "sign_bss": sign_bss,
        "agree": agree,
        "count": int(agree.sum()),
    }

    # -- 2. Murphy decomposition per T-007 lead group ------------------------------
    log("[metrics] Murphy decomposition (REL - RES + UNC) per lead group ...")
    murphy = {}
    for model, groups in RELIABILITY_GROUPS.items():
        prob = prob_ens if model == "ens" else prob_ext
        occ = occ_ens if model == "ens" else occ_ext
        days = ENS_LEAD_DAYS if model == "ens" else EXT_LEAD_DAYS
        for label, (lo, hi) in groups:
            cols = [j for j, L in enumerate(days) if lo <= L <= hi]
            murphy[f"{model}:{label}"] = murphy_decomposition(prob[:, cols].ravel(), occ[:, cols].ravel())
    m["murphy"] = murphy

    # -- 3. labeled synthetic divergence demonstration -----------------------------
    log("[metrics] synthetic monotone-recalibration divergence demo (labeled) ...")
    base_rate_ens = float(occ_ens.mean())
    base_rate_ext15 = float(occ_ext[:, :15].mean())
    demo = {}
    demo["ens_days_1_15"] = monotone_recalibration_comparison(
        prob_ens.ravel(),
        occ_ens.ravel(),
        {
            "square": lambda x: x**2,
            "shrink_to_half": lambda x: 0.5 + (x - 0.5) * 0.5,
            "pow0.8_calibrating": lambda x: x**0.8,
            "constant_base_rate": lambda x: np.full_like(x, base_rate_ens),
        },
    )
    demo["ext_days_1_15"] = monotone_recalibration_comparison(
        prob_ext[:, :15].ravel(),
        occ_ext[:, :15].ravel(),
        {
            "square": lambda x: x**2,
            "shrink_to_half": lambda x: 0.5 + (x - 0.5) * 0.5,
            "pow0.8_calibrating": lambda x: x**0.8,
            "constant_base_rate": lambda x: np.full_like(x, base_rate_ext15),
        },
    )
    m["demo"] = demo

    # -- 3b. measured base-rate probe (labeled synthetic subsampling) -----------
    log("[metrics] base-rate subsampling probe (AUC stable vs BS follows UNC) ...")
    m["br_probe"] = {
        "ens_days_1_15": base_rate_subsampling_probe(
            prob_ens.ravel(), occ_ens.ravel(),
            event_fractions=BR_PROBE_FRACTIONS, n_replicates=BR_PROBE_REPLICATES, seed=DEFAULT_SEED,
        ),
        "ext_days_1_15": base_rate_subsampling_probe(
            prob_ext[:, :15].ravel(), occ_ext[:, :15].ravel(),
            event_fractions=BR_PROBE_FRACTIONS, n_replicates=BR_PROBE_REPLICATES, seed=DEFAULT_SEED,
        ),
    }

    # -- 4. grid-point-wise variant (DIFFERENT event, clearly labeled) -------------
    log("[metrics] grid-point-wise variant (different event — labeled) ...")
    ens_day_gp = helpers["ens_day_gp"]  # (init, lead, member, lat, lon)
    ext_day_gp = helpers["ext_day_gp"]
    thr_ens, thr_ext = helpers["thr_ens"], helpers["thr_ext"]
    truth_daily_gp = helpers["truth_daily_gp"]
    gp_index = helpers["truth_gp_index"]
    valid_ens, valid_ext = helpers["valid_ens"], helpers["valid_ext"]
    n_lat, n_lon = ens_day_gp.shape[-2], ens_day_gp.shape[-1]

    def gp_prob_occ(day_gp: np.ndarray, thr: np.ndarray, valid_days: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        # member axis -> last for member_event_fraction
        arr = day_gp.transpose(0, 1, 3, 4, 2)  # (init, lead, lat, lon, member)
        thr_field = np.broadcast_to(thr[:, :, None, None], arr.shape[:-1])
        prob = member_event_fraction(arr, thr_field)  # (init, lead, lat, lon)
        tidx = np.vectorize(lambda d: gp_index[str(d)])(valid_days)
        truth_at_valid = truth_daily_gp[tidx]  # (init, lead, lat, lon)
        occ = (truth_at_valid < thr[:, :, None, None]).astype("float64")
        return prob, occ

    gp_prob_ens, gp_occ_ens = gp_prob_occ(ens_day_gp, thr_ens, valid_ens)
    gp_prob_ext, gp_occ_ext = gp_prob_occ(ext_day_gp, thr_ext, valid_ext)
    helpers["gp_prob_ens"], helpers["gp_occ_ens"] = gp_prob_ens, gp_occ_ens
    helpers["gp_prob_ext"], helpers["gp_occ_ext"] = gp_prob_ext, gp_occ_ext

    def gp_lead_auc(prob: np.ndarray, occ: np.ndarray) -> dict:
        n_init, n_leads = prob.shape[0], prob.shape[1]
        n_gp = n_lat * n_lon
        out = {
            "auc": np.full(n_leads, np.nan),
            "ci_low_block": np.full(n_leads, np.nan),
            "ci_high_block": np.full(n_leads, np.nan),
            "n_pairs": np.full(n_leads, n_init * n_gp, dtype=np.int64),
            "n_events": np.zeros(n_leads, dtype=np.int64),
        }
        for j in range(n_leads):
            p, o = prob[:, j].ravel(), occ[:, j].ravel()
            out["n_events"][j] = int(o.sum())
            out["auc"][j] = roc_auc_score(p, o)
            r = auc_bootstrap_ci(
                p,
                o,
                n_boot=GP_N_BOOT_LEAD,
                seed=DEFAULT_SEED,
                group_ids=np.repeat(np.arange(n_init), n_gp),
                block_ids=block_ids,
            )
            out["ci_low_block"][j], out["ci_high_block"][j] = r["ci_low"], r["ci_high"]
        return out

    m["gp_lead_ens"] = gp_lead_auc(gp_prob_ens, gp_occ_ens)
    m["gp_lead_ext"] = gp_lead_auc(gp_prob_ext, gp_occ_ext)

    def gp_pooled(prob: np.ndarray, occ: np.ndarray) -> dict:
        n_init, n_leads = prob.shape[0], prob.shape[1]
        n_gp = n_lat * n_lon
        p, o = prob.ravel(), occ.ravel()
        r = auc_bootstrap_ci(
            p,
            o,
            n_boot=GP_N_BOOT_POOLED,
            seed=DEFAULT_SEED,
            group_ids=np.repeat(np.arange(n_init), n_leads * n_gp),
            block_ids=block_ids,
        )
        return {
            "auc": roc_auc_score(p, o),
            "ci_low_block": r["ci_low"],
            "ci_high_block": r["ci_high"],
            "n_pairs": int(p.size),
            "n_events": int(o.sum()),
            "base_rate": float(o.mean()),
        }

    m["gp_pooled"] = {
        "ens:days 1-15": gp_pooled(gp_prob_ens, gp_occ_ens),
        "ext:days 1-46": gp_pooled(gp_prob_ext, gp_occ_ext),
    }
    m["gp_base_rate_map_ens"] = gp_occ_ens.mean(axis=(0, 1))  # (lat, lon)
    m["gp_base_rate_map_ext"] = gp_occ_ext.mean(axis=(0, 1))
    return m


# --------------------------------------------------------------------------- #
# Store artifacts                                                               #
# --------------------------------------------------------------------------- #


def store_artifacts(inp: dict, helpers: dict, m: dict) -> None:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lead_groups = helpers["lead_groups"]
    pool_names = list(POOLS)
    gp_pool_names = list(m["gp_pooled"])
    demo_pools = ("ens_days_1_15", "ext_days_1_15")
    demo_cases = [f"{pool}:{variant}" for pool in demo_pools for variant in DEMO_VARIANTS]
    br_pools = list(m["br_probe"])
    br_levels = [float(f) for f in BR_PROBE_FRACTIONS]

    def demo_arr(key: str) -> np.ndarray:
        return np.array([m["demo"][pool][variant][key] for pool in demo_pools for variant in DEMO_VARIANTS])

    def br_arr(key: str) -> np.ndarray:
        return np.array([[m["br_probe"][pool][f][key] for f in br_levels] for pool in br_pools])

    ds = xr.Dataset(
        {
            # -- Germany-mean AUC per lead day ----------------------------------
            "auc_ens": (("lead_day_ens",), m["lead_ens"]["auc"]),
            "auc_ens_ci_low_iid": (("lead_day_ens",), m["lead_ens"]["ci_low_iid"]),
            "auc_ens_ci_high_iid": (("lead_day_ens",), m["lead_ens"]["ci_high_iid"]),
            "auc_ens_ci_low_block": (("lead_day_ens",), m["lead_ens"]["ci_low_block"]),
            "auc_ens_ci_high_block": (("lead_day_ens",), m["lead_ens"]["ci_high_block"]),
            "n_pairs_ens": (("lead_day_ens",), m["lead_ens"]["n_pairs"]),
            "n_events_ens": (("lead_day_ens",), m["lead_ens"]["n_events"]),
            "auc_ext": (("lead_day_ext",), m["lead_ext"]["auc"]),
            "auc_ext_ci_low_iid": (("lead_day_ext",), m["lead_ext"]["ci_low_iid"]),
            "auc_ext_ci_high_iid": (("lead_day_ext",), m["lead_ext"]["ci_high_iid"]),
            "auc_ext_ci_low_block": (("lead_day_ext",), m["lead_ext"]["ci_low_block"]),
            "auc_ext_ci_high_block": (("lead_day_ext",), m["lead_ext"]["ci_high_block"]),
            "n_pairs_ext": (("lead_day_ext",), m["lead_ext"]["n_pairs"]),
            "n_events_ext": (("lead_day_ext",), m["lead_ext"]["n_events"]),
            # -- per-day model-ranking agreement (documented tie rule) -----------
            "rank_delta_auc": (("lead_day_common",), m["rank"]["delta_auc"]),
            "rank_delta_bss": (("lead_day_common",), m["rank"]["delta_bss"]),
            "rank_sign_auc": (("lead_day_common",), m["rank"]["sign_auc"]),
            "rank_sign_bss": (("lead_day_common",), m["rank"]["sign_bss"]),
            "rank_agree": (("lead_day_common",), m["rank"]["agree"]),
            "rank_agree_count": ((), np.int64(m["rank"]["count"])),
            # -- pooled over init x lead-day pairs -------------------------------
            "pooled_auc": (("pool",), [m["pools"][k]["auc"] for k in pool_names]),
            "pooled_ci_low_iid": (("pool",), [m["pools"][k]["ci_low_iid"] for k in pool_names]),
            "pooled_ci_high_iid": (("pool",), [m["pools"][k]["ci_high_iid"] for k in pool_names]),
            "pooled_ci_low_block": (("pool",), [m["pools"][k]["ci_low_block"] for k in pool_names]),
            "pooled_ci_high_block": (("pool",), [m["pools"][k]["ci_high_block"] for k in pool_names]),
            "pooled_n_pairs": (("pool",), [m["pools"][k]["n_pairs"] for k in pool_names]),
            "pooled_n_events": (("pool",), [m["pools"][k]["n_events"] for k in pool_names]),
            # -- Murphy decomposition per lead group ------------------------------
            "murphy_bs": (("lead_group",), [m["murphy"][g]["bs"] for g in lead_groups]),
            "murphy_rel": (("lead_group",), [m["murphy"][g]["rel"] for g in lead_groups]),
            "murphy_res": (("lead_group",), [m["murphy"][g]["res"] for g in lead_groups]),
            "murphy_unc": (("lead_group",), [m["murphy"][g]["unc"] for g in lead_groups]),
            "murphy_base_rate": (("lead_group",), [m["murphy"][g]["base_rate"] for g in lead_groups]),
            "murphy_n": (("lead_group",), [m["murphy"][g]["n"] for g in lead_groups]),
            "murphy_n_groups": (("lead_group",), [m["murphy"][g]["n_groups"] for g in lead_groups]),
            "murphy_identity_residual": (("lead_group",), [m["murphy"][g]["identity_residual"] for g in lead_groups]),
            # -- labeled synthetic divergence demo --------------------------------
            "demo_auc": (("demo_case",), demo_arr("auc")),
            "demo_bs": (("demo_case",), demo_arr("bs")),
            "demo_rel": (("demo_case",), demo_arr("rel")),
            "demo_res": (("demo_case",), demo_arr("res")),
            "demo_unc": (("demo_case",), demo_arr("unc")),
            "demo_base_rate": (("demo_case",), demo_arr("base_rate")),
            # -- measured base-rate probe (labeled synthetic subsampling) --------
            "br_probe_base_rate": (("br_pool", "br_level"), br_arr("base_rate")),
            "br_probe_auc_mean": (("br_pool", "br_level"), br_arr("auc_mean")),
            "br_probe_auc_std": (("br_pool", "br_level"), br_arr("auc_std")),
            "br_probe_bs_mean": (("br_pool", "br_level"), br_arr("bs_mean")),
            "br_probe_bs_std": (("br_pool", "br_level"), br_arr("bs_std")),
            "br_probe_unc_mean": (("br_pool", "br_level"), br_arr("unc_mean")),
            "br_probe_n_events": (("br_pool", "br_level"), br_arr("n_events")),
            "br_probe_n_pairs": (("br_pool", "br_level"), br_arr("n_pairs")),
            # -- grid-point-wise variant (DIFFERENT event — labeled) --------------
            "gp_auc_ens": (("lead_day_ens",), m["gp_lead_ens"]["auc"]),
            "gp_auc_ens_ci_low_block": (("lead_day_ens",), m["gp_lead_ens"]["ci_low_block"]),
            "gp_auc_ens_ci_high_block": (("lead_day_ens",), m["gp_lead_ens"]["ci_high_block"]),
            "gp_n_pairs_ens": (("lead_day_ens",), m["gp_lead_ens"]["n_pairs"]),
            "gp_n_events_ens": (("lead_day_ens",), m["gp_lead_ens"]["n_events"]),
            "gp_auc_ext": (("lead_day_ext",), m["gp_lead_ext"]["auc"]),
            "gp_auc_ext_ci_low_block": (("lead_day_ext",), m["gp_lead_ext"]["ci_low_block"]),
            "gp_auc_ext_ci_high_block": (("lead_day_ext",), m["gp_lead_ext"]["ci_high_block"]),
            "gp_n_pairs_ext": (("lead_day_ext",), m["gp_lead_ext"]["n_pairs"]),
            "gp_n_events_ext": (("lead_day_ext",), m["gp_lead_ext"]["n_events"]),
            "gp_pooled_auc": (("gp_pool",), [m["gp_pooled"][k]["auc"] for k in gp_pool_names]),
            "gp_pooled_ci_low_block": (("gp_pool",), [m["gp_pooled"][k]["ci_low_block"] for k in gp_pool_names]),
            "gp_pooled_ci_high_block": (("gp_pool",), [m["gp_pooled"][k]["ci_high_block"] for k in gp_pool_names]),
            "gp_pooled_n_pairs": (("gp_pool",), [m["gp_pooled"][k]["n_pairs"] for k in gp_pool_names]),
            "gp_pooled_base_rate": (("gp_pool",), [m["gp_pooled"][k]["base_rate"] for k in gp_pool_names]),
            "gp_base_rate_map_ens": (("latitude", "longitude"), m["gp_base_rate_map_ens"]),
            "gp_base_rate_map_ext": (("latitude", "longitude"), m["gp_base_rate_map_ext"]),
        },
        coords={
            "lead_day_ens": np.asarray(ENS_LEAD_DAYS),
            "lead_day_ext": np.asarray(EXT_LEAD_DAYS),
            "lead_day_common": np.asarray(COMMON_LEAD_DAYS),
            "lead_group": lead_groups,
            "pool": pool_names,
            "gp_pool": gp_pool_names,
            "demo_case": demo_cases,
            "br_pool": br_pools,
            "br_level": br_levels,
            "latitude": EXPECTED_BOX_LATS,
            "longitude": EXPECTED_BOX_LONS,
        },
        attrs={
            "description": (
                "T-009 result: ROC-AUC vs Brier score on the STORED T-007 member-fraction probabilities "
                "(event: Germany-mean daily T2M < p10). AUC per lead day with bootstrap 95% CIs (iid + "
                "week-block) and pooled over init x lead-day pairs; Murphy decomposition (REL/RES/UNC) per "
                "T-007 lead group; labeled synthetic monotone-recalibration divergence demo; clearly-labeled "
                "grid-point-wise variant (different event)."
            ),
            "event": "Germany-mean daily T2M < p10 (T-005 p10_native_1991_2020) — same stored (p, o) pairs as T-007",
            "sample_size_caveat": SAMPLE_SIZE_CAVEAT,
            "rank_agreement_rule": RANK_AGREEMENT_RULE,
            "grid_point_variant_caveat": GRID_POINT_CAVEAT,
            "demo_caveat": DEMO_CAVEAT,
            "br_probe_caveat": BR_PROBE_CAVEAT,
            "bootstrap": (
                f"percentile 95% CI, n_boot={DEFAULT_N_BOOT} (Germany-mean) / {GP_N_BOOT_LEAD} (grid-point per "
                f"lead day) / {GP_N_BOOT_POOLED} (grid-point pooled), seed={DEFAULT_SEED}; iid over pairs and "
                f"Monday-aligned week-block variants; single-class replicates discarded and counted"
            ),
            "murphy_definition": (
                "exact decomposition over distinct forecast values: BS = REL - RES + UNC; "
                "UNC = base_rate*(1-base_rate); REL = sum_k (n_k/N)(p_k - o_k)^2; "
                "RES = sum_k (n_k/N)(o_k - base_rate)^2; identity verified numerically on every call"
            ),
            "computed_by": "pipeline/01_t009_auc_vs_brier.py",
            "computed_at_utc": now,
        },
    )
    ds.to_netcdf(paths.t009_auc_vs_brier_nc)
    log(f"[output] {paths.t009_auc_vs_brier_nc}")


# --------------------------------------------------------------------------- #
# Written report — from the RE-OPENED stored artifacts (L-005)                 #
# --------------------------------------------------------------------------- #


def build_report_from_stored() -> str:
    """Generate the written AUC-vs-Brier comparison from the STORED artifacts
    only — every quoted number is computed here from the re-opened files
    (L-005 rule), so re-runs cannot go stale."""
    ds = xr.open_dataset(paths.t009_auc_vs_brier_nc)
    t007 = xr.open_dataset(paths.t007_brier_per_lead_day_nc)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    days_c = t007.lead_day_common.values.astype(int)
    days_e = t007.lead_day_ext.values.astype(int)
    pools = [str(p) for p in ds.pool.values]
    groups = [str(g) for g in ds.lead_group.values]
    demo_cases = [str(c) for c in ds.demo_case.values]

    def pool_row(name: str) -> str:
        j = pools.index(name)
        return (
            f"| {name} | {int(ds.pooled_n_pairs.values[j])} | {int(ds.pooled_n_events.values[j])} | "
            f"{ds.pooled_auc.values[j]:.3f} | [{ds.pooled_ci_low_block.values[j]:.3f}, {ds.pooled_ci_high_block.values[j]:.3f}] | "
            f"[{ds.pooled_ci_low_iid.values[j]:.3f}, {ds.pooled_ci_high_iid.values[j]:.3f}] |"
        )

    # events per lead day, per segment (Teacher follow-up: the ranges differ —
    # ENS/Ext days 1-15 have identical occurrences, the Ext tail reaches 9)
    ev_ens = (int(ds.n_events_ens.values.min()), int(ds.n_events_ens.values.max()))
    ev_ext_c = (int(ds.n_events_ext.values[:15].min()), int(ds.n_events_ext.values[:15].max()))
    ev_ext_tail = (int(ds.n_events_ext.values[15:].min()), int(ds.n_events_ext.values[15:].max()))
    ev_range_common = f"{ev_ens[0]}–{ev_ens[1]}" if ev_ens == ev_ext_c else f"{ev_ens[0]}–{ev_ens[1]} (ENS) / {ev_ext_c[0]}–{ev_ext_c[1]} (Ext)"
    # stored per-day model-ranking agreement (documented tie rule, auditable)
    rank_count = int(ds.rank_agree_count.values)
    rank_agree = ds.rank_agree.values.astype(int)
    rank_sign_auc = ds.rank_sign_auc.values.astype(int)
    rank_sign_bss = ds.rank_sign_bss.values.astype(int)
    auc_tie_days = [int(d) for d, s in zip(days_c, rank_sign_auc) if s == 0]

    # per-lead-day head-to-head table (common days 1-15; last column = stored
    # ranking agreement under the documented sign rule, auditable per day)
    h2h_lines = [
        "| lead day | AUC ENS | AUC Ext | AUC CI (block) ENS | AUC CI (block) Ext | BS ENS | BS Ext | BSS ENS | BSS Ext | rank agree |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for j, L in enumerate(days_c):
        agree_str = "yes" if rank_agree[j] else f"no (AUC {'tie' if rank_sign_auc[j] == 0 else ('Ext' if rank_sign_auc[j] > 0 else 'ENS')}, BSS {'tie' if rank_sign_bss[j] == 0 else ('Ext' if rank_sign_bss[j] > 0 else 'ENS')})"
        h2h_lines.append(
            f"| {L} | {ds.auc_ens.values[j]:.3f} | {ds.auc_ext.values[j]:.3f} | "
            f"[{ds.auc_ens_ci_low_block.values[j]:.2f}, {ds.auc_ens_ci_high_block.values[j]:.2f}] | "
            f"[{ds.auc_ext_ci_low_block.values[j]:.2f}, {ds.auc_ext_ci_high_block.values[j]:.2f}] | "
            f"{t007.brier_ens.values[j]:.4f} | {t007.brier_ext.values[j]:.4f} | "
            f"{t007.bss_ens.values[j]:+.3f} | {t007.bss_ext.values[j]:+.3f} | {agree_str} |"
        )

    # Ext-only tail summary
    tail = days_e >= TAIL_START
    tail_auc = ds.auc_ext.values[tail]
    tail_auc_lo = ds.auc_ext_ci_low_block.values[tail]
    tail_auc_hi = ds.auc_ext_ci_high_block.values[tail]
    tail_bss = t007.bss_ext.values[tail]

    # per-lead-day CI widths (the sample-size problem, measured)
    width_ens = ds.auc_ens_ci_high_block.values - ds.auc_ens_ci_low_block.values
    width_ext = ds.auc_ext_ci_high_block.values - ds.auc_ext_ci_low_block.values
    gp_width_ens = ds.gp_auc_ens_ci_high_block.values - ds.gp_auc_ens_ci_low_block.values
    mean_width_ens = float(np.mean(width_ens))
    mean_width_ext_c = float(np.mean(width_ext[:15]))
    mean_gp_width_ens = float(np.mean(gp_width_ens))

    # zero-width CIs on perfectly separated days (measured, not assumed): the
    # bootstrap CANNOT express uncertainty under perfect separation
    def _zero_width_stats(width: np.ndarray, days: np.ndarray) -> tuple[list[int], float, float]:
        zero_days = [int(d) for d, w in zip(days, width) if w == 0.0]
        incl = float(np.mean(width))
        excl = float(np.mean(width[width > 0])) if (width > 0).any() else float("nan")
        return zero_days, incl, excl

    ens_days_all = ds.lead_day_ens.values.astype(int)
    ext_days_all = ds.lead_day_ext.values.astype(int)
    zero_days_ens, width_ens_incl, width_ens_excl = _zero_width_stats(width_ens, ens_days_all)
    zero_days_ext_c, width_ext_c_incl, width_ext_c_excl = _zero_width_stats(width_ext[:15], ext_days_all[:15])

    # Murphy table
    murphy_lines = [
        "| lead group | n | base rate | BS | REL | RES | UNC | BS−(REL−RES+UNC) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for j, g in enumerate(groups):
        murphy_lines.append(
            f"| {g} | {int(ds.murphy_n.values[j])} | {ds.murphy_base_rate.values[j]:.3f} | "
            f"{ds.murphy_bs.values[j]:.4f} | {ds.murphy_rel.values[j]:.4f} | {ds.murphy_res.values[j]:.4f} | "
            f"{ds.murphy_unc.values[j]:.4f} | {ds.murphy_identity_residual.values[j]:.1e} |"
        )

    # divergence demo table
    demo_lines = [
        "| case | AUC | BS | REL | RES | UNC |",
        "|---|---|---|---|---|---|",
    ]
    for j, c in enumerate(demo_cases):
        demo_lines.append(
            f"| {c} | {ds.demo_auc.values[j]:.4f} | {ds.demo_bs.values[j]:.4f} | "
            f"{ds.demo_rel.values[j]:.4f} | {ds.demo_res.values[j]:.4f} | {ds.demo_unc.values[j]:.4f} |"
        )

    # verified facts for the written answer (all computed from stored numbers)
    def demo_val(case: str, var: str) -> float:
        return float(ds[var].values[demo_cases.index(case)])

    ens_id_auc = demo_val("ens_days_1_15:identity", "demo_auc")
    ens_sq_auc = demo_val("ens_days_1_15:square", "demo_auc")
    ens_id_bs = demo_val("ens_days_1_15:identity", "demo_bs")
    ens_sq_bs = demo_val("ens_days_1_15:square", "demo_bs")
    ens_sh_bs = demo_val("ens_days_1_15:shrink_to_half", "demo_bs")
    ens_const_auc = demo_val("ens_days_1_15:constant_base_rate", "demo_auc")
    ens_const_bs = demo_val("ens_days_1_15:constant_base_rate", "demo_bs")
    ens_const_unc = demo_val("ens_days_1_15:constant_base_rate", "demo_unc")
    ens_cal_auc = demo_val("ens_days_1_15:pow0.8_calibrating", "demo_auc")
    ens_cal_bs = demo_val("ens_days_1_15:pow0.8_calibrating", "demo_bs")
    ext_id_auc = demo_val("ext_days_1_15:identity", "demo_auc")
    ext_sq_auc = demo_val("ext_days_1_15:square", "demo_auc")
    ext_id_bs = demo_val("ext_days_1_15:identity", "demo_bs")
    ext_sq_bs = demo_val("ext_days_1_15:square", "demo_bs")
    ext_cal_bs = demo_val("ext_days_1_15:pow0.8_calibrating", "demo_bs")
    mean_p_ens = float(t007.prob_ens.values.mean())
    base_rate_ens_pool = float(t007.occ_ens.values.mean())

    # measured base-rate probe (labeled synthetic subsampling, stored)
    br_pools = [str(p) for p in ds.br_pool.values]
    br_levels = [float(x) for x in ds.br_level.values]
    br_level_labels = {1.0: "all (full sample)", 0.5: "half (thinned)", 0.25: "quarter (thinned)"}
    probe_lines = [
        "| pool | events kept | base rate | AUC (mean±std) | BS (mean) | UNC (mean) |",
        "|---|---|---|---|---|---|",
    ]
    for i, pool in enumerate(br_pools):
        for j, lev in enumerate(br_levels):
            probe_lines.append(
                f"| {pool} | {br_level_labels.get(lev, lev)} | {ds.br_probe_base_rate.values[i, j]:.3f} | "
                f"{ds.br_probe_auc_mean.values[i, j]:.3f}±{ds.br_probe_auc_std.values[i, j]:.3f} | "
                f"{ds.br_probe_bs_mean.values[i, j]:.4f} | {ds.br_probe_unc_mean.values[i, j]:.4f} |"
            )

    def br_val(pool: str, lev: float, var: str) -> float:
        return float(ds[var].values[br_pools.index(pool), br_levels.index(lev)])

    probe_ens_auc = [br_val("ens_days_1_15", lev, "br_probe_auc_mean") for lev in br_levels]
    probe_ens_bs = [br_val("ens_days_1_15", lev, "br_probe_bs_mean") for lev in br_levels]
    probe_ens_unc = [br_val("ens_days_1_15", lev, "br_probe_unc_mean") for lev in br_levels]
    probe_ens_br = [br_val("ens_days_1_15", lev, "br_probe_base_rate") for lev in br_levels]

    pooled_ens_auc = float(ds.pooled_auc.values[pools.index("ens:days 1-15")])
    pooled_ext_auc = float(ds.pooled_auc.values[pools.index("ext:days 1-15")])
    pooled_tail_auc = float(ds.pooled_auc.values[pools.index("ext:days 16-46")])
    mean_bss_ens = float(np.mean(t007.bss_ens.values))
    mean_bss_ext_c = float(np.mean(t007.bss_ext.sel(lead_day_ext=days_c).values))
    mean_bs_ens = float(np.mean(t007.brier_ens.values))
    mean_bs_ext_c = float(np.mean(t007.brier_ext.sel(lead_day_ext=days_c).values))

    # correlation across common lead days between AUC and BSS (per model)
    corr_ens = float(np.corrcoef(ds.auc_ens.values, t007.bss_ens.values)[0, 1])
    corr_ext = float(np.corrcoef(ds.auc_ext.values[:15], t007.bss_ext.sel(lead_day_ext=days_c).values)[0, 1])

    # grid-point variant numbers
    gp_pools = [str(p) for p in ds.gp_pool.values]
    gp_ens_auc = float(ds.gp_pooled_auc.values[gp_pools.index("ens:days 1-15")])
    gp_ext_auc = float(ds.gp_pooled_auc.values[gp_pools.index("ext:days 1-46")])
    gp_br_map_ens = ds.gp_base_rate_map_ens.values
    gp_br_min, gp_br_max = float(gp_br_map_ens.min()), float(gp_br_map_ens.max())

    # Murphy: how much of BS is calibration (REL) vs base rate (UNC) pooled
    j_ens_all = groups.index("ens:days 1-15 (all)")
    j_ext_all = groups.index("ext:days 1-46 (all)")
    rel_ens_all = float(ds.murphy_rel.values[j_ens_all])
    res_ens_all = float(ds.murphy_res.values[j_ens_all])
    unc_ens_all = float(ds.murphy_unc.values[j_ens_all])
    rel_ext_all = float(ds.murphy_rel.values[j_ext_all])
    res_ext_all = float(ds.murphy_res.values[j_ext_all])
    unc_ext_all = float(ds.murphy_unc.values[j_ext_all])

    lines = []
    A = lines.append
    A("# T-009: ROC-AUC vs Brier score — head-to-head on the T-007 example data")
    A("")
    A(f"Generated {now} by `pipeline/01_t009_auc_vs_brier.py` from the RE-OPENED stored")
    A("artifacts (`data/processed/t009_auc_vs_brier.nc`, `data/processed/t007_*.nc`) — every")
    A("number below is computed from those files at generation time (L-005 rule).")
    A("")
    A("Event: **Germany-mean daily T2M < p10** (T-005 climatology), forecast probability =")
    A("member fraction of the 50 members below the valid-day p10; IFS ENS days 1–15 vs IFS")
    A("Extended Range days 1–46, 22 common inits 2021-02-01..2021-04-15.")
    A("")
    A("## 1. ROC-AUC pooled over init × lead-day pairs")
    A("")
    A("| pool | n pairs | n events | AUC | 95% CI (week-block over inits) | 95% CI (iid over pairs) |")
    A("|---|---|---|---|---|---|")
    for name in pools:
        A(pool_row(name))
    A("")
    A("**Sample-size problem (stated loudly):** the Germany-mean event gives ONE (p, o) pair")
    A(f"per init × lead day — **n = 22 pairs per lead day**, of which only {ev_range_common} are "
      f"events on the common days 1–15 (ENS and Ext have identical occurrences there) and "
      f"{ev_ext_tail[0]}–{ev_ext_tail[1]} in the Ext-only tail 16–46.")
    A(f"The mean week-block 95% CI width per lead day is **{mean_width_ens:.2f} (ENS)** / "
      f"**{mean_width_ext_c:.2f} (Ext, days 1–15)** — i.e. a per-lead-day AUC is barely")
    A("informative on its own. Pooling over lead days raises n but the pairs are serially")
    A("correlated (shared valid days), so the week-block-over-inits CI (not the iid one) is")
    A("the honest uncertainty.")
    A("")
    A(f"**Zero-width CIs on perfectly separated days (measured):** on lead days {zero_days_ens} (ENS; "
      f"Ext days 1–15: {zero_days_ext_c}) the forecasts separate events perfectly (AUC = 1.00) and the "
      "bootstrap CI is degenerate [1.00, 1.00] — **the bootstrap cannot express uncertainty under "
      "perfect separation**. The mean week-block CI width is therefore stated both ways: "
      f"**{width_ens_incl:.2f} including** those days and **{width_ens_excl:.2f} excluding** them "
      f"(ENS days 1–15; Ext days 1–15: {width_ext_c_incl:.2f} incl. / {width_ext_c_excl:.2f} excl.) — "
      "the headline noise figure is not optimistic.")
    A("")
    A("## 2. Head-to-head per lead day: AUC vs BS vs BSS (common lead days 1–15)")
    A("")
    A("\n".join(h2h_lines))
    A("")
    A(f"Ext-only tail days 16–46 (no ENS counterpart): AUC mean {float(np.mean(tail_auc)):.3f} "
      f"(range {float(np.min(tail_auc)):.3f}..{float(np.max(tail_auc)):.3f}), mean BSS {float(np.mean(tail_bss)):+.3f}.")
    A(f"On common days 1–15 the models are nearly indistinguishable by both metrics (mean BS "
      f"{mean_bs_ens:.4f} ENS vs {mean_bs_ext_c:.4f} Ext; mean BSS {mean_bss_ens:+.3f} vs {mean_bss_ext_c:+.3f}; "
      f"pooled AUC {pooled_ens_auc:.3f} vs {pooled_ext_auc:.3f}) — consistent with the T-007/L-008 result.")
    A(f"Across the 15 common lead days, AUC and BSS agree on the per-day model ranking in "
      f"**{rank_count}/15 days** (stored `rank_agree`/`rank_agree_count`; documented rule: "
      f"sign(Ext−ENS) equal in both metrics, exact float ties count as ties — a tie in one metric "
      f"and a strict preference in the other is a disagreement; {len(auc_tie_days)} days have exact "
      f"AUC ties: {auc_tie_days}). The per-day AUC–BSS correlation is r = {corr_ens:.2f} (ENS) / {corr_ext:.2f} (Ext).")
    A("")
    A("## 3. Murphy decomposition of the Brier score (same pairs)")
    A("")
    A("BS = REL − RES + UNC, exact decomposition over the distinct forecast values; the")
    A("identity residual is verified numerically on every call (column 8, always ~0).")
    A("")
    A("\n".join(murphy_lines))
    A("")
    A(f"Reading (pooled groups): for ENS days 1–15, BS = {ds.murphy_bs.values[j_ens_all]:.4f} = "
      f"REL {rel_ens_all:.4f} − RES {res_ens_all:.4f} + UNC {unc_ens_all:.4f}; for Ext days 1–46, "
      f"BS = {ds.murphy_bs.values[j_ext_all]:.4f} = REL {rel_ext_all:.4f} − RES {res_ext_all:.4f} + UNC {unc_ext_all:.4f}. "
      "UNC is the base-rate term (the climatology-constant forecast score) — raw BS mostly")
    A("measures how frequent the event is (L-005); RES is the discrimination-like term AUC")
    A("relates to; REL is the calibration term AUC cannot see (next section).")
    A("")
    A("## 4. Demonstrated divergence: same AUC, different BS (labeled synthetic)")
    A("")
    A("Controlled transformations of the STORED probabilities (synthetic demonstration, not")
    A("new forecasts). `square` (p→p²), `shrink_to_half` (p→0.5+(p−0.5)/2) and `pow0.8_calibrating`")
    A("(p→p^0.8) are strictly monotone — the ranking is unchanged, so AUC, RES and UNC are exactly")
    A("invariant (verified loudly in the code); only REL moves, hence BS — in both directions:")
    A("")
    A("\n".join(demo_lines))
    A("")
    A(f"- ENS days 1–15 pooled: AUC {ens_id_auc:.4f} → {ens_sq_auc:.4f} (identical to 1e-12) under `square`,")
    A(f"  but BS {ens_id_bs:.4f} → {ens_sq_bs:.4f} (and {ens_sh_bs:.4f} under `shrink_to_half`).")
    A(f"- Ext days 1–15 pooled: AUC {ext_id_auc:.4f} → {ext_sq_auc:.4f} (identical), BS {ext_id_bs:.4f} → {ext_sq_bs:.4f}.")
    A(f"- A constant forecast (p ≡ base rate) has AUC = {ens_const_auc:.2f} (no discrimination at all) but")
    A(f"  BS = {ens_const_bs:.4f} = UNC = {ens_const_unc:.4f} — exactly the climatology reference BSS measures against.")
    A(f"- **Symmetry:** the demo works in BOTH directions — `pow0.8_calibrating` (p→p^0.8, strictly")
    A(f"  monotone; the stored forecasts slightly UNDERforecast, mean p {mean_p_ens:.3f} < base rate "
      f"{base_rate_ens_pool:.3f})")
    A(f"  is a CALIBRATING transform: it LOWERS BS {ens_id_bs:.4f} → {ens_cal_bs:.4f} (ENS; Ext "
      f"{ext_id_bs:.4f} → {ext_cal_bs:.4f})")
    A(f"  at identical AUC ({ens_id_auc:.4f} → {ens_cal_auc:.4f}). AUC cannot distinguish better from")
    A("  worse calibration in either direction — only BS moves (via REL).")
    A("")
    A("This is the concrete case where the two metrics tell different stories: **AUC is")
    A("calibration-blind** — it sees only the ranking (a RES-like quantity), while BS sees")
    A("REL − RES + UNC, i.e. calibration + discrimination + base rate.")
    A("")
    A("## 5. Grid-point-wise variant (DIFFERENT event — clearly labeled)")
    A("")
    A(ds.attrs["grid_point_variant_caveat"])
    A("")
    A(f"Measured: pooled grid-point AUC {gp_ens_auc:.3f} (ENS days 1–15) / {gp_ext_auc:.3f} (Ext days 1–46); "
      f"mean per-lead-day week-block CI width {mean_gp_width_ens:.2f} (vs {mean_width_ens:.2f} for the "
      f"Germany-mean event at n=22) — the larger sample tightens the CI, but the event is different: the "
      f"per-grid-point base rate ranges {gp_br_min:.2f}..{gp_br_max:.2f} (map stored as gp_base_rate_map_*), so "
      "pooled grid-point AUC partly measures spatial climatological contrast, not forecast discrimination.")
    A("")
    A("## 6. Written answer to the user hypothesis (verified against the stored numbers)")
    A("")
    A("**Hypothesis (user, 2026-12-23):** \"area under the curve (ROC-AUC) is a worse measure")
    A("than Brier score\" for ensemble event forecasts (member fraction like 13/50).")
    A("")
    A("**Answer: refined — confirmed for this use case, with one property in AUC's favor.**")
    A("")
    A("### Where the stored numbers support \"AUC is worse\"")
    A("")
    A(f"1. **AUC is calibration-blind (demonstrated, section 4):** strictly monotone")
    A(f"   recalibrations of the stored probabilities leave AUC exactly unchanged "
      f"({ens_id_auc:.4f} → {ens_sq_auc:.4f}) while BS moves ({ens_id_bs:.4f} → {ens_sq_bs:.4f}); only the")
    A("   Murphy REL term moves — in BOTH directions (worsening and calibrating transforms,")
    A("   section 4). A forecast can rank days perfectly and still be badly calibrated —")
    A("   AUC cannot see that, BS can.")
    A(f"2. **AUC is extremely noisy on the aggregated event (measured, section 1):** n = 22 pairs")
    A(f"   per lead day ({ev_range_common} events on the common days 1–15; {ev_ext_tail[0]}–{ev_ext_tail[1]} in the Ext tail), mean week-block CI width {mean_width_ens:.2f} on the")
    A(f"   [0, 1] scale ({width_ens_excl:.2f} excluding the zero-width perfectly-separated days "
      f"{zero_days_ens} — the bootstrap cannot express uncertainty under perfect separation).")
    A("   Per-lead-day AUC on a Germany-mean event is barely informative on its")
    A("   own; BS per lead day is a mean over the same 22 pairs and — unlike AUC — is defined")
    A("   even when a lead day has few or no events.")
    A("")
    A("### What speaks for AUC")
    A("")
    A("3. **Base-rate independence.** Raw BS is base-rate-dominated — MEASURED (section 3):")
    A(f"   UNC (base rate only) = {unc_ens_all:.4f} exceeds the ENS pooled BS {ds.murphy_bs.values[j_ens_all]:.4f} itself, so raw BS")
    A("   comparisons across events/leads with different base rates are meaningless (L-005);")
    A("   BSS vs the climatological reference is the fair BS-based ranking metric. AUC is")
    A("   base-rate-independent **by construction** — and this is also MEASURED with the")
    A("   labeled synthetic base-rate probe (stored `br_probe_*`: ALL non-events kept, events")
    A(f"   thinned to 100/50/25 %, {BR_PROBE_REPLICATES} seeded replicates per level — not new forecasts):")
    A("")
    A("\n".join(probe_lines))
    A("")
    A(f"   AUC stays ~stable ({probe_ens_auc[0]:.3f} → {probe_ens_auc[1]:.3f} → {probe_ens_auc[2]:.3f}, ENS days 1–15) while the base rate")
    A(f"   drops ({probe_ens_br[0]:.3f} → {probe_ens_br[1]:.3f} → {probe_ens_br[2]:.3f}) and BS follows UNC")
    A(f"   ({probe_ens_bs[0]:.4f} → {probe_ens_bs[1]:.4f} → {probe_ens_bs[2]:.4f} vs UNC {probe_ens_unc[0]:.4f} → "
      f"{probe_ens_unc[1]:.4f} → {probe_ens_unc[2]:.4f}). Raw BS moves with the base rate; AUC does not.")
    A("")
    A("### Where AUC and Brier agree (verified)")
    A("")
    A(f"- Both rank the two models as nearly indistinguishable on common days 1–15 (section 2),")
    A(f"  consistent with T-007/L-008; both see skill vs climatology (pooled AUC {pooled_ens_auc:.3f} >> 0.5,")
    A(f"  mean BSS {mean_bss_ens:+.3f} > 0), and both degrade into the Ext tail (pooled tail AUC {pooled_tail_auc:.3f}).")
    A("- AUC relates to the Murphy RES term (discrimination-like); BS = REL − RES + UNC contains")
    A("  it — AUC is not \"wrong\", it is **incomplete**: it answers only \"do event days get higher")
    A("  probabilities than non-event days?\", not \"how good are the probabilities?\".")
    A("")
    A("**Practical consequence for the user's question** (\"do days with higher forecast fractions")
    A("actually see more exceedances?\"): that is a discrimination question — AUC answers it, but")
    A("on a Germany-mean event only with large samples (pool lead days / grid points, with the")
    A("event-definition caveat of section 5). For judging the probabilities themselves, Brier")
    A("(with the Murphy decomposition and BSS vs a stated reference) is the more informative")
    A("measure — it sees calibration, which AUC provably cannot.")
    A("")
    A("## Caveats")
    A("")
    A("- Single example year (2021), event-season window (elevated base rate ~0.24–0.27 vs")
    A("  climatological ~0.10) — raw BS values across lead days are not comparable (L-005).")
    A("- 22 inits; serial correlation of inits (week-block CIs reported alongside iid).")
    A(f"- Bootstrap CIs discard single-class replicates (counted in the artifact); with only")
    A(f"  {ev_range_common} events per lead day on the common days 1–15 ({ev_ext_tail[0]}–{ev_ext_tail[1]} in the Ext tail) "
      "the per-lead-day AUC distribution is discrete and coarse.")
    A(f"- Zero-width CIs on perfectly separated days {zero_days_ens} (ENS): the bootstrap cannot")
    A(f"  express uncertainty under perfect separation — mean CI width {width_ens_incl:.2f} incl. / "
      f"{width_ens_excl:.2f} excl. those days.")
    A("- The base-rate probe (section 6) is a labeled synthetic subsampling of stored pairs,")
    A("  not new forecasts.")
    A("- The grid-point-wise variant is a DIFFERENT event (section 5) — never compare its AUC")
    A("  values with the Germany-mean AUC values.")
    A("- The divergence demo (section 4) is a labeled synthetic transformation of stored")
    A("  probabilities, not a new forecast.")
    A("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Main                                                                          #
# --------------------------------------------------------------------------- #


def main() -> int:
    t0 = datetime.now(timezone.utc)
    log("[load] stored T-007/T-005 artifacts + protocol decision + local raw stores ...")
    inp = load_inputs()

    log("[grid] running grid/input/consistency checks (BEFORE any metric) ...")
    report, helpers = run_checks(inp)
    write_grid_report(report)
    n_fail = len(report.failed)
    log(f"[grid] {len(report.checks)} checks, {n_fail} failed")
    if n_fail:
        raise GridMismatchError(report)

    log("[metrics] computing AUC / Murphy / head-to-head / divergence demo / grid-point variant ...")
    m = compute_metrics(inp, helpers)

    log("[store] writing artifacts ...")
    store_artifacts(inp, helpers, m)

    log("[report] generating the written report from the RE-OPENED stored artifacts (L-005) ...")
    report_md = build_report_from_stored()
    paths.t009_report_md.write_text(report_md, encoding="utf-8")
    log(f"[output] {paths.t009_report_md}")
    log(f"[done] total {((datetime.now(timezone.utc) - t0).total_seconds()):.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
