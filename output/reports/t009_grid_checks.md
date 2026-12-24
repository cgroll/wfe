### T-009 grid/input checks (run BEFORE any metric)

| check | status | message |
|---|---|---|
| stored_shapes | PASS | prob/occ shapes ens (22, 15)/(22, 15), ext (22, 46)/(22, 46) (expect (22,15)/(22,46)) |
| stored_prob_matches_member_series | PASS | member fractions recomputed from t007_germany_mean_member_series.nc match stored prob_*/prob_ext (max |diff| ens 0.00e+00, ext 0.00e+00) |
| stored_occ_matches_member_series | PASS | occurrences recomputed from the stored truth series + valid days + p10 thresholds match stored occ_* exactly |
| stored_scores_consistent | PASS | stored brier_*/base_rate_* equal mean (p-o)^2 / mean o recomputed from stored prob/occ |
| init_coords_identical | PASS | init coordinate identical in t007_brier_per_lead_day.nc and t007_germany_mean_member_series.nc (2021-02-01 .. 2021-04-15, n=22) |
| lead_groups_match_t007 | PASS | T-009 lead groups ['ens:days 1-5', 'ens:days 6-10', 'ens:days 11-15', 'ens:days 1-15 (all)', 'ext:days 1-5', 'ext:days 6-10', 'ext:days 11-15', 'ext:days 16-30', 'ext:days 31-46', 'ext:days 1-46 (all)'] == stored T-007 reliability groups ['ens:days 1-5', 'ens:days 6-10', 'ens:days 11-15', 'ens:days 1-15 (all)', 'ext:days 1-5', 'ext:days 6-10', 'ext:days 11-15', 'ext:days 16-30', 'ext:days 31-46', 'ext:days 1-46 (all)']: True |
| box_coordinates[ens] | PASS | lat/lon == T-005 native box (6x9): True |
| units[ens] | PASS | 2m_temperature units 'K' -> K (to_kelvin loud) |
| latitude_weights[ens] | PASS | stored == direct box weights (max |diff| 0.00e+00) |
| box_coordinates[ext] | PASS | lat/lon == T-005 native box (6x9): True |
| units[ext] | PASS | 2m_temperature units 'K' -> K (to_kelvin loud) |
| latitude_weights[ext] | PASS | stored == direct box weights (max |diff| 0.00e+00) |
| box_coordinates[truth] | PASS | lat/lon == T-005 native box (6x9): True |
| units[truth] | PASS | 2m_temperature units 'K' -> K (to_kelvin loud) |
| latitude_weights[truth] | PASS | stored == direct box weights (max |diff| 0.00e+00) |
| members[ens] | PASS | number dim n=50, values 1..50: True |
| members[ext] | PASS | number dim n=50, values 1..50: True |
| lead_convention[ens] | PASS | ENS leads 0..360 h 6-hourly (expect 0..360) |
| lead_convention[ext] | PASS | Ext leads 1..46 days (expect 1..46) |
| init_sets_match_stored | PASS | raw-store inits == stored T-007 inits (n=22): True |
| ext_offset_consistent | PASS | protocol decision offset -1 == stored member-series attr -1 |
| valid_days_match_stored | PASS | valid days recomputed from raw-store inits + conventions == stored valid_day_*/valid_day_ext |
| p10_thresholds_match_stored | PASS | p10 thresholds looked up from the T-005 climatology == stored p10_threshold_* |
| raw_stores_reproduce_stored_prob | PASS | Germany-mean member fractions from the RAW stores match stored prob_* (max |diff| ens 0.00e+00, ext 0.00e+00) — pins box/weights/alignment/offset |
| truth_daily_field_consistent | PASS | area-weighted mean of the grid-point daily truth field vs stored truth_daily on 119 days: max |diff| 1.14e-13 K |
| truth_coverage_complete | PASS | all valid days present in the grid-point truth daily field; missing: [] |

**Verdict: OK**
