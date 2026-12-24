#!/usr/bin/env python3
"""T-007 main download: member-level IFS ENS + IFS Extended Range + ERA5 truth
for the Germany-mean Brier evaluation (WB2 partial Zarr reads, pre-flight
guarded, catalog-wired).

Scope (T-007, documented pre-flight decision — see
``output/reports/t007_preflight_plan.json``):

- **Init set**: all IFS Extended Range native inits (Mon + Thu, 00 UTC) from
  **2021-02-01 through 2021-04-15** (22 inits) — the T-005 example year 2021,
  window chosen from the STORED T-005 event data: 31 of the year's 37
  below-p10 days fall in Feb-May 2021 (the remaining 6 are in August, outside
  any affordable init window — recorded limitation). ENS is subset to the
  SAME init days (00 UTC) for a paired comparison.
- **Leads**: ENS lead days 1-15 (lead hours 0..354; the 8-lead chunk geometry
  means day 15 already touches the last lead chunk, so the full init is
  transferred — lead subsetting cannot reduce ENS transfer, L-005); Ext lead
  days 1-46 (all leads, incl. the 16-46 tail).
- **Truth**: ERA5 6-hourly over the full valid-time range of both models
  (computed from the protocol decision + the ENS lead-day convention).
- **Ext store/convention**: read from ``output/reports/t007_protocol_checks.json``
  (the L-004 empirical calibration of ``01_t007_protocol_probe.py``); this
  stage refuses to run without a decision (loud).

STRICT RULE (user, 2026-12-23), mechanical form: before any data bytes are
transferred, this stage lists the remote chunk objects (metadata only),
computes the EXACT planned transfer per dataset (``wfe/transfer_plan.py``)
and aborts with ``BudgetExceededError`` when the total exceeds ``--max-gb``
(default 10.0 GB). On abort: STOP and report to the Chief Architect — no data
was transferred, no workaround applied.

Stage logic (ADR-003): register/skip-if-verified, download to staging, move
into place, fingerprint -> catalog update only on change, resolve().

Run: uv run python pipeline/01_t007_download.py [--force] [--dataset NAME] [--workers N] [--max-gb 10.0]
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
from wfe.paths import ProjPaths
from wfe.transfer_plan import (
    assert_chunk_geometry,
    check_transfer_budget,
    list_chunk_sizes,
    n_chunk_blocks,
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

DOWNLOAD_SCRIPT = "pipeline/01_t007_download.py"

# --------------------------------------------------------------------------- #
# Scope constants (T-007)                                                      #
# --------------------------------------------------------------------------- #

VARIABLE = "2m_temperature"

IFS_ENS_STORE = (
    "gs://weatherbench2/datasets/ifs_ens/"
    "2018-2022-240x121_equiangular_with_poles_conservative.zarr"
)
ERA5_STORE = (
    "gs://weatherbench2/datasets/era5/"
    "1959-2023_01_10-6h-240x121_equiangular_with_poles_conservative.zarr"
)
KNOWN_EXT_STORES = {
    "raw": "gs://weatherbench2/datasets/ifs_extended_range/raw/ifs-ext-single-level-avg.zarr",
    "daily": "gs://weatherbench2/datasets/ifs_extended_range/daily/ifs-ext-full-single-level-avg.zarr",
}

# Init window (T-007 scope decision, see module docstring): all Ext-native
# inits (Mon/Thu 00 UTC) in this inclusive date range.
INIT_DATE_RANGE = ("2021-02-01", "2021-04-15")

# ENS lead days 1..15 (T-006/T-005 convention: lead day L = UTC day init+L-1,
# mean of the four synoptic steps {00,06,12,18} UTC = lead hours
# 24*(L-1)+{0,6,12,18}); Ext lead days 1..46 (all leads of the chosen store).
ENS_LEAD_DAYS = tuple(range(1, 16))
EXT_LEAD_DAYS = tuple(range(1, 47))

# Strict transfer envelope (user rule 2026-12-23): total planned transfer of
# this stage run must not exceed this; the pre-flight guard enforces it.
TOTAL_TRANSFER_BUDGET_GB = 10.0

ENS_DATASET = "wb2_ifs_ens_t2m_members_de_2021feb_apr"
EXT_DATASET = "wb2_ifs_ext_t2m_members_de_2021feb_apr"
TRUTH_DATASET = "wb2_era5_t2m_de_2021feb_may_truth"


def log(msg: str) -> None:
    print(msg, flush=True)


def load_protocol_decision() -> dict:
    """The L-004 protocol decision from the probe stage (loud if missing)."""
    p = paths.t007_protocol_checks_json
    if not p.exists():
        raise FileNotFoundError(
            f"protocol decision missing: {p} — run pipeline/01_t007_protocol_probe.py first (loud stop)"
        )
    decision = json.loads(p.read_text(encoding="utf-8"))
    store_key = decision.get("chosen_store")
    if store_key not in KNOWN_EXT_STORES:
        raise ValueError(f"decision chosen_store {store_key!r} not in known Ext stores {sorted(KNOWN_EXT_STORES)} (loud)")
    if decision.get("store_url") != KNOWN_EXT_STORES[store_key]:
        raise ValueError(f"decision store_url {decision.get('store_url')!r} != known URL for {store_key!r} (loud)")
    if not isinstance(decision.get("valid_day_offset_days"), int):
        raise ValueError(f"decision valid_day_offset_days missing/invalid: {decision.get('valid_day_offset_days')!r} (loud)")
    return decision


def ext_init_dates_in_range(ext_ds: xr.Dataset) -> np.ndarray:
    """All Ext-native init dates (00 UTC) within INIT_DATE_RANGE (inclusive)."""
    times = ext_ds.time.values.astype("datetime64[ns]")
    hours = (times.astype("datetime64[h]") - times.astype("datetime64[D]")).astype(int)
    if not (hours == 0).all():
        raise ValueError(f"Ext inits are not all at 00 UTC (hours {np.unique(hours)}) — loud stop")
    dates = times.astype("datetime64[D]")
    sel = (dates >= np.datetime64(INIT_DATE_RANGE[0])) & (dates <= np.datetime64(INIT_DATE_RANGE[1]))
    out = dates[sel]
    if out.size == 0:
        raise ValueError(f"no Ext inits within {INIT_DATE_RANGE} — loud stop")
    weekdays = set(d.astype(object).strftime("%a") for d in out)
    if not weekdays <= {"Mon", "Thu"}:
        raise ValueError(f"Ext inits in range are not Mon/Thu only: {weekdays} — loud stop")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="T-007 main download (pre-flight guarded, catalog-wired).")
    parser.add_argument("--force", action="store_true", help="re-download even when fingerprints match")
    parser.add_argument("--dataset", choices=[ENS_DATASET, EXT_DATASET, TRUTH_DATASET], default=None)
    parser.add_argument("--workers", type=int, default=16, help="parallel download threads (default 16)")
    parser.add_argument("--max-gb", type=float, default=TOTAL_TRANSFER_BUDGET_GB,
                        help=f"strict total transfer budget in GB (default {TOTAL_TRANSFER_BUDGET_GB})")
    args = parser.parse_args(argv)

    import gcsfs

    fs = gcsfs.GCSFileSystem(token="anon")
    decision = load_protocol_decision()
    ext_store = KNOWN_EXT_STORES[decision["chosen_store"]]
    ext_offset = int(decision["valid_day_offset_days"])
    log(f"[decision] Ext store: {decision['chosen_store']} ({ext_store})")
    log(f"[decision] valid-day convention: {decision['valid_day_convention']} (offset {ext_offset:+d} days)")

    specs = {
        ENS_DATASET: {"kind": "ens", "source": IFS_ENS_STORE, "local_path": paths.wb2_ifs_ens_members_de_store},
        EXT_DATASET: {"kind": "ext", "source": ext_store, "local_path": paths.wb2_ifs_ext_members_de_store},
        TRUTH_DATASET: {"kind": "truth", "source": ERA5_STORE, "local_path": paths.wb2_era5_truth_de_store},
    }

    t0 = time.time()
    log("[preflight] opening remote coordinates (metadata only) ...")
    ens_ds = open_remote(IFS_ENS_STORE)
    ext_ds = open_remote(ext_store)
    era_ds = open_remote(ERA5_STORE)

    # ---- init set: Ext-native inits in range, matched in ENS at 00 UTC ------
    init_dates = ext_init_dates_in_range(ext_ds)
    ext_idx = time_positions(ext_ds, [str(d) for d in init_dates], label="ext")
    ens_targets = [f"{d}T00:00" for d in init_dates]
    ens_idx = time_positions(ens_ds, ens_targets, label="ens")
    # verify the ENS positions really are 00 UTC on the init dates
    ens_times = ens_ds.time.values.astype("datetime64[ns]")[ens_idx]
    if not np.array_equal(ens_times.astype("datetime64[D]"), init_dates):
        raise ValueError("ENS init positions do not match the Ext init dates (loud)")
    ens_hours = (ens_times.astype("datetime64[h]") - ens_times.astype("datetime64[D]")).astype(int)
    if not (ens_hours == 0).all():
        raise ValueError(f"ENS inits not at 00 UTC: hours {np.unique(ens_hours)} (loud)")
    log(f"[preflight] {init_dates.size} common inits (Ext-native Mon/Thu 00 UTC) "
        f"{init_dates[0]} .. {init_dates[-1]}")

    # ---- lead geometry -------------------------------------------------------
    ens_lead_units = ens_ds.prediction_timedelta.attrs.get("units")
    if ens_lead_units != "hours":
        raise ValueError(f"ENS prediction_timedelta units {ens_lead_units!r} != 'hours' (loud)")
    ens_leads_h = ens_ds.prediction_timedelta.values.astype(np.int64)
    ext_lead_units = ext_ds.prediction_timedelta.attrs.get("units")
    if ext_lead_units != "days":
        raise ValueError(f"Ext prediction_timedelta units {ext_lead_units!r} != 'days' (loud)")
    ext_leads_d = ext_ds.prediction_timedelta.values.astype(np.int64)
    # ENS lead days 1..15 need lead hours 24*(L-1)+{0,6,12,18} <= 354 h
    max_ens_lead_h = 24 * (max(ENS_LEAD_DAYS) - 1) + 18
    if int(ens_leads_h.max()) < max_ens_lead_h:
        raise ValueError(f"ENS leads only reach {ens_leads_h.max()} h, need {max_ens_lead_h} h for day {max(ENS_LEAD_DAYS)} (loud)")
    if int(ext_leads_d.min()) != 1 or int(ext_leads_d.max()) != max(EXT_LEAD_DAYS):
        raise ValueError(f"Ext leads {ext_leads_d.min()}..{ext_leads_d.max()} != 1..{max(EXT_LEAD_DAYS)} (loud)")

    # ---- truth window from both models' valid-day ranges ---------------------
    first_init, last_init = init_dates[0], init_dates[-1]
    ens_valid_min = first_init + np.timedelta64(min(ENS_LEAD_DAYS) - 1, "D")
    ens_valid_max = last_init + np.timedelta64(max(ENS_LEAD_DAYS) - 1, "D")
    ext_valid_min = first_init + np.timedelta64(int(ext_leads_d.min()) + ext_offset, "D")
    ext_valid_max = last_init + np.timedelta64(int(ext_leads_d.max()) + ext_offset, "D")
    truth_start_day = min(ens_valid_min, ext_valid_min)
    truth_end_day = max(ens_valid_max, ext_valid_max)
    truth_window = (f"{truth_start_day}T00:00", f"{truth_end_day}T18:00")
    log(f"[preflight] valid days: ENS {ens_valid_min}..{ens_valid_max}, Ext {ext_valid_min}..{ext_valid_max} "
        f"(offset {ext_offset:+d}); truth window {truth_window}")

    truth_start = int(time_positions(era_ds, [truth_window[0]], label="era5")[0])
    truth_end = int(time_positions(era_ds, [truth_window[1]], label="era5")[0])

    # ---- chunk-geometry asserts (all dims, per store) ------------------------
    ens_zarray = remote_zarray(fs, IFS_ENS_STORE, VARIABLE)
    ens_zattrs = remote_zattrs(fs, IFS_ENS_STORE, VARIABLE)
    ext_zarray = remote_zarray(fs, ext_store, VARIABLE)
    ext_zattrs = remote_zattrs(fs, ext_store, VARIABLE)
    era_zarray = remote_zarray(fs, ERA5_STORE, VARIABLE)
    era_zattrs = remote_zattrs(fs, ERA5_STORE, VARIABLE)
    assert_chunk_geometry(
        ens_zarray, ens_zattrs,
        expected_dims=("time", "number", "prediction_timedelta", "longitude", "latitude"),
        single_chunk_dims=("number", "longitude", "latitude"),
        unit_chunk_dims=("time",),
        label="ifs_ens member store",
    )
    assert_chunk_geometry(
        ext_zarray, ext_zattrs,
        expected_dims=("time", "number", "prediction_timedelta", "latitude", "longitude"),
        single_chunk_dims=("number", "latitude", "longitude"),
        unit_chunk_dims=("time",),
        label="ifs_ext member store",
    )
    assert_chunk_geometry(
        era_zarray, era_zattrs,
        expected_dims=("time", "longitude", "latitude"),
        single_chunk_dims=("longitude", "latitude"),
        label="ERA5 store",
    )
    log("[preflight] remote chunk geometry asserted in all dims (3 stores)")

    ens_lead_chunks = n_chunk_blocks(int(ens_leads_h.size), int(ens_zarray["chunks"][2]))
    ext_lead_chunks = n_chunk_blocks(int(ext_leads_d.size), int(ext_zarray["chunks"][2]))
    era_chunk_steps = int(era_zarray["chunks"][0])
    # ENS lead days 1..15 touch lead indices 0..59 -> ALL ens_lead_chunks
    # (8-lead chunks; day 15 needs index 59 in the last chunk) — documented:
    # lead subsetting cannot reduce the ENS transfer (L-005).
    ens_needed_lead_idx_max = max_ens_lead_h // 6
    ens_chunks_needed = ens_needed_lead_idx_max // int(ens_zarray["chunks"][2]) + 1
    if ens_chunks_needed != ens_lead_chunks:
        log(f"[preflight] NOTE: ENS days 1-15 need {ens_chunks_needed} of {ens_lead_chunks} lead chunks")

    # ---- exact transfer plan + budget guard -----------------------------------
    names = [args.dataset] if args.dataset else list(specs)
    needed = []
    for n in names:
        spec = specs[n]
        final = Path(spec["local_path"])
        ok = False
        if not args.force and final.exists():
            try:
                ok = bool(get_entry(n).get("sha256")) and verify_checksum(n)
            except CatalogError:
                ok = False
        if ok:
            log(f"[skip] {n}: local data verified against the catalog — nothing to do")
            resolve(n, verify=False)
        else:
            needed.append(n)

    plans: dict[str, int] = {}
    if needed:
        log("[preflight] listing remote chunk objects (metadata only) to plan the exact transfer ...")
        listings: dict[str, dict[str, int]] = {}
        for n in needed:
            spec = specs[n]
            if spec["source"] not in listings:
                listings[spec["source"]] = list_chunk_sizes(fs, spec["source"], VARIABLE)
        for n in needed:
            spec = specs[n]
            listing = listings[spec["source"]]
            if spec["kind"] == "ens":
                plans[n] = plan_member_transfer_bytes(listing, ens_idx, ens_lead_chunks)
            elif spec["kind"] == "ext":
                plans[n] = plan_member_transfer_bytes(listing, ext_idx, ext_lead_chunks)
            else:
                plans[n] = plan_timechunk_transfer_bytes(listing, truth_start, truth_end, era_chunk_steps)
        log("[preflight] planned transfer (exact, sum of intersecting chunk object sizes):")
        for n, b in plans.items():
            log(f"  {n}: {b / 1e9:.3f} GB")
        total = check_transfer_budget(plans, int(args.max_gb * 1e9))  # raises BudgetExceededError = loud STOP
        log(f"[guard] planned total {total / 1e9:.3f} GB within budget {args.max_gb:.1f} GB — proceeding")

        # persist the pre-flight plan (documented before any download)
        plan_doc = {
            "written_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "stage": DOWNLOAD_SCRIPT,
            "budget_gb": args.max_gb,
            "planned_total_bytes": int(sum(plans.values())),
            "planned_bytes_per_dataset": {k: int(v) for k, v in plans.items()},
            "init_date_range": list(INIT_DATE_RANGE),
            "n_inits": int(init_dates.size),
            "init_dates": [str(d) for d in init_dates],
            "ens_lead_days": list(ENS_LEAD_DAYS),
            "ens_lead_hours_max_needed": int(max_ens_lead_h),
            "ens_lead_chunks_transferred": int(ens_lead_chunks),
            "ext_store": ext_store,
            "ext_lead_days": list(EXT_LEAD_DAYS),
            "ext_valid_day_offset_days": ext_offset,
            "truth_window": list(truth_window),
            "protocol_decision": {
                "chosen_store": decision["chosen_store"],
                "valid_day_convention": decision["valid_day_convention"],
                "decided_at_utc": decision.get("decided_at_utc"),
            },
            "scope_rationale": (
                "All Ext-native inits (Mon/Thu 00 UTC) 2021-02-01..2021-04-15 (22 inits), ENS matched to the "
                "same init days. Window chosen from the STORED T-005 event data: 31 of the example year 2021's "
                "37 below-p10 days fall in Feb-May 2021 (valid window Feb 1 - May 30/31 covers all of them; "
                "the remaining 6 are in August, outside any affordable init window). ENS lead days 1-15 "
                "(lead subsetting cannot reduce transfer: 8-lead chunks, day 15 touches the last chunk); "
                "Ext lead days 1-46 incl. the 16-46 tail. Pre-flight planned total must stay under the "
                "~10 GB envelope (strict rule, user 2026-12-23)."
            ),
        }
        paths.t007_preflight_plan_json.write_text(json.dumps(plan_doc, indent=2), encoding="utf-8")
        log(f"[preflight] plan written to {paths.t007_preflight_plan_json}")

        # ---- downloads ---------------------------------------------------------
        for n in needed:
            spec = specs[n]
            final = Path(spec["local_path"])
            staging = final.parent / f".staging-{final.name}"
            if staging.exists():
                shutil.rmtree(staging) if staging.is_dir() else staging.unlink()
            log(f"[download] {n}: partial read from {spec['source']}")
            t1 = time.time()
            try:
                if spec["kind"] == "ens":
                    sub = canonical_member_subset(ens_ds, ens_idx, VARIABLE, label=n)
                    chunks = {
                        "time": 1,
                        "number": int(sub.sizes["number"]),
                        "prediction_timedelta": int(ens_zarray["chunks"][2]),
                        "latitude": int(sub.sizes["latitude"]),
                        "longitude": int(sub.sizes["longitude"]),
                    }
                elif spec["kind"] == "ext":
                    sub = canonical_member_subset(ext_ds, ext_idx, VARIABLE, label=n)
                    chunks = {
                        "time": 1,
                        "number": int(sub.sizes["number"]),
                        "prediction_timedelta": int(ext_zarray["chunks"][2]),
                        "latitude": int(sub.sizes["latitude"]),
                        "longitude": int(sub.sizes["longitude"]),
                    }
                else:
                    sub = canonical_era5_subset(era_ds, truth_start, truth_end, VARIABLE, label=n)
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
                    shutil.rmtree(staging) if staging.is_dir() else staging.unlink()
            elapsed = time.time() - t1
            log(f"[download] {n}: done in {elapsed:.1f}s — planned {plans[n] / 1e9:.3f} GB, "
                f"local store {local_size_bytes(final) / 1e6:.1f} MB")
            # record post-download local state in the pre-flight plan document.
            # NOTE: this block records LOCAL store sizes and wall-clock timings
            # only — NOT measured transferred bytes (transfer = planned exactly
            # by chunk-exact construction, L-005).
            try:
                plan_doc = json.loads(paths.t007_preflight_plan_json.read_text(encoding="utf-8"))
                record = plan_doc.setdefault("post_download_record", {})
                record.setdefault("download_seconds_per_dataset", {})[n] = round(elapsed, 1)
                record.setdefault("local_bytes_per_dataset", {})[n] = int(local_size_bytes(final))
                record["completed_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                record["note"] = (
                    "NOT measured transferred bytes: transfer = planned exactly by chunk-exact construction "
                    "(L-005); this block records local store sizes and wall-clock timings only"
                )
                paths.t007_preflight_plan_json.write_text(json.dumps(plan_doc, indent=2), encoding="utf-8")
            except Exception as e:  # operational metadata only — never fail the stage on it
                log(f"[warn] could not update the plan JSON with the post-download record: {e}")

            # catalog registration (ADR-003): register + fingerprint + resolve
            register_dataset(
                n,
                local_path=final,
                source=spec["source"],
                description=_description(n, init_dates, truth_window, decision),
                download_script=DOWNLOAD_SCRIPT,
            )
            changed = refresh_checksum(n)
            entry = get_entry(n)
            log(f"[catalog] {n}: sha256={str(entry.get('sha256'))[:16]}… size={entry.get('size_bytes')} updated={changed}")
            resolve(n, verify=False)
    else:
        log("[preflight] all datasets verified against the catalog — nothing to download")

    log(f"[done] total stage time {time.time() - t0:.1f}s")
    return 0


def _description(name: str, init_dates: np.ndarray, truth_window: tuple[str, str], decision: dict) -> str:
    n = int(init_dates.size)
    rng = f"{init_dates[0]}..{init_dates[-1]}"
    if name == ENS_DATASET:
        return (
            f"IFS ENS T2M member-level forecasts (50 members, number 1..50), WB2 240x121 grid, T-005 Germany "
            f"box subset (6 lat x 9 lon, 48-55.5 N / 3-15 E). Subset: 2m_temperature, {n} common inits "
            f"{rng} (Ext-native Mon/Thu 00 UTC), all 61 lead times (0..360 h, 6-hourly instantaneous; "
            f"evaluation uses lead days 1-15). Partial Zarr read from the member store; global spatial "
            f"chunks ([1,50,8,240,121]) set the transfer cost (~235 MB/init, L-005). Canonical dim order, "
            f"de-noised float64 coordinates (positional box slicing, L-001), full-grid-sliced cell-area "
            f"weights attached (L-006)."
        )
    if name == EXT_DATASET:
        return (
            f"IFS Extended Range T2M member-level forecasts (50 members, number 1..50; native 24 h mean "
            f"product), WB2 240x121 grid, T-005 Germany box subset (6x9). Subset: 2m_temperature, {n} inits "
            f"{rng} (Mon/Thu 00 UTC), all 46 leads (days 1..46). Store and valid-day convention from the "
            f"T-007 protocol probe (L-004): {decision['valid_day_convention']}. Partial Zarr read; global "
            f"chunks ([1,50,23,121,240]) set the transfer cost (~140 MB/init). Canonical dim order "
            f"(remote has latitude/longitude swapped vs ifs_ens), de-noised coordinates, full-grid-sliced "
            f"weights attached."
        )
    return (
        f"ERA5 T2M truth for the T-007 evaluation: 6-hourly 2m_temperature {truth_window[0]}..{truth_window[1]} "
        f"(covers the valid-day range of both models incl. the Ext 46-day tail), T-005 Germany box subset "
        f"(6x9), same grid as the forecast subsets. Partial Zarr read; global chunks ([8,240,121]) set the "
        f"transfer cost. Canonical dim order (time, latitude, longitude), de-noised coordinates, "
        f"full-grid-sliced weights attached."
    )


if __name__ == "__main__":
    raise SystemExit(main())
