### T-004 grid assertions (BEFORE any metric, L-001 rule)

- **member forecast (wb2_ifs_ens_t2m_members_europe_2022m01)** (`/home/user/research/weather-forecast-evaluation/data/raw/wb2_ifs_ens_t2m_members_europe_2022m01.zarr`)
  - sizes: `{'time': 20, 'number': 50, 'prediction_timedelta': 61, 'longitude': 37, 'latitude': 27}`
  - longitude: convention **-180..180**, range (-12.0, 42.0)
  - latitude range: (36.0, 75.0)
  - ensemble dim: `number` | lead time: `{'name': 'prediction_timedelta', 'dtype': 'int64', 'unit': 'hours', 'size': 61, 'first_values': ['0', '6', '12', '18']}`
- **ERA5 truth (wb2_era5_t2m_europe_2022m01_truth)** (`/home/user/research/weather-forecast-evaluation/data/raw/wb2_era5_t2m_europe_2022m01_truth.zarr`)
  - sizes: `{'time': 137, 'longitude': 37, 'latitude': 27}`
  - longitude: convention **-180..180**, range (-12.0, 42.0)
  - latitude range: (36.0, 75.0)
  - ensemble dim: `None` | lead time: `None`
- **event thresholds** (`/home/user/research/weather-forecast-evaluation/data/processed/t004_event_thresholds_europe_2022m01.nc`)
  - sizes: `{'init_time': 20, 'lead_time': 61, 'latitude': 27, 'longitude': 37, 'dayofyear': 366, 'hour': 4}`
  - longitude: convention **-180..180**, range (-12.0, 42.0)
  - latitude range: (36.0, 75.0)
  - ensemble dim: `None` | lead time: `{'name': 'lead_time', 'dtype': 'int64', 'unit': 'hours', 'size': 61, 'first_values': ['0', '6', '12', '18']}`

| check | status | message |
|---|---|---|
| coord_presence | PASS | both datasets have longitude and latitude |
| longitude_convention | PASS | conventions compatible (member forecast (wb2_ifs_ens_t2m_members_europe_2022m01): -180..180, ERA5 truth (wb2_era5_t2m_europe_2022m01_truth): -180..180) |
| coordinate_lengths | PASS | longitude n=37, latitude n=27 on both sides |
| allclose[longitude] | PASS | nominal longitude values equal within atol=1e-06 |
| allclose[latitude] | PASS | nominal latitude values equal within atol=1e-06 |
| exact_join[longitude] | PASS | xarray inner join keeps all 37 expected longitude values |
| exact_join[latitude] | PASS | xarray inner join keeps all 27 expected latitude values |
| ensemble_dimension | WARN | only one side has an ensemble dim (member forecast (wb2_ifs_ens_t2m_members_europe_2022m01): number, ERA5 truth (wb2_era5_t2m_europe_2022m01_truth): None) — aggregation/broadcasting must be explicit |
| region_coverage[member forecast (wb2_ifs_ens_t2m_members_europe_2022m01)] | PASS | covers region lon[-12.5, 42.5] lat[35.0, 75.0] |
| region_coverage[ERA5 truth (wb2_era5_t2m_europe_2022m01_truth)] | PASS | covers region lon[-12.5, 42.5] lat[35.0, 75.0] |
| coord_presence | PASS | both datasets have longitude and latitude |
| longitude_convention | PASS | conventions compatible (member forecast (wb2_ifs_ens_t2m_members_europe_2022m01): -180..180, event thresholds: -180..180) |
| coordinate_lengths | PASS | longitude n=37, latitude n=27 on both sides |
| allclose[longitude] | PASS | nominal longitude values equal within atol=1e-06 |
| allclose[latitude] | PASS | nominal latitude values equal within atol=1e-06 |
| exact_join[longitude] | PASS | xarray inner join keeps all 37 expected longitude values |
| exact_join[latitude] | PASS | xarray inner join keeps all 27 expected latitude values |
| ensemble_dimension | WARN | only one side has an ensemble dim (member forecast (wb2_ifs_ens_t2m_members_europe_2022m01): number, event thresholds: None) — aggregation/broadcasting must be explicit |
| lead_time_unit | PASS | lead time: member forecast (wb2_ifs_ens_t2m_members_europe_2022m01) 'prediction_timedelta' (int64, unit=hours); event thresholds 'lead_time' (int64, unit=hours) |
| region_coverage[member forecast (wb2_ifs_ens_t2m_members_europe_2022m01)] | PASS | covers region lon[-12.5, 42.5] lat[35.0, 75.0] |
| region_coverage[event thresholds] | PASS | covers region lon[-12.5, 42.5] lat[35.0, 75.0] |
| lead_time_alignment | PASS | forecast prediction_timedelta == thresholds lead_time (61 leads, 0..360 h) |
| ensemble_members | PASS | ensemble dim 'number' with 50 members (expected 50) |
| latitude_weights | PASS | latitude_weights present on the forecast store: n=27, finite and positive (full-grid weights sliced to the box, WB2 semantics) |
| bss_reference_fields | PASS | ref_freq_p10/ref_freq_frost present in the thresholds artifact (BSS reference) |
| truth_availability | PASS | 1220/1220 valid times (init+lead) present in the truth store |

**Verdict: OK**
