### check_grid: forecast (wb2_ifs_ens_t2m_2022)  vs  truth (wb2_era5_t2m_2022)  (expect=same)

- **forecast (wb2_ifs_ens_t2m_2022)** (`/home/user/research/weather-forecast-evaluation/data/raw/wb2_ifs_ens_t2m_2022.zarr`)
  - sizes: `{'time': 730, 'prediction_timedelta': 61, 'longitude': 240, 'latitude': 121}`
  - longitude: convention **0..360**, range (0.0, 358.5)
  - latitude range: (-90.0, 90.0)
  - ensemble dim: `None` | lead time: `{'name': 'prediction_timedelta', 'dtype': 'int64', 'unit': 'hours', 'size': 61, 'first_values': ['0', '6', '12', '18']}`
- **truth (wb2_era5_t2m_2022)** (`/home/user/research/weather-forecast-evaluation/data/raw/wb2_era5_t2m_2022.zarr`)
  - sizes: `{'time': 1500, 'longitude': 240, 'latitude': 121}`
  - longitude: convention **0..360**, range (0.0, 358.5)
  - latitude range: (-90.0, 90.0)
  - ensemble dim: `None` | lead time: `None`

| check | status | message |
|---|---|---|
| coord_presence | PASS | both datasets have longitude and latitude |
| longitude_convention | PASS | conventions compatible (forecast (wb2_ifs_ens_t2m_2022): 0..360, truth (wb2_era5_t2m_2022): 0..360) |
| coordinate_lengths | PASS | longitude n=240, latitude n=121 on both sides |
| allclose[longitude] | PASS | nominal longitude values equal within atol=1e-06 |
| allclose[latitude] | PASS | nominal latitude values equal within atol=1e-06 |
| exact_join[longitude] | PASS | xarray inner join keeps all 240 expected longitude values |
| exact_join[latitude] | PASS | xarray inner join keeps all 121 expected latitude values |
| ensemble_dimension | PASS | neither dataset has an ensemble dim |
| lead_time_alignment | PASS | forecast prediction_timedelta == reference lead_time (61 leads, 0..360 h) |
| region_coverage[global] | PASS | box lon[-180.0, 178.5] lat[-90.0, 90.0] covered by both datasets |
| region_coverage[tropics] | PASS | box lon[-180.0, 178.5] lat[-19.500000000000007, 19.499999999999996] covered by both datasets |
| region_coverage[northern-hemisphere] | PASS | box lon[-180.0, 178.5] lat[20.999999999999993, 90.0] covered by both datasets |
| region_coverage[southern-hemisphere] | PASS | box lon[-180.0, 178.5] lat[-90.0, -21.000000000000004] covered by both datasets |
| region_coverage[europe] | PASS | box lon[-12.0, 42.0] lat[36.0, 74.99999999999997] covered by both datasets |
| region_coverage[north-america] | PASS | box lon[-118.5, -75.0] lat[25.49999999999999, 59.999999999999986] covered by both datasets |
| region_coverage[north-atlantic] | PASS | box lon[-69.00000000000006, -10.5] lat[25.49999999999999, 64.49999999999997] covered by both datasets |
| region_coverage[north-pacific] | PASS | box lon[-180.0, 178.5] lat[25.49999999999999, 59.999999999999986] covered by both datasets |
| region_coverage[east-asia] | PASS | box lon[103.5, 150.0] lat[25.49999999999999, 59.999999999999986] covered by both datasets |
| region_coverage[ausnz] | PASS | box lon[121.5, 174.0] lat[-44.99999999999999, -13.5] covered by both datasets |
| region_coverage[arctic] | PASS | box lon[-180.0, 178.5] lat[61.49999999999999, 90.0] covered by both datasets |
| region_coverage[antarctic] | PASS | box lon[-180.0, 178.5] lat[-90.0, -60.00000000000001] covered by both datasets |
| region_coverage[northern-africa] | PASS | box lon[-12.0, 37.5] lat[5.999999999999996, 31.499999999999993] covered by both datasets |
| region_coverage[southern-africa] | PASS | box lon[13.5, 37.5] lat[-28.500000000000007, 4.5] covered by both datasets |
| region_coverage[south-america] | PASS | box lon[-75.0, -45.0] lat[-39.00000000000001, 4.5] covered by both datasets |
| region_coverage[west-asia] | PASS | box lon[43.5, 102.0] lat[16.499999999999993, 59.999999999999986] covered by both datasets |
| region_coverage[south-east-asia] | PASS | box lon[96.0, 124.5] lat[-12.000000000000004, 24.0] covered by both datasets |

**Verdict: OK**
