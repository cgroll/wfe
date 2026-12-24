### T-007 grid/input checks (run BEFORE any metric)

| check | status | message |
|---|---|---|
| box_coordinates[ens] | PASS | lat [48.0, 49.5, 51.0, 52.5, 54.0, 55.5] lon [3.0, 4.5, 6.0, 7.5, 9.0, 10.5, 12.0, 13.5, 15.0] == T-005 native box (6x9) |
| box_coordinates[ext] | PASS | lat [48.0, 49.5, 51.0, 52.5, 54.0, 55.5] lon [3.0, 4.5, 6.0, 7.5, 9.0, 10.5, 12.0, 13.5, 15.0] == T-005 native box (6x9) |
| box_coordinates[truth] | PASS | lat [48.0, 49.5, 51.0, 52.5, 54.0, 55.5] lon [3.0, 4.5, 6.0, 7.5, 9.0, 10.5, 12.0, 13.5, 15.0] == T-005 native box (6x9) |
| exact_join_vs_t005_holding[ens] | PASS | de-noised (9 decimals) xarray inner+exact join keeps 6/6 lat, 9/9 lon vs the local T-005 WB2 holding (raw, noisy local coords: 1/6 lat, 6/9 lon — the documented L-001 float noise on the local holding; both sides de-noised before joining, T-005 practice) |
| exact_join_vs_t005_holding[ext] | PASS | de-noised (9 decimals) xarray inner+exact join keeps 6/6 lat, 9/9 lon vs the local T-005 WB2 holding (raw, noisy local coords: 1/6 lat, 6/9 lon — the documented L-001 float noise on the local holding; both sides de-noised before joining, T-005 practice) |
| exact_join_vs_t005_holding[truth] | PASS | de-noised (9 decimals) xarray inner+exact join keeps 6/6 lat, 9/9 lon vs the local T-005 WB2 holding (raw, noisy local coords: 1/6 lat, 6/9 lon — the documented L-001 float noise on the local holding; both sides de-noised before joining, T-005 practice) |
| latitude_weights[ens] | PASS | stored == full-grid-sliced == direct box weights (max |diff| vs full-grid: 0.00e+00, vs direct: 0.00e+00) |
| latitude_weights[ext] | PASS | stored == full-grid-sliced == direct box weights (max |diff| vs full-grid: 0.00e+00, vs direct: 0.00e+00) |
| latitude_weights[truth] | PASS | stored == full-grid-sliced == direct box weights (max |diff| vs full-grid: 0.00e+00, vs direct: 0.00e+00) |
| units[ens] | PASS | 2m_temperature units 'K' -> K (to_kelvin loud) |
| units[ext] | PASS | 2m_temperature units 'K' -> K (to_kelvin loud) |
| units[truth] | PASS | 2m_temperature units 'K' -> K (to_kelvin loud) |
| members[ens] | PASS | number dim n=50, values 1..50 (expect 50 members, 1..50) |
| members[ext] | PASS | number dim n=50, values 1..50 (expect 50 members, 1..50) |
| lead_convention[ens] | PASS | ENS leads 0..360 h step [6] (units attr 'hours') — expect 0..360 h 6-hourly |
| lead_convention[ext] | PASS | Ext leads 1..46 days (units attr 'days') — expect 1..46 days per the protocol decision (store 'raw') |
| protocol_decision_present | PASS | valid_day_offset_days = -1 (lead L (days) covers the UTC calendar day init + (L-1) — the native 24 h mean ENDS at the store valid_time label init + L days (candidate 'ending', decided by RMSE vs ERA5 truth)) |
| init_sets_identical | PASS | ENS 22 inits == Ext 22 inits, all 00 UTC: True (2021-02-01 .. 2021-04-15) |
| valid_days_match_on_common_leads | PASS | ENS valid day (init+L-1) == Ext valid day (init+L-1) on lead days 1-15: True — a wrong Ext offset would break this loudly |
| truth_consistency_vs_t005_series | PASS | ERA5-subset Germany-mean daily vs local T-005 wb2_native_daily on 119 overlap days: max |diff| 1.137e-13 K (tol 0.01 K) — pins truth <-> p10-threshold consistency |
| ens_alignment_reverified | PASS | ENS lead-day alignment vs truth (days 1-10 RMSE): {'t006_init_plus_L_minus_1': 1.1690640363433449, 'shifted_init_plus_L': 1.4900440466884022} -> pick 't006_init_plus_L_minus_1' (expect 't006_init_plus_L_minus_1') |
| ext_alignment_reverified | PASS | Ext lead-day alignment vs truth (days 1-10 RMSE): {'decision_offset_-1': 1.14857426235878, 'shifted_offset_+0': 1.4835979158229122} -> pick 'decision_offset_-1' (expect 'decision_offset_-1') |
| p10_lookup_complete | PASS | p10 thresholds looked up for all 1342 (init, lead day) valid days, no NaN |
| truth_coverage_complete | PASS | all valid days present in the truth daily series; missing: [] |
| reference_frequency_curve | PASS | per-day-of-year climatological event frequency from the T-005 1991-2020 window: min 0.1000 max 0.1250 mean 0.1001, n samples per doy min 8 |

**Verdict: OK**

## Empirical lead-day alignment evidence (L-004 re-verification on the main data)

Member-mean Germany-mean series vs ERA5 truth, RMSE pooled over lead days 1-10 [K]:

- ENS candidates: {'t006_init_plus_L_minus_1': 1.1690640363433449, 'shifted_init_plus_L': 1.4900440466884022}
- Ext candidates: {'decision_offset_-1': 1.14857426235878, 'shifted_offset_+0': 1.4835979158229122}

## Scope (from the pre-flight plan)

- inits: 22 common inits 2021-02-01 .. 2021-04-15
- ENS lead days 1..15; Ext lead days 1..46 (store gs://weatherbench2/datasets/ifs_extended_range/raw/ifs-ext-single-level-avg.zarr)
- truth window: ['2021-02-01T00:00', '2021-05-30T18:00']
- planned transfer total: 8.300 GB (budget 10.0 GB)
