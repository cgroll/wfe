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
   (demonstrated in `sibling-project-a/pipeline/05_analyse_results.py` for
   Pangu 2022 — an old note there documents ~30 % RMSE deviation from
   latitude weighting, addressed with the `UniformGridRegion`).
4. **Explain deviations:** domain (region definition!), weights,
   climatology period, lead selection — every deviation must have a nameable
   cause.

**Important caveat from the bug history:** the comparison is only as good as
our own data basis. In the `sibling-project-a` prototype the ACC comparison
"ours vs. WB2 ref" ran on a mutilated domain (19 instead of 37 longitudes) —
the curves still looked plausible. **Therefore: grid assertions before any
comparison** (see [data requirements](data-requirements.md), learning L-001).

## Extended Range: data yes, ready-made results no

For `ifs_extended_range` the dataset exists (50 members, 2×/week, leads
0–46 days, 2016–2022, plus daily/weekly/biweekly aggregates and reforecasts),
but **none** of the 377 benchmark files covers Extended Range. Evaluating
there means computing ourselves — and paying special attention to the
`prediction_timedelta` **unit** (days, not hours).

## Open points

- [ ] Pick the reference file for the first use case (proposal:
      `ens_mean_vs_era5_240x121_2022.nc` for IFS ENS; a own Germany bounding
      box is **not** directly comparable to the WB2 region `europe` — align
      region definitions!)
- [ ] Adopt WB2 region definitions (`weatherbench2.regions`) as the common
      basis instead of own bounding boxes
- [ ] Fix the open longitude bug in `sibling-project-a` (separate task) so
      its Pangu-2022 comparison is clean again
