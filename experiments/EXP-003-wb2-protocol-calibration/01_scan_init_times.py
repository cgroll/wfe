"""EXP-003 step 01: scan candidate init-time ranges against the published reference curve.

Computes the per-init-time spatial MSE (WB2 latitude weights, WB2 regions with
publicly documented boxes) for all 730 inits of 2022 from the local catalog
datasets, then scores every contiguous init range [a..b] against the published
reference RMSE curve (max relative deviation over all leads x fingerprint
regions). Writes evidence to this experiment folder only.

Grid assertions run BEFORE any metric (L-001 rule) — same as the main stage.

Run: uv run python experiments/EXP-003-wb2-protocol-calibration/01_scan_init_times.py
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import xarray as xr

# experiments read wfe/ and data/ — make the project importable when run directly
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from wfe.catalog import resolve
from wfe.data_access import assert_grid, convert_prediction_timedelta, open_local
from wfe.regions import latitude_weights, wb2_regions
from wfe.wb2_metrics import build_region_averagers, compute_per_init_spatial_mse

EXP_DIR = Path(__file__).resolve().parent
OUT_DIR = EXP_DIR / "output"
OUT_DIR.mkdir(parents=True, exist_ok=True)

FORECAST_DATASET = "wb2_ifs_ens_t2m_2022"
TRUTH_DATASET = "wb2_era5_t2m_2022"
REFERENCE_DATASET = "wb2_ref_ens_mean_vs_era5_240x121_2022"
VARIABLE = "2m_temperature"

# fingerprint regions: publicly documented boxes only (+ land variants)
FINGERPRINT_BOXES = [
    "global",
    "tropics",
    "northern-hemisphere",
    "southern-hemisphere",
    "europe",
    "north-america",
    "arctic",
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reuse-per-init", action="store_true",
                        help="load the saved per_init_mse_fingerprint.nc instead of recomputing")
    args = parser.parse_args()

    t0 = time.time()
    fc_path = resolve(FORECAST_DATASET)
    truth_path = resolve(TRUTH_DATASET)
    ref_path = resolve(REFERENCE_DATASET)
    forecast = open_local(fc_path)
    truth = open_local(truth_path)
    reference = open_local(ref_path)

    # L-001: grid assertions before any metric
    report = assert_grid("forecast", forecast, "truth", truth, expect="same")
    print(f"[grid] forecast vs truth OK ({len(report.checks)} checks)")

    forecast = convert_prediction_timedelta(forecast)
    regions = wb2_regions(truth["land_sea_mask"], box_names=FINGERPRINT_BOXES)
    region_names = list(regions)
    print(f"[regions] fingerprint regions: {region_names}")

    per_init_path = OUT_DIR / "per_init_mse_fingerprint.nc"
    if args.reuse_per_init and per_init_path.exists():
        print(f"[metric] reusing saved {per_init_path}")
        saved = xr.open_dataset(per_init_path)
        region_names = [str(r) for r in saved["region"].values]

        class _R:
            pass

        per_init = _R()
        per_init.mse = saved["spatial_mse"].values
        per_init.available = saved["truth_available"].values
        per_init.init_times = saved["init_time"].values
        per_init.lead_hours = saved["lead_time"].values
        per_init.region_names = region_names
    else:
        averagers = build_region_averagers(regions, forecast.latitude.values, forecast.longitude.values)
        print(f"[metric] per-init spatial MSE over {forecast.sizes['time']} inits ...")
        t1 = time.time()
        per_init = compute_per_init_spatial_mse(
            forecast[VARIABLE], truth[VARIABLE], averagers,
            lead_time_dim="prediction_timedelta", init_time_dim="time", truth_time_dim="time",
        )
        print(f"[metric] done in {time.time() - t1:.1f}s; "
              f"unavailable init/lead pairs: {int((~per_init.available).sum())}")

        # save per-init output (experiment folder only)
        ds = xr.Dataset(
            {
                "spatial_mse": (("init_time", "lead_time", "region"), per_init.mse),
                "truth_available": (("init_time", "lead_time"), per_init.available),
            },
            coords={
                "init_time": per_init.init_times,
                "lead_time": per_init.lead_hours,
                "region": region_names,
            },
        )
        ds.to_netcdf(per_init_path)
        print(f"[output] {per_init_path}")

    # -------------------------------------------------------------- #
    # scan contiguous init ranges                                     #
    # -------------------------------------------------------------- #
    ref = reference["rmse.2m_temperature"]
    ref_regions = [str(r) for r in ref.region.values]
    ref_leads = np.asarray(ref["lead_time"].values, dtype="int64")
    lead_pos = {int(l): i for i, l in enumerate(ref_leads)}
    our_lead_pos = np.array([lead_pos[int(l)] for l in per_init.lead_hours])

    # target RMSE per (lead, fingerprint region) from the reference
    target_rmse = np.stack(
        [ref.values[ref_regions.index(r), our_lead_pos] for r in region_names], axis=1
    )  # (n_leads, n_regions)

    mse = per_init.mse  # (n_inits, n_leads, n_regions), NaN where truth unavailable
    n_inits = mse.shape[0]
    avail = per_init.available  # (n_inits, n_leads)

    # cumsum over inits (NaN -> 0) + available-pair counts, so range means are O(1)
    mse0 = np.where(np.isnan(mse), 0.0, mse)
    cnt = avail.astype("float64")[:, :, None] * np.ones((1, 1, mse.shape[2]))
    csum = np.concatenate([np.zeros((1, *mse0.shape[1:])), np.cumsum(mse0, axis=0)], axis=0)
    ccnt = np.concatenate([np.zeros((1, *cnt.shape[1:])), np.cumsum(cnt, axis=0)], axis=0)

    # score every contiguous range [a..b] (0-based inclusive): max over
    # leads x regions of |sqrt(mean_mse) - ref_rmse| / ref_rmse.
    # STRICT: a range with any unavailable init/lead pair scores inf (WB2's
    # exact-label truth selection would have failed on such a range).
    print(f"[scan] scoring all contiguous init ranges ({n_inits} inits) ...")
    t2 = time.time()
    a_idx, b_idx = np.triu_indices(n_inits, k=0)  # a <= b
    n_ranges = a_idx.size
    score = np.zeros(n_ranges)  # accumulated with np.maximum -> start at 0 (best)
    chunk = 50_000
    for r in range(mse.shape[2]):
        for lo in range(0, n_ranges, chunk):
            hi = min(lo + chunk, n_ranges)
            a, b = a_idx[lo:hi], b_idx[lo:hi]
            s = csum[b + 1, :, r] - csum[a, :, r]          # (m, n_leads)
            c = ccnt[b + 1, :, r] - ccnt[a, :, r]          # available pairs
            full = (b - a + 1)[:, None]                    # pairs in range
            with np.errstate(invalid="ignore", divide="ignore"):
                mean = s / np.maximum(c, 1)
                rel = np.abs(np.sqrt(mean) - target_rmse[:, r][None, :]) / target_rmse[:, r][None, :]
            rel = np.where(c >= full, rel, np.inf)         # strict: missing pairs -> inf
            score[lo:hi] = np.maximum(score[lo:hi], np.max(rel, axis=1))
    print(f"[scan] done in {time.time() - t2:.1f}s over {n_ranges} ranges")

    order = np.argsort(score)
    findings = []
    for k in order[:15]:
        a, b = int(a_idx[k]), int(b_idx[k])
        findings.append({
            "init_start": str(per_init.init_times[a]),
            "init_end": str(per_init.init_times[b]),
            "n_inits": b - a + 1,
            "max_rel_dev_rmse": float(score[k]),
        })

    def score_range(a: int, b: int) -> float:
        k = np.where((a_idx == a) & (b_idx == b))[0]
        return float(score[k[0]]) if k.size else float("nan")

    n_full_avail = int((avail.all(axis=1)).sum())

    # lenient variant: per-lead skipna mean over ALL 730 inits (only available
    # pairs) — what the curve would look like if late-Dec inits contributed
    # where their truth exists
    with np.errstate(invalid="ignore"):
        mean_lenient = np.nanmean(np.where(avail[:, :, None], mse, np.nan), axis=0)
        rel_lenient = np.abs(np.sqrt(mean_lenient) - target_rmse) / target_rmse
    lenient_all730 = float(np.nanmax(rel_lenient))

    # 00-UTC-only inits (every other init), strict within available pairs
    sub = np.arange(0, n_inits, 2)
    with np.errstate(invalid="ignore"):
        m00 = np.where(avail[sub][:, :, None], mse[sub], np.nan)
        mean00 = np.nanmean(m00, axis=0)
        rel00 = np.abs(np.sqrt(mean00) - target_rmse) / target_rmse
    utc00_only = float(np.nanmax(rel00))

    candidates = {
        "all_730_strict": score_range(0, n_inits - 1),
        "all_730_lenient_per_lead": lenient_all730,
        "first_720_fully_available_strict": score_range(0, n_full_avail - 1),
        "00utc_only_lenient": utc00_only,
    }

    result = {
        "fingerprint_regions": region_names,
        "n_inits": n_inits,
        "n_fully_available_inits": n_full_avail,
        "unavailable_pairs": int((~avail).sum()),
        "score_definition": "max over leads x fingerprint regions of |sqrt(mean MSE over range) - ref RMSE| / ref RMSE; strict ranges with unavailable pairs score inf",
        "best_ranges": findings,
        "candidate_scores_max_rel_dev_rmse": candidates,
        "elapsed_s": time.time() - t0,
    }
    (OUT_DIR / "init_range_scan.json").write_text(json.dumps(result, indent=2))

    lines = ["# EXP-003 step 01 — init-time range scan", ""]
    lines.append(f"Fingerprint regions: {region_names}")
    lines.append(f"Inits: {n_inits} (2022, 00+12 UTC); fully available: {n_full_avail}; "
                 f"unavailable init/lead pairs: {int((~avail).sum())}")
    lines.append("")
    lines.append("Score = max relative RMSE deviation vs the published reference over all "
                 "61 leads x fingerprint regions (strict: ranges with unavailable init/lead "
                 "pairs score inf).")
    lines.append("")
    lines.append("## Best contiguous init ranges")
    lines.append("")
    lines.append("| init start | init end | n inits | max rel dev (RMSE) |")
    lines.append("|---|---|---|---|")
    for f in findings:
        lines.append(f"| {f['init_start']} | {f['init_end']} | {f['n_inits']} | "
                     f"{f['max_rel_dev_rmse']:.3e} |")
    lines.append("")
    lines.append("## Candidate ranges of interest")
    lines.append("")
    for k, v in candidates.items():
        lines.append(f"- {k}: max rel dev (RMSE) = {v:.3e}")
    lines.append("")
    (OUT_DIR / "init_range_scan.md").write_text("\n".join(lines))
    print("\n".join(lines))
    print(f"\n[output] {OUT_DIR / 'init_range_scan.json'} and .md")
    print(f"total elapsed: {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
