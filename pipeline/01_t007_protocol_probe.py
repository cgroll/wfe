#!/usr/bin/env python3
"""T-007 protocol probe: calibrate the undocumented IFS Extended Range valid-time
convention empirically (L-004) BEFORE the main download.

Why this stage exists (L-004, T-006 context): the WB2 ``ifs_extended_range``
stores embed undocumented protocol choices that differ from ``ifs_ens``:

- dimension order ``(time, number, prediction_timedelta, latitude, longitude)``
  — latitude BEFORE longitude (ifs_ens: longitude before latitude);
- ``prediction_timedelta`` in **days** (ifs_ens: hours), leads 1..46 in the
  ``raw/ifs-ext-single-level-avg.zarr`` store but 0..45 in
  ``daily/ifs-ext-full-single-level-avg.zarr``;
- float32 lat/lon coordinates (ifs_ens/ERA5: float64, with ~1e-14 noise —
  L-001: box slicing is positional on de-noised coordinates, see
  ``wfe/wb2_subset.py``);
- a 2D ``valid_time`` coordinate (days since 2016-01-05) whose label is
  ``init + lead`` — but WHICH UTC day the native 24 h mean product covers
  (ending at the label vs starting at it) is not documented.

This probe downloads a SMALL subset (2 inits from the raw store, 1 init from
the daily store, ERA5 truth for Feb-Mar 2021 — planned exactly pre-flight,
budget-guarded) and decides empirically against ERA5 truth:

1. **raw vs daily store**: element-wise comparison on the Germany box — are
   they the same data with a shifted lead label?
2. **valid-day convention**: candidate alignments (24 h mean ENDING at the
   valid_time label -> UTC day init+L-1, vs STARTING at it -> UTC day init+L)
   are scored by RMSE of the member-mean Germany-mean series against the ERA5
   Germany-mean daily truth; the minimum wins loudly
   (:func:`wfe.member_brier.pick_min_rmse_alignment`, required margin) — an
   ambiguous result STOPS loudly instead of guessing.

Outputs: ``data/raw/wb2_t007_protocol_probe/`` (three small Zarr stores,
catalog-registered with fingerprint), ``output/reports/t007_protocol_checks.json``
(the decision + evidence, read by ``01_t007_download.py``) and
``output/reports/t007_protocol_checks.md``.

Run: uv run python pipeline/01_t007_protocol_probe.py [--force] [--workers N] [--max-gb 1.0]
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import xarray as xr

from wfe.catalog import CatalogError, get_entry, refresh_checksum, register_dataset, resolve, verify_checksum
from wfe.germany_mean import daily_means, to_kelvin
from wfe.member_brier import box_area_mean, pick_min_rmse_alignment
from wfe.paths import ProjPaths
from wfe.transfer_plan import (
    assert_chunk_geometry,
    check_transfer_budget,
    list_chunk_sizes,
    plan_member_transfer_bytes,
    plan_timechunk_transfer_bytes,
)
from wfe.wb2_subset import (
    canonical_era5_subset,
    canonical_member_subset,
    local_size_bytes,
    open_remote,
    remote_zarray,
    remote_zattrs,
    replace_with_staging,
    time_positions,
    write_store,
)

paths = ProjPaths()

DOWNLOAD_SCRIPT = "pipeline/01_t007_protocol_probe.py"
PROBE_DATASET = "wb2_t007_protocol_probe"

# --------------------------------------------------------------------------- #
# Scope constants (T-007)                                                      #
# --------------------------------------------------------------------------- #

VARIABLE = "2m_temperature"

EXT_RAW_STORE = (
    "gs://weatherbench2/datasets/ifs_extended_range/"
    "raw/ifs-ext-single-level-avg.zarr"
)
EXT_DAILY_STORE = (
    "gs://weatherbench2/datasets/ifs_extended_range/"
    "daily/ifs-ext-full-single-level-avg.zarr"
)
ERA5_STORE = (
    "gs://weatherbench2/datasets/era5/"
    "1959-2023_01_10-6h-240x121_equiangular_with_poles_conservative.zarr"
)

# Probe inits (Mon 00 UTC; both are also in the main init set — the probe
# transfer is accounted separately in the pre-flight plan).
PROBE_INIT_DATES_RAW = ("2021-02-01", "2021-02-08")  # raw store
PROBE_INIT_DATES_DAILY = ("2021-02-01",)             # daily store (cross-check)
# ERA5 truth window covering all probe valid days under BOTH candidate
# conventions (init 2021-02-08 + 46 d = 2021-03-26; + margin to Mar 31).
PROBE_TRUTH_WINDOW = ("2021-02-01 00:00", "2021-03-31 18:00")

PROBE_BUDGET_GB = 1.0  # small separate envelope; combined with the main
# download the T-007 total stays under the ~10 GB rule (documented in the report)
ALIGNMENT_MARGIN = 1.05  # required RMSE ratio for a loud decision


def log(msg: str) -> None:
    print(msg, flush=True)


# --------------------------------------------------------------------------- #
# Analysis on the stored probe                                                 #
# --------------------------------------------------------------------------- #


def _germany_mean_member_series(sub: xr.Dataset) -> np.ndarray:
    """(n_init, n_member, n_lead) Germany-mean series from a canonical member subset."""
    da = to_kelvin(sub[VARIABLE])
    values = np.asarray(
        da.transpose("time", "number", "prediction_timedelta", "latitude", "longitude").values,
        dtype="float64",
    )
    w = np.asarray(sub["latitude_weights"].values, dtype="float64")
    return box_area_mean(values, w)


def _truth_daily_series(sub: xr.Dataset) -> xr.DataArray:
    """ERA5 Germany-mean DAILY series (T-005 daily_means convention) from the probe truth store."""
    da = to_kelvin(sub[VARIABLE])
    values = np.asarray(da.transpose("time", "latitude", "longitude").values, dtype="float64")
    w = np.asarray(sub["latitude_weights"].values, dtype="float64")
    series6h = box_area_mean(values, w)
    s = xr.DataArray(series6h, dims=("time",), coords={"time": sub.time.values}, name="truth_6h")
    return daily_means(s)


def _alignment_rmse(
    fcst: np.ndarray,            # (n_init, n_lead) member-mean Germany-mean series
    init_dates: np.ndarray,      # (n_init,) datetime64[D]
    lead_values: np.ndarray,     # (n_lead,) int lead values (days)
    truth_daily: xr.DataArray,   # daily truth series with 'time' coord (dates at 00 UTC)
    offset_days: int,            # valid UTC day = init + lead_value + offset_days
) -> tuple[float, dict[int, float], int]:
    """RMSE of the forecast vs truth under one valid-day alignment.

    Returns (overall RMSE, {lead_value: RMSE}, n_pairs). Pairs whose valid day
    is outside the truth range are skipped.
    """
    truth_dates = truth_daily.time.values.astype("datetime64[D]")
    truth_vals = np.asarray(truth_daily.values, dtype="float64")
    tindex = {str(d): i for i, d in enumerate(truth_dates)}
    sq_all: list[float] = []
    per_lead: dict[int, list[float]] = {}
    n_pairs = 0
    for i in range(fcst.shape[0]):
        for j in range(fcst.shape[1]):
            valid_day = init_dates[i] + np.timedelta64(int(lead_values[j]) + offset_days, "D")
            key = str(valid_day)
            if key not in tindex:
                continue
            err = float(fcst[i, j]) - float(truth_vals[tindex[key]])
            sq_all.append(err * err)
            per_lead.setdefault(int(lead_values[j]), []).append(err * err)
            n_pairs += 1
    if not sq_all:
        raise ValueError("no overlapping (forecast, truth) pairs for this alignment — loud stop")
    overall = float(np.sqrt(np.mean(sq_all)))
    per_lead_rmse = {lv: float(np.sqrt(np.mean(v))) for lv, v in sorted(per_lead.items())}
    return overall, per_lead_rmse, n_pairs


def analyze_probe(probe_dir: Path) -> dict:
    """All protocol evidence + the decision, computed from the STORED probe."""
    raw = xr.open_zarr(probe_dir / "ext_raw.zarr", consolidated=True)
    daily = xr.open_zarr(probe_dir / "ext_daily.zarr", consolidated=True)
    truth = xr.open_zarr(probe_dir / "era5_truth.zarr", consolidated=True)

    evidence: dict = {}

    # -- 1. raw vs daily store, element-wise on the box ----------------------
    common_init = np.datetime64(PROBE_INIT_DATES_DAILY[0], "ns")
    i_raw = int(np.flatnonzero(raw.time.values.astype("datetime64[ns]") == common_init)[0])
    i_dly = int(np.flatnonzero(daily.time.values.astype("datetime64[ns]") == common_init)[0])
    raw_leads = raw.prediction_timedelta.values.astype(np.int64)
    dly_leads = daily.prediction_timedelta.values.astype(np.int64)
    evidence["raw_store_leads_days"] = [int(raw_leads[0]), int(raw_leads[-1])]
    evidence["daily_store_leads_days"] = [int(dly_leads[0]), int(dly_leads[-1])]
    raw_vals = np.asarray(
        raw[VARIABLE].isel(time=i_raw).transpose("number", "prediction_timedelta", "latitude", "longitude").values,
        dtype="float64",
    )
    dly_vals = np.asarray(
        daily[VARIABLE].isel(time=i_dly).transpose("number", "prediction_timedelta", "latitude", "longitude").values,
        dtype="float64",
    )
    # hypothesis: daily lead slot j (label value j) == raw lead slot j (label value j+1)
    n_compare = min(raw_vals.shape[1], dly_vals.shape[1])
    diffs = np.abs(raw_vals[:, :n_compare] - dly_vals[:, :n_compare])
    evidence["raw_vs_daily_elementwise_max_abs_diff_K"] = float(diffs.max())
    evidence["raw_vs_daily_elementwise_mean_abs_diff_K"] = float(diffs.mean())
    evidence["raw_vs_daily_compared_lead_slots"] = int(n_compare)

    # -- 2. Germany-mean member-mean series + truth --------------------------
    raw_gm = _germany_mean_member_series(raw)      # (n_init, n_member, n_lead)
    raw_mm = raw_gm.mean(axis=1)                   # member mean -> (n_init, n_lead)
    raw_init_dates = raw.time.values.astype("datetime64[D]")
    truth_daily = _truth_daily_series(truth)

    # candidate alignments for the RAW store (lead values 1..46 days):
    #   'ending'   : 24 h mean ENDING at valid_time label (init+L) -> UTC day init+L-1 (offset -1)
    #   'starting' : 24 h mean STARTING at valid_time label      -> UTC day init+L   (offset  0)
    raw_candidates = {"ending": -1, "starting": 0}
    raw_rmse_all: dict[str, float] = {}
    raw_rmse_short: dict[str, float] = {}
    raw_per_lead: dict[str, dict[int, float]] = {}
    raw_n_pairs: dict[str, int] = {}
    for name, off in raw_candidates.items():
        overall, per_lead, n_pairs = _alignment_rmse(raw_mm, raw_init_dates, raw_leads, truth_daily, off)
        raw_rmse_all[name] = overall
        raw_per_lead[name] = per_lead
        raw_n_pairs[name] = n_pairs
        short = [v for lv, v in per_lead.items() if 1 <= lv <= 10]
        raw_rmse_short[name] = float(np.sqrt(np.mean(short))) if short else float("nan")
    evidence["raw_alignment_rmse_all_leads_K"] = raw_rmse_all
    evidence["raw_alignment_rmse_lead_days_1_10_K"] = raw_rmse_short
    evidence["raw_alignment_per_lead_day_rmse_K"] = {
        k: {str(lv): v for lv, v in d.items()} for k, d in raw_per_lead.items()
    }
    evidence["raw_alignment_n_pairs"] = raw_n_pairs

    # -- 3. daily store cross-check (lead values 0..45) ----------------------
    dly_gm = _germany_mean_member_series(daily)
    dly_mm = dly_gm.mean(axis=1)
    dly_init_dates = daily.time.values.astype("datetime64[D]")
    # under the raw<->daily shift hypothesis, daily lead L == raw lead L+1, so
    # 'ending' for the daily store means valid day = init + L (offset 0).
    dly_candidates = {"ending_shifted": 0, "starting_shifted": 1}
    dly_rmse_short: dict[str, float] = {}
    for name, off in dly_candidates.items():
        _, per_lead, _ = _alignment_rmse(dly_mm, dly_init_dates, dly_leads, truth_daily, off)
        short = [v for lv, v in per_lead.items() if 0 <= lv <= 9]
        dly_rmse_short[name] = float(np.sqrt(np.mean(short))) if short else float("nan")
    evidence["daily_alignment_rmse_lead_slots_0_9_K"] = dly_rmse_short

    # -- 4. the decision (loud) ----------------------------------------------
    decision_raw = pick_min_rmse_alignment(raw_rmse_short, margin=ALIGNMENT_MARGIN)
    offset = raw_candidates[decision_raw]
    decision = {
        "decided_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "chosen_store": "raw",
        "store_url": EXT_RAW_STORE,
        "lead_coordinate": {
            "name": "prediction_timedelta",
            "units": "days",
            "first": int(raw_leads[0]),
            "last": int(raw_leads[-1]),
        },
        "valid_day_convention": (
            f"lead L (days) covers the UTC calendar day init + (L{offset:+d}) — the native 24 h mean "
            f"{'ENDS at' if offset == -1 else 'STARTS at'} the store valid_time label init + L days "
            f"(candidate {decision_raw!r}, decided by RMSE vs ERA5 truth)"
        ),
        "valid_day_offset_days": int(offset),
        "alignment_margin_required": ALIGNMENT_MARGIN,
        "decided_by": "raw_alignment_rmse_lead_days_1_10_K (member-mean Germany-mean series vs ERA5 Germany-mean daily truth)",
        "evidence": evidence,
    }
    return decision


# --------------------------------------------------------------------------- #
# Report                                                                       #
# --------------------------------------------------------------------------- #


def build_report(decision: dict, planned: dict[str, int], actual_local_bytes: int, elapsed: dict[str, float]) -> str:
    ev = decision["evidence"]
    L: list[str] = []
    L.append("# T-007 protocol checks — IFS Extended Range valid-time convention (L-004 calibration)")
    L.append("")
    L.append(f"Generated: {decision['decided_at_utc']} by `{DOWNLOAD_SCRIPT}`. All evidence computed from the")
    L.append("STORED probe subsets (`data/raw/wb2_t007_protocol_probe/`, catalog-registered) — L-005 rule.")
    L.append("")
    L.append("## 1. Why this probe exists")
    L.append("")
    L.append("The WB2 `ifs_extended_range` stores embed undocumented protocol choices (L-004):")
    L.append("")
    L.append("- dimension order `(time, number, prediction_timedelta, latitude, longitude)` — latitude")
    L.append("  BEFORE longitude (ifs_ens: longitude before latitude);")
    L.append("- `prediction_timedelta` in **days** (ifs_ens: hours); leads 1..46 in the `raw` store vs")
    L.append("  0..45 in the `daily` store;")
    L.append("- float32 lat/lon coordinates (ifs_ens/ERA5: float64 with ~1e-14 noise — L-001: box")
    L.append("  slicing is positional on de-noised coordinates, `wfe/wb2_subset.py`);")
    L.append("- a 2D `valid_time` label = init + lead, but which UTC day the native 24 h mean covers")
    L.append("  (ending vs starting at the label) is not documented.")
    L.append("")
    L.append("## 2. Probe scope and transfer (pre-flight planned, exact from chunk listings)")
    L.append("")
    L.append("| dataset | planned transfer | download time |")
    L.append("|---|---|---|")
    for name, b in planned.items():
        L.append(f"| {name} | {b / 1e6:.1f} MB | {elapsed.get(name, float('nan')):.1f} s |")
    L.append(f"| **total** | **{sum(planned.values()) / 1e9:.3f} GB** | |")
    L.append("")
    L.append(f"Local probe stores: {actual_local_bytes / 1e6:.1f} MB (Germany box only — the global-chunk")
    L.append("geometry sets the TRANSFER cost, not the region size, L-005).")
    L.append("")
    L.append("## 3. Evidence")
    L.append("")
    L.append(f"- raw store leads: {ev['raw_store_leads_days'][0]}..{ev['raw_store_leads_days'][1]} days; "
             f"daily store leads: {ev['daily_store_leads_days'][0]}..{ev['daily_store_leads_days'][1]} days.")
    same = ev["raw_vs_daily_elementwise_max_abs_diff_K"] < 1e-6
    L.append(f"- raw vs daily store, element-wise on the box ({ev['raw_vs_daily_compared_lead_slots']} lead slots, "
             f"same init {PROBE_INIT_DATES_DAILY[0]}): max |diff| = "
             f"{ev['raw_vs_daily_elementwise_max_abs_diff_K']:.3e} K, mean |diff| = "
             f"{ev['raw_vs_daily_elementwise_mean_abs_diff_K']:.3e} K "
             f"→ {'IDENTICAL data, daily lead label = raw lead label − 1' if same else 'DIFFERENT data — stores are not interchangeable'}.")
    L.append("")
    L.append("RMSE of the member-mean Germany-mean series vs the ERA5 Germany-mean daily truth, per candidate")
    L.append("valid-day alignment (raw store, lead days 1–10 pooled — the short-lead discrimination window):")
    L.append("")
    L.append("| candidate | meaning | RMSE days 1–10 [K] | RMSE all leads [K] | n pairs |")
    L.append("|---|---|---|---|---|")
    meaning = {
        "ending": "24 h mean ENDS at valid_time label → UTC day init+L−1",
        "starting": "24 h mean STARTS at valid_time label → UTC day init+L",
    }
    for name in ("ending", "starting"):
        L.append(f"| {name} | {meaning[name]} | {ev['raw_alignment_rmse_lead_days_1_10_K'][name]:.4f} | "
                 f"{ev['raw_alignment_rmse_all_leads_K'][name]:.4f} | {ev['raw_alignment_n_pairs'][name]} |")
    L.append("")
    L.append("Per-lead-day RMSE (days 1–10), raw store:")
    L.append("")
    L.append("| lead day | ending [K] | starting [K] |")
    L.append("|---|---|---|")
    for lv in sorted(int(k) for k in ev["raw_alignment_per_lead_day_rmse_K"]["ending"]):
        e = ev["raw_alignment_per_lead_day_rmse_K"]["ending"].get(str(lv))
        s = ev["raw_alignment_per_lead_day_rmse_K"]["starting"].get(str(lv))
        L.append(f"| {lv} | {e if e is None else f'{e:.4f}'} | {s if s is None else f'{s:.4f}'} |")
    L.append("")
    L.append(f"Daily-store cross-check (lead slots 0–9): {ev['daily_alignment_rmse_lead_slots_0_9_K']}.")
    L.append("")
    L.append("## 4. Decision (loud, margin-enforced)")
    L.append("")
    L.append(f"- **chosen store:** `{decision['chosen_store']}` ({decision['store_url']})")
    L.append(f"- **lead coordinate:** {decision['lead_coordinate']}")
    L.append(f"- **valid-day convention:** {decision['valid_day_convention']}")
    L.append(f"- **valid_day_offset_days:** {decision['valid_day_offset_days']} (valid UTC day = init + lead + offset)")
    L.append(f"- decided by: {decision['decided_by']}; required margin {decision['alignment_margin_required']}")
    L.append("")
    L.append("The ENS side needs no probe: the ifs_ens store is the one already verified in T-003/T-004")
    L.append("(leads in hours, 6-hourly instantaneous, valid time = init + lead); its lead-day alignment is")
    L.append("re-verified empirically in the T-007 evaluation grid checks on the main data.")
    L.append("")
    return "\n".join(L)


# --------------------------------------------------------------------------- #
# Main: pre-flight (exact plan + budget guard) -> download -> analyze          #
# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="T-007 protocol probe (Ext valid-time convention calibration).")
    parser.add_argument("--force", action="store_true", help="re-download even when the fingerprint matches")
    parser.add_argument("--workers", type=int, default=16, help="parallel download threads (default 16)")
    parser.add_argument("--max-gb", type=float, default=PROBE_BUDGET_GB, help=f"probe transfer budget in GB (default {PROBE_BUDGET_GB})")
    args = parser.parse_args(argv)

    import gcsfs

    fs = gcsfs.GCSFileSystem(token="anon")
    probe_dir = paths.t007_protocol_probe_store

    # skip when the probe exists, is catalog-verified and a decision exists
    if not args.force and (probe_dir / "ext_raw.zarr").exists() and paths.t007_protocol_checks_json.exists():
        try:
            if get_entry(PROBE_DATASET).get("sha256") and verify_checksum(PROBE_DATASET):
                log(f"[skip] probe verified against the catalog and decision exists — nothing to do ({probe_dir})")
                return 0
        except CatalogError:
            pass

    t0 = time.time()
    log("[preflight] opening remote coordinates (metadata only) ...")
    raw_ds = open_remote(EXT_RAW_STORE)
    dly_ds = open_remote(EXT_DAILY_STORE)
    era_ds = open_remote(ERA5_STORE)

    raw_idx = time_positions(raw_ds, list(PROBE_INIT_DATES_RAW), label="ext raw")
    dly_idx = time_positions(dly_ds, list(PROBE_INIT_DATES_DAILY), label="ext daily")
    truth_start = int(time_positions(era_ds, [PROBE_TRUTH_WINDOW[0]], label="era5")[0])
    truth_end = int(time_positions(era_ds, [PROBE_TRUTH_WINDOW[1]], label="era5")[0])

    # chunk-geometry asserts (F4a hardening pattern) in ALL dims, per store
    raw_zarray = remote_zarray(fs, EXT_RAW_STORE, VARIABLE)
    raw_zattrs = remote_zattrs(fs, EXT_RAW_STORE, VARIABLE)
    dly_zarray = remote_zarray(fs, EXT_DAILY_STORE, VARIABLE)
    dly_zattrs = remote_zattrs(fs, EXT_DAILY_STORE, VARIABLE)
    era_zarray = remote_zarray(fs, ERA5_STORE, VARIABLE)
    era_zattrs = remote_zattrs(fs, ERA5_STORE, VARIABLE)
    assert_chunk_geometry(
        raw_zarray, raw_zattrs,
        expected_dims=("time", "number", "prediction_timedelta", "latitude", "longitude"),
        single_chunk_dims=("number", "latitude", "longitude"),
        unit_chunk_dims=("time",),
        label="ifs_ext raw store",
    )
    assert_chunk_geometry(
        dly_zarray, dly_zattrs,
        expected_dims=("time", "number", "prediction_timedelta", "latitude", "longitude"),
        single_chunk_dims=("number", "latitude", "longitude"),
        unit_chunk_dims=("time",),
        label="ifs_ext daily store",
    )
    assert_chunk_geometry(
        era_zarray, era_zattrs,
        expected_dims=("time", "longitude", "latitude"),
        single_chunk_dims=("longitude", "latitude"),
        label="ERA5 store",
    )
    log("[preflight] remote chunk geometry asserted in all dims (3 stores)")

    n_raw_lead_chunks = int(np.ceil(raw_ds.sizes["prediction_timedelta"] / int(raw_zarray["chunks"][2])))
    n_dly_lead_chunks = int(np.ceil(dly_ds.sizes["prediction_timedelta"] / int(dly_zarray["chunks"][2])))
    era_chunk_steps = int(era_zarray["chunks"][0])

    log("[preflight] listing remote chunk objects (metadata only) to plan the exact transfer ...")
    listings = {
        "ext_raw": list_chunk_sizes(fs, EXT_RAW_STORE, VARIABLE),
        "ext_daily": list_chunk_sizes(fs, EXT_DAILY_STORE, VARIABLE),
        "era5_truth": list_chunk_sizes(fs, ERA5_STORE, VARIABLE),
    }
    plans = {
        "ext_raw": plan_member_transfer_bytes(listings["ext_raw"], raw_idx, n_raw_lead_chunks),
        "ext_daily": plan_member_transfer_bytes(listings["ext_daily"], dly_idx, n_dly_lead_chunks),
        "era5_truth": plan_timechunk_transfer_bytes(listings["era5_truth"], truth_start, truth_end, era_chunk_steps),
    }
    log("[preflight] planned transfer (exact, sum of intersecting chunk object sizes):")
    for name, b in plans.items():
        log(f"  {name}: {b / 1e6:.1f} MB")
    total = check_transfer_budget(plans, int(args.max_gb * 1e9))  # raises BudgetExceededError = loud STOP
    log(f"[guard] planned total {total / 1e9:.3f} GB within probe budget {args.max_gb:.1f} GB — proceeding")

    # ---- downloads (staging + replace) --------------------------------------
    elapsed: dict[str, float] = {}
    probe_dir.mkdir(parents=True, exist_ok=True)
    jobs = [
        ("ext_raw", raw_ds, raw_idx, "member", raw_zarray),
        ("ext_daily", dly_ds, dly_idx, "member", dly_zarray),
        ("era5_truth", era_ds, None, "era5", era_zarray),
    ]
    for name, ds, idx, kind, zarray in jobs:
        final = probe_dir / f"{name}.zarr"
        staging = probe_dir / f".staging-{name}.zarr"
        if staging.exists():
            shutil.rmtree(staging)
        log(f"[download] {name}: partial read from {ds.attrs.get('wfe_source')}")
        t1 = time.time()
        try:
            if kind == "member":
                sub = canonical_member_subset(ds, idx, VARIABLE, label=name)
                chunks = {
                    "time": 1,
                    "number": int(sub.sizes["number"]),
                    "prediction_timedelta": int(zarray["chunks"][2]),
                    "latitude": int(sub.sizes["latitude"]),
                    "longitude": int(sub.sizes["longitude"]),
                }
            else:
                sub = canonical_era5_subset(ds, truth_start, truth_end, VARIABLE, label=name)
                chunks = {
                    "time": era_chunk_steps,
                    "latitude": int(sub.sizes["latitude"]),
                    "longitude": int(sub.sizes["longitude"]),
                }
            log(f"  subset: {dict(sub.sizes)} — writing to staging {staging}")
            write_store(sub, staging, args.workers, chunks)
            replace_with_staging(staging, final)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        elapsed[name] = time.time() - t1
        log(f"[download] {name}: done in {elapsed[name]:.1f}s — planned {plans[name] / 1e6:.1f} MB, "
            f"local store {local_size_bytes(final) / 1e6:.1f} MB")

    # ---- catalog registration (ADR-003 pattern) ------------------------------
    register_dataset(
        PROBE_DATASET,
        local_path=probe_dir,
        source=f"{EXT_RAW_STORE} ; {EXT_DAILY_STORE} ; {ERA5_STORE}",
        description=(
            "T-007 protocol probe: small WB2 subsets used to calibrate the undocumented IFS Extended Range "
            "valid-time convention empirically (L-004) BEFORE the main download. ext_raw.zarr: 2m_temperature, "
            f"inits {PROBE_INIT_DATES_RAW} (00 UTC), all 46 leads (days 1..46), 50 members, T-005 Germany box "
            f"(6x9). ext_daily.zarr: same from the daily store, init {PROBE_INIT_DATES_DAILY} (leads 0..45). "
            f"era5_truth.zarr: ERA5 2m_temperature 6-hourly {PROBE_TRUTH_WINDOW}, same box. Partial Zarr reads; "
            "global spatial chunks set the transfer cost (L-005). Canonical dim order, de-noised float64 "
            "coordinates (positional box slicing, L-001), full-grid-sliced cell-area weights attached (L-006)."
        ),
        download_script=DOWNLOAD_SCRIPT,
    )
    changed = refresh_checksum(PROBE_DATASET)
    entry = get_entry(PROBE_DATASET)
    log(f"[catalog] sha256={str(entry.get('sha256'))[:16]}… size={entry.get('size_bytes')} catalog-updated={changed}")
    resolve(PROBE_DATASET, verify=False)

    # ---- analysis + decision --------------------------------------------------
    log("[analyze] computing protocol evidence from the stored probe ...")
    decision = analyze_probe(probe_dir)
    decision["probe_planned_bytes"] = {k: int(v) for k, v in plans.items()}
    decision["probe_planned_total_bytes"] = int(sum(plans.values()))
    decision["probe_download_seconds"] = {k: round(v, 1) for k, v in elapsed.items()}
    decision["probe_local_bytes"] = int(local_size_bytes(probe_dir))
    decision["preflight_seconds"] = round(time.time() - t0, 1)

    paths.t007_protocol_checks_json.write_text(json.dumps(decision, indent=2, default=str), encoding="utf-8")
    report = build_report(decision, plans, decision["probe_local_bytes"], elapsed)
    paths.t007_protocol_checks_md.write_text(report, encoding="utf-8")
    log(f"[output] {paths.t007_protocol_checks_json}")
    log(f"[output] {paths.t007_protocol_checks_md}")
    log("")
    log("=== DECISION ===")
    log(f"chosen store: {decision['chosen_store']} ({decision['store_url']})")
    log(f"valid-day convention: {decision['valid_day_convention']}")
    log(f"valid_day_offset_days: {decision['valid_day_offset_days']}")
    log(f"evidence RMSE days 1-10: {decision['evidence']['raw_alignment_rmse_lead_days_1_10_K']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
