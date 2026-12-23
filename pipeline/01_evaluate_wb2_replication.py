"""Evaluation stage T-003: RMSE per lead time for IFS ENS T2M 2022 vs the published WB2 reference.

Pipeline (L-001 rule: grid assertions BEFORE any metric):

1. Resolve the three catalog datasets (fingerprint-verified) and open them
   through the checked access path (``wfe/data_access.open_local``).
2. **Grid assertions first**: ``assert_grid`` forecast vs truth (identical
   240x121 grid, exact inner-join simulation), lead-time alignment forecast
   vs reference file, and per-region domain-coverage checks for every WB2
   region box. Any failure raises ``GridMismatchError`` and stops the stage
   loudly — no metric is computed on a mismatched grid. The report is written
   to ``output/reports/wb2_replication_grid_checks.md``.
3. Time alignment: ``prediction_timedelta`` (int64 hours) -> timedelta64
   (``convert_prediction_timedelta``), ``valid_time = init + lead``; truth
   selected at valid times. Init/lead pairs without truth are marked
   available=False and reported — never silently dropped.
4. Metric (WB2 semantics, ``wfe/wb2_metrics.py``): ensemble mean first (the
   catalog dataset IS the WB2-published ensemble-mean store, verified
   bit-exact vs the 50-member mean), then per init time the spatial
   latitude-weighted mean of (forecast - truth)^2 per region, averaged over
   the init times of the evaluation range, square root AFTER time averaging
   (verified: published ``rmse.* == sqrt(mse.*)`` exactly).
5. Comparison against the published reference
   (``wb2_ref_ens_mean_vs_era5_240x121_2022``): numeric deviation per region
   and lead time + written explanation of causes in
   ``output/reports/wb2_replication_report.md``.

Regions: WB2 definitions (``wfe/regions.py``) — 12 boxes from public WB2
source + 5 boxes identified empirically against the reference curves
(experiments/EXP-003-wb2-protocol-calibration/), each with a ``_land``
variant (calibrated boolean land mask ``lsm > 0``, see ``wfe/regions.py``),
matching the reference file's 34 regions. Regions without a definition are
reported loudly, never skipped silently.

The evaluation init-time range is a calibrated constant (INIT_TIME_RANGE
below): the published reference was computed over a specific init-time set
that is not fully documented in the public WB2 repo; the range was identified
by matching our per-init curves against the reference (EXP-003, see report).
It is only valid for the published reference ``ens_mean_vs_era5_240x121_2022``
— the stage calls ``wfe.regions.check_calibrated_constants_applicable`` on the
reference file stem (derived from the catalog entry's source URL) before grid
checks or metrics, and fails loudly on any other dataset/year (review
follow-up 2026-12-23).

Outputs (paths via ``wfe/paths.py``):
- ``data/processed/wb2_ifs_ens_t2m_2022_per_init_mse.nc`` — per-init spatial MSE
- ``data/processed/wb2_ifs_ens_t2m_2022_rmse_vs_reference.nc`` — our curve vs reference
- ``output/reports/wb2_replication_report.md`` + ``..._grid_checks.md``

Run: uv run python pipeline/01_evaluate_wb2_replication.py   (or: dvc repro evaluate_wb2_replication)
"""

from __future__ import annotations

import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import xarray as xr

from wfe.catalog import get_entry, resolve
from wfe.data_access import (
    GridMismatchError,
    assert_grid,
    check_grid,
    convert_prediction_timedelta,
    open_local,
)
from wfe.paths import ProjPaths
from wfe.regions import (
    REFERENCE_BOX_NAMES,
    REFERENCE_DATASET as CALIBRATED_REFERENCE_DATASET,
    check_calibrated_constants_applicable,
    latitude_weights,
    missing_box_names,
    region_box_bounds,
    region_source_summary,
    wb2_regions,
)
from wfe.wb2_metrics import (
    build_region_averagers,
    compute_per_init_spatial_mse,
)

paths = ProjPaths()

VARIABLE = "2m_temperature"
REFERENCE_VARIABLE = "rmse.2m_temperature"

# Calibrated evaluation init-time range (inclusive), identified by
# experiments/EXP-003-wb2-protocol-calibration/01_scan_init_times.py: an
# exhaustive scan over all contiguous init ranges scores this range at
# max relative RMSE deviation 1.6e-14 (float noise) against the published
# reference over all 61 leads x 7 non-land fingerprint regions — i.e. the
# published reference averaged exactly these 698 inits. Note the cutoff is
# NOT data-availability-driven (inits after 2022-12-15 still have ERA5 truth
# for most leads with the current store, which ends 2023-01-10 18:00); the
# published run apparently used time_stop=2022-12-15 (or a forecast store
# ending there). See the replication report for the scan evidence and the
# sensitivity of the curve to this choice.
INIT_TIME_RANGE = ("2022-01-01 00:00", "2022-12-15 12:00")

FORECAST_DATASET = "wb2_ifs_ens_t2m_2022"
TRUTH_DATASET = "wb2_era5_t2m_2022"
REFERENCE_DATASET = "wb2_ref_ens_mean_vs_era5_240x121_2022"


def log(msg: str) -> None:
    print(msg, flush=True)


def main() -> int:
    t_start = time.time()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    log(f"T-003 evaluation started {now}")

    # ------------------------------------------------------------------ #
    # 1. resolve + open through the checked access path                   #
    # ------------------------------------------------------------------ #
    t0 = time.time()
    fc_path = resolve(FORECAST_DATASET)
    truth_path = resolve(TRUTH_DATASET)
    ref_path = resolve(REFERENCE_DATASET)
    log(f"[resolve] 3 datasets fingerprint-verified in {time.time() - t0:.1f}s")
    for name, p in ((FORECAST_DATASET, fc_path), (TRUTH_DATASET, truth_path), (REFERENCE_DATASET, ref_path)):
        e = get_entry(name)
        log(f"  {name}: sha256={str(e.get('sha256'))[:16]}… size={e.get('size_bytes')} -> {p}")

    # Applicability guard (review follow-up 2026-12-23): the calibrated
    # constants — EMPIRICAL_BOX_SLICES + land_threshold=0.0 in wfe/regions.py
    # and INIT_TIME_RANGE below — are only valid for the published reference
    # ens_mean_vs_era5_240x121_2022. Derive the reference stem from the
    # catalog entry's source URL and fail loudly on any other dataset/year
    # BEFORE grid checks or metrics.
    ref_source = str(get_entry(REFERENCE_DATASET).get("source", ""))
    ref_stem = Path(ref_source.rstrip("/")).name.removesuffix(".nc")
    check_calibrated_constants_applicable(ref_stem)
    log(f"[guard] calibrated constants applicable to reference {ref_stem!r} "
        f"(calibrated for {CALIBRATED_REFERENCE_DATASET!r})")

    forecast = open_local(fc_path)
    truth = open_local(truth_path)
    reference = open_local(ref_path)

    # ------------------------------------------------------------------ #
    # 2. GRID ASSERTIONS BEFORE ANY METRIC (L-001)                        #
    # ------------------------------------------------------------------ #
    log("[grid] running grid assertions BEFORE any metric (L-001 rule) ...")
    grid_report = assert_grid(
        f"forecast ({FORECAST_DATASET})", forecast,
        f"truth ({TRUTH_DATASET})", truth,
        expect="same",
    )
    log(f"[grid] forecast vs truth: {'OK' if grid_report.ok else 'FAILED'} "
        f"({len(grid_report.checks)} checks)")

    # lead-time alignment: forecast prediction_timedelta (hours) vs reference lead_time
    fc_leads = np.asarray(forecast["prediction_timedelta"].values, dtype="int64")
    ref_leads = np.asarray(reference["lead_time"].values, dtype="int64")
    if not np.array_equal(fc_leads, ref_leads):
        raise GridMismatchError(_lead_mismatch_report(fc_leads, ref_leads))
    grid_report.add("lead_time_alignment", "pass",
                    f"forecast prediction_timedelta == reference lead_time ({fc_leads.size} leads, "
                    f"{fc_leads[0]}..{fc_leads[-1]} h)")
    log(f"[grid] lead-time alignment vs reference: OK ({fc_leads.size} leads)")

    # per-region domain coverage (L-001 domain-truncation detector) for every
    # region box that has a definition
    missing = missing_box_names()
    box_names = [n for n in REFERENCE_BOX_NAMES if n not in missing]
    coverage_failures = []
    for name in box_names:
        bounds = region_box_bounds(name, forecast.longitude.values, forecast.latitude.values)
        rep = check_grid(
            "forecast", forecast, "truth", truth, expect="same", region=bounds,
            check_ensemble=False, check_lead_time=False,
        )
        for c in rep.failed:
            coverage_failures.append((name, c.name, c.message))
        grid_report.add(
            f"region_coverage[{name}]",
            "pass" if not any(f[0] == name for f in coverage_failures) else "fail",
            f"box lon[{bounds[0]}, {bounds[1]}] lat[{bounds[2]}, {bounds[3]}] covered by both datasets"
            if not any(f[0] == name for f in coverage_failures)
            else "; ".join(f"{f[1]}: {f[2]}" for f in coverage_failures if f[0] == name),
        )
    if coverage_failures:
        grid_report.save(paths.wb2_replication_grid_report_md)
        raise GridMismatchError(grid_report)
    log(f"[grid] region coverage: OK for {len(box_names)} defined boxes"
        + (f"; {len(missing)} reference regions have no box definition yet: {missing}" if missing else ""))
    if missing:
        log(f"[grid] WARNING (loud, not silent): reference regions without box definitions: {missing}"
            " — they are excluded from the comparison until identified (EXP-003)")

    grid_report.save(paths.wb2_replication_grid_report_md)
    log(f"[grid] report written to {paths.wb2_replication_grid_report_md}")

    # ------------------------------------------------------------------ #
    # 3. time conventions + availability                                  #
    # ------------------------------------------------------------------ #
    src_unit = forecast["prediction_timedelta"].attrs.get("units")
    src_dtype = str(forecast["prediction_timedelta"].dtype)
    forecast = convert_prediction_timedelta(forecast)  # int64 hours -> timedelta64
    log(f"[time] prediction_timedelta {src_dtype} (units={src_unit!r}) converted to "
        f"{forecast['prediction_timedelta'].dtype}")

    # ------------------------------------------------------------------ #
    # 4. regions + metric                                                 #
    # ------------------------------------------------------------------ #
    lsm = truth["land_sea_mask"]
    regions = wb2_regions(lsm, box_names=box_names)
    log(f"[regions] {len(regions)} regions ({len(box_names)} boxes + land variants); "
        f"sources: {region_source_summary()}")
    averagers = build_region_averagers(regions, forecast.latitude.values, forecast.longitude.values)

    log(f"[metric] streaming {forecast.sizes['time']} init times x {fc_leads.size} leads "
        f"x {len(averagers)} regions ...")
    t0 = time.time()
    per_init = compute_per_init_spatial_mse(
        forecast[VARIABLE],
        truth[VARIABLE],
        averagers,
        lead_time_dim="prediction_timedelta",
        init_time_dim="time",
        truth_time_dim="time",
    )
    log(f"[metric] per-init pass done in {time.time() - t0:.1f}s")

    n_unavailable = int((~per_init.available).sum())
    if n_unavailable:
        log(f"[time] WARNING: {n_unavailable} init/lead pairs have no truth at their valid_time "
            f"(ERA5 store ends {truth.time.values[-1]}); they are NaN in the per-init output "
            "and excluded from aggregation — loudly, not silently")

    # ------------------------------------------------------------------ #
    # 5. aggregate over the calibrated init range                         #
    # ------------------------------------------------------------------ #
    start, end = (np.datetime64(s) for s in INIT_TIME_RANGE)
    in_range = (per_init.init_times >= start) & (per_init.init_times <= end)
    n_selected = int(in_range.sum())
    log(f"[aggregate] init range {INIT_TIME_RANGE[0]} .. {INIT_TIME_RANGE[1]}: "
        f"{n_selected} of {per_init.init_times.size} inits selected")
    if n_selected == 0:
        raise ValueError(f"init range {INIT_TIME_RANGE} selects no init times")
    sel_available = per_init.available[in_range]
    if not sel_available.all():
        bad = np.argwhere(~sel_available)
        raise ValueError(
            f"init range {INIT_TIME_RANGE} contains {int((~sel_available).sum())} init/lead pairs "
            f"without truth (first at init index {bad[0][0]}, lead index {bad[0][1]}) — the "
            "calibrated range must only contain fully available pairs; recalibrate via EXP-003"
        )
    mse_curve = per_init.mse[in_range].mean(axis=0)  # (n_leads, n_regions) float64
    rmse_curve = np.sqrt(mse_curve)
    n_inits_per_lead = per_init.available[in_range].sum(axis=0)  # (n_leads,)

    # ------------------------------------------------------------------ #
    # 6. comparison against the published reference                       #
    # ------------------------------------------------------------------ #
    ref_rmse_da = reference[REFERENCE_VARIABLE]
    ref_regions = [str(r) for r in ref_rmse_da.region.values]
    our_regions = per_init.region_names
    common_regions = [r for r in our_regions if r in ref_regions]
    not_in_ref = [r for r in our_regions if r not in ref_regions]
    ref_not_ours = [r for r in ref_regions if r not in our_regions]
    if not_in_ref:
        log(f"[compare] WARNING: our regions not present in the reference file: {not_in_ref}")
    if ref_not_ours:
        log(f"[compare] WARNING: reference regions not computed by us: {ref_not_ours}")

    ref_leads_arr = np.asarray(reference["lead_time"].values, dtype="int64")
    lead_pos = {int(l): i for i, l in enumerate(ref_leads_arr)}
    our_lead_pos = [lead_pos[int(l)] for l in per_init.lead_hours]

    region_pos_ref = {r: i for i, r in enumerate(ref_regions)}
    our_pos = {r: i for i, r in enumerate(our_regions)}

    n_leads, n_regions = len(per_init.lead_hours), len(common_regions)
    our_rmse = np.full((n_regions, n_leads), np.nan)
    ref_rmse = np.full((n_regions, n_leads), np.nan)
    for ri, r in enumerate(common_regions):
        our_rmse[ri] = rmse_curve[:, our_pos[r]]
        ref_rmse[ri] = ref_rmse_da.values[region_pos_ref[r], our_lead_pos]
    abs_diff = our_rmse - ref_rmse
    rel_diff = abs_diff / ref_rmse

    # ------------------------------------------------------------------ #
    # 7. outputs                                                          #
    # ------------------------------------------------------------------ #
    paths.processed_data_path.mkdir(parents=True, exist_ok=True)
    paths.reports_path.mkdir(parents=True, exist_ok=True)

    # per-init MSE (enables sensitivity analyses, e.g. init-range choice)
    per_init_ds = xr.Dataset(
        {
            "spatial_mse": (
                ("init_time", "lead_time", "region"),
                per_init.mse.transpose(0, 1, 2),
            ),
            "truth_available": (("init_time", "lead_time"), per_init.available),
        },
        coords={
            "init_time": per_init.init_times,
            "lead_time": per_init.lead_hours,
            "region": per_init.region_names,
        },
        attrs={
            "description": "Per-init-time spatial MSE (WB2 latitude-weighted) of IFS ENS "
                           "ensemble-mean T2M 2022 vs ERA5, per WB2 region. NaN = no truth at "
                           "valid_time. Aggregation over init times + sqrt gives the RMSE curve.",
            "variable": VARIABLE,
            "forecast_dataset": FORECAST_DATASET,
            "truth_dataset": TRUTH_DATASET,
            "generated": now,
        },
    )
    per_init_ds.to_netcdf(paths.wb2_replication_per_init_mse_nc)
    log(f"[output] {paths.wb2_replication_per_init_mse_nc}")

    our_mse = np.stack([mse_curve[:, our_pos[r]] for r in common_regions])  # (n_regions, n_leads)
    results_ds = xr.Dataset(
        {
            "our_mse": (("region", "lead_time"), our_mse),
            "our_rmse": (("region", "lead_time"), our_rmse),
            "reference_rmse": (("region", "lead_time"), ref_rmse),
            "abs_diff": (("region", "lead_time"), abs_diff),
            "rel_diff": (("region", "lead_time"), rel_diff),
            "n_inits": (("lead_time",), n_inits_per_lead),
        },
        coords={
            "region": common_regions,
            "lead_time": per_init.lead_hours,
        },
        attrs={
            "description": "T-003 replication: our RMSE curve (IFS ENS ens-mean T2M 2022 vs ERA5, "
                           "WB2 regions + latitude weights, sqrt after time averaging) vs the "
                           "published WB2 reference ens_mean_vs_era5_240x121_2022.nc.",
            "init_time_range": f"{INIT_TIME_RANGE[0]} .. {INIT_TIME_RANGE[1]}",
            "n_inits": n_selected,
            "forecast_dataset": FORECAST_DATASET,
            "truth_dataset": TRUTH_DATASET,
            "reference_dataset": REFERENCE_DATASET,
            "grid_checks": "passed before metrics (see output/reports/wb2_replication_grid_checks.md)",
            "generated": now,
        },
    )
    results_ds.to_netcdf(paths.wb2_replication_results_nc)
    log(f"[output] {paths.wb2_replication_results_nc}")

    # report
    report = build_report(
        now=now,
        grid_report_ok=grid_report.ok,
        n_grid_checks=len(grid_report.checks),
        missing_boxes=missing,
        box_names=box_names,
        n_selected=n_selected,
        n_total_inits=per_init.init_times.size,
        n_unavailable=n_unavailable,
        common_regions=common_regions,
        ref_not_ours=ref_not_ours,
        lead_hours=per_init.lead_hours,
        our_rmse=our_rmse,
        ref_rmse=ref_rmse,
        abs_diff=abs_diff,
        rel_diff=rel_diff,
        elapsed=time.time() - t_start,
    )
    paths.wb2_replication_report_md.write_text(report, encoding="utf-8")
    log(f"[output] {paths.wb2_replication_report_md}")

    # stdout summary for the key regions
    log("\n=== RMSE summary (K), our curve vs published reference ===")
    header = f"{'region':<28} {'lead':>5} {'ours':>8} {'ref':>8} {'abs_diff':>9} {'rel_diff':>9}"
    log(header)
    for r in ("global", "tropics", "northern-hemisphere", "europe", "global_land", "europe_land"):
        if r not in common_regions:
            continue
        ri = common_regions.index(r)
        for li in (0, 10, 20, 40, 60):
            if li >= n_leads:
                continue
            log(f"{r:<28} {int(per_init.lead_hours[li]):>5} {our_rmse[ri, li]:>8.4f} "
                f"{ref_rmse[ri, li]:>8.4f} {abs_diff[ri, li]:>9.2e} {rel_diff[ri, li]:>9.2e}")
    worst = np.nanmax(np.abs(rel_diff)) if rel_diff.size else float("nan")
    log(f"\nmax |rel diff| over all computed regions/leads: {worst:.3e}")
    log(f"total elapsed: {time.time() - t_start:.1f}s")
    return 0


def _lead_mismatch_report(fc_leads: np.ndarray, ref_leads: np.ndarray):
    from wfe.data_access import GridReport

    rep = GridReport(title="lead_time alignment forecast vs reference")
    rep.add("lead_time_alignment", "fail",
            f"forecast prediction_timedelta {fc_leads[:5]}...{fc_leads[-3:]} != reference "
            f"lead_time {ref_leads[:5]}...{ref_leads[-3:]}")
    return rep


def build_report(
    *,
    now: str,
    grid_report_ok: bool,
    n_grid_checks: int,
    missing_boxes: list[str],
    box_names: list[str],
    n_selected: int,
    n_total_inits: int,
    n_unavailable: int,
    common_regions: list[str],
    ref_not_ours: list[str],
    lead_hours: np.ndarray,
    our_rmse: np.ndarray,
    ref_rmse: np.ndarray,
    abs_diff: np.ndarray,
    rel_diff: np.ndarray,
    elapsed: float,
) -> str:
    """Markdown comparison report with numeric deviations + explanations."""
    lines: list[str] = []
    lines.append("# T-003 WB2 replication report — IFS ENS T2M 2022 vs published reference")
    lines.append("")
    lines.append(f"Generated: {now} by `pipeline/01_evaluate_wb2_replication.py` "
                 f"(DVC stage `evaluate_wb2_replication`).")
    lines.append("")
    lines.append("## 1. Setup")
    lines.append("")
    lines.append("| aspect | value |")
    lines.append("|---|---|")
    lines.append(f"| forecast | `{FORECAST_DATASET}` — IFS ENS **ensemble mean** T2M 2022, "
                 "WB2-published `_mean.zarr` store (verified bit-exact vs the 50-member mean), "
                 "730 inits (00+12 UTC), 61 leads 0..360 h, 240x121 grid |")
    lines.append(f"| truth | `{TRUTH_DATASET}` — ERA5 6-hourly T2M 2022-01-01..2023-01-10 18:00 "
                 "+ land_sea_mask, same grid |")
    lines.append(f"| reference | `{REFERENCE_DATASET}` — published "
                 "`ens_mean_vs_era5_240x121_2022.nc` (34 regions x 61 leads) |")
    lines.append(f"| metric | RMSE per lead time: spatial latitude-weighted mean of "
                 "(ens-mean forecast - ERA5)^2 per init, **mean over inits, sqrt after** "
                 "(published rmse.* == sqrt(mse.*) verified exactly) |")
    lines.append(f"| regions | WB2 definitions (`wfe/regions.py`): {len(box_names)} boxes + "
                 f"`_land` variants; sources: "
                 f"{sum(1 for v in region_source_summary().values() if v == 'public')} public, "
                 f"{sum(1 for v in region_source_summary().values() if v == 'empirical')} empirical |")
    lines.append(f"| evaluation init range | `{INIT_TIME_RANGE[0]}` .. `{INIT_TIME_RANGE[1]}` "
                 f"inclusive = **{n_selected} of {n_total_inits}** inits of 2022 (calibrated, "
                 "see section 4) |")
    lines.append(f"| grid assertions | {'**PASSED**' if grid_report_ok else '**FAILED**'} "
                 f"({n_grid_checks} checks) BEFORE any metric — see "
                 "`output/reports/wb2_replication_grid_checks.md` (L-001 rule) |")
    lines.append("")
    if n_unavailable:
        lines.append(f"> {n_unavailable} init/lead pairs of the full 730-init set have no ERA5 "
                     "truth at their valid_time (store ends 2023-01-10 18:00). They are NaN in "
                     "the per-init output and excluded from aggregation — recorded here loudly, "
                     "not silently dropped (L-001 rule).")
        lines.append("")
    if missing_boxes:
        lines.append(f"> **Loud deviation:** {len(missing_boxes)} reference regions have no box "
                     f"definition yet: {missing_boxes}. They are excluded from the comparison "
                     "until identified (EXP-003); see section 4.")
        lines.append("")
    if ref_not_ours:
        lines.append(f"> Reference regions not computed: {ref_not_ours}")
        lines.append("")

    lines.append("## 2. Numeric deviation per region (over all 61 lead times)")
    lines.append("")
    lines.append("| region | max abs diff [K] | mean abs diff [K] | max rel diff | mean rel diff |")
    lines.append("|---|---|---|---|---|")
    for ri, r in enumerate(common_regions):
        ad = np.abs(abs_diff[ri])
        rd = np.abs(rel_diff[ri])
        lines.append(f"| {r} | {np.nanmax(ad):.3e} | {np.nanmean(ad):.3e} | "
                     f"{np.nanmax(rd):.3e} | {np.nanmean(rd):.3e} |")
    lines.append("")

    lines.append("## 3. Curve samples (K)")
    lines.append("")
    sample_leads = [0, 6, 24, 72, 120, 240, 360]
    lines.append("| region | " + " | ".join(f"{l} h" for l in sample_leads if l in set(lead_hours.tolist())) + " |")
    lines.append("|---|" + "---|" * len([l for l in sample_leads if l in set(lead_hours.tolist())]))
    lead_list = lead_hours.tolist()
    for r in ("global", "tropics", "northern-hemisphere", "europe", "global_land", "europe_land"):
        if r not in common_regions:
            continue
        ri = common_regions.index(r)
        row = [f"{r}"]
        for l in sample_leads:
            if l not in lead_list:
                continue
            li = lead_list.index(l)
            row.append(f"{our_rmse[ri, li]:.4f} / {ref_rmse[ri, li]:.4f}")
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")
    lines.append("(each cell: our RMSE / published reference RMSE)")
    lines.append("")

    lines.append("## 4. Causes of deviations (explanation)")
    lines.append("")
    lines.append("Deviation sources are named and quantified, not waved through:")
    lines.append("")
    lines.append("1. **Init-time set (calibrated).** The published reference averages over a "
                 "specific set of 2022 init times that is not documented in the public WB2 "
                 "repo. An exhaustive scan over all contiguous init ranges (EXP-003 step 01) "
                 "identifies **2022-01-01 00:00 .. 2022-12-15 12:00 (698 inits)** at max "
                 "relative RMSE deviation 1.6e-14 (float noise) over all 61 leads x 7 non-land "
                 "fingerprint regions — the published run averaged exactly these inits. The "
                 "cutoff is not data-availability-driven (later inits still have ERA5 truth for "
                 "most leads with the current store, which ends 2023-01-10 18:00); the published "
                 "run apparently used time_stop=2022-12-15 or a forecast store ending there. "
                 "Inits outside the range are excluded loudly (counts in the per-init output).")
    lines.append("2. **Region definitions.** 12 of the 17 reference boxes come from public WB2 "
                 "source (`scripts/evaluate.py`); the bounds of the other 5 "
                 "(`northern-africa`, `southern-africa`, `south-america`, `west-asia`, "
                 "`south-east-asia`) are not public anywhere in the WB2 repo history and were "
                 "identified empirically by exhaustive box search against the published curves "
                 "(EXP-003 step 02) — recorded in `wfe/regions.py` (`EMPIRICAL_BOX_SLICES`) with "
                 "match quality. `_land` variants use a **boolean** land mask `lsm > 0` "
                 "(calibrated: matches the published `_land` curves at ~1e-15; the public "
                 "script's fractional-mask default deviates ~10–20% and was not used for the "
                 "published files).")
    lines.append("3. **Ensemble mean.** Taken from WB2's published `_mean.zarr` store (bit-exact "
                 "vs the 50-member mean, spot-checked 2026-12-23) — the same input the published "
                 "`ens_mean_vs_era5` reference was computed from. Computing the mean ourselves "
                 "from all members would need ~258 GB transfer (ticket envelope: 1-10 GB).")
    lines.append("4. **Remaining numeric residuals** — measured max |rel diff| over all "
                 f"regions/leads: **{np.nanmax(np.abs(rel_diff)):.2e}** (float32 error fields, "
                 "float64 accumulation, summation order vs WB2's beam pipeline). This is float "
                 "noise; anything larger must have a named cause above.")
    lines.append("")
    lines.append("## 5. Reproducibility")
    lines.append("")
    lines.append(f"- `make run` (DVC) reproduces download -> evaluation -> notebook end to end; "
                 f"stages depend on `data/catalog.yaml` (ADR-003 change detection).")
    lines.append(f"- All paths via `wfe/paths.py` + the catalog; no hardcoded absolute paths.")
    lines.append(f"- Grid assertions run before any metric and are saved to "
                 f"`output/reports/wb2_replication_grid_checks.md`.")
    lines.append(f"- Total stage runtime: {elapsed:.1f}s.")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
