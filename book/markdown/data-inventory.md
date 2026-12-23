---
title: Data inventory
---

# Data inventory: what already exists locally?

Status at project founding (2026-12-23). All paths relative to `~/research`;
the most important are also exposed as `external_*` properties in
`wfe/paths.py`. Access is read-only (see `project.yaml` → guardrails).

## ERA5 (observations / truth)

| Holding | Path | Extent |
|---|---|---|
| **Z500, 6-hourly, 1979–2019** (yearly zarrs) | `sibling-project-c/data/downloads/era5/z500_6h_years/` | 472 MB, 41 years — exactly covers the climatology period |
| **Germany, hourly** (monthly NetCDFs) | `sibling-project-b/data/inputs/era5_de_hourly/` | 1.3 GB, `era5_2018-10.nc` .. `era5_2026-03.nc` (+ wind snapshots) |
| SLP Atlantic, daily (+ climatology) | `sibling-project-e/data/downloads/era5_slp_atlantic_daily.zarr`, `..._climatology_daily.zarr` | — |
| Euro-Atlantic subset 2022 | `sibling-project-i/data/raw/era5_euro_atlantic_2022-11-15_2022-12-30.zarr` | — |
| further | `sibling-project-f/data/downloads/era5/`, `sibling-project-g/data/downloads/era5/` | — |

Remote alternative: WB2 ERA5 (`gs://weatherbench2/datasets/era5/...`,
6-hourly 1959–2023, global 1.5° grid) — anonymously accessible.

## Self-computed climatologies

| Holding | Path | Note |
|---|---|---|
| **Z500 climatology 6h, 1979–2019 (recomputed)** | `sibling-project-c/pipeline/31_z500_climatology_6h_recomputed.py` | script recomputes from the ERA5 Z500 zarrs above; check against Grams climatology on the 1.5° grid |
| WB Z500 climatology (downloads) | `sibling-project-c/pipeline/15_download_wb_z500_climatology.py`, `24_..._6h.py` | ready-made WB climatology as reference |
| SLP climatology (daily) | `sibling-project-e/data/downloads/era5_slp_climatology_daily.zarr` | — |
| Wind bias climatologies 10 m/100 m | `sibling-project-h/data-hub/data/wind-bias/wind_bias_climatology_era5_*.nc`, `sibling-project-g/data/downloads/wind-bias/climatology_era5_*` | for wind applications |

**Gap (deliberately open):** event metrics (Brier) need climatology
**quantiles** (e.g. p10 of T2M per grid point × day × hour). The local
climatologies are means; the public WB climatology is too. → computing our own
quantile climatology from ERA5 is a planned pipeline step (methodology
template: `sibling-project-d`).

## Forecasts (local holdings)

| Holding | Path | Extent |
|---|---|---|
| **IFS Extended Range, Germany** | `sibling-project-b/data/inputs/swst/ifs_ext_de/` | 1232 NetCDFs (one file per init date), 2022-03-07 .. 2026-06-26, 155 MB; Mon/Thu pattern |
| **IFS ENS, Germany** | `sibling-project-b/data/inputs/swst/ifs_ens_de/` | 3.5 GB |
| Download/extraction scripts | `sibling-project-b/reference/synthetic-weather-trading/pipeline/01_download_ifs_ext.py`, `01_download_ifs_ens.py`, `21_extract_ifs_ext_daily.py` | reusable |

Remote alternative: WB2 GCS (Pangu, GenCast, IFS ENS, IFS Extended Range,
HRES, GraphCast, Aurora, NeuralGCM …) — see
[data requirements](data-requirements.md).

## Ready-made benchmark results (Google)

`gs://weatherbench2/benchmark_results/` — 377 NetCDF files with precomputed
metrics per model/truth/grid/year. Details and naming scheme:
[WB2 comparison](wb2-benchmark.md). This is the yardstick against which own
evaluation results are checked in this project.
