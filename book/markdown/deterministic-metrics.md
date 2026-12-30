---
title: Deterministic metrics
---

# Deterministic metrics: RMSE, MAE, Bias, ACC

Deterministic metrics compare a single predicted value (per grid point,
init time and lead time) with the observation.

## RMSE — Root Mean Squared Error

$$
\mathrm{RMSE} = \sqrt{\frac{1}{N}\sum_{i=1}^{N} (f_i - o_i)^2}
$$

**Intuition:** typical size of the error, in the unit of the variable
(kelvin, m²/s² …). Squaring **punishes large errors disproportionately**.

| Pro | Con |
|---|---|
| Unit of the variable → directly interpretable | Sensitive to outliers (one large error dominates) |
| Standard in NWP; WB2 reference files exist | Says nothing about systematic offset (bias) on its own |
| | Averaging over region/time hides spatial patterns |

**Practical pitfall (from the predecessor prototype, sibling-project-a):** for regional subsets the
grid cells must be **latitude-weighted** (cell area ∝ cos φ). WB2's default
weights extend cell bounds to ±90° — on a pre-cut subset that gives wrong
weights and deviating RMSE values (there, a custom `UniformGridRegion` with
sin-based cell areas was needed).

## MAE — Mean Absolute Error

$$
\mathrm{MAE} = \frac{1}{N}\sum_{i=1}^{N} |f_i - o_i|
$$

More robust against outliers than RMSE, also in the variable's unit. Rule of
thumb: RMSE ≥ MAE; the larger the gap, the heavier the tail of the error
distribution.

## Bias (mean error)

$$
\mathrm{Bias} = \frac{1}{N}\sum_{i=1}^{N} (f_i - o_i)
$$

Shows the **systematic** component: positive = forecast too warm/too high. A
model can have small RMSE and large bias (when errors scatter randomly) —
always read bias and RMSE together.

## ACC — Anomaly Correlation Coefficient

$$
\mathrm{ACC} = \frac{\langle f' \cdot o' \rangle}{\sqrt{\langle f'^2 \rangle \langle o'^2 \rangle}}
$$

where $f' = f - c$ and $o' = o - c$ are the **anomalies** with respect to a
climatology $c$.

**Why this needs a climatology:** ACC measures how well the forecast hits the
*deviation from the climatological mean* — not the absolute value. Without a
climatology there is no ACC. In practice (WB2) this is the ERA5 climatology
1990–2019, resolved by day-of-year × hour-of-day per grid point.

| Pro | Con |
|---|---|
| Removes the trivial seasonal cycle → compares the actual "weather part" | Depends entirely on the climatology choice (period, resolution) |
| Dimensionless, comparable across variables/regions | Distorted by a poor climatology (e.g. means only, no diurnal resolution) |
| The ACC = 0.6 threshold is commonly used as "still useful" | Space-time averaging hides local failures |

**WB2 implementation:** `weatherbench2.metrics.ACC(climatology=...)` — the
climatology is passed as a dataset and selected per valid time via
`dayofyear`/`hour`. Warning: WB2 does **not** spatially align the climatology
with the forecast — mismatched coordinates (see the longitude bug in
the predecessor prototype (sibling-project-a), learning L-001) cause silent inner joins.

## Worked example: paired RMSE comparison of two forecast products (T-006)

Ticket T-006 compares **IFS ENS** (15-day ensemble) against **IFS Extended
Range** (46-day sub-seasonal product) on Germany-mean daily T2M, using RMSE —
the metric above — in its *paired* form. The full analysis is the executable
notebook `02_t006_ens_vs_ext_rmse` (Analysis section) with the written report
`output/reports/t006_ens_vs_ext_report.md`; this section teaches the method
and the pitfalls that mattered.

**Setup.** Both models are evaluated against the same ERA5 truth on
*identical (init, valid-time) samples* — the common init days of the two
holdings (1232 inits, 2022-03..2026-06). "Paired" means every error pair
(ENS error, Ext error) shares init and valid day, so the *difference* of the
two RMSE curves can be bootstrapped over inits directly (paired bootstrap;
calendar-month blocks because consecutive inits share valid times).

**Pitfall 1 — valid-time alignment of daily-mean products.** The Ext holding
stores t2m as the native S2S product "24 h mean *ending at* lead 24·L h", i.e.
the mean of UTC day `init + L − 1`, while the ENS holding is instantaneous.
Guessing the alignment shifts every comparison by a day. It was verified
*empirically before any metric* (grid checks): the candidate alignment with
the clear RMSE minimum against ERA5 wins (0.65 K vs 1.5 K for the ±1 day
alternatives). Rule: value-based convention checks beat documentation.

**Pitfall 2 — different grids.** ENS/ERA5 use a 35×37 (0.25°) grid, Ext a
6×7 (1.5°) grid. Comparing grid-point-wise is impossible; comparing
*Germany-mean series* (area-weighted, full-grid-equivalent cell-area weights
— learning L-006) makes them comparable, but the two "Germany means" are not
the same quantity: the coarse-minus-fine truth difference has a measurable
bias/RMSE (stored in the T-006 artifacts). The analysis therefore reports
*both* evaluations: the headline one (each model's native mean vs the same
fine-grid truth — what a user of the product sees) and an identical-grid
sensitivity (both models aggregated on the same 6×7 points vs the coarse
truth — what removes grid representativity and leaves a **model/product
difference**: temporal sampling (the stored 8-step-vs-4-step ENS sensitivity
alone is mean |Δ| 0.128 K, larger than the +0.04 K same-grid residual),
ensemble size (51 vs 101 members) and model configuration are still bundled).
At day 1 these two evaluations disagree strongly (the headline gap is mostly
representativity); at days 2–15 the representativity residual partly cancels
the small same-grid model/product difference. Never read a cross-grid RMSE
difference as a model difference without quantifying the grid residual — and
never read an identical-grid difference as pure model physics either.

**Pitfall 3 — what the ensemble mean adds.** The control-vs-mean extra shows
the value-add (RMSE(control) − RMSE(mean)) is *negative* at the shortest
leads (averaging smears still-predictable detail) and grows to ≈ +1 K by day
15 — read value-add per lead day, not as a single number.

**Result summary (numbers verified against the stored artifacts):** Ext is
significantly worse at day 1 in the headline evaluation (Δ ≈ +0.21 K), mostly
grid representativity; on identical grids Ext is consistently slightly worse
(≈ +0.04 K, significant on most of days 1–15) — a model/product difference,
not pure model physics (temporal sampling, ensemble size and configuration
remain bundled); days 2–15 show no significant headline difference (day 15 is
marginally significant, Ext better); days 16–46 have no ENS counterpart
(Ext-only RMSE grows to ≈ 3 K, flattening from ~day 25).
