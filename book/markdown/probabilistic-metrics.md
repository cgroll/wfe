---
title: Probabilistic metrics
---

# Probabilistic metrics: CRPS and ensemble evaluation

Ensemble forecasts (GenCast, IFS ENS: 50 members each) deliver not one number
but a **distribution**. Probabilistic metrics score that distribution as a
whole.

## CRPS — Continuous Ranked Probability Score

$$
\mathrm{CRPS} = \underbrace{\mathbb{E}|X - y|}_{\text{skill}} - \frac{1}{2}\underbrace{\mathbb{E}|X - X'|}_{\text{spread}}
$$

- $X, X'$ are ensemble members, $y$ the observation.
- **Skill term:** mean absolute deviation of the members from the truth.
- **Spread term:** mean pairwise distance between members — punishes an
  over-dispersive (too wide) ensemble.

**Intuition:** CRPS is the generalized absolute-error metric for
distributions — like MAE for deterministic forecasts, but for the whole
distribution. Unit: again the variable's unit (kelvin). **Lower is better.**

| Pro | Con |
|---|---|
| Considers calibration *and* sharpness together | Less intuitively decomposable than Brier + reliability |
| Fair comparison of ensembles of different sizes (with corrections) | Needs an ensemble — not applicable to deterministic models |
| WB2 reference: `weatherbench2.metrics.CRPS` / `SpatialCRPS` | Pointwise CRPS cubes grow fast (init × lead × grid) |

**Important identity (documented in the predecessor prototype's code, sibling-project-a):** CRPS on
anomalies == CRPS on raw values. The climatology shift cancels in both terms.
Anomalies are still often subtracted so scores are interpretable as "pure
weather signal" — consistent with the ACC definition.

## Spread-skill relationship

A well-calibrated ensemble has spread ≈ skill: the members' scatter should
match the actual error size. Too little spread = overconfident, too much =
underconfident. WB2 offers `CRPSSpread` and `CRPSSkill` as separate metrics
for this.

## Gaussian CRPS

For models that predict a **Gaussian distribution** (mean + std) instead of
an ensemble (e.g. NeuralGCM), there is `GaussianCRPS` — same idea, closed
form instead of member pairs.

## Practical notes (from the predecessor prototype, sibling-project-a)

- The ensemble dimension is named differently per dataset: GenCast = `sample`,
  IFS ENS = `number`. Check before evaluating!
- `prediction_timedelta` is stored as int64 in the GCS stores (unit depends
  on the dataset: hours for `ifs_ens`, days for `ifs_extended_range`) and
  must be converted to `timedelta64` before WB2's `apply_time_conventions`.
- The spread term can be computed lazily with dask via the sorted-rank formula
  (Zamo & Naveau 2018) — necessary because WB2's `SpatialCRPS` otherwise
  loads the whole forecast eagerly.
