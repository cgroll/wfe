### T-006 grid/input checks — IFS ENS DE vs IFS Ext DE vs ERA5 DE (BEFORE any metric, L-001 rule)

- **ifs_ens_de[0]** (`/home/user/research/sibling-project-b/data/inputs/swst/ifs_ens_de/2020-10-15.nc`)
  - sizes: `{'lead_hours': 85, 'latitude': 35, 'longitude': 37}`
  - longitude: convention **ambiguous**, range (6.0, 15.0)
  - latitude range: (47.0, 55.5)
  - ensemble dim: `None` | lead time: `{'name': 'lead_hours', 'dtype': 'int32', 'unit': None, 'size': 85, 'first_values': ['0', '3', '6', '9']}`
- **ifs_ext_de[0]** (`/home/user/research/sibling-project-b/data/inputs/swst/ifs_ext_de/2022-03-07.nc`)
  - sizes: `{'lead_hours_t2m': 46, 'latitude': 6, 'longitude': 7, 'lead_hours_ws10': 185}`
  - longitude: convention **ambiguous**, range (6.0, 15.0)
  - latitude range: (48.0, 55.5)
  - ensemble dim: `None` | lead time: `None`
- **era5_de_6h** (`/home/user/research/sibling-project-b/data/inputs/swst/era5_de_6h.nc`)
  - sizes: `{'time': 11444, 'latitude': 35, 'longitude': 37}`
  - longitude: convention **ambiguous**, range (6.0, 15.0)
  - latitude range: (47.0, 55.5)
  - ensemble dim: `None` | lead time: `None`

| check | status | message |
|---|---|---|
| inventory_ens | PASS | 2081 ENS init files 2020-10-15..2026-06-26 |
| inventory_ext | PASS | 1232 Ext init files 2022-03-07..2026-06-26 |
| inventory_ext_non_nc | WARN | non-NetCDF entries in ifs_ext_de (ignored by the *.nc glob): ['2022-03-03.tmpdir'] |
| common_inits | PASS | 1232 common init days 2022-03-07..2026-06-26 (all Ext inits have an ENS counterpart: True) |
| ext_schedule | WARN | Ext init schedule is NOT Mon/Thu throughout (ticket assumption): Mon/Thu-only months (2022, 3)..(2023, 5) (15), fully daily months (2023, 7)..(2026, 6) (36), transition [(2023, 6)]. ECMWF moved the extended range to daily runs in 2023. Main sample = ALL common init days; a Mon/Thu-only sensitivity is stored alongside. |
| ens_grid_uniform | PASS | all 2081 ENS files share one grid (35 lat x 37 lon) |
| ens_leads_uniform | PASS | all 2081 ENS files share one lead set (n=85, 0..360 h): steps [3, 6] h — 3-hourly up to 144 h (lead days 1..6), then 6-hourly. NOTE: the ticket said '3 h steps' throughout; the holding is 3-hourly only to 144 h — the 4-synoptic-step daily mean is unaffected (all multiples of 6 h exist to 360 h), the 8-step sensitivity is restricted to the 3-hourly days (documented) |
| ens_units | PASS | all ENS t2m vars: units degC, step_type instant (converted to K via to_kelvin) |
| ens_init_valid_time | PASS | all 2081 ENS files: init_time == filename 00 UTC and valid_time == init + lead_hours (exact) |
| ens_members | PASS | ENS members_in_mean distribution: {51: 2081} (51 throughout expected) |
| ext_grid_uniform | PASS | all 1232 Ext files share one grid (6 lat x 7 lon) |
| ext_leads_uniform | PASS | all Ext files: t2m leads 24..1104 h daily = lead days 1..46 (n=46) |
| ext_units | PASS | all Ext t2m_mean: units degC, comment 'mean over the 24 h ending at lead_hours_t2m' (native S2S daily-mean product) |
| ext_members | WARN | Ext members_t2m is NOT uniform: {51: 137, 101: 1095} — the ensemble mean is over different member counts across the record (ECMWF upgrade); quantified via the era split in the report |
| grid_ens_vs_era5 | PASS | ENS and ERA5 share the identical 35x37 grid (exact inner join keeps all 35 lat / 37 lon, raw and de-noised) |
| grid_ext_subset_of_ens | PASS | Ext 6x7 grid points are an exact subset of the ENS/ERA5 35x37 grid points (6/6 lat, 7/7 lon survive the exact join) — the coarse-grid sensitivity (ENS and ERA5 aggregated on the Ext points) is well-defined |
| grids_differ_between_models | WARN | ENS/ERA5 use the 35x37 (0.25 deg) grid, Ext the 6x7 (1.5 deg) grid — the models are compared as Germany-mean SERIES (each aggregated on its own native grid with the T-005 full-grid-equivalent cell-area weights, L-006 rule); the residual representativity difference is quantified in the report (ERA5 on both grids + identical-grid sensitivity), not ignored |
| latitude_order | WARN | latitude storage order: ['ens=desc', 'ext=desc', 'era5=desc'] — handled by explicit sortby in denoise_spatial_coordinates (never joined raw) |
| ext_box_attr | WARN | Ext file attr 'box: lat 47.0-55.5, lon 6.0-15.0' says lat 47.0-55.5 but the actual grid starts at 48.0 N (lat 48.0-55.5) — attribute inconsistent with the grid; the actual grid coordinates are used (documented in the sibling project's ADR 0013 as decision DO-1/DW-1) |
| era5_six_hourly | PASS | ERA5 strictly 6-hourly (11444 steps 2018-10-01T00:00:00.000000000..2026-07-31T18:00:00.000000000) |
| era5_synoptic_hours | PASS | ERA5 hours of day exactly [0, 6, 12, 18] |
| era5_units | PASS | ERA5 t2m units 'degC' (converted to K via to_kelvin) |
| ens_lead_coverage | PASS | ENS leads cover the four synoptic steps {00,06,12,18} UTC of every lead day 1..15 (day 15 needs leads 336..354 h <= 360 h; day 16 would need 366 h — not available, hence days 1..15) |
| ens_8step_coverage | WARN | the 8-step (3-hourly) ENS daily-mean sensitivity exists only for lead days [1, 2, 3, 4, 5, 6] (the holding is 3-hourly only to 144 h, then 6-hourly) — stored as NaN beyond; the main 4-synoptic-step convention is unaffected |
| ext_lead_coverage | PASS | Ext t2m leads cover lead days 1..46 (24..1104 h daily) |
| valid_time_alignment | PASS | Ext lead 24L == 24 h mean of UTC day init+L-1 CONFIRMED empirically (300 samples, 60 inits x leads [1, 2, 3, 4, 5]): RMSE vs ERA5 daily at offset 0 = 0.650 K vs offset -1 = 1.525 K, offset +1 = 1.552 K (clear minimum at offset 0) |
| valid_time_alignment_ens_crosscheck | PASS | cross-check Ext lead day L vs the ENS daily mean of the shifted lead day L+offset: RMSE at offset 0 (same valid day) = 0.454 K vs -1 = 1.470 K, +1 = 1.433 K (same model family; informational — n per offset {-1: 240, 0: 300, 1: 300}) |
| truth_coverage | WARN | ERA5 truth ends 2026-07-31; late inits lose their longest leads (samples per lead day stored as n): e.g. lead day 46 misses 10 of 1232 inits. Days 1..15 fully covered: True. |

> Lead-day convention: lead day L = the L-th 24 h period after init = UTC day init+(L-1) (00 UTC inits). Ext native lead 24L h = the S2S 24 h mean ending at init+24L h = the mean of that UTC day; ENS lead day L = mean of the four synoptic steps {00,06,12,18} UTC of that day (leads 24(L-1)+{0,6,12,18}); truth = ERA5 Germany-mean daily mean (T-005 daily_means) of that UTC day.
> The two models are NEVER combined grid-point-wise: each is aggregated on its own native grid first (area_weighted_spatial_mean, full-grid-equivalent weights); the comparison happens on the resulting 1D Germany-mean daily series, paired per (init, valid day).

**Verdict: OK**
