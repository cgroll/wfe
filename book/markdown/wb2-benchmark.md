---
title: WB2 comparison
---

# Comparing against Google WeatherBench 2

Google's WeatherBench 2 provides not only data but also **ready-made
benchmark results**. Own evaluation runs should be checked against them —
replication is at the same time the best test of our own pipeline.

## The WB2 evaluation protocol (verified against the reference files)

| Aspect | WB2 standard |
|---|---|
| **Forecast inits** | daily **00 + 12 UTC** (2 runs/day); Extended Range: 2×/week (Mon+Thu) |
| **Lead times** | deterministic: **6–240 h in 6-h steps** (40 leads); ensembles: up to **360 h** (61 leads incl. 0) |
| **Evaluation period** | one full year per model — files for **2018, 2020, 2022** depending on data coverage; official test year in the paper: 2020 |
| **Truth** | ERA5, 6-hourly (alternative: HRES-T0 analysis → `*_vs_hres_t0_*.nc`) |
| **Metrics** | RMSE/MSE, ACC (anomalies vs. 1990–2019 climatology), among others `vector_rmse`, `prediction_activity` |
| **Spatial aggregation** | latitude-weighted means over **34 predefined regions** (`global`, `tropics`, `europe`, … plus `_land` variants) |
| **Levels** | 500/700/850 hPa + surface variables |

## The benchmark_results files

Naming scheme: `<model>_vs_<truth>_<grid>_<year>.nc`, e.g.
`pangu_vs_era5_240x121_2022.nc` or `ens_mean_vs_era5_240x121_2022.nc`
(IFS ENS ensemble mean). 377 files in total; grids: 240×121 (1.5°),
64×32 (5.625°), 1440×721 (0.25°).

**Structure of a reference file** (verified on the Pangu example):

```
dims:    region (34) × lead_time (40) × level (3: 500/700/850)
coords:  lead_time = [6, 12, ..., 240]  (int32, hours)
vars:    rmse.<var>, mse.<var>, acc.<var>, vector_rmse.<var>,
         prediction_activity.<var>   (each region × lead_time × level)
```

The values are already **averaged over all init times of the year** — an own
replication must follow the same averaging path (init mean → lead curve →
region comparison).

## Replication strategy for this project

1. **Same ingredients:** same model, same year, same region (e.g. `europe`),
   same variable, same grid (240×121).
2. **Same averaging path:** mean over init times, latitude-weighted over the
   region, plotted as a lead-time curve.
3. **Plot the comparison:** own curve against the WB2 reference curve
   (demonstrated in the predecessor prototype's `pipeline/05_analyse_results.py`
   (sibling-project-a) for Pangu 2022 — an old note there documents ~30 % RMSE
   deviation from latitude weighting, addressed with the `UniformGridRegion`).
4. **Explain deviations:** domain (region definition!), weights,
   climatology period, lead selection — every deviation must have a nameable
   cause.

**Important caveat from the bug history:** the comparison is only as good as
our own data basis. In the predecessor prototype (sibling-project-a) the ACC comparison
"ours vs. WB2 ref" ran on a mutilated domain (19 instead of 37 longitudes) —
the curves still looked plausible. **Therefore: grid assertions before any
comparison** (see [data requirements](data-requirements.md), learning L-001).

## Extended Range: data yes, ready-made results no

For `ifs_extended_range` the dataset exists (50 members, 2×/week, leads
0–46 days, 2016–2022, plus daily/weekly/biweekly aggregates and reforecasts),
but **none** of the 377 benchmark files covers Extended Range. Evaluating
there means computing ourselves — and paying special attention to the
`prediction_timedelta` **unit** (days, not hours).

## Replication status (T-003, 2026-12-23): IFS ENS T2M 2022 reproduced at float-noise level

Our own pipeline (`make run`: `download_wb2_subset` → `evaluate_wb2_replication`
→ notebook) reproduces the published reference curve
`ens_mean_vs_era5_240x121_2022.nc` for IFS ENS ensemble-mean T2M 2022 with
**max relative deviation 1.6e-14 over all 34 regions × 61 lead times** — float
noise. Grid assertions ran before any metric (L-001 rule) and passed
(`output/reports/wb2_replication_grid_checks.md`); full numeric tables and
explanations: `output/reports/wb2_replication_report.md`; analysis notebook:
[WB2 replication](../notebooks/02_wb2_replication.ipynb).

The published reference embeds protocol choices that are **not documented in
the public WB2 repo**; we calibrated them empirically against the reference
curves themselves (experiments/EXP-003-wb2-protocol-calibration/, evidence in
`output/` there):

| protocol choice | calibrated value | match quality |
|---|---|---|
| init-time set averaged | 2022-01-01 00:00 .. 2022-12-15 12:00 (698 of 730 inits; exhaustive scan over all contiguous ranges, next-best ~2e-3) | 1.6e-14 |
| region boxes | 12 from public `scripts/evaluate.py`; 5 (`northern-africa`, `southern-africa`, `south-america`, `west-asia`, `south-east-asia`) identified by exhaustive box search — not public anywhere in the repo history | ~4–8e-16 per box, unique candidate |
| `_land` mask semantics | boolean `land_sea_mask > 0` (the public script's fractional default deviates ~10–20%) | ~1e-15 |
| ensemble mean | WB2-published `_mean.zarr` store (verified bit-exact vs the 50-member mean; computing it ourselves would need ~258 GB transfer vs the 1–10 GB ticket envelope) | bit-exact spot check |
| RMSE aggregation | spatial latitude-weighted mean of squared error per init → mean over inits → **sqrt after** (published `rmse.* == sqrt(mse.*)` exactly) | verified on the reference file |

Data: partial Zarr reads only (~3.4 GB total: IFS ENS ens-mean T2M 2022 subset,
ERA5 T2M 2022 + buffer + land-sea mask, reference NetCDF), fingerprinted in
`data/catalog.yaml` (ADR-002/003); DVC tracks the catalog, not the data.

## Open points

- [x] Pick the reference file for the first use case (`ens_mean_vs_era5_240x121_2022.nc` for IFS ENS — done in T-003)
- [x] Adopt WB2 region definitions (`weatherbench2.regions` semantics + `scripts/evaluate.py` boxes) as the common basis — done in T-003 (`wfe/regions.py`); 5 non-public boxes and the `_land` mask semantics calibrated empirically (see above)
- [ ] Fix the open longitude bug in the predecessor prototype (sibling-project-a;
      separate task outside this repo) so its Pangu-2022 comparison is clean again
- [ ] Event-definition decision (absolute vs. climatological quantile) → first
      Brier use case with reliability diagrams (T-004)
