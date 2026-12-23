# Grid consistency check report

Generated: 2026-12-23 16:59 UTC by `pipeline/01_check_data_access.py` (DVC stage `check_data_access`, ticket T-001).

Every evaluation dataset must pass through this checked access path (`wfe/data_access.py`) before any metric is computed — learning L-001 (xarray inner+exact joins drop mismatched coordinates silently) makes grid assertions mandatory.

## Verification summary

| # | verification | result |
|---|---|---|
| 1 | C1 raw pair fails loudly on longitude convention | PASS |
| 2 | C2 normalized pair passes as safe subset | PASS |
| 3 | D1 grid differences between the two IFS ENS holdings are flagged | PASS |
| 4 | D2 ensemble dimension difference is flagged (WB2 'number' vs local aggregated) | PASS |
| 5 | D3 lead-time representation difference is flagged (WB2 prediction_timedelta int64 hours vs local lead_hours int32) | PASS |
| 6 | D4 WB2 prediction_timedelta (int64, hours) converts to timedelta64 | PASS |
| 7 | E1 L-001 old pair fails loudly (not silently) | PASS |
| 8 | E2 exact-join simulation reproduces 19 of 37 longitudes | PASS |
| 9 | E3 real xarray subtraction keeps exactly 19 longitudes | PASS |
| 10 | E4a normalization fixes the float-noise join loss (19 -> 29 survivors) | PASS |
| 11 | E4b domain truncation still fails loudly after normalization | PASS |
| 12 | F1 old forecast vs observations passes | PASS |
| 13 | F2 WB2 era5 vs WB2 climatology passes | PASS |

**Overall: ALL VERIFICATIONS PASSED** (must-pass checks must pass; the L-001 must-fail checks must fail loudly).

## A/B: one WB2 dataset + one local holding

### A/B: dataset summaries via the checked access path

- **wb2_era5_6h_240x121** (`gs://weatherbench2/datasets/era5/1959-2023_01_10-6h-240x121_equiangular_with_poles_conservative.zarr`)
  - sizes: `{'time': 93544, 'longitude': 240, 'latitude': 121, 'level': 13}`
  - longitude: convention **0..360**, range (0.0, 358.5)
  - latitude range: (-90.0, 90.0)
  - ensemble dim: `None` | lead time: `None`
- **local_era5_z500 (2019.zarr)** (`/home/user/research/sibling-project-c/data/downloads/era5/z500_6h_years/2019.zarr`)
  - sizes: `{'time': 1460, 'latitude': 41, 'longitude': 81}`
  - longitude: convention **-180..180**, range (-79.5, 40.5)
  - latitude range: (29.999999999999993, 90.0)
  - ensemble dim: `None` | lead time: `None`

| check | status | message |
|---|---|---|
| access_path | PASS | WB2 dataset opened anonymously via open_wb2(); local holding opened via open_local() with paths from wfe/paths.py (no hardcoded absolute paths) |
| wb2_longitude_convention | PASS | WB2 store uses longitude convention 0..360 (range (0.0, 358.5)) — must be normalized before combining with -180..180 holdings |
| local_longitude_convention | PASS | local holding uses longitude convention -180..180 (range (-79.5, 40.5)) |

**Verdict: OK**

## C1: WB2 era5 vs local Z500 — RAW (no normalization)

### check_grid: wb2_era5  vs  local_z500  (expect=subset)

- **wb2_era5** (`gs://weatherbench2/datasets/era5/1959-2023_01_10-6h-240x121_equiangular_with_poles_conservative.zarr`)
  - sizes: `{'time': 93544, 'longitude': 240, 'latitude': 121, 'level': 13}`
  - longitude: convention **0..360**, range (0.0, 358.5)
  - latitude range: (-90.0, 90.0)
  - ensemble dim: `None` | lead time: `None`
- **local_z500** (`/home/user/research/sibling-project-c/data/downloads/era5/z500_6h_years/2019.zarr`)
  - sizes: `{'time': 1460, 'latitude': 41, 'longitude': 81}`
  - longitude: convention **-180..180**, range (-79.5, 40.5)
  - latitude range: (29.999999999999993, 90.0)
  - ensemble dim: `None` | lead time: `None`

| check | status | message |
|---|---|---|
| coord_presence | PASS | both datasets have longitude and latitude |
| longitude_convention | **FAIL** | convention mismatch: wb2_era5 uses 0..360, local_z500 uses -180..180. xarray joins inner+exact: combining them now silently drops longitudes (L-001 cause 1). Call normalize_longitude() on both first, then re-check. |
| coordinate_lengths | PASS | subset mode: other longitude n=81 (ref 240), latitude n=41 (ref 121) |
| allclose[longitude] | PASS | local_z500's longitude values are contained in wb2_era5's within atol=1e-06 |
| allclose[latitude] | PASS | local_z500's latitude values are contained in wb2_era5's within atol=1e-06 |
| exact_join[longitude] | **FAIL** | xarray inner+exact join keeps only 28 of 81 expected longitude values ( wb2_era5 n=240, local_z500 n=81 ) — silent data loss (L-001 failure mode). allclose may still pass; the join is float-exact. Normalize + de-noise both sides (normalize_longitude) and re-check. |
| exact_join[latitude] | PASS | xarray inner join keeps all 41 expected latitude values |
| ensemble_dimension | PASS | neither dataset has an ensemble dim |

**Verdict: FAILED — do not combine these datasets without explicit harmonization.**

## C2: WB2 era5 vs local Z500 — after normalize_longitude (expect=subset)

### check_grid: wb2_era5_norm  vs  local_z500_norm  (expect=subset)

- **wb2_era5_norm** (`gs://weatherbench2/datasets/era5/1959-2023_01_10-6h-240x121_equiangular_with_poles_conservative.zarr`)
  - sizes: `{'time': 93544, 'longitude': 240, 'latitude': 121, 'level': 13}`
  - longitude: convention **-180..180**, range (-180.0, 178.5)
  - latitude range: (-90.0, 90.0)
  - ensemble dim: `None` | lead time: `None`
- **local_z500_norm** (`/home/user/research/sibling-project-c/data/downloads/era5/z500_6h_years/2019.zarr`)
  - sizes: `{'time': 1460, 'latitude': 41, 'longitude': 81}`
  - longitude: convention **-180..180**, range (-79.5, 40.5)
  - latitude range: (29.999999999999993, 90.0)
  - ensemble dim: `None` | lead time: `None`

| check | status | message |
|---|---|---|
| coord_presence | PASS | both datasets have longitude and latitude |
| longitude_convention | PASS | conventions compatible (wb2_era5_norm: -180..180, local_z500_norm: -180..180) |
| coordinate_lengths | PASS | subset mode: other longitude n=81 (ref 240), latitude n=41 (ref 121) |
| allclose[longitude] | PASS | local_z500_norm's longitude values are contained in wb2_era5_norm's within atol=1e-06 |
| allclose[latitude] | PASS | local_z500_norm's latitude values are contained in wb2_era5_norm's within atol=1e-06 |
| exact_join[longitude] | PASS | xarray inner join keeps all 81 expected longitude values |
| exact_join[latitude] | PASS | xarray inner join keeps all 41 expected latitude values |
| ensemble_dimension | PASS | neither dataset has an ensemble dim |

**Verdict: OK**

## D: ensemble & lead-time conventions — WB2 ifs_ens vs local 2020-10-15.nc

### check_grid: wb2_ifs_ens  vs  local_ifs_ens_de (2020-10-15.nc)  (expect=same)

- **wb2_ifs_ens** (`gs://weatherbench2/datasets/ifs_ens/2018-2022-240x121_equiangular_with_poles_conservative.zarr`)
  - sizes: `{'time': 3652, 'number': 50, 'prediction_timedelta': 61, 'longitude': 240, 'latitude': 121, 'level': 3}`
  - longitude: convention **0..360**, range (0.0, 358.5)
  - latitude range: (-90.0, 90.0)
  - ensemble dim: `number` | lead time: `{'name': 'prediction_timedelta', 'dtype': 'int64', 'unit': 'hours', 'size': 61, 'first_values': ['0', '6', '12', '18']}`
- **local_ifs_ens_de (2020-10-15.nc)** (`/home/user/research/sibling-project-b/data/inputs/swst/ifs_ens_de/2020-10-15.nc`)
  - sizes: `{'lead_hours': 85, 'latitude': 35, 'longitude': 37}`
  - longitude: convention **ambiguous**, range (6.0, 15.0)
  - latitude range: (47.0, 55.5)
  - ensemble dim: `None` | lead time: `{'name': 'lead_hours', 'dtype': 'int32', 'unit': None, 'size': 85, 'first_values': ['0', '3', '6', '9']}`

| check | status | message |
|---|---|---|
| coord_presence | PASS | both datasets have longitude and latitude |
| longitude_convention | PASS | conventions compatible (wb2_ifs_ens: 0..360, local_ifs_ens_de (2020-10-15.nc): ambiguous) |
| coordinate_lengths | **FAIL** | length mismatch: longitude 240 vs 37, latitude 121 vs 35 — an inner join silently truncates to the smaller grid (L-001 domain truncation). |
| allclose[longitude] | **FAIL** | longitude values differ beyond atol=1e-06 — genuinely different grids |
| allclose[latitude] | **FAIL** | latitude values differ beyond atol=1e-06 — genuinely different grids |
| exact_join[longitude] | **FAIL** | xarray inner+exact join keeps only 4 of 240 expected longitude values ( wb2_ifs_ens n=240, local_ifs_ens_de (2020-10-15.nc) n=37 ) — silent data loss (L-001 failure mode). allclose may still pass; the join is float-exact. Normalize + de-noise both sides (normalize_longitude) and re-check. |
| exact_join[latitude] | **FAIL** | xarray inner+exact join keeps only 1 of 121 expected latitude values ( wb2_ifs_ens n=121, local_ifs_ens_de (2020-10-15.nc) n=35 ) — silent data loss (L-001 failure mode). allclose may still pass; the join is float-exact. Normalize + de-noise both sides (normalize_longitude) and re-check. |
| ensemble_dimension | WARN | only one side has an ensemble dim (wb2_ifs_ens: number, local_ifs_ens_de (2020-10-15.nc): None) — aggregation/broadcasting must be explicit |
| lead_time_unit[local_ifs_ens_de (2020-10-15.nc)] | WARN | lead time 'lead_hours' is int32 without a 'units' attribute — unit must be confirmed per dataset before conversion (hours for ifs_ens, days for ifs_extended_range) |
| lead_time_unit | PASS | lead time: wb2_ifs_ens 'prediction_timedelta' (int64, unit=hours); local_ifs_ens_de (2020-10-15.nc) 'lead_hours' (int32, unit=None) |

> WB2 ifs_ens: ensemble dim 'number' (n=50), prediction_timedelta int64 with units='hours' -> convert_prediction_timedelta() yields timedelta64[s]. Local IFS ENS DE files store lead_hours (int32, no units attribute) and aggregated members (t2m_control/t2m_mean/t2m_std) — both representations must be harmonized explicitly before any combined evaluation.

**Verdict: FAILED — do not combine these datasets without explicit harmonization.**

## E1: L-001 reproduction — old forecast vs old climatology (MUST FAIL LOUDLY)

### check_grid: old_forecast  vs  old_climatology  (expect=same)

- **old_forecast** (`/home/user/research/sibling-project-a/data/downloads/forecasts/pangu_europe_2022-01-01_2022-12-31/data.zarr`)
  - sizes: `{'time': 730, 'prediction_timedelta': 40, 'longitude': 37, 'latitude': 27, 'level': 1}`
  - longitude: convention **-180..180**, range (-12.0, 42.0)
  - latitude range: (36.0, 74.99999999999997)
  - ensemble dim: `None` | lead time: `{'name': 'prediction_timedelta', 'dtype': 'timedelta64[s]', 'unit': 'timedelta64', 'size': 40, 'first_values': ['21600 seconds', '43200 seconds', '64800 seconds', '86400 seconds']}`
- **old_climatology** (`/home/user/research/sibling-project-a/data/downloads/climatology/europe/data.zarr`)
  - sizes: `{'hour': 4, 'dayofyear': 366, 'longitude': 29, 'latitude': 27, 'level': 1}`
  - longitude: convention **ambiguous**, range (0.0, 41.99999999999999)
  - latitude range: (36.0, 74.99999999999997)
  - ensemble dim: `None` | lead time: `None`

| check | status | message |
|---|---|---|
| coord_presence | PASS | both datasets have longitude and latitude |
| longitude_convention | PASS | conventions compatible (old_forecast: -180..180, old_climatology: ambiguous) |
| coordinate_lengths | **FAIL** | length mismatch: longitude 37 vs 29, latitude 27 vs 27 — an inner join silently truncates to the smaller grid (L-001 domain truncation). |
| allclose[longitude] | **FAIL** | longitude values differ beyond atol=1e-06 — genuinely different grids |
| allclose[latitude] | PASS | nominal latitude values equal within atol=1e-06 |
| exact_join[longitude] | **FAIL** | xarray inner+exact join keeps only 19 of 37 expected longitude values ( old_forecast n=37, old_climatology n=29 ) — silent data loss (L-001 failure mode). allclose may still pass; the join is float-exact. Normalize + de-noise both sides (normalize_longitude) and re-check. |
| exact_join[latitude] | PASS | xarray inner join keeps all 27 expected latitude values |
| ensemble_dimension | PASS | neither dataset has an ensemble dim |
| region_coverage[old_forecast] | PASS | covers region lon[-12.5, 42.5] lat[35.0, 75.0] |
| region_coverage[old_climatology] | **FAIL** | does NOT cover region lon[-12.5, 42.5] lat[35.0, 75.0]: has lon[0.0, 42.0] lat[36.0, 74.99999999999997] — domain truncated (L-001 cause 1) |

> Real xarray subtraction forecast - climatology on one slice keeps **19 of 37 longitudes** (surviving: [0.0, 1.5, 3.0, 4.5, 6.0, 9.0, 12.0, 13.5, 18.0, 19.5, 22.5, 24.0, 27.0, 28.5, 31.5, 34.5, 36.0, 39.0, 40.5]) — this is the ACC-on-19/37 failure mode of learning L-001, reproduced on the old artifact.

**Verdict: FAILED — do not combine these datasets without explicit harmonization.**

## E4: same pair after normalize_longitude (noise fixed, truncation remains)

### check_grid: old_forecast_norm  vs  old_climatology_norm  (expect=same)

- **old_forecast_norm** (`/home/user/research/sibling-project-a/data/downloads/forecasts/pangu_europe_2022-01-01_2022-12-31/data.zarr`)
  - sizes: `{'time': 730, 'prediction_timedelta': 40, 'longitude': 37, 'latitude': 27, 'level': 1}`
  - longitude: convention **-180..180**, range (-12.0, 42.0)
  - latitude range: (36.0, 74.99999999999997)
  - ensemble dim: `None` | lead time: `{'name': 'prediction_timedelta', 'dtype': 'timedelta64[s]', 'unit': 'timedelta64', 'size': 40, 'first_values': ['21600 seconds', '43200 seconds', '64800 seconds', '86400 seconds']}`
- **old_climatology_norm** (`/home/user/research/sibling-project-a/data/downloads/climatology/europe/data.zarr`)
  - sizes: `{'hour': 4, 'dayofyear': 366, 'longitude': 29, 'latitude': 27, 'level': 1}`
  - longitude: convention **ambiguous**, range (0.0, 42.0)
  - latitude range: (36.0, 74.99999999999997)
  - ensemble dim: `None` | lead time: `None`

| check | status | message |
|---|---|---|
| coord_presence | PASS | both datasets have longitude and latitude |
| longitude_convention | PASS | conventions compatible (old_forecast_norm: -180..180, old_climatology_norm: ambiguous) |
| coordinate_lengths | **FAIL** | length mismatch: longitude 37 vs 29, latitude 27 vs 27 — an inner join silently truncates to the smaller grid (L-001 domain truncation). |
| allclose[longitude] | **FAIL** | longitude values differ beyond atol=1e-06 — genuinely different grids |
| allclose[latitude] | PASS | nominal latitude values equal within atol=1e-06 |
| exact_join[longitude] | **FAIL** | xarray inner+exact join keeps only 29 of 37 expected longitude values ( old_forecast_norm n=37, old_climatology_norm n=29 ) — silent data loss (L-001 failure mode). allclose may still pass; the join is float-exact. Normalize + de-noise both sides (normalize_longitude) and re-check. |
| exact_join[latitude] | PASS | xarray inner join keeps all 27 expected latitude values |
| ensemble_dimension | PASS | neither dataset has an ensemble dim |
| region_coverage[old_forecast_norm] | PASS | covers region lon[-12.5, 42.5] lat[35.0, 75.0] |
| region_coverage[old_climatology_norm] | **FAIL** | does NOT cover region lon[-12.5, 42.5] lat[35.0, 75.0]: has lon[0.0, 42.0] lat[36.0, 74.99999999999997] — domain truncated (L-001 cause 1) |

**Verdict: FAILED — do not combine these datasets without explicit harmonization.**

## F1: positive control — old forecast vs old observations (both normalized)

### check_grid: old_forecast  vs  old_observations  (expect=same)

- **old_forecast** (`/home/user/research/sibling-project-a/data/downloads/forecasts/pangu_europe_2022-01-01_2022-12-31/data.zarr`)
  - sizes: `{'time': 730, 'prediction_timedelta': 40, 'longitude': 37, 'latitude': 27, 'level': 1}`
  - longitude: convention **-180..180**, range (-12.0, 42.0)
  - latitude range: (36.0, 74.99999999999997)
  - ensemble dim: `None` | lead time: `{'name': 'prediction_timedelta', 'dtype': 'timedelta64[s]', 'unit': 'timedelta64', 'size': 40, 'first_values': ['21600 seconds', '43200 seconds', '64800 seconds', '86400 seconds']}`
- **old_observations** (`/home/user/research/sibling-project-a/data/downloads/observations/europe_2022-01-01_2022-12-31/data.zarr`)
  - sizes: `{'time': 1500, 'longitude': 37, 'latitude': 27, 'level': 1}`
  - longitude: convention **-180..180**, range (-12.0, 42.0)
  - latitude range: (36.0, 74.99999999999997)
  - ensemble dim: `None` | lead time: `None`

| check | status | message |
|---|---|---|
| coord_presence | PASS | both datasets have longitude and latitude |
| longitude_convention | PASS | conventions compatible (old_forecast: -180..180, old_observations: -180..180) |
| coordinate_lengths | PASS | longitude n=37, latitude n=27 on both sides |
| allclose[longitude] | PASS | nominal longitude values equal within atol=1e-06 |
| allclose[latitude] | PASS | nominal latitude values equal within atol=1e-06 |
| exact_join[longitude] | PASS | xarray inner join keeps all 37 expected longitude values |
| exact_join[latitude] | PASS | xarray inner join keeps all 27 expected latitude values |
| ensemble_dimension | PASS | neither dataset has an ensemble dim |
| region_coverage[old_forecast] | PASS | covers region lon[-12.5, 42.5] lat[35.0, 75.0] |
| region_coverage[old_observations] | PASS | covers region lon[-12.5, 42.5] lat[35.0, 75.0] |

**Verdict: OK**

## F2: positive control — WB2 era5 vs WB2 hourly climatology (same 240x121 grid)

### check_grid: wb2_era5  vs  wb2_climatology  (expect=same)

- **wb2_era5** (`gs://weatherbench2/datasets/era5/1959-2023_01_10-6h-240x121_equiangular_with_poles_conservative.zarr`)
  - sizes: `{'time': 93544, 'longitude': 240, 'latitude': 121, 'level': 13}`
  - longitude: convention **0..360**, range (0.0, 358.5)
  - latitude range: (-90.0, 90.0)
  - ensemble dim: `None` | lead time: `None`
- **wb2_climatology** (`gs://weatherbench2/datasets/era5-hourly-climatology/1990-2019_6h_240x121_equiangular_with_poles_conservative.zarr`)
  - sizes: `{'hour': 4, 'dayofyear': 366, 'longitude': 240, 'latitude': 121, 'level': 13}`
  - longitude: convention **0..360**, range (0.0, 358.5)
  - latitude range: (-90.0, 90.0)
  - ensemble dim: `None` | lead time: `None`

| check | status | message |
|---|---|---|
| coord_presence | PASS | both datasets have longitude and latitude |
| longitude_convention | PASS | conventions compatible (wb2_era5: 0..360, wb2_climatology: 0..360) |
| coordinate_lengths | PASS | longitude n=240, latitude n=121 on both sides |
| allclose[longitude] | PASS | nominal longitude values equal within atol=1e-06 |
| allclose[latitude] | PASS | nominal latitude values equal within atol=1e-06 |
| exact_join[longitude] | PASS | xarray inner join keeps all 240 expected longitude values |
| exact_join[latitude] | PASS | xarray inner join keeps all 121 expected latitude values |
| ensemble_dimension | PASS | neither dataset has an ensemble dim |

**Verdict: OK**
