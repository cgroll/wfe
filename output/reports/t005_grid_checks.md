### T-005 grid/input checks — wb2_t2m_de_6h.nc vs era5_de_6h.nc (BEFORE any metric, L-001 rule)

- **wb2_t2m_de_6h** (`/home/user/research/sibling-project-b/data/inputs/swst/wb2_t2m_de_6h.nc`)
  - sizes: `{'time': 64284, 'longitude': 9, 'latitude': 6}`
  - longitude: convention **ambiguous**, range (3.0, 14.999999999999998)
  - latitude range: (47.99999999999999, 55.499999999999986)
  - ensemble dim: `None` | lead time: `None`
- **era5_de_6h** (`/home/user/research/sibling-project-b/data/inputs/swst/era5_de_6h.nc`)
  - sizes: `{'time': 11444, 'latitude': 35, 'longitude': 37}`
  - longitude: convention **ambiguous**, range (6.0, 15.0)
  - latitude range: (47.0, 55.5)
  - ensemble dim: `None` | lead time: `None`

| check | status | message |
|---|---|---|
| coord_presence[wb2] | PASS | time, longitude, latitude present |
| coord_presence[era5de] | PASS | time, longitude, latitude present |
| time_range[wb2] | PASS | 1979-01-01T00:00:00.000000000 .. 2022-12-31T18:00:00.000000000 (64284 steps) |
| six_hourly[wb2] | PASS | strictly 6-hourly (64284 steps) |
| synoptic_hours[wb2] | PASS | hours of day exactly [0, 6, 12, 18] |
| finite_t2m[wb2] | PASS | t2m finite everywhere; range 244.35..313.13 (K) |
| units[wb2] | PASS | t2m units declared: 'K' (converted to K explicitly via to_kelvin) |
| time_range[era5de] | PASS | 2018-10-01T00:00:00.000000000 .. 2026-07-31T18:00:00.000000000 (11444 steps) |
| six_hourly[era5de] | PASS | strictly 6-hourly (11444 steps) |
| synoptic_hours[era5de] | PASS | hours of day exactly [0, 6, 12, 18] |
| finite_t2m[era5de] | PASS | t2m finite everywhere; range -28.82..40.02 (degC) |
| units[era5de] | PASS | t2m units declared: 'degC' (converted to K explicitly via to_kelvin) |
| latitude_order | WARN | latitude order differs (ascending vs descending) — handled by explicit sortby in denoise_spatial_coordinates/area_weighted_spatial_mean, never silently |
| dim_order | WARN | t2m dims differ (wb2 ('time', 'longitude', 'latitude') vs era5de ('time', 'latitude', 'longitude')) — handled by explicit transpose in area_weighted_spatial_mean |
| domain_difference | WARN | domains differ: wb2 lon[3.0..14.999999999999998] lat[47.99999999999999..55.499999999999986] (6x9) vs era5de lon[6.0..15.0] lat[47.0..55.5] (35x37) — common domain used for cross-source comparison: lon(6.0, 15.0) lat(48.0, 55.5) |
| exact_join_raw_coordinates | WARN | L-001 float noise DETECTED in the raw coordinates: exact inner join keeps only 4/7 longitudes and 1/6 latitudes of the WB2 common-domain points against the ERA5-DE grid — raw coordinates must NOT be joined or selected against each other; de-noising (round to 9 decimals) is applied explicitly and re-checked below (L-002 rule) |
| exact_join_denoised | PASS | after explicit de-noising all 7 longitudes and 6 latitudes of the WB2 common-domain points survive the exact join against the ERA5-DE grid |
| common_domain_coverage | PASS | both holdings cover the common domain lon[6.0..15.0] lat[48.0..55.5] (wb2 6x7 points, era5de 31x37 points) |
| exact_join_time_overlap | PASS | time inner join over the overlap 2018-10-01..2022-12-31 keeps all 6212 6-hourly steps on both sides |

> Longitude conventions: wb2 'ambiguous', era5de 'ambiguous' — both regional slices within [0, 180], compatible.
> The two holdings are NOT combined grid-point-wise anywhere in this stage: each is aggregated on its own grid first (area_weighted_spatial_mean); cross-source comparison happens on the resulting 1D daily series (time-joined, checked above) and on the explicitly de-noised common-domain subsets.

**Verdict: OK**
