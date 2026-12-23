# EXP-003 step 01 — init-time range scan

Fingerprint regions: ['global', 'global_land', 'tropics', 'tropics_land', 'northern-hemisphere', 'northern-hemisphere_land', 'southern-hemisphere', 'southern-hemisphere_land', 'europe', 'europe_land', 'north-america', 'north-america_land', 'arctic', 'arctic_land']
Inits: 730 (2022, 00+12 UTC); fully available: 720; unavailable init/lead pairs: 100

Score = max relative RMSE deviation vs the published reference over all 61 leads x fingerprint regions (strict: ranges with unavailable init/lead pairs score inf).

## Best contiguous init ranges

| init start | init end | n inits | max rel dev (RMSE) |
|---|---|---|---|
| 2022-01-01T00:00:00.000000000 | 2022-12-15T12:00:00.000000000 | 698 | 1.645e-14 |
| 2022-01-01T12:00:00.000000000 | 2022-12-15T12:00:00.000000000 | 697 | 1.978e-03 |
| 2022-01-01T00:00:00.000000000 | 2022-12-15T00:00:00.000000000 | 697 | 2.848e-03 |
| 2022-01-01T12:00:00.000000000 | 2022-12-15T00:00:00.000000000 | 696 | 2.886e-03 |
| 2022-01-01T12:00:00.000000000 | 2022-12-16T00:00:00.000000000 | 698 | 2.942e-03 |
| 2022-01-01T00:00:00.000000000 | 2022-12-16T00:00:00.000000000 | 699 | 3.231e-03 |
| 2022-01-02T00:00:00.000000000 | 2022-12-15T12:00:00.000000000 | 696 | 3.603e-03 |
| 2022-01-02T00:00:00.000000000 | 2022-12-16T00:00:00.000000000 | 697 | 3.731e-03 |
| 2022-01-02T00:00:00.000000000 | 2022-12-15T00:00:00.000000000 | 695 | 3.834e-03 |
| 2022-01-01T12:00:00.000000000 | 2022-12-16T12:00:00.000000000 | 699 | 3.848e-03 |
| 2022-01-02T00:00:00.000000000 | 2022-12-16T12:00:00.000000000 | 698 | 3.892e-03 |
| 2022-01-02T00:00:00.000000000 | 2022-12-17T00:00:00.000000000 | 699 | 4.047e-03 |
| 2022-01-01T00:00:00.000000000 | 2022-12-16T12:00:00.000000000 | 700 | 4.123e-03 |
| 2022-01-01T12:00:00.000000000 | 2022-12-17T00:00:00.000000000 | 700 | 4.207e-03 |
| 2022-01-01T00:00:00.000000000 | 2022-12-14T12:00:00.000000000 | 696 | 4.213e-03 |

## Candidate ranges of interest

- all_730_strict: max rel dev (RMSE) = inf
- all_730_lenient_per_lead: max rel dev (RMSE) = 3.331e-02
- first_720_fully_available_strict: max rel dev (RMSE) = 3.068e-02
- 00utc_only_lenient: max rel dev (RMSE) = 1.831e-01
