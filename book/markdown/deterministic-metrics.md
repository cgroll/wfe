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

**Practical pitfall (from `sibling-project-a`):** for regional subsets the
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
`sibling-project-a`, learning L-001) cause silent inner joins.
