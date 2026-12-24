# T-005 report — p10 of the Germany-mean daily T2M + below-p10 analysis

Generated: 2026-12-24 09:16 UTC by `pipeline/01_t005_germany_mean_analysis.py` (DVC stage `t005_germany_mean_analysis`). All numbers below are generated from the stored artifacts (`data/processed/t005_*.nc`, re-opened after writing) — L-005 rule. **Revision: review F1 weighting fix applied** (full-grid-equivalent area weights; see section 7).

## 1. Setup

| aspect | value |
|---|---|
| sources (local, read-only) | `wb2_t2m_de_6h.nc` (WB2 ERA5 T2M, 1979–2022, 6-hourly, 6 lat × 9 lon, 48–55.5 N / 3–15 E, K) and `era5_de_6h.nc` (ERA5, 2018-10–2026-07, 6-hourly, 35 × 37, 47–55.5 N / 6–15 E, degC → converted to K) |
| aggregation | area-weighted spatial mean (**full-grid-equivalent cell-area weights**: midpoint bounds + half-step edge extension = 'weights on the full source grid, then slice', the T-003 practice per `wfe/regions.py::cut_box_subset`; review F1) over each holding's own grid → 6-hourly series → daily means (00–24 UTC = mean of the 4 synoptic steps 0/6/12/18) |
| event | Germany-mean **daily** T2M < p10 of that same series, p10 per canonical (leap-aligned) day-of-year |
| reference window | **1991-01-01..2020-12-31** (WMO standard, same window as T-004); sensitivity: 1979–2022 full record, 1981–2010 |
| quantity | p10 of the **spatially aggregated** Germany mean — different from T-004's grid-point-wise p10 |
| grid/input checks | run BEFORE any metric, see `output/reports/t005_grid_checks.md` (incl. the L-001 float-noise finding on the WB2 coordinates and its explicit de-noising) |

## 2. Grid-representativity: the two 'Germany means' are not the same quantity

Over the overlap period 2018-10-01..2022-12-31 (1553 days), daily Germany means compared (all stats of *second minus first* series, stored in `t005_below_p10_analysis.nc` attrs):

| comparison | bias [K] | std [K] | min [K] | max [K] | corr |
|---|---|---|---|---|---|
| ERA5-DE native − WB2 native (**total difference**) | -0.533 | 0.596 | -2.33 | +1.65 | 0.9982 |
| WB2 common − WB2 native (WB2 western strip 3–6 E dropped) | -0.318 | 0.435 | -1.83 | +1.42 | 0.9989 |
| ERA5-DE native − ERA5-DE common (southern strip 47–48 N dropped) | -0.366 | 0.241 | -1.08 | +0.58 | 0.9994 |
| ERA5-DE common − WB2 common (same domain, 0.25° vs 1.5° remap) | +0.150 | 0.181 | -0.70 | +0.76 | 0.9997 |
| ERA5-DE at WB2 points − WB2 common (identical points) | +0.111 | 0.097 | -0.33 | +0.55 | 0.9999 |
| ERA5-DE common − ERA5-DE at WB2 points (sampling density) | +0.039 | 0.141 | -0.67 | +0.46 | 0.9998 |

**Decomposition (exact):** total -0.533 K = southern-domain effect -0.366 K + western-domain effect -0.318 K + same-domain resolution/remap residual +0.150 K. With the corrected full-grid-equivalent weights (review F1) the total difference is small (-0.53 K): the two domain effects are comparable in magnitude (southern strip 47–48 N -0.37 K — the ERA5-DE box reaches further south into the Alpine foreland; western strip 3–6 E -0.32 K — the WB2 box reaches further west), and the same-domain resolution/remap residual is +0.15 K. The day-to-day **correlation is high (0.9982 native, 0.9997 common domain)** — the series vary together; they differ mainly in their mean level. Consequence: below-p10 counts from the two sources are only compared **on the common domain** (section 5); the native-domain ERA5-DE series must not be evaluated against the WB2-native p10 (caveat quantified in section 5).

Additional L-001 finding (details in the grid-check report): the WB2 subset's coordinates carry float noise (~1e-14, e.g. longitude 7.499999999999999, latitude 47.99999999999999) — raw exact joins against the clean ERA5-DE grid silently drop points (detector fired: only part of the common-domain longitudes/latitudes survive). All cross-source selections here use explicitly de-noised coordinates (round to 9 decimals) with the exact-join simulation re-run and passing.

## 3. What is p10 of the Germany-mean daily T2M? (native domain, window 1991–2020)

| day | p10 [K] | p10 [°C] |
|---|---|---|
| Jan 15 | 272.14 | -1.01 |
| Apr 15 | 277.45 | +4.30 |
| Jul 15 | 287.19 | +14.04 |
| Oct 15 | 280.12 | +6.97 |
| **annual minimum** (doy 6, 01-06) | **268.81** | **-4.34** |
| **annual maximum** (doy 215, 08-02) | **289.93** | **+16.78** |
| DJF mean of the p10 curve | 271.39 | -1.76 |
| JJA mean of the p10 curve | 287.38 | +14.23 |

The p10 threshold follows the annual cycle: mid-winter values around **272.1 K (-1.0 °C)** (mid-January), mid-summer around **287.2 K (+14.0 °C)** (mid-July) — an annual range of 21.1 K. 'Below p10' therefore means different absolute temperatures in different seasons: a summer day below its p10 can be far warmer than a winter day above its p10.

**Window sensitivity** (native domain; max/mean absolute deviation of the p10 curve from the 1991–2020 curve, and the Jan 15 / Jul 15 values):

| window | max |Δp10| [K] | mean |Δp10| [K] | p10 Jan 15 [K] | p10 Jul 15 [K] |
|---|---|---|---|---|
| **1991–2020 (main)** | — | — | 272.14 | 287.19 |
| 1979–2022 (full record) | 3.04 | 0.49 | 270.02 | 287.29 |
| 1981–2010 | 3.72 | 0.57 | 270.52 | 287.49 |

The window choice matters more for the **winter** threshold (max DJF deviation 3.72 K across the sensitivity windows, colder windows → lower winter p10) than for the **summer** threshold (max JJA deviation 2.16 K). 1991–2020 is kept as the main window (WMO standard, consistent with T-004); the sensitivity is stored in `t005_p10_germany_mean_daily_climatology.nc`.

**Common-domain variant** (6–15 E, 48–55.5 N, same window): p10 Jan 15 = 271.03 K (-2.12 °C), Jul 15 = 287.11 K (+13.96 °C); mean difference vs the native curve -0.54 K (max abs 1.62 K). Used only for the harmonized cross-source comparison (section 5).

## 4. When does real data fall below p10? (native domain, WB2 series 1979–2022)

Total: **2084 of 16071 days (13.0%)** fall below their day-of-year p10. Split by window membership: in-window 1991–2020 **1096/10958 = 10.0018%** (≈10% by construction — exact fraction stated, F5; 10.00% rounded), pre-window 1979–1990 **21.1%**, post-window 2021–2022 **8.4%**. The overall 13.0% is not a defect: the pre-window years were colder relative to the 1991–2020 climatology (early-record years dominate the high counts, see per-year table), the post-2020 years warmer — a real climate signal, not a computation error (L-005 discipline).

### 4.1 The 'only in winter?' hypothesis — **rejected** for occurrence

| season | below-p10 days | total days | rate | share of all below-p10 days |
|---|---|---|---|---|
| DJF | 492 | 3971 | 12.4% | 23.6% |
| MAM | 545 | 4048 | 13.5% | 26.2% |
| JJA | 578 | 4048 | 14.3% | 27.7% |
| SON | 469 | 4004 | 11.7% | 22.5% |

Per calendar month (pooled over 1979–2022):

| month | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| below-p10 days | 177 | 162 | 147 | 217 | 181 | 183 | 200 | 195 | 164 | 123 | 182 | 153 |
| rate | 13.0% | 13.0% | 10.8% | 16.4% | 13.3% | 13.9% | 14.7% | 14.3% | 12.4% | 9.0% | 13.8% | 11.2% |

Below-p10 days occur in **every month of the year** (123–217 days per month over 44 years); summer (JJA) even holds the **largest share (27.7%)** of all below-p10 days. This is by construction of a per-day-of-year quantile: each calendar day has its own threshold, so exceedances can happen year-round. **What IS winter-concentrated is persistence**: the longest spells cluster in the cold season (table below) — but summer spells of up to 20 days (1987-07-24..1987-08-12) also occur.

### 4.2 Per-year counts (1979–2022)

Most below-p10 days: 1985 (113), 1987 (109), 1979 (105), 1980 (102), 1986 (97). Fewest: 2015 (19), 2018 (19), 2014 (13), 2019 (13), 2020 (7). Climatological expectation ≈ 37 days/year (10%); the high counts cluster early in the record, the low counts in recent years (warming relative to the 1991–2020 window). Full per-year table: `t005_below_p10_analysis.nc` (`below_per_year_native`); figure `02_t005_below_p10_per_year.png`.

### 4.3 Longest below-p10 spells (top 10; all 640 spells stored, sorted by length)

| # | start | end | length [days] |
|---|---|---|---|
| 1 | 1986-02-04 | 1986-03-04 | 29 |
| 2 | 2013-03-11 | 2013-04-08 | 29 |
| 3 | 1985-11-11 | 1985-11-30 | 20 |
| 4 | 1987-07-24 | 1987-08-12 | 20 |
| 5 | 1985-01-03 | 1985-01-20 | 18 |
| 6 | 1993-11-16 | 1993-12-01 | 16 |
| 7 | 1980-06-21 | 1980-07-05 | 15 |
| 8 | 1982-01-07 | 1982-01-21 | 15 |
| 9 | 1987-03-03 | 1987-03-17 | 15 |
| 10 | 1996-12-22 | 1997-01-05 | 15 |

## 5. Recent years 2018–2026 — harmonized common-domain comparison

Both sources evaluated on the **common domain 6–15 E, 48–55.5 N** against the **common-domain p10** (from the WB2 common-domain series, 1991–2020). 2018 (from Oct) and 2026 (to Jul) are partial years (total days in parentheses).

| year | WB2 common | ERA5-DE common | ERA5-DE common, bias-corrected* | (ERA5-DE native vs native p10 — caveat, not a result) |
|---|---|---|---|---|
| 2018 | 20 | 2 (92 d) | 3 | 10 |
| 2019 | 15 | 18 (365 d) | 23 | 38 |
| 2020 | 6 | 8 (366 d) | 10 | 21 |
| 2021 | 41 | 38 (365 d) | 41 | 60 |
| 2022 | 22 | 21 (365 d) | 23 | 35 |
| 2023 | — | 20 (365 d) | 21 | 26 |
| 2024 | — | 14 (366 d) | 17 | 36 |
| 2025 | — | 19 (365 d) | 19 | 28 |
| 2026 | — | 3 (212 d) | 4 | 14 |

\* bias-corrected = ERA5-DE common-domain daily series minus the overlap bias (+0.150 K, section 2) — a sensitivity, not the main result.

**Why harmonization is mandatory (same-period comparison over the overlap 2018-10-01..2022-12-31):** WB2 native against its own p10: **5.34%** below-p10 days; ERA5-DE native against the WB2-native p10 (unharmonized): **10.56%** — a ~2.0× distortion from the domain/weighting differences. The harmonized pair agrees: WB2 common **5.54%** vs ERA5-DE common **5.60%**. (With the pre-F1 pole-extended weights the unharmonized rate was ~38% over the ERA5-DE record; with the corrected weights it is 9.4% — still wrong, but no longer absurd; see section 7.)

The two sources agree on the year ranking after harmonization: **2021 stands out in both** (WB2 common: 41 days; ERA5-DE common: 38 days, 41 bias-corrected), and 2023–2026 (beyond the WB2 record) show below-p10 counts in the same range as the late 2010s.

## 6. Example-year recommendation for T-007 (Brier, WB2 forecast coverage 2018–2022)

Evidence per candidate year (native domain, WB2 series — the same grid T-007 will aggregate on):

| year | below-p10 days | distinct spells | longest spell | annual mean anomaly vs 1991–2020 [K] |
|---|---|---|---|---|
| 2018 | 19 | 7 | 2018-02-25..2018-03-03 (7 d) | +1.02 |
| 2019 | 13 | 7 | 2019-04-11..2019-04-14 (4 d) | +0.92 |
| 2020 | 7 | 4 | 2020-05-11..2020-05-13 (3 d) | +1.13 |
| 2021 | 37 | 12 | 2021-02-09..2021-02-14 (6 d) | -0.09 |
| 2022 | 24 | 7 | 2022-12-11..2022-12-18 (8 d) | +1.14 |

**Recommendation: 2021 (primary), 2022 (secondary contrast).** (Selection criteria, applied to the stored numbers: primary = most below-p10 days; secondary = most below-p10 days among the remaining years — the warm-year contrast.)

- **2021** — 37 below-p10 days (climatological expectation ≈ 37; the other candidate years have 7–24), 12 distinct spells (largest event sample for reliability diagrams), longest spell 2021-02-09..2021-02-14 (6 d), and a **near-normal annual mean (-0.09 K anomaly)** — cold episodes inside a near-normal year, i.e. not 'only extremes'. February 2021 alone had 6 below-p10 days with a minimum daily Germany mean of 266.87 K (-6.28 °C) on 2021-02-12. The finding is robust across domains and sources (section 5: 41 WB2-common / 38 ERA5-DE-common / 41 bias-corrected days).
- **2022** — the contrast candidate: a **warm year** (+1.14 K anomaly) with 24 below-p10 days but a pronounced spell (2022-12-11..2022-12-18 (8 d)). Trade-off: fewer events than 2021 weaken the reliability statistics, but the year tests whether the models capture a cold spell inside an otherwise warm year — the 'cold year vs representative year' trade-off. If only one year can be afforded (transfer budget, L-005), take **2021**.

For T-007 the event threshold must be the p10 climatology of the **same domain the T-007 aggregation uses**; if T-007 aggregates over the WB2 box (3–15 E, 48–55.5 N, 1.5° — reproducible from the WB2 remote store), the native-domain p10 stored in `t005_p10_germany_mean_daily_climatology.nc` (`p10_native_1991_2020`) is the matching threshold — computed with the same full-grid-equivalent weights (review F1), so T-007 must slice full-grid weights the same way.

## 7. What changed vs the previous version (review F1 — weighting fix)

**The bug (F1, MAJOR):** `area_weighted_spatial_mean` applied `wfe/regions/latitude_weights` to the **cut** grids. That function extends the edge cell bounds to the poles — correct on a full global grid, wrong on a cut: on the 6-row WB2 Germany cut it put **~87% of the total weight on the southernmost row** (48 N). The `wfe/regions.py::cut_box_subset` docstring prescribes the opposite order explicitly: compute weights on the full grid, then slice (T-003 practice).

**The fix:** `wfe/germany_mean.regional_cell_area_weights` — cell bounds at midpoints, extended at the edges by half the grid step; for a regular grid this is exactly full-grid-weights-then-slice (pinned by `tests/test_germany_mean.py::test_regional_weights_match_full_grid_slice` against an explicit global 1.5° grid). All series, climatologies and statistics were recomputed.

| quantity | previous version (pole-extended weights) | this version (full-grid-equivalent) |
|---|---|---|
| p10 Jan 15 (native, 1991–2020) | 270.54 K (−2.61 °C) | 272.14 K (-1.01 °C) |
| p10 Jul 15 (native, 1991–2020) | 287.12 K (+13.97 °C) | 287.19 K (+14.04 °C) |
| representativity total bias (ERA5-DE native − WB2 native) | −3.99 K | -0.53 K |
| unharmonized below-p10 rate (ERA5-DE native vs native p10, full ERA5-DE record) | ~38% | 9.4% |
| below-p10 days total 1979–2022 (native) | 2025 (12.6%) | 2084 (13.0%) |
| 2021 below-p10 days (native) | 44 | 37 |

**Qualitative conclusions re-verified against the new stored numbers:** (a) year-round exceedances hold — every month has below-p10 days (123–217 per month), JJA still the largest season share (27.7%); (b) the per-year ranking changed in detail (top years now 1985, 1987, 1979, 1980, 1986; fewest 2015, 2018, 2014, 2019, 2020) but the early-record vs recent-years contrast is unchanged; (c) the **primary recommendation holds**: 2021 still has the most below-p10 days of 2018–2022 (37) with a near-normal annual mean (-0.09 K); (d) the secondary candidate changed from 2018 to **2022** — with the corrected weights 2022 has more below-p10 days (24 vs 19 in 2018) and a longer spell (2022-12-11..2022-12-18 (8 d)) at a similarly warm anomaly (+1.14 K).

## 8. Artifacts and reproducibility

| artifact | content |
|---|---|
| `t005_germany_mean_daily_t2m.nc` | Germany-mean 6-hourly + daily series, both sources, native + common domain, all in K |
| `t005_p10_germany_mean_daily_climatology.nc` | p10/mean/n_samples per day-of-year: native 1991–2020 (main), native 1979–2022 + 1981–2010 (sensitivity), common 1991–2020 |
| `t005_below_p10_analysis.nc` | per-year/per-month/per-season below-p10 counts, all 640 spells, source-comparison statistics |
| `output/reports/t005_grid_checks.md` | grid/input checks written BEFORE any metric (L-001 rule) |
| `output/images/02_t005_*.png` | figures (book notebook `02_t005_p10_germany_mean.ipynb`) |
| `wfe/germany_mean.py` + `tests/test_germany_mean.py` | helpers + tests (units, full-grid-equivalent area weights, daily aggregation, day-of-year quantile, counts, spells, de-noising) |

Helpers are unit-tested (`uv run pytest tests/test_germany_mean.py`); no hardcoded absolute paths (all via `wfe/paths.py`); the sibling holdings are read-only, writes stay inside this repo.
