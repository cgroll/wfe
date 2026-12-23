# T-003 WB2 replication report — IFS ENS T2M 2022 vs published reference

Generated: 2026-12-23 17:40 UTC by `pipeline/01_evaluate_wb2_replication.py` (DVC stage `evaluate_wb2_replication`).

## 1. Setup

| aspect | value |
|---|---|
| forecast | `wb2_ifs_ens_t2m_2022` — IFS ENS **ensemble mean** T2M 2022, WB2-published `_mean.zarr` store (verified bit-exact vs the 50-member mean), 730 inits (00+12 UTC), 61 leads 0..360 h, 240x121 grid |
| truth | `wb2_era5_t2m_2022` — ERA5 6-hourly T2M 2022-01-01..2023-01-10 18:00 + land_sea_mask, same grid |
| reference | `wb2_ref_ens_mean_vs_era5_240x121_2022` — published `ens_mean_vs_era5_240x121_2022.nc` (34 regions x 61 leads) |
| metric | RMSE per lead time: spatial latitude-weighted mean of (ens-mean forecast - ERA5)^2 per init, **mean over inits, sqrt after** (published rmse.* == sqrt(mse.*) verified exactly) |
| regions | WB2 definitions (`wfe/regions.py`): 17 boxes + `_land` variants; sources: 24 public, 10 empirical |
| evaluation init range | `2022-01-01 00:00` .. `2022-12-15 12:00` inclusive = **698 of 730** inits of 2022 (calibrated, see section 4) |
| grid assertions | **PASSED** (26 checks) BEFORE any metric — see `output/reports/wb2_replication_grid_checks.md` (L-001 rule) |

> 100 init/lead pairs of the full 730-init set have no ERA5 truth at their valid_time (store ends 2023-01-10 18:00). They are NaN in the per-init output and excluded from aggregation — recorded here loudly, not silently dropped (L-001 rule).

## 2. Numeric deviation per region (over all 61 lead times)

| region | max abs diff [K] | mean abs diff [K] | max rel diff | mean rel diff |
|---|---|---|---|---|
| global | 3.997e-14 | 1.181e-15 | 1.645e-14 | 5.822e-16 |
| global_land | 7.994e-15 | 8.918e-16 | 2.358e-15 | 3.583e-16 |
| tropics | 5.107e-15 | 3.513e-16 | 4.972e-15 | 3.925e-16 |
| tropics_land | 1.332e-15 | 4.222e-16 | 1.172e-15 | 3.221e-16 |
| northern-hemisphere | 2.132e-14 | 1.014e-15 | 6.446e-15 | 4.039e-16 |
| northern-hemisphere_land | 1.776e-14 | 1.212e-15 | 4.432e-15 | 4.129e-16 |
| southern-hemisphere | 6.661e-15 | 6.625e-16 | 2.718e-15 | 3.713e-16 |
| southern-hemisphere_land | 3.109e-15 | 9.064e-16 | 1.250e-15 | 3.316e-16 |
| europe | 4.885e-15 | 6.152e-16 | 1.642e-15 | 3.110e-16 |
| europe_land | 3.109e-15 | 6.789e-16 | 1.058e-15 | 3.130e-16 |
| north-america | 4.441e-15 | 9.610e-16 | 1.079e-15 | 3.240e-16 |
| north-america_land | 4.885e-15 | 1.449e-15 | 1.277e-15 | 4.540e-16 |
| north-atlantic | 3.553e-15 | 5.069e-16 | 1.742e-15 | 3.601e-16 |
| north-atlantic_land | 3.109e-15 | 6.989e-16 | 1.065e-15 | 3.032e-16 |
| north-pacific | 1.110e-15 | 3.704e-16 | 7.991e-16 | 3.123e-16 |
| north-pacific_land | 3.553e-15 | 7.717e-16 | 1.352e-15 | 3.845e-16 |
| east-asia | 2.220e-15 | 7.135e-16 | 1.249e-15 | 3.323e-16 |
| east-asia_land | 2.220e-15 | 7.025e-16 | 7.515e-16 | 2.776e-16 |
| ausnz | 1.998e-15 | 4.586e-16 | 1.105e-15 | 3.205e-16 |
| ausnz_land | 2.220e-15 | 5.660e-16 | 9.907e-16 | 3.035e-16 |
| arctic | 9.770e-15 | 1.034e-15 | 2.169e-15 | 3.129e-16 |
| arctic_land | 7.105e-15 | 1.241e-15 | 1.428e-15 | 3.647e-16 |
| antarctic | 3.553e-15 | 1.296e-15 | 9.981e-16 | 4.460e-16 |
| antarctic_land | 1.954e-14 | 1.416e-15 | 3.936e-15 | 3.815e-16 |
| northern-africa | 1.776e-15 | 5.679e-16 | 9.832e-16 | 3.238e-16 |
| northern-africa_land | 2.665e-15 | 6.225e-16 | 1.255e-15 | 3.422e-16 |
| southern-africa | 2.220e-15 | 5.278e-16 | 1.113e-15 | 3.265e-16 |
| southern-africa_land | 2.220e-15 | 5.205e-16 | 1.472e-15 | 3.383e-16 |
| south-america | 2.220e-15 | 5.315e-16 | 1.078e-15 | 3.068e-16 |
| south-america_land | 2.220e-15 | 7.317e-16 | 1.198e-15 | 4.120e-16 |
| west-asia | 2.665e-15 | 7.317e-16 | 8.733e-16 | 2.897e-16 |
| west-asia_land | 3.109e-15 | 7.025e-16 | 8.789e-16 | 2.759e-16 |
| south-east-asia | 1.110e-15 | 3.695e-16 | 9.605e-16 | 3.523e-16 |
| south-east-asia_land | 1.332e-15 | 4.150e-16 | 1.219e-15 | 3.427e-16 |

## 3. Curve samples (K)

| region | 0 h | 6 h | 24 h | 72 h | 120 h | 240 h | 360 h |
|---|---|---|---|---|---|---|---|
| global | 1.0530 / 1.0530 | 0.7797 / 0.7797 | 0.8501 / 0.8501 | 1.0720 / 1.0720 | 1.3740 / 1.3740 | 2.1113 / 2.1113 | 2.4299 / 2.4299 |
| tropics | 0.7476 / 0.7476 | 0.6860 / 0.6860 | 0.6850 / 0.6850 | 0.7597 / 0.7597 | 0.8017 / 0.8017 | 0.9308 / 0.9308 | 1.0271 / 1.0271 |
| northern-hemisphere | 1.4535 / 1.4535 | 0.9748 / 0.9748 | 1.1187 / 1.1187 | 1.4041 / 1.4041 | 1.7972 / 1.7972 | 2.8202 / 2.8202 | 3.3070 / 3.3070 |
| europe | 1.0671 / 1.0671 | 0.8514 / 0.8514 | 0.9057 / 0.9057 | 1.1774 / 1.1774 | 1.5620 / 1.5620 | 2.5912 / 2.5912 | 2.9746 / 2.9746 |
| global_land | 1.5673 / 1.5673 | 1.1283 / 1.1283 | 1.2489 / 1.2489 | 1.5293 / 1.5293 | 1.9149 / 1.9149 | 2.9231 / 2.9231 | 3.3899 / 3.3899 |
| europe_land | 1.1773 / 1.1773 | 0.9350 / 0.9350 | 0.9929 / 0.9929 | 1.2759 / 1.2759 | 1.6789 / 1.6789 | 2.7918 / 2.7918 | 3.2003 / 3.2003 |

(each cell: our RMSE / published reference RMSE)

## 4. Causes of deviations (explanation)

Deviation sources are named and quantified, not waved through:

1. **Init-time set (calibrated).** The published reference averages over a specific set of 2022 init times that is not documented in the public WB2 repo. An exhaustive scan over all contiguous init ranges (EXP-003 step 01) identifies **2022-01-01 00:00 .. 2022-12-15 12:00 (698 inits)** at max relative RMSE deviation 1.6e-14 (float noise) over all 61 leads x 7 non-land fingerprint regions — the published run averaged exactly these inits. The cutoff is not data-availability-driven (later inits still have ERA5 truth for most leads with the current store, which ends 2023-01-10 18:00); the published run apparently used time_stop=2022-12-15 or a forecast store ending there. Inits outside the range are excluded loudly (counts in the per-init output).
2. **Region definitions.** 12 of the 17 reference boxes come from public WB2 source (`scripts/evaluate.py`); the bounds of the other 5 (`northern-africa`, `southern-africa`, `south-america`, `west-asia`, `south-east-asia`) are not public anywhere in the WB2 repo history and were identified empirically by exhaustive box search against the published curves (EXP-003 step 02) — recorded in `wfe/regions.py` (`EMPIRICAL_BOX_SLICES`) with match quality. `_land` variants use a **boolean** land mask `lsm > 0` (calibrated: matches the published `_land` curves at ~1e-15; the public script's fractional-mask default deviates ~10–20% and was not used for the published files).
3. **Ensemble mean.** Taken from WB2's published `_mean.zarr` store (bit-exact vs the 50-member mean, spot-checked 2026-12-23) — the same input the published `ens_mean_vs_era5` reference was computed from. Computing the mean ourselves from all members would need ~258 GB transfer (ticket envelope: 1-10 GB).
4. **Remaining numeric residuals** — measured max |rel diff| over all regions/leads: **1.64e-14** (float32 error fields, float64 accumulation, summation order vs WB2's beam pipeline). This is float noise; anything larger must have a named cause above.

## 5. Reproducibility

- `make run` (DVC) reproduces download -> evaluation -> notebook end to end; stages depend on `data/catalog.yaml` (ADR-003 change detection).
- All paths via `wfe/paths.py` + the catalog; no hardcoded absolute paths.
- Grid assertions run before any metric and are saved to `output/reports/wb2_replication_grid_checks.md`.
- Total stage runtime: 131.0s.
