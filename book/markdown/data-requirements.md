---
title: Data requirements
---

# Which data is needed for what — and where does it come from?

Every metric has data prerequisites. This chapter records what is needed and
where it comes from (local holdings: [data inventory](data-inventory.md)).

## The three data roles

| Role | Needed for | Typical source |
|---|---|---|
| **Truth / observation** | every metric: the "true" state to score against | ERA5 reanalysis (6-hourly) |
| **Forecast** | the model being evaluated | WB2 GCS (Pangu, GenCast, IFS ENS, HRES, …) or own runs |
| **Climatology** | ACC (anomalies!), event quantiles, Brier skill reference, SEEPS | ERA5-based, 30-year period |

**Rule of thumb:** whoever computes anomalies needs a climatology — and it
must come from somewhere. "Somewhere" is either the ready-made WB2 store or a
climatology computed from ERA5 ourselves.

## WeatherBench 2 as a data source (remote, anonymous)

All WB2 data lives publicly in `gs://weatherbench2/datasets/` (Zarr,
anonymous access via `gcsfs`, grid 240×121 = 1.5°):

| Dataset | Content | Note |
|---|---|---|
| `era5/1959-2023_01_10-6h-...` | ERA5 truth, 6-hourly, 1959–2023 | standard truth |
| `era5-hourly-climatology/1990-2019_6h-...` | climatology 1990–2019 by day-of-year × hour (00/06/12/18 UTC) | **means only** (+ SEEPS fields for precipitation); no stds/quantiles |
| `pangu/2018-2022_0012-...` | Pangu-Weather, inits 00+12 UTC, leads 6–240 h in 6-h steps | deterministic |
| `gencast/2020-...` | GenCast, 50 members (`sample`), 12-h steps to 360 h | ensemble |
| `ifs_ens/2018-2022-...` (also 2016–2024) | IFS ENS, 50 members (`number`), 6-h steps to 360 h | ensemble |
| `ifs_extended_range/` | IFS Extended Range, 50 members, inits 2×/week (Mon+Thu), leads 0–46 **days** | `raw/`, `daily/`, `weekly/`, `biweekly/` + reforecasts |
| `hres/`, `hres_t0/` | ECMWF HRES forecast resp. analysis | alternative truth (`_vs_hres_t0` benchmark files) |

## Temporal alignment: valid_time = init + lead

Forecasts are stored by **init time** and **lead time**; observations by
**valid time**. To compare, the following must hold:

```
valid_time = init_time + lead_time   →   truth.sel(time=valid_time)
```

Practical consequences:

- The truth extraction needs a **buffer** beyond the period end
  (`end + max_lead_hours`), otherwise late valid times are missing.
- `prediction_timedelta` is stored as int64 in the GCS stores and must be
  converted to `timedelta64` before WB2's `apply_time_conventions` —
  **check the unit per dataset** (hours for `ifs_ens`, days for
  `ifs_extended_range`!).
- Init frequency is model-dependent: Pangu/IFS ENS daily 00+12 UTC, Extended
  Range only 2× per week. Comparisons must be cut to common init and lead
  times.

## Spatial harmonization: the grid and its traps

**Good news:** WB2 delivers all datasets already on the same 1.5° grid
(240×121, "equiangular with poles", conservatively remapped) — **no
regridding needed**, only regional subsets.

**The traps** (all really occurred in the predecessor prototype
(sibling-project-a); recorded as learning L-001):

1. **Longitude convention:** GCS stores use 0..360°, configs often
   −180..180°. Normalizing only some datasets silently cuts regions
   (e.g. Europe only 0..42 °E instead of −12..42 °E).
2. **Float precision:** the same nominal coordinate can be stored differently
   in different stores (`7.5` vs `7.499999999999999`). xarray joins
   **inner and exact** on arithmetic → coordinates that are not bitwise equal
   disappear **silently**. In the predecessor prototype's ACC only 19 of 37
   longitudes survived this way.
3. **Ensemble dimension:** named `sample` (GenCast) or `number` (IFS ENS).
4. **Latitude weights:** for regional subsets, area weights must be computed
   from the actual grid step (sin-based), not from WB2's default (±90°
   extension).

**Consequence for this framework:** before every evaluation, grid assertions
run (equal coordinate lengths + `allclose` with tolerance, ensemble dimension
check, unified longitude convention) — fail loudly instead of silently
corrupting. **Implemented in T-001** as the single checked access path
`wfe/data_access.py` (`open_wb2` / `open_local` / `normalize_longitude` /
`check_grid` / `assert_grid`): the exact inner-join simulation catches what
`allclose` misses, and `assert_grid` raises `GridMismatchError` in any
evaluation stage. DVC stage `check_data_access` writes the report to
`output/reports/grid_check_report.md` and reproduces the L-001 failure mode
(19 of 37 longitudes) on the old predecessor-prototype (sibling-project-a)
climatology artifact;
the notebook [Grid checks in action](../notebooks/02_grid_checks.ipynb) shows
the checks running on real data. Tests: `uv run pytest tests/ -v`.
