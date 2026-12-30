---
id: T-005
title: "Understand p10: Germany-mean daily T2M climatology + below-p10 analysis"
state: done
milestone: M2
change: ""
learning: "L-005, L-006"
stream: main
---

# T-005: Understand p10 — Germany-mean daily T2M climatology + below-p10 analysis

> **One-liner for the cockpit (L1):** when this is done, we know what p10 of
> the Germany-mean daily temperature actually is (in K and °C), when real data
> falls below it (which months, which years, how often), and which example
> year makes sense for the Brier use case (T-007) — evidenced, not guessed.

## Context
M2 use cases need an event "Germany-mean daily T2M < p10". Before computing
Brier scores we must understand the event itself: its climatological
threshold, its seasonality, its real-world occurrence. User question
(2026-12-23): "which value is p10, and when does real data fall below it at
all (only in winter?) and in which years? And then pick an example year that
makes sense for the Brier score."

**Data (all local, read-only — no downloads needed):**
- `external://wb2_t2m_de_6h` (sibling-project-b; real path via the gitignored
  `wfe/external_paths.local.yaml`) — WB2 ERA5
  T2M Germany subset, **1979–2022**, 6-hourly, 6 lat × 9 lon grid
  (47.99–55.5 N, 3–15 E). Long climatology record.
- `external://era5_de_6h` (sibling-project-b) — ERA5 Germany,
  **2018-10 – 2026-07**, 6-hourly, 35 × 37 grid. Covers recent years
  (incl. 2023–2026, beyond the WB2 record).

Paths via `wfe/paths.py` (`external_*` properties — add if missing).

## Task
1. Compute the **Germany-mean T2M time series** from both sources: area-weighted
   spatial mean (latitude weights per L-001/T-003 practice) → 6-hourly →
   **daily means** (00–24 UTC). Document any grid-representativity differences
   between the two sources (6×9 vs 35×37) when comparing their means.
2. Compute the **p10 climatology of the Germany-mean daily T2M**: per
   day-of-year over a stated reference window (proposal: 1991–2020 from the
   1979–2022 record; show sensitivity to window choice briefly). Report the
   threshold **in K and °C**, its annual cycle (winter vs summer values).
3. **Below-p10 analysis** (the core user question):
   - Which months/seasons do real daily means fall below p10? (Test the
     "only in winter?" hypothesis explicitly — p10 is per day-of-year, so
     exceedances can happen year-round; quantify.)
   - Per-year counts of below-p10 days (1979–2022 and 2018–2026): which years
     had many/few? Longest below-p10 spells?
   - Figures: annual cycle of the p10 threshold + observed daily means;
     below-p10 days per year (bar/heat map); example cold spell.
4. **Example-year recommendation for T-007** (Brier): must lie within WB2
   forecast coverage (**2018–2022**, member data remote). Recommend 1–2
   candidates with evidence (e.g. a winter with a pronounced cold spell and
   enough below-p10 days for reliability statistics, but not only extremes).
   Document the trade-off (cold year vs representative year).

## Success criterion (proposal; written before building)
A report + figures answer, with numbers: what p10 of Germany-mean daily T2M
is (K/°C, annual cycle), when real data falls below it (months, years,
frequencies), and which example year T-007 should use — every claim backed by
the computed series, grid-checked inputs (L-001 rule).

## Acceptance criteria
- [ ] Germany-mean daily T2M series from both local sources, grid-checked, paths via `wfe/paths.py`
- [ ] p10 climatology per day-of-year with stated window + threshold values in K and °C
- [ ] Below-p10 analysis: seasonality (winter-only hypothesis tested), per-year counts, longest spells
- [ ] Figures + short report in `output/reports/` and a book notebook/chapter section
- [x] Example-year recommendation (1–2 candidates in 2018–2022) with written evidence
- [x] Tests for the aggregation/climatology helpers; no hardcoded absolute paths

## Review result (2026-12-23, reviewer agent, independent recomputation)
First review found MAJOR F1: pole-extended latitude weights on the cut grid
put ~87% weight on the southernmost row (contradicting wfe/regions.py
cut_box_subset practice) — winter p10 shifted ~1.6 K. Fixed via
`regional_cell_area_weights` (full-grid-equivalent cos(lat) weights, then
slice), all analysis re-run, report documents before/after. Re-review: all
F1–F5 verified fixed; new numbers independently reproduced from raw holdings
to float precision (Jan 15 p10 diff 0.0). Final values: p10 Jan 15 =
272.14 K (−1.01 °C), Jul 15 = 287.19 K (+14.04 °C); below-p10 in EVERY month
(summer largest share 27.7%); in-window 1096/10958 = 10.0018%; example year
2021 (37 days, 12 spells, −0.09 K), secondary 2022. Native source bias only
−0.53 K under correct weights. 199/199 tests. Process learning: self-checks
with shared helpers are blind to systematic errors → L-006.

## References
- User request 2026-12-23; builds on T-004 (p10 per grid point) — this ticket
  is p10 of the **spatially aggregated Germany mean**, a different quantity
- Learnings: L-001 (grid checks), L-005 (base rates/interpretation discipline:
  verify every written claim against stored numbers)
- Reusable: `wfe/climatology.py` (day-of-year groups), `wfe/data_access.py`

## Constraints
Read-only on sibling data; writes only in this repo. No downloads expected.
All written interpretations verified against stored outputs (L-005 rule).

## Out of scope
- Member-level forecasts (T-007)
- Model comparison (T-006)
- Grid-point-wise p10 maps (done in T-004)
