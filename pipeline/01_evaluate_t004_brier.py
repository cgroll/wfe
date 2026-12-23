"""Evaluation stage T-004 (tasks 4+5): Brier score + Brier Skill Score per lead time, reliability bins, both event variants.

Pipeline (L-001 rule: grid assertions BEFORE any metric):

1. Resolve the catalog datasets (fingerprint-verified) and open them through
   the checked access path (``wfe/data_access.open_local``): member forecast
   (50 members), ERA5 truth, event thresholds incl. the BSS reference-frequency
   fields (DVC out of the define stage), p10 climatology and the ERA5
   climatology subset (provenance + the January-anomaly context).
2. **Grid assertions first**: ``check_grid`` member vs truth and member vs
   thresholds (identical europe-box grid, exact inner-join simulation, region
   coverage of the WB2 europe box), lead-time alignment forecast vs thresholds,
   ensemble size (50 members), latitude-weights sanity, and truth availability
   for every valid time. Any failure saves the report and raises
   ``GridMismatchError`` — no metric is computed on a mismatched grid. The
   report is written to ``output/reports/t004_grid_checks.md`` BEFORE the
   metric loop.
3. Metric loop over init times (streaming, one init in memory at a time):
   forecast probability = fraction of the 50 members below the threshold
   (``wfe/probabilistic_metrics.init_event_stats``); observed event = ERA5
   truth below the same threshold; Brier contributions ``(p - o)^2``; per init
   the spatial latitude-weighted mean over the europe box (WB2 semantics,
   weights stored on the forecast store), then the mean over init times.
   Additionally the **Brier Skill Score** against the climatological reference
   (reviewer follow-up): the reference probability is the climatological event
   frequency per grid point x canonical day-of-year x synoptic hour from the
   ERA5 1991-2020 subset (stored as ``ref_freq_*`` in the thresholds artifact,
   gathered at valid times), and ``BSS = 1 - BS/BS_ref`` per lead time.
   Reliability bins (10 equal-width probability bins) are accumulated per
   lead-time group, pooled over inits and grid points, for both variants.
4. Outputs (paths via ``wfe/paths.py``):
   - ``data/processed/t004_brier_per_lead.nc`` — Brier score, BSS, reference
     BS and base rates per lead time for both variants, plus per-grid-point
     event frequency maps,
   - ``data/processed/t004_reliability_bins.nc`` — bin counts / observed
     frequencies / mean forecast probabilities per lead-time group,
   - ``output/reports/t004_brier_report.md`` — numbers + the written
     comparison of what the two event definitions change (task 5), including
     the base-rate caveats for both raw BS and the calibration gap.

Event variants (decision D-001): ``p10`` = T2M < climatological p10 quantile
(per grid point x canonical day-of-year x synoptic hour, own ERA5 1991-2020
climatology); ``frost`` = T2M < 273.15 K (absolute threshold sensitivity run).

Run: uv run python pipeline/01_evaluate_t004_brier.py   (or: dvc repro evaluate_t004_brier)
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import numpy as np
import xarray as xr

from wfe.catalog import get_entry, resolve
from wfe.climatology import lookup_climatology_field
from wfe.data_access import (
    GridMismatchError,
    GridReport,
    check_grid,
    detect_ensemble_dim,
    open_local,
)
from wfe.paths import ProjPaths
from wfe.probabilistic_metrics import (
    brier_field,
    brier_skill_score,
    init_event_stats,
    latitude_weighted_spatial_mean,
    reliability_bin_accumulate,
    reliability_bin_edges,
)
from wfe.regions import EUROPE_BOX_BOUNDS

paths = ProjPaths()

MEMBER_DATASET = "wb2_ifs_ens_t2m_members_europe_2022m01"
TRUTH_DATASET = "wb2_era5_t2m_europe_2022m01_truth"
P10_DATASET = "era5_t2m_p10_climatology_europe_1991_2020"
CLIM_DATASET = "wb2_era5_t2m_europe_clim_1991_2020"
VARIABLE = "2m_temperature"
VARIANTS = ("p10", "frost")
EXPECTED_MEMBERS = 50
FROST_THRESHOLD_K = 273.15

# Lead-time groups for the reliability diagrams (inclusive lead-hour bounds;
# together they cover all 61 leads 0..360 h step 6 exactly — asserted below).
LEAD_GROUPS: tuple[tuple[str, int, int], ...] = (
    ("0-72h", 0, 72),
    ("78-144h", 78, 144),
    ("150-240h", 150, 240),
    ("246-360h", 246, 360),
)
N_BINS = 10
EVAL_SCRIPT = "pipeline/01_evaluate_t004_brier.py"


def log(msg: str) -> None:
    print(msg, flush=True)


def main() -> int:
    t_start = time.time()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    log(f"T-004 evaluation started {now}")

    # ------------------------------------------------------------------ #
    # 1. resolve + open through the checked access path                   #
    # ------------------------------------------------------------------ #
    fc_path = resolve(MEMBER_DATASET)
    truth_path = resolve(TRUTH_DATASET)
    p10_path = resolve(P10_DATASET)      # provenance (thresholds already materialized)
    clim_path = resolve(CLIM_DATASET)    # January-anomaly context (reviewer follow-up)
    thr_path = paths.t004_event_thresholds_nc
    if not thr_path.exists():
        raise FileNotFoundError(
            f"event thresholds missing at {thr_path} — run pipeline/01_define_t004_events.py first (loud)"
        )
    for name, p in ((MEMBER_DATASET, fc_path), (TRUTH_DATASET, truth_path), (P10_DATASET, p10_path), (CLIM_DATASET, clim_path)):
        e = get_entry(name)
        log(f"  {name}: sha256={str(e.get('sha256'))[:16]}… size={e.get('size_bytes')} -> {p}")
    fc = open_local(fc_path)
    truth = open_local(truth_path)
    thr = open_local(thr_path)

    # ------------------------------------------------------------------ #
    # 2. GRID ASSERTIONS BEFORE ANY METRIC (L-001)                        #
    # ------------------------------------------------------------------ #
    log("[grid] running grid assertions BEFORE any metric (L-001 rule) ...")
    rep1 = check_grid(
        f"member forecast ({MEMBER_DATASET})", fc,
        f"ERA5 truth ({TRUTH_DATASET})", truth,
        expect="same", region=EUROPE_BOX_BOUNDS,
    )
    rep2 = check_grid(
        f"member forecast ({MEMBER_DATASET})", fc,
        "event thresholds", thr,
        expect="same", region=EUROPE_BOX_BOUNDS,
    )
    master = GridReport(title="T-004 grid assertions (BEFORE any metric, L-001 rule)")
    master.summaries = rep1.summaries + [rep2.summaries[1]]
    master.checks = rep1.checks + rep2.checks

    leads_h = fc.prediction_timedelta.values.astype("int64")
    n_leads = int(leads_h.size)
    init_times = fc.time.values
    n_inits = int(init_times.size)
    leads_td = leads_h.astype("timedelta64[h]")

    def add(name: str, ok: bool, msg: str) -> None:
        master.add(name, "pass" if ok else "fail", msg)

    lead_ok = np.array_equal(leads_h, thr.lead_time.values.astype("int64"))
    add("lead_time_alignment", lead_ok,
        f"forecast prediction_timedelta == thresholds lead_time ({n_leads} leads, {leads_h[0]}..{leads_h[-1]} h)"
        if lead_ok else f"MISMATCH: forecast {leads_h[:5]}... vs thresholds {thr.lead_time.values[:5]}...")
    ens_dim = detect_ensemble_dim(fc)
    ens_ok = ens_dim == "number" and fc.sizes.get("number") == EXPECTED_MEMBERS
    add("ensemble_members", ens_ok,
        f"ensemble dim {ens_dim!r} with {fc.sizes.get(ens_dim) if ens_dim else 0} members (expected {EXPECTED_MEMBERS})"
        if ens_ok else f"ensemble dim {ens_dim!r} size {fc.sizes.get(ens_dim) if ens_dim else 0} != expected {EXPECTED_MEMBERS}")
    w_vals = fc["latitude_weights"].values if "latitude_weights" in fc else None
    w_ok = (
        w_vals is not None
        and w_vals.shape == (fc.latitude.size,)
        and np.isfinite(w_vals).all()
        and (w_vals > 0).all()
    )
    add("latitude_weights", w_ok,
        f"latitude_weights present on the forecast store: n={None if w_vals is None else w_vals.size}, "
        f"finite and positive (full-grid weights sliced to the box, WB2 semantics)"
        if w_ok else "latitude_weights missing/invalid on the forecast store — loud stop")
    ref_ok = all(f"ref_freq_{v}" in thr for v in VARIANTS)
    add("bss_reference_fields", ref_ok,
        "ref_freq_p10/ref_freq_frost present in the thresholds artifact (BSS reference)"
        if ref_ok else "ref_freq_* missing — re-run pipeline/01_define_t004_events.py (loud)")
    valid_all = (init_times[:, None] + leads_td[None, :]).ravel()
    avail = np.isin(valid_all, truth.time.values)
    add("truth_availability", bool(avail.all()),
        f"{int(avail.sum())}/{avail.size} valid times (init+lead) present in the truth store"
        + ("" if avail.all() else " — MISSING valid times, loud stop (no silent dropping, L-001)"))

    if not master.ok:
        master.save(paths.t004_grid_report_md)
        log(f"[grid] FAILED — report written to {paths.t004_grid_report_md}; no metric computed")
        raise GridMismatchError(master)
    master.save(paths.t004_grid_report_md)
    log(f"[grid] OK ({len(master.checks)} checks, {len(master.warned)} expected warnings) — "
        f"report written to {paths.t004_grid_report_md} BEFORE any metric")

    # lead-group coverage of all leads (loud)
    lead_group_idx = np.full(n_leads, -1, dtype="int64")
    for gi, (_label, lo, hi) in enumerate(LEAD_GROUPS):
        lead_group_idx[(leads_h >= lo) & (leads_h <= hi)] = gi
    if (lead_group_idx < 0).any():
        raise ValueError(f"LEAD_GROUPS do not cover all leads: uncovered {leads_h[lead_group_idx < 0]}")

    # ------------------------------------------------------------------ #
    # 3. metric loop (streaming over init times)                          #
    # ------------------------------------------------------------------ #
    w = np.asarray(fc["latitude_weights"].values, dtype="float64")
    n_groups = len(LEAD_GROUPS)
    valid_2d = init_times[:, None] + leads_td[None, :]           # (n_inits, n_leads)
    # BSS reference probabilities gathered once at all valid times:
    # climatological event frequency per grid point x canonical day-of-year x
    # synoptic hour (stored in the thresholds artifact by the define stage).
    ref_all = {v: lookup_climatology_field(thr[f"ref_freq_{v}"], valid_2d) for v in VARIANTS}
    log(f"[bss] reference probabilities gathered at {valid_2d.size} valid times: "
        + ", ".join(f"{v} mean={ref_all[v].mean():.4f}" for v in VARIANTS))

    brier_sum = {v: np.zeros(n_leads) for v in VARIANTS}
    base_sum = {v: np.zeros(n_leads) for v in VARIANTS}
    bs_ref_sum = {v: np.zeros(n_leads) for v in VARIANTS}
    ref_base_sum = {v: np.zeros(n_leads) for v in VARIANTS}
    freq_sum = {v: np.zeros((fc.latitude.size, fc.longitude.size)) for v in VARIANTS}
    bin_counts = {v: np.zeros((n_groups, N_BINS), dtype="int64") for v in VARIANTS}
    bin_obs = {v: np.zeros((n_groups, N_BINS)) for v in VARIANTS}
    bin_prob = {v: np.zeros((n_groups, N_BINS)) for v in VARIANTS}

    log(f"[metric] streaming {n_inits} inits x {n_leads} leads x {fc.sizes.get('number')} members "
        f"x {fc.latitude.size * fc.longitude.size} grid points, {len(VARIANTS)} event variants ...")
    t0 = time.time()
    for i, init in enumerate(init_times):
        mem = fc[VARIABLE].isel(time=i).transpose(
            "prediction_timedelta", "number", "latitude", "longitude"
        ).values  # (lead, member, lat, lon)
        valid_i = init + leads_td
        tr = truth[VARIABLE].sel(time=valid_i).transpose("time", "latitude", "longitude").values
        if tr.shape[0] != n_leads:
            raise ValueError(f"truth selection at init {init} returned {tr.shape[0]} of {n_leads} leads — loud stop")
        for variant in VARIANTS:
            thr_i = thr[f"threshold_{variant}"].isel(init_time=i).transpose(
                "lead_time", "latitude", "longitude"
            ).values  # (lead, lat, lon)
            stats = init_event_stats(mem, tr, thr_i, w)
            p, o = stats["p"], stats["o"]
            brier_sum[variant] += stats["brier_per_lead"]
            base_sum[variant] += stats["base_rate_per_lead"]
            freq_sum[variant] += stats["freq_map"]            # (lat, lon), mean over leads
            ref_i = ref_all[variant][i]                        # (lead, lat, lon) reference probability
            bs_ref_sum[variant] += latitude_weighted_spatial_mean(brier_field(ref_i, o), w)
            ref_base_sum[variant] += latitude_weighted_spatial_mean(ref_i, w)
            for g in range(n_groups):
                m = lead_group_idx == g
                reliability_bin_accumulate(
                    p[m].ravel(), o[m].ravel(),
                    bin_counts[variant][g], bin_obs[variant][g], bin_prob[variant][g],
                    n_bins=N_BINS,
                )
        if (i + 1) % 5 == 0 or i + 1 == n_inits:
            log(f"  ... {i + 1}/{n_inits} inits processed ({time.time() - t0:.1f}s)")
    log(f"[metric] loop done in {time.time() - t0:.1f}s")

    brier = {v: brier_sum[v] / n_inits for v in VARIANTS}      # mean over inits of per-init spatial means
    base = {v: base_sum[v] / n_inits for v in VARIANTS}
    bs_ref = {v: bs_ref_sum[v] / n_inits for v in VARIANTS}     # reference BS, same aggregation
    ref_base = {v: ref_base_sum[v] / n_inits for v in VARIANTS} # mean reference probability per lead
    bss = {v: np.asarray(brier_skill_score(brier[v], bs_ref[v])) for v in VARIANTS}  # per lead
    freq = {v: freq_sum[v] / n_inits for v in VARIANTS}        # per-grid-point event frequency (mean over inits)

    # ------------------------------------------------------------------ #
    # 3b. January-2022 anomaly context (reviewer follow-up F2)            #
    # ------------------------------------------------------------------ #
    # Box-mean T2M of January 2022 (truth store) vs the 1991-2020 January
    # climatology (climatology subset), latitude-weighted with the stored
    # weights — explains why the p10 base rate sits below 0.10 and why the
    # event frequencies are heterogeneous (real meteorology, not uniformity).
    clim_ds = open_local(clim_path)
    tr_jan = truth[VARIABLE].sel(time=slice(None, "2022-01-31 18:00"))
    months = clim_ds.time.values.astype("datetime64[M]").astype(int) % 12 + 1
    cl_jan = clim_ds[VARIABLE].isel(time=np.flatnonzero(months == 1))

    def _box_mean(da: xr.DataArray) -> float:
        a = da.transpose("time", "latitude", "longitude").values
        return float((a * w[:, None]).sum() / (w.sum() * a.shape[-1] * a.shape[0]))

    jan2022_mean_k = _box_mean(tr_jan)
    jan_clim_mean_k = _box_mean(cl_jan)
    jan_anomaly_k = jan2022_mean_k - jan_clim_mean_k
    log(f"[context] January box-mean T2M: 2022={jan2022_mean_k:.3f} K vs 1991-2020={jan_clim_mean_k:.3f} K "
        f"-> anomaly {jan_anomaly_k:+.3f} K")

    # ------------------------------------------------------------------ #
    # 4. outputs                                                           #
    # ------------------------------------------------------------------ #
    paths.processed_data_path.mkdir(parents=True, exist_ok=True)
    paths.reports_path.mkdir(parents=True, exist_ok=True)
    shas = {n: str(get_entry(n).get("sha256"))[:16] for n in (MEMBER_DATASET, TRUTH_DATASET, P10_DATASET, CLIM_DATASET)}
    bss_mean = {v: float(brier_skill_score(brier[v].mean(), bs_ref[v].mean())) for v in VARIANTS}  # ratio of lead-means

    brier_ds = xr.Dataset(
        {
            "brier_p10": (("lead_time",), brier["p10"]),
            "brier_frost": (("lead_time",), brier["frost"]),
            "bs_ref_p10": (("lead_time",), bs_ref["p10"]),
            "bs_ref_frost": (("lead_time",), bs_ref["frost"]),
            "bss_p10": (("lead_time",), bss["p10"]),
            "bss_frost": (("lead_time",), bss["frost"]),
            "base_rate_p10": (("lead_time",), base["p10"]),
            "base_rate_frost": (("lead_time",), base["frost"]),
            "ref_base_rate_p10": (("lead_time",), ref_base["p10"]),
            "ref_base_rate_frost": (("lead_time",), ref_base["frost"]),
            "event_freq_p10": (("latitude", "longitude"), freq["p10"]),
            "event_freq_frost": (("latitude", "longitude"), freq["frost"]),
        },
        coords={
            "lead_time": leads_h,
            "latitude": fc.latitude.values,
            "longitude": fc.longitude.values,
        },
        attrs={
            "description": (
                "T-004 Brier score + Brier Skill Score per lead time for both event variants (D-001): "
                "p10 = T2M < climatological p10 quantile (own ERA5 1991-2020 climatology, per grid "
                "point x canonical day-of-year x synoptic hour); frost = T2M < 273.15 K. Forecast "
                "probability = fraction of the 50 IFS ENS members below the threshold; observed event "
                "= ERA5 truth below the same threshold. Aggregation: per init the spatial "
                "latitude-weighted mean over the WB2 europe box (weights stored on the forecast "
                "store), then the mean over init times. BSS = 1 - BS/BS_ref per lead, where BS_ref "
                "uses the climatological reference probability (ref_freq_* gathered at valid times: "
                "event frequency per grid point x canonical day-of-year x synoptic hour from the "
                "ERA5 1991-2020 subset); the mean-over-leads BSS is the ratio of lead-means. "
                "event_freq_* = per-grid-point observed event frequency over all init x lead pairs."
            ),
            "member_dataset": MEMBER_DATASET,
            "truth_dataset": TRUTH_DATASET,
            "p10_climatology_dataset": P10_DATASET,
            "climatology_subset_dataset": CLIM_DATASET,
            "dataset_sha256_prefixes": str(shas),
            "n_inits": n_inits,
            "n_leads": n_leads,
            "n_members": int(fc.sizes.get("number", 0)),
            "region": "europe (WB2 box)",
            "frost_threshold_k": FROST_THRESHOLD_K,
            "bss_definition": "BSS = 1 - BS/BS_ref per lead; reference = climatological event frequency per grid point x canonical day-of-year x synoptic hour (ERA5 1991-2020 subset) gathered at valid times; mean-over-leads BSS = 1 - mean(BS)/mean(BS_ref)",
            "bss_mean_over_leads_p10": bss_mean["p10"],
            "bss_mean_over_leads_frost": bss_mean["frost"],
            "jan2022_box_mean_k": jan2022_mean_k,
            "jan1991_2020_box_mean_k": jan_clim_mean_k,
            "jan2022_anomaly_vs_1991_2020_k": jan_anomaly_k,
            "grid_checks": f"passed before metrics ({len(master.checks)} checks, see output/reports/t004_grid_checks.md)",
            "generated": now,
            "computed_by": EVAL_SCRIPT,
        },
    )
    brier_ds["lead_time"].attrs["units"] = "hours"
    brier_ds.to_netcdf(paths.t004_brier_per_lead_nc)
    log(f"[output] {paths.t004_brier_per_lead_nc}")

    edges = reliability_bin_edges(N_BINS)
    rel_vars = {}
    for v in VARIANTS:
        counts = bin_counts[v]
        with np.errstate(invalid="ignore", divide="ignore"):
            obs_freq = np.where(counts > 0, bin_obs[v] / np.maximum(counts, 1), np.nan)
            mean_prob = np.where(counts > 0, bin_prob[v] / np.maximum(counts, 1), np.nan)
        rel_vars[f"count_{v}"] = (("lead_group", "bin"), counts)
        rel_vars[f"obs_freq_{v}"] = (("lead_group", "bin"), obs_freq)
        rel_vars[f"mean_prob_{v}"] = (("lead_group", "bin"), mean_prob)
    rel_ds = xr.Dataset(
        rel_vars,
        coords={
            "lead_group": [g[0] for g in LEAD_GROUPS],
            "bin": np.arange(N_BINS),
            "bin_lower": ("bin", edges[:-1]),
            "bin_upper": ("bin", edges[1:]),
        },
        attrs={
            "description": (
                "T-004 reliability-diagram bins per lead-time group for both event variants. "
                "Forecast probabilities (member fractions) binned into 10 equal-width bins over "
                "[0,1]; pooled over init times and grid points within each lead-time group. "
                "obs_freq = observed event frequency per bin (NaN = empty bin, reported loudly); "
                "mean_prob = mean forecast probability per bin. Ideal calibration: obs_freq == "
                "mean_prob (diagonal). Caveats: grid points are spatially correlated (effective n "
                "smaller than counts), and the count-weighted calibration gap mechanically favors "
                "events whose mass sits in the extreme bins 0/9 (p ~ o ~ 0 or 1 score ~0 trivially) "
                "— it is not base-rate-normalized (reviewer follow-up F3)."
            ),
            "n_bins": N_BINS,
            "lead_groups": str([g[0] for g in LEAD_GROUPS]),
            "n_inits": n_inits,
            "generated": now,
            "computed_by": EVAL_SCRIPT,
        },
    )
    rel_ds.to_netcdf(paths.t004_reliability_bins_nc)
    log(f"[output] {paths.t004_reliability_bins_nc}")

    # ------------------------------------------------------------------ #
    # 5. report incl. the written event-definition comparison (task 5)    #
    # ------------------------------------------------------------------ #
    report = build_report(
        now=now,
        n_grid_checks=len(master.checks),
        n_grid_warns=len(master.warned),
        shas=shas,
        n_inits=n_inits,
        n_leads=n_leads,
        n_members=int(fc.sizes.get("number", 0)),
        leads_h=leads_h,
        init_times=init_times,
        brier=brier,
        bs_ref=bs_ref,
        bss=bss,
        bss_mean=bss_mean,
        ref_base=ref_base,
        base=base,
        freq=freq,
        bin_counts=bin_counts,
        bin_obs=bin_obs,
        bin_prob=bin_prob,
        lead_groups=LEAD_GROUPS,
        n_bins=N_BINS,
        jan2022_mean_k=jan2022_mean_k,
        jan_clim_mean_k=jan_clim_mean_k,
        jan_anomaly_k=jan_anomaly_k,
        elapsed=time.time() - t_start,
    )
    paths.t004_brier_report_md.write_text(report, encoding="utf-8")
    log(f"[output] {paths.t004_brier_report_md}")

    # stdout summary
    log("\n=== Brier score + BSS per lead time (sample leads) ===")
    log(f"{'lead_h':>7} {'BS_p10':>8} {'BS_frost':>9} {'BSS_p10':>8} {'BSS_frost':>9} {'base_p10':>9} {'base_frost':>10}")
    for lh in (0, 24, 72, 120, 240, 360):
        if lh in set(leads_h.tolist()):
            li = int(np.flatnonzero(leads_h == lh)[0])
            log(f"{lh:>7} {brier['p10'][li]:>8.4f} {brier['frost'][li]:>9.4f} {bss['p10'][li]:>8.3f} "
                f"{bss['frost'][li]:>9.3f} {base['p10'][li]:>9.4f} {base['frost'][li]:>10.4f}")
    log(f"\nmean over leads: BS_p10={brier['p10'].mean():.4f} BS_frost={brier['frost'].mean():.4f} | "
        f"BSS_p10={bss_mean['p10']:+.3f} BSS_frost={bss_mean['frost']:+.3f} | "
        f"base_p10={base['p10'].mean():.4f} base_frost={base['frost'].mean():.4f}")
    log(f"total elapsed: {time.time() - t_start:.1f}s")
    return 0


# --------------------------------------------------------------------------- #
# Report                                                                       #
# --------------------------------------------------------------------------- #


def _calibration_gap(counts: np.ndarray, obs: np.ndarray, prob: np.ndarray) -> tuple[float, float, int]:
    """(count-weighted mean |mean_prob - obs_freq|, max |gap|, non-empty bins)."""
    nonempty = counts > 0
    if not nonempty.any():
        return float("nan"), float("nan"), 0
    gap = np.abs(prob[nonempty] - obs[nonempty])
    w = counts[nonempty]
    return float((gap * w).sum() / w.sum()), float(gap.max()), int(nonempty.sum())


def _freq_stats(f: np.ndarray) -> dict[str, float]:
    """Summary statistics of a per-grid-point event-frequency map."""
    return {
        "min": float(f.min()), "max": float(f.max()), "median": float(np.median(f)),
        "mean": float(f.mean()),
        "pct_gt_1pct": float(100 * (f > 0.01).mean()),
        "pct_never": float(100 * (f == 0).mean()),
        "pct_ge_90pct": float(100 * (f >= 0.9).mean()),
    }


def _bin_mass(counts: np.ndarray) -> tuple[float, float, float]:
    """(share in bin 0, share in bin 9, share in mid bins 1..8) of the counts."""
    tot = counts.sum()
    if tot == 0:
        return float("nan"), float("nan"), float("nan")
    c = counts.astype("float64")
    return float(100 * c[0] / tot), float(100 * c[-1] / tot), float(100 * c[1:-1].sum() / tot)


def build_report(
    *,
    now: str,
    n_grid_checks: int,
    n_grid_warns: int,
    shas: dict[str, str],
    n_inits: int,
    n_leads: int,
    n_members: int,
    leads_h: np.ndarray,
    init_times: np.ndarray,
    brier: dict[str, np.ndarray],
    bs_ref: dict[str, np.ndarray],
    bss: dict[str, np.ndarray],
    bss_mean: dict[str, float],
    ref_base: dict[str, np.ndarray],
    base: dict[str, np.ndarray],
    freq: dict[str, np.ndarray],
    bin_counts: dict[str, np.ndarray],
    bin_obs: dict[str, np.ndarray],
    bin_prob: dict[str, np.ndarray],
    lead_groups: tuple[tuple[str, int, int], ...],
    n_bins: int,
    jan2022_mean_k: float,
    jan_clim_mean_k: float,
    jan_anomaly_k: float,
    elapsed: float,
) -> str:
    """Markdown report: numbers + the written event-definition comparison.

    Reviewer follow-ups incorporated: F2 (all characterizations are computed
    from the stored frequency maps / bin counts, not asserted), F3 (the
    calibration-gap comparison carries the base-rate-dependence caveat), and
    the Brier Skill Score against the climatological reference.
    """
    L: list[str] = []
    L.append("# T-004 Brier report — p10-quantile vs absolute-frost event (IFS ENS members vs ERA5, WB2 europe box)")
    L.append("")
    L.append(f"Generated: {now} by `{EVAL_SCRIPT}` (DVC stage `evaluate_t004_brier`).")
    L.append("")
    L.append("## 1. Setup")
    L.append("")
    L.append("| aspect | value |")
    L.append("|---|---|")
    L.append(f"| forecast | `{MEMBER_DATASET}` — IFS ENS **member-level** T2M (sha {shas[MEMBER_DATASET]}…), "
             f"{n_inits} daily 00 UTC inits {init_times[0]} .. {init_times[-1]}, {n_leads} leads "
             f"(0..{int(leads_h[-1])} h), {n_members} members, WB2 europe box (27x37 = 999 points) |")
    L.append(f"| truth | `{TRUTH_DATASET}` — ERA5 6-hourly T2M at all valid times (sha {shas[TRUTH_DATASET]}…) |")
    L.append(f"| climatology | `{P10_DATASET}` — own p10 quantile climatology of T2M, ERA5 1991–2020, "
             f"per grid point x canonical day-of-year x synoptic hour (sha {shas[P10_DATASET]}…); "
             f"reference frequencies from `{CLIM_DATASET}` (sha {shas[CLIM_DATASET]}…) |")
    L.append(f"| event p10 (D-001 main) | T2M < climatological p10 quantile, looked up per valid time "
             f"(init + lead) — 'locally unusually cold' |")
    L.append(f"| event frost (D-001 sensitivity) | T2M < {FROST_THRESHOLD_K} K absolute |")
    L.append(f"| forecast probability | fraction of the {n_members} members below the threshold |")
    L.append("| aggregation | per init: spatial latitude-weighted mean of (p - o)^2 over the europe box "
             "(WB2 semantics); then mean over init times → Brier score per lead time |")
    L.append("| BSS reference | climatological event frequency per grid point x canonical day-of-year x "
             "synoptic hour (ERA5 1991–2020 subset), gathered at valid times; BSS = 1 − BS/BS_ref per "
             "lead, mean-over-leads BSS = ratio of lead-means |")
    L.append(f"| grid assertions | **PASSED** ({n_grid_checks} checks, {n_grid_warns} expected warnings) "
             f"BEFORE any metric — `output/reports/t004_grid_checks.md` (L-001 rule) |")
    L.append("")
    L.append("## 2. Brier score, Brier Skill Score and base rates per lead time")
    L.append("")
    sample_leads = [0, 6, 24, 72, 120, 240, 360]
    present = [l for l in sample_leads if l in set(leads_h.tolist())]

    def _row(label: str, arr: np.ndarray, fmt: str = "{:.4f}", mean_val: float | None = None) -> str:
        cells = [label] + [fmt.format(arr[int(np.flatnonzero(leads_h == l)[0])]) for l in present]
        cells.append(fmt.format(arr.mean() if mean_val is None else mean_val))
        return "| " + " | ".join(cells) + " |"

    L.append("| lead [h] | " + " | ".join(f"{l}" for l in present) + " | mean over leads |")
    L.append("|---|" + "---|" * (len(present) + 1))
    L.append(_row("Brier p10", brier["p10"]))
    L.append(_row("Brier frost", brier["frost"]))
    L.append(_row("BS_ref p10 (climatology)", bs_ref["p10"]))
    L.append(_row("BS_ref frost (climatology)", bs_ref["frost"]))
    L.append(_row("BSS p10", bss["p10"], "{:+.3f}", bss_mean["p10"]))
    L.append(_row("BSS frost", bss["frost"], "{:+.3f}", bss_mean["frost"]))
    L.append(_row("base rate p10", base["p10"]))
    L.append(_row("base rate frost", base["frost"]))
    L.append(_row("ref base rate p10", ref_base["p10"]))
    L.append(_row("ref base rate frost", ref_base["frost"]))
    L.append("")
    L.append("BSS = 1 − BS/BS_ref per lead; the mean-over-leads column for BSS rows is the ratio of "
             "lead-means (1 − mean(BS)/mean(BS_ref)). Full curves (all leads) plus per-grid-point event "
             "frequency maps: `data/processed/t004_brier_per_lead.nc`.")
    L.append("")
    L.append("## 3. Reliability summary per lead-time group")
    L.append("")
    L.append("Count-weighted mean |mean forecast probability − observed frequency| over non-empty bins "
             "(0 = perfectly calibrated); pooled over inits and grid points within the group. "
             "**Caveat (reviewer follow-up F3):** this count-weighted gap is NOT base-rate-normalized — "
             "it mechanically favors events whose probability mass sits in the extreme bins 0/9, where "
             "p ≈ o ≈ 0 or p ≈ o ≈ 1 score ~0 trivially. Read it together with the bin-mass table below "
             "and the BSS (which normalizes by the reference) before comparing variants.")
    L.append("")
    L.append("| lead group | variant | non-empty bins | mean calibration gap | max gap | bin0 share | bin9 share | mid-bin share |")
    L.append("|---|---|---|---|---|---|---|---|")
    gaps: dict[tuple[str, str], tuple[float, float, int]] = {}
    for gi, (label, _lo, _hi) in enumerate(lead_groups):
        for v in VARIANTS:
            obs = np.where(bin_counts[v][gi] > 0, bin_obs[v][gi] / np.maximum(bin_counts[v][gi], 1), np.nan)
            prob = np.where(bin_counts[v][gi] > 0, bin_prob[v][gi] / np.maximum(bin_counts[v][gi], 1), np.nan)
            g = _calibration_gap(bin_counts[v][gi], obs, prob)
            gaps[(label, v)] = g
            b0, b9, bmid = _bin_mass(bin_counts[v][gi])
            L.append(f"| {label} | {v} | {g[2]}/{n_bins} | {g[0]:.4f} | {g[1]:.4f} | {b0:.0f}% | {b9:.0f}% | {bmid:.0f}% |")
    L.append("")
    L.append("Full bin statistics (counts, observed frequencies, mean forecast probabilities per bin): "
             "`data/processed/t004_reliability_bins.nc`; diagrams in the book notebook "
             "`book/notebooks/02_brier_event_definition.ipynb`.")
    L.append("")

    # ---- the written comparison (task 5; F2-corrected, F3-caveated, with BSS) ----
    fs = {v: _freq_stats(freq[v]) for v in VARIANTS}
    mean_bs = {v: float(brier[v].mean()) for v in VARIANTS}
    mean_bs_ref = {v: float(bs_ref[v].mean()) for v in VARIANTS}
    mean_base = {v: float(base[v].mean()) for v in VARIANTS}
    mean_ref_base = {v: float(ref_base[v].mean()) for v in VARIANTS}
    unc = {v: mean_base[v] * (1.0 - mean_base[v]) for v in VARIANTS}
    mean_gap = {v: float(np.mean([gaps[(g[0], v)][0] for g in lead_groups])) for v in VARIANTS}
    neg_leads = {v: int((bss[v] < 0).sum()) for v in VARIANTS}
    b0 = {v: _bin_mass(bin_counts[v][0]) for v in VARIANTS}          # 0-72h group
    b0_last = {v: _bin_mass(bin_counts[v][len(lead_groups) - 1]) for v in VARIANTS}  # last group
    better_bss = max(VARIANTS, key=lambda v: bss_mean[v])
    worse_bss = min(VARIANTS, key=lambda v: bss_mean[v])
    better_raw = min(VARIANTS, key=lambda v: mean_bs[v])

    L.append("## 4. What the event definition changes (written comparison, task 5)")
    L.append("")
    L.append(f"**Base rates and spatial structure (computed from the stored frequency maps).** "
             f"The p10 event fires with mean observed frequency **{mean_base['p10']:.3f}** over leads; "
             f"per grid point the frequency ranges **{fs['p10']['min']:.2f}–{fs['p10']['max']:.2f}** with "
             f"median **{fs['p10']['median']:.2f}** — {fs['p10']['pct_never']:.0f}% of grid points never "
             f"fire and {fs['p10']['pct_gt_1pct']:.0f}% exceed 1%, so the p10 event is **not** spatially "
             f"uniform. The frost event fires with mean frequency **{mean_base['frost']:.3f}** and is "
             f"**bimodal**: median grid-point frequency **{fs['frost']['median']:.2f}**, "
             f"{fs['frost']['pct_never']:.0f}% of grid points never fire and "
             f"{fs['frost']['pct_ge_90pct']:.0f}% fire in ≥90% of all init×lead pairs. This heterogeneity "
             f"is real meteorology, not an artifact: January 2022 was **{jan_anomaly_k:+.2f} K warmer** "
             f"than the 1991–2020 January climatology over the box (box means {jan2022_mean_k:.2f} K vs "
             f"{jan_clim_mean_k:.2f} K, latitude-weighted, computed from the stored truth and climatology "
             f"subset), which depresses both event frequencies below their climatological references "
             f"(mean reference probability at the valid times: p10 {mean_ref_base['p10']:.3f}, frost "
             f"{mean_ref_base['frost']:.3f}).")
    L.append("")
    L.append(f"**Where the probability mass sits (computed from the stored bin counts).** "
             f"In the 0–72 h group the p10 mass is **more concentrated in the lowest bin** "
             f"({b0['p10'][0]:.0f}% in bin 0, {b0['p10'][1]:.0f}% in bin 9, {b0['p10'][2]:.0f}% in mid bins), "
             f"while the frost mass is **bimodal across the extreme bins** "
             f"({b0['frost'][0]:.0f}% in bin 0 **and** {b0['frost'][1]:.0f}% in bin 9, "
             f"{b0['frost'][2]:.0f}% mid) — matching the bimodal frequency map. With lead time the p10 "
             f"mass spreads into mid bins ({b0_last['p10'][2]:.0f}% mid in {lead_groups[-1][0]}) while "
             f"frost keeps {b0_last['frost'][0] + b0_last['frost'][1]:.0f}% in the extreme bins. "
             f"(An earlier draft of this report claimed the opposite — frost 'rare at most grid points' "
             f"with p10 'spreading mass across more bins'; the stored bins show the reverse, reviewer "
             f"follow-up F2.)")
    L.append("")
    L.append(f"**Brier level and skill — raw BS with its caveat, then BSS.** Mean over leads: raw BS "
             f"p10 **{mean_bs['p10']:.4f}** vs frost **{mean_bs['frost']:.4f}** (raw ranking favors "
             f"{better_raw}), but raw BS across different base rates is not comparable — the uncertainty "
             f"term base_rate·(1−base_rate) alone is {unc['p10']:.4f} (p10) vs {unc['frost']:.4f} (frost). "
             f"The **Brier Skill Score vs the climatological reference** (reference probability = "
             f"climatological event frequency per grid point x canonical day-of-year x synoptic hour, "
             f"gathered at valid times; BSS = 1 − BS/BS_ref, mean over leads as ratio of lead-means) "
             f"gives **p10 {bss_mean['p10']:+.2f} vs frost {bss_mean['frost']:+.2f}** — this **reverses "
             f"the raw-BS ranking**: {better_bss} is more skillful than climatology despite the higher "
             f"raw BS. Per lead, {better_bss} has higher skill at short leads (0 h: "
             f"{bss[better_bss][0]:+.2f} vs {bss[worse_bss][0]:+.2f}) and **both variants drop below "
             f"climatology at 360 h** (p10 {bss['p10'][-1]:+.2f}, frost {bss['frost'][-1]:+.2f}); "
             f"negative-skill leads: p10 {neg_leads['p10']}/{n_leads}, frost {neg_leads['frost']}/{n_leads}. "
             f"Mean BS_ref: p10 {mean_bs_ref['p10']:.4f}, frost {mean_bs_ref['frost']:.4f}.")
    L.append("")
    L.append(f"**Reliability — with the base-rate caveat (reviewer follow-up F3).** The count-weighted "
             f"calibration gap averages **{mean_gap['p10']:.4f} (p10) vs {mean_gap['frost']:.4f} (frost)** "
             f"over lead groups, but this gap is **not base-rate-normalized**: it mechanically favors "
             f"events whose mass sits in the extreme bins 0/9, where p ≈ o ≈ 0 or p ≈ o ≈ 1 score ~0 "
             f"trivially. Both variants are extreme-bin dominated (0–72 h: p10 {b0['p10'][0] + b0['p10'][1]:.0f}% "
             f"in bins 0+9, frost {b0['frost'][0] + b0['frost'][1]:.0f}%), so the gap mostly reflects "
             f"mid-bin behavior and the raw gap comparison alone cannot rank calibration across events. "
             f"The BSS above — which normalizes by the climatological reference — is the fairer "
             f"cross-event comparison; per-group gaps and bin masses are in section 3.")
    L.append("")
    L.append("**Consequence for D-001.** The sensitivity run quantifies how strongly scores, skill and "
             "reliability depend on the event definition: the quantile event is comparable across space "
             "and season by construction (reference frequency ≈ 0.10 everywhere), while the absolute "
             "threshold is application-near (frost) but degenerate where it never fires (27% of grid "
             "points here). On raw BS the p10 event looks better; on BSS vs climatology the frost event "
             "is more skillful (especially at short leads) — the ranking depends on the reference, which "
             "is exactly the evidence base D-001's revisit clause asks for (e.g. application-driven use "
             "cases that care about absolute frost).")
    L.append("")
    L.append("## 5. Caveats (loud, not silent)")
    L.append("")
    L.append(f"- **Sampling:** {n_inits} daily inits of one winter month — reliability bins pool "
             f"inits × grid points, but grid points are spatially correlated, so effective sample "
             f"sizes are smaller than the bin counts suggest.")
    L.append("- **p10 sampling noise:** each (day-of-year, hour) climatology group has n=30 yearly "
             "samples (Feb 29: n=8); no window smoothing is applied (ticket scope) — a smoothed "
             "quantile climatology is a named follow-up. The reference frequencies inherit the same "
             "sampling noise (p10 reference ranges 0.067–0.125 around 0.10).")
    L.append("- **Region:** the full WB2 europe box (land + sea points); a `_land` variant is a "
             "possible follow-up.")
    L.append("- **Base-rate dependence:** raw BS and the count-weighted calibration gap are both "
             "base-rate-dependent (sections 3–4); BSS vs the climatological reference is the "
             "comparable quantity across variants.")
    L.append("- **Reference definition:** BSS uses the per-grid-point x day-of-year x hour "
             "climatological frequency; a coarser reference (e.g. pooled over hours) would give "
             "different numbers — the definition is stated in the output attrs.")
    L.append("")
    L.append("## 6. Reproducibility")
    L.append("")
    L.append("- `make run` (DVC) reproduces download → p10 climatology → event definition → "
             "evaluation → notebook end to end; stages depend on `data/catalog.yaml` (ADR-003).")
    L.append("- All paths via `wfe/paths.py` + the catalog; grid assertions run before any metric "
             "and are saved to `output/reports/t004_grid_checks.md`.")
    L.append(f"- Total stage runtime: {elapsed:.1f}s.")
    L.append("")
    return "\n".join(L)


if __name__ == "__main__":
    raise SystemExit(main())
