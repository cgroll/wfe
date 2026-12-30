---
title: Data inventory
---

# Data inventory: what already exists locally?

Status at project founding (2026-12-23). External holdings (sibling projects)
are referenced by **logical key** — the real local absolute paths live in the
gitignored `wfe/external_paths.local.yaml` (structure template:
`wfe/external_paths.example.yaml`) and are displayed as `external://<key>`.
The most important holdings are also exposed as `external_*` properties in
`wfe/paths.py`. Access is read-only (see `project.yaml` → guardrails).

## ERA5 (observations / truth)

| Holding | Reference | Extent |
|---|---|---|
| **Z500, 6-hourly, 1979–2019** (yearly zarrs) | `external://era5_z500_6h` (sibling-project-c) | 472 MB, 41 years — exactly covers the climatology period |
| **Germany, hourly** (monthly NetCDFs) | `external://era5_de_hourly` (sibling-project-b) | 1.3 GB, `era5_2018-10.nc` .. `era5_2026-03.nc` (+ wind snapshots) |
| SLP Atlantic, daily (+ climatology) | sibling-project-e | — |
| Euro-Atlantic subset 2022 | sibling-project-i | — |
| further | sibling-project-f, sibling-project-g | — |

Remote alternative: WB2 ERA5 (`gs://weatherbench2/datasets/era5/...`,
6-hourly 1959–2023, global 1.5° grid) — anonymously accessible.

## Self-computed climatologies

| Holding | Reference | Note |
|---|---|---|
| **Z500 climatology 6h, 1979–2019 (recomputed)** | sibling-project-c pipeline (`31_z500_climatology_6h_recomputed.py`) | script recomputes from the ERA5 Z500 zarrs above; check against the sibling project's own Z500 climatology on the 1.5° grid |
| WB Z500 climatology (downloads) | sibling-project-c pipeline (`15_download_wb_z500_climatology.py`, `24_..._6h.py`) | ready-made WB climatology as reference |
| SLP climatology (daily) | sibling-project-e | — |
| Wind bias climatologies 10 m/100 m | `wind_bias_climatology_era5_*.nc` (sibling-project-h), `climatology_era5_*` (sibling-project-g) | for wind applications |

**Gap (deliberately open):** event metrics (Brier) need climatology
**quantiles** (e.g. p10 of T2M per grid point × day × hour). The local
climatologies are means; the public WB climatology is too. → computing our own
quantile climatology from ERA5 is a planned pipeline step (methodology
template: sibling-project-d).

## Forecasts (local holdings)

| Holding | Reference | Extent |
|---|---|---|
| **IFS Extended Range, Germany** | `external://ifs_ext_de` (sibling-project-b) | 1232 NetCDFs (one file per init date), 2022-03-07 .. 2026-06-26, 155 MB; Mon/Thu pattern |
| **IFS ENS, Germany** | `external://ifs_ens_de` (sibling-project-b) | 3.5 GB |
| Download/extraction scripts | sibling-project-b reference pipeline (`01_download_ifs_ext.py`, `01_download_ifs_ens.py`, `21_extract_ifs_ext_daily.py`) | reusable |

Remote alternative: WB2 GCS (Pangu, GenCast, IFS ENS, IFS Extended Range,
HRES, GraphCast, Aurora, NeuralGCM …) — see
[data requirements](data-requirements.md).

## Ready-made benchmark results (Google)

`gs://weatherbench2/benchmark_results/` — 377 NetCDF files with precomputed
metrics per model/truth/grid/year. Details and naming scheme:
[WB2 comparison](wb2-benchmark.md). This is the yardstick against which own
evaluation results are checked in this project.
