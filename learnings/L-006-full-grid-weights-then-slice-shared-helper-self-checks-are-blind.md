---
id: L-006
date: 2026-12-24
type: main
status: assessed
workstream: "main — T-005 p10 of Germany-mean daily T2M + below-p10 analysis (WB2 ERA5 Germany subset 1979–2022, 6x9 cut vs ERA5-DE 2018-10–2026-07, 35x37)"
tickets: ["T-005"]
tags: [area-weights, latitude-weights, pole-extension, cut-grid, regional-mean, germany-mean, p10, climatology, quantile, review-follow-up, f1, self-verification, independence, negative-result]
milestone: "M2"
outcome: "partly"
context: "T-005 computed the Germany-mean daily T2M series from two local read-only holdings (WB2 ERA5 subset wb2_t2m_de_6h.nc, 1979–2022, 6-hourly, 6 lat x 9 lon, 48–55.5 N / 3–15 E, K; ERA5-DE era5_de_6h.nc, 2018-10–2026-07, 6-hourly, 35x37, degC converted loudly to K), aggregated with area weights -> daily means (00–24 UTC) -> p10 per canonical leap-aligned day-of-year over 1991–2020, plus below-p10 counts/spells and an example-year recommendation for T-007. First version applied wfe/regions.latitude_weights (pole-extended edge bounds) to the CUT grids. The implementer ran an independent fact-check that reproduced every report number to 1e-13 K — but calling the SAME weighting helper. Independent review 2026-12-24 (follow-up F1, MAJOR): the reviewer derived the cell-area weights from scratch and found the systematic error; fix = wfe/germany_mean.regional_cell_area_weights (full-grid-equivalent weights), all series recomputed, report revised (output/reports/t005_p10_germany_mean_report.md section 7), rule pinned by tests/test_germany_mean.py."
why: "Measured (reviewer, 2026-12-24, review F1): applying the pole-extended latitude_weights to the cut 6-row WB2 Germany grid puts ~87% of the total area weight on the southernmost row (48 N; hand-verified share 0.876 vs correct 0.180). Headline impact: winter p10 of Germany-mean daily T2M shifts ~1.6 K (Jan 15: 270.54 K / -2.61 degC pole-extended vs 272.14 K / -1.01 degC corrected); the representativity headline (ERA5-DE native - WB2 native) shrinks from -3.99 K to -0.53 K; the unharmonized below-p10 rate drops from ~38% to 9.4%. Qualitative conclusions (year-round exceedances, primary example year 2021) were robust; quantitative headlines were not. Measured (process): the implementer's fact-check agreed to 1e-13 K while sharing the weighting helper — agreement to machine precision between two computations that share a helper is evidence of transcription fidelity, not correctness; only the reviewer's from-scratch weight derivation caught the systematic error. Presumed: that midpoint-bounds-plus-half-step-edge-extension weights equal full-grid-weights-then-sliced for any REGULAR grid (pinned by test against an explicit global 1.5 deg grid; irregular grids raise loudly instead — equivalence there is not claimed)."
revisit_if: "Whenever a new region or grid is aggregated (always compute weights on the full source grid, then slice — or use regional_cell_area_weights); when wfe/regions.latitude_weights is refactored (its pole extension is correct ONLY on full global grids); when T-007 aggregates forecasts (must slice full-grid weights the same way and use the p10 climatology of its own aggregation domain); if a non-regular grid appears (regional_cell_area_weights raises — a new weight definition is needed); before trusting any verification that shares helpers with the original computation."
---

# L-006: Cell-area weights belong to the full grid, not the cut — and self-checks that share helpers cannot catch systematic errors

> **Cockpit one-liner:** applying pole-extended latitude weights to a CUT
> regional grid put ~87% of the area weight on the edge row — the winter p10
> headline moved ~1.6 K (Jan 15: -2.61 vs -1.01 degC) and a representativity
> headline shrank from -3.99 K to -0.53 K under correct weights. Rule, now
> pinned by tests: compute cos(lat) cell-area weights on the FULL source grid,
> then slice to the region; never apply pole-extended weight functions to cut
> grids. Process: the implementer's fact-check reproduced every number to
> 1e-13 K but used the SAME weighting helper, so it could not catch the
> systematic error — the reviewer, deriving weights from scratch, found it.
> Independence must extend to the helper functions themselves.

## 1. Hypothesis
We believed (T-005 setup, building on T-003/T-004 practice): (a) the
established WB2 latitude-weight helper (`wfe/regions.latitude_weights`,
WB2 `get_lat_weights` semantics) could be applied directly to the cut
regional grids for the Germany-mean aggregation — it had been correct in the
T-003/T-004 full-grid pipeline; (b) an independent implementer fact-check
recomputing all report numbers would catch any remaining error before review.
Success criterion (written before building, T-005): a report + figures
answering, with numbers, what p10 of the Germany-mean daily T2M is (K/°C,
annual cycle), when real data falls below it (months, years, frequencies),
and which example year T-007 should use — every claim backed by the computed
series, grid-checked inputs (L-001 rule).

## 2. Experiment
Setup (DVC stage `t005_germany_mean_analysis`,
`pipeline/01_t005_germany_mean_analysis.py`; helpers `wfe/germany_mean.py`):
two local read-only holdings — `wb2_t2m_de_6h.nc` (WB2 ERA5 T2M Germany
subset, 1979–2022, 6-hourly, 6 lat × 9 lon, K) and `era5_de_6h.nc` (ERA5
Germany, 2018-10–2026-07, 6-hourly, 35 × 37, degC → K via `to_kelvin`).
Aggregation: area-weighted spatial mean over each holding's own grid →
6-hourly series → daily means (00–24 UTC = mean of the 4 synoptic steps
{0,6,12,18}, loud on partial days) → p10 per canonical leap-aligned
day-of-year over 1991–2020 (sensitivity windows 1979–2022, 1981–2010) →
below-p10 counts per month/year, spells, source comparison. Grid/input checks
BEFORE any metric (`output/reports/t005_grid_checks.md`). **First version
applied `wfe/regions.latitude_weights` to the cut grids** — the suspected
bug. The implementer then ran an independent fact-check: top-level
recomputation of every report number, agreement to **1e-13 K** — while
calling the same weighting helper. Independent review (2026-12-24): the
reviewer derived the cell-area weights **from scratch** (sin differences of
full-grid cell bounds), found the discrepancy, and raised follow-up **F1
(MAJOR)**. Fix: `wfe/germany_mean.regional_cell_area_weights`
(full-grid-equivalent weights); all series, climatologies and statistics
recomputed; report revised (section 7 of
`output/reports/t005_p10_germany_mean_report.md`); rule pinned by
`tests/test_germany_mean.py`.

## 3. Result
**Result 1 — the pole-extension trap on cut grids (MEASURED by the reviewer,
review F1, MAJOR; explicit negative result about our own tooling).**
`latitude_weights` extends the edge cell bounds to the poles — correct on a
full global grid, wrong on a cut. On the 6-row WB2 Germany cut
(48.0–55.5 N, step 1.5°) it put **~87% of the total area weight on the
southernmost row** (48 N; hand-verified share 0.876; correct share 0.180).
Headline impact (previous version → corrected):

| quantity | pole-extended weights | full-grid-equivalent |
|---|---|---|
| p10 Jan 15 (native, 1991–2020) | 270.54 K (−2.61 °C) | **272.14 K (−1.01 °C)** — shift ~1.6 K |
| p10 Jul 15 (native, 1991–2020) | 287.12 K (+13.97 °C) | 287.19 K (+14.04 °C) |
| representativity bias (ERA5-DE native − WB2 native) | −3.99 K | **−0.53 K** |
| unharmonized below-p10 rate (ERA5-DE native vs WB2-native p10) | ~38% | 9.4% (harmonized truth ~5.5%) |
| below-p10 days total 1979–2022 (native) | 2025 (12.6%) | 2084 (13.0%) |
| 2021 below-p10 days (native) | 44 | 37 |
| secondary example year | 2018 | **2022** |

**Robustness split (measured):** qualitative conclusions survived the fix —
year-round exceedances (every month has below-p10 days), the early-record vs
recent-years contrast, and the primary example year 2021. Quantitative
headlines did not. The `wfe/regions.py::cut_box_subset` docstring had
prescribed the correct order explicitly (weights on the full grid, then
slice) — the aggregation path did not follow its own documented practice.

**Result 2 — the rule, now pinned by tests (measured).** Compute cos(lat)
cell-area weights on the **FULL source grid, then slice** to the region
(T-003 practice); never apply pole-extended weight functions to cut grids.
`regional_cell_area_weights` implements full-grid-equivalent weights for
regular grids (midpoint bounds + half-step edge extension) and raises loudly
on irregular grids, <2 latitudes, or non-increasing input. Three tests pin
it: `test_regional_weights_hand_computed` (hand-computed sin-difference
expectation for lats [48.0, 49.5, 51.0]), `test_regional_weights_match_full_grid_slice`
(equality with weights computed on an explicit global 1.5° grid then sliced,
rel 1e-9), `test_regional_weights_no_pole_extension_on_cut`
(**anti-pole-extension assertion**: southernmost-row share < 0.25 where
pole-extended would be ~0.876; max/min share ratio < 1.5).

**Result 3 — process negative result (explicit): self-verification with
shared helpers does not protect against systematic errors.** The
implementer's fact-check reproduced all numbers to **1e-13 K** — but used the
SAME weighting helper, so it could only catch transcription/random errors,
not a systematic error inside the helper (both sides wrong identically →
perfect agreement). The reviewer, deriving weights from scratch, found it.
Independence must extend to the helper functions themselves, not only to the
top-level computation.

**Result 4 — substantive T-005 results (final, corrected weights; measured).**
p10 of Germany-mean daily T2M (1991–2020, native domain): **Jan 15 = 272.14 K
(−1.01 °C), Jul 15 = 287.19 K (+14.04 °C)**; annual min 268.81 K (doy 6), max
289.93 K (doy 215). Below-p10 days occur in **EVERY month** (123–217 per
month over 44 years) — the "only in winter" hypothesis is **rejected**;
summer (JJA) holds the largest share (27.7%); what is winter-concentrated is
spell persistence. In-window 1991–2020: **1096/10958 = 10.0018%** (≈10% by
construction); overall 2084/16071 = 13.0% with pre-window 21.1% / post-window
8.4% — a real climate signal, not a defect. Example year for T-007: **2021**
(37 below-p10 days, 12 spells, longest 2021-02-09..14, near-normal anomaly
−0.09 K), secondary **2022** (24 days, warm +1.14 K, 8-day spell
2022-12-11..18). The two native "Germany means" differ by only **−0.53 K**
under correct weights (misreported as −3.99 K before F1); day-to-day
correlation 0.9982 — cross-source counts are only compared on the
harmonized common domain.

## 4. Concept explanation (mandatory)
**Concept A — why pole extension is wrong on a cut grid.** The area of a
zonal latitude band on the sphere is proportional to
**sin(upper bound) − sin(lower bound)**. On a full global grid the outermost
cells genuinely reach the poles, so extending the edge bounds to ±90° is
correct there. On a cut grid the edge row's cell ends half a grid step beyond
its outermost point (the midpoint to its missing neighbor) — extending it to
the pole instead assigns that row the area of ALL latitudes from the edge to
the pole, which dwarfs every other row. Hand-computed for the WB2 Germany
cut (48.0–55.5 N, step 1.5°): pole-extended southern row
sin(48.75°) − sin(−90°) = 1.752 of a total ~2.00 → **87.6%** of the weight;
full-grid-equivalent sin(48.75°) − sin(47.25°) = 0.0175 of ~0.097 → **18.0%**,
with all six rows within a factor 1.18 of each other.

```mermaid
flowchart TB
    A[Latitude grid] --> B{Full global grid<br/>or cut region?}
    B -->|full global| C[Edge cells truly reach the poles<br/>pole extension CORRECT<br/>wfe/regions.latitude_weights]
    B -->|cut region| D[Edge cell ends half a step out<br/>pole extension assigns the edge row<br/>the area of everything to the pole]
    D --> E[~87% of weight on the southernmost row<br/>Germany-mean becomes nearly a single-row mean<br/>winter p10 shifted ~1.6 K]
    C --> F[Correct: compute weights on the FULL grid,<br/>then slice to the region<br/>= regional_cell_area_weights on regular grids]
```

**Concept B — why shared-helper self-checks are blind.** A verification that
recomputes a result while calling the same helper functions as the original
computation shares every systematic error inside those helpers: both sides
are wrong identically, so they agree to machine precision. Such a check
measures **transcription fidelity** (did the numbers get copied/computed
consistently?), not **correctness** (is the method right?). Catching a
systematic error requires independence at the helper layer too: derive the
critical quantities (here: cell-area weights) from first principles or a
second, separately written implementation.

```mermaid
flowchart LR
    A[Original computation<br/>top-level code + HELPER H] --> C{Compare}
    B[Self-check<br/>own top-level code + SAME helper H] --> C
    C -->|agree to 1e-13 K| D[Only transcription fidelity proven<br/>systematic error inside H cancels out<br/>INVISIBLE to this check]
    E[Reviewer<br/>weights derived FROM SCRATCH<br/>no shared helper] --> F[Systematic error VISIBLE<br/>F1 found: pole extension on cut grid]
```

Why it behaved this way in our case: `latitude_weights` was written and
tested for the full global WB2 grid (T-003), where pole extension is exactly
right; reusing it on a cut grid silently changed its meaning. And the
fact-check reused the aggregation helper because reusing helpers is the
normal, DRY way to write a check — which is precisely why the independence
requirement must be stated explicitly for the helper layer.

## 5. Assessment and consequence
Progress after the fix: T-005 works end to end with corrected weights, tests
and independent review; all quantitative headlines re-verified against the
recomputed stored artifacts. Dead ends (kept in section 3): pole-extended
weights on cut grids, and shared-helper self-verification treated as
sufficient protection — both plausible-looking, both wrong. Consequences:
1. **Weighting rule:** cell-area weights are computed on the full source grid
   and sliced, or via `regional_cell_area_weights` on regular cut grids;
   `latitude_weights` is only for full global grids. Pinned by three tests
   incl. a hand-computed expectation and an anti-pole-extension assertion.
2. **T-007 inheritance:** the Brier evaluation must aggregate with the same
   full-grid-equivalent weights and use the p10 climatology of its own
   aggregation domain (`p10_native_1991_2020` if it aggregates over the WB2
   box) — thresholds and aggregation must share the weighting convention.
3. **Process rule:** independent verification must derive critical helpers
   (weights, thresholds) from scratch or via a second implementation;
   agreement to machine precision between helper-sharing computations is
   reported as transcription fidelity only, never as correctness evidence.
4. **Cross-source comparisons** only on the harmonized common domain; native
   "Germany means" differ by −0.53 K natively (domain effects: southern strip
   −0.37 K, western strip −0.32 K, resolution residual +0.15 K).
Decision records affected: none changed (D-001 unchanged); the T-003
`cut_box_subset` practice is confirmed and now test-pinned in the aggregation
path as well.
- [x] Dead end: archived, learning kept
- [x] Progress: promoted with tests and independent review
- [ ] Updated: `PROJECT.md` · decision record · `pm/transfer.md` · cockpit

## 6. Open questions
- Do any other callers apply `latitude_weights` to a cut grid outside
  `cut_box_subset`? (The documented cut path is correct by construction; a
  callers audit is pending.)
- `regional_cell_area_weights` is defined for regular grids only — an
  irregular or rotated grid raises loudly; a general definition (e.g. from
  explicit cell bounds in the file) would be needed then.
- Window sensitivity of the winter p10 (max deviation 3.72 K across the
  1979–2022 / 1981–2010 sensitivity windows vs 1991–2020): which window does
  T-007 standardize on beyond the WMO-standard 1991–2020?
- The Feb 29 threshold rests on leap-year samples only (n=8 in 1991–2020) —
  sampling noise on that single day-of-year group.
- Should "derive critical helpers from scratch" become a standing item on the
  review checklist (the F1/F2-style process rule made mechanical)?
