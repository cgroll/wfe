# T-007 protocol checks — IFS Extended Range valid-time convention (L-004 calibration)

Generated: 2026-12-24 07:34 UTC by `pipeline/01_t007_protocol_probe.py`. All evidence computed from the
STORED probe subsets (`data/raw/wb2_t007_protocol_probe/`, catalog-registered) — L-005 rule.

## 1. Why this probe exists

The WB2 `ifs_extended_range` stores embed undocumented protocol choices (L-004):

- dimension order `(time, number, prediction_timedelta, latitude, longitude)` — latitude
  BEFORE longitude (ifs_ens: longitude before latitude);
- `prediction_timedelta` in **days** (ifs_ens: hours); leads 1..46 in the `raw` store vs
  0..45 in the `daily` store;
- float32 lat/lon coordinates (ifs_ens/ERA5: float64 with ~1e-14 noise — L-001: box
  slicing is positional on de-noised coordinates, `wfe/wb2_subset.py`);
- a 2D `valid_time` label = init + lead, but which UTC day the native 24 h mean covers
  (ending vs starting at the label) is not documented.

## 2. Probe scope and transfer (pre-flight planned, exact from chunk listings)

| dataset | planned transfer | download time |
|---|---|---|
| ext_raw | 281.5 MB | 33.0 s |
| ext_daily | 140.7 MB | 16.6 s |
| era5_truth | 18.6 MB | 3.9 s |
| **total** | **0.441 GB** | |

Local probe stores: 1.0 MB (Germany box only — the global-chunk
geometry sets the TRANSFER cost, not the region size, L-005).

## 3. Evidence

- raw store leads: 1..46 days; daily store leads: 0..45 days.
- raw vs daily store, element-wise on the box (46 lead slots, same init 2021-02-01): max |diff| = 0.000e+00 K, mean |diff| = 0.000e+00 K → IDENTICAL data, daily lead label = raw lead label − 1.

RMSE of the member-mean Germany-mean series vs the ERA5 Germany-mean daily truth, per candidate
valid-day alignment (raw store, lead days 1–10 pooled — the short-lead discrimination window):

| candidate | meaning | RMSE days 1–10 [K] | RMSE all leads [K] | n pairs |
|---|---|---|---|---|
| ending | 24 h mean ENDS at valid_time label → UTC day init+L−1 | 1.1878 | 4.3454 | 92 |
| starting | 24 h mean STARTS at valid_time label → UTC day init+L | 1.7070 | 4.4540 | 92 |

Per-lead-day RMSE (days 1–10), raw store:

| lead day | ending [K] | starting [K] |
|---|---|---|
| 1 | 0.3940 | 1.6451 |
| 2 | 0.0961 | 1.7411 |
| 3 | 0.2216 | 1.0246 |
| 4 | 0.5381 | 1.2238 |
| 5 | 0.2626 | 1.1063 |
| 6 | 0.4267 | 2.6428 |
| 7 | 0.4399 | 3.0878 |
| 8 | 1.2642 | 4.5950 |
| 9 | 4.2625 | 5.7441 |
| 10 | 6.2038 | 6.3264 |
| 11 | 6.8015 | 7.3466 |
| 12 | 7.7979 | 8.4476 |
| 13 | 8.5829 | 8.2976 |
| 14 | 8.3724 | 6.8670 |
| 15 | 7.0836 | 7.9786 |
| 16 | 7.5409 | 8.6558 |
| 17 | 8.2940 | 7.8359 |
| 18 | 7.7484 | 5.9686 |
| 19 | 5.9567 | 5.3749 |
| 20 | 5.4264 | 5.5052 |
| 21 | 5.5853 | 5.1276 |
| 22 | 4.9359 | 6.2597 |
| 23 | 5.9518 | 6.8731 |
| 24 | 6.4988 | 6.1128 |
| 25 | 6.0020 | 3.3984 |
| 26 | 3.6480 | 1.9761 |
| 27 | 2.1249 | 1.7979 |
| 28 | 1.7968 | 1.6947 |
| 29 | 1.8447 | 2.2743 |
| 30 | 2.1632 | 2.6783 |
| 31 | 2.4891 | 3.9779 |
| 32 | 3.8076 | 2.5575 |
| 33 | 2.3445 | 2.0736 |
| 34 | 1.9716 | 1.1155 |
| 35 | 0.9437 | 0.9746 |
| 36 | 0.7479 | 0.3517 |
| 37 | 0.4413 | 0.6957 |
| 38 | 0.3623 | 2.7536 |
| 39 | 2.4565 | 2.0935 |
| 40 | 2.1987 | 2.3015 |
| 41 | 2.2977 | 0.7949 |
| 42 | 0.7668 | 0.9087 |
| 43 | 0.7932 | 1.3564 |
| 44 | 1.2810 | 2.3498 |
| 45 | 1.9427 | 2.6443 |
| 46 | 2.1845 | 3.1200 |

Daily-store cross-check (lead slots 0–9): {'ending_shifted': 1.0192533191572042, 'starting_shifted': 1.5723837077868998}.

## 4. Decision (loud, margin-enforced)

- **chosen store:** `raw` (gs://weatherbench2/datasets/ifs_extended_range/raw/ifs-ext-single-level-avg.zarr)
- **lead coordinate:** {'name': 'prediction_timedelta', 'units': 'days', 'first': 1, 'last': 46}
- **valid-day convention:** lead L (days) covers the UTC calendar day init + (L-1) — the native 24 h mean ENDS at the store valid_time label init + L days (candidate 'ending', decided by RMSE vs ERA5 truth)
- **valid_day_offset_days:** -1 (valid UTC day = init + lead + offset)
- decided by: raw_alignment_rmse_lead_days_1_10_K (member-mean Germany-mean series vs ERA5 Germany-mean daily truth); required margin 1.05

The ENS side needs no probe: the ifs_ens store is the one already verified in T-003/T-004
(leads in hours, 6-hourly instantaneous, valid time = init + lead); its lead-day alignment is
re-verified empirically in the T-007 evaluation grid checks on the main data.
