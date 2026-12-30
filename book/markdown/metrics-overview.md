---
title: Metric map
---

# Metric map: which question does which metric answer?

Evaluating weather forecasts starts with: **what question are we asking?**
The metric follows from the question — not the other way round. Roughly three
families:

| Family | Question | Typical metrics | Needs |
|---|---|---|---|
| **Deterministic** | How close is the forecast to the truth? | RMSE, MAE, Bias, ACC | truth (ERA5); for ACC additionally a climatology |
| **Probabilistic (ensemble)** | How good is the whole predicted distribution? | CRPS, spread, reliability | ensemble forecast + truth |
| **Event-based** | How well is a specific event predicted? | Brier score, ROC AUC, reliability diagram, SEEPS | event definition (threshold!) + probabilities + truth |

## The central distinction

**Deterministic metrics** score a single predicted value (e.g. the ensemble
mean). They answer "how far off?" but say nothing about uncertainty.

**Probabilistic metrics** score the whole predicted distribution. CRPS, for
example, measures both how close the members are to the truth *and* how wide
the ensemble spreads.

**Event-based metrics** reduce everything to a binary event ("frost yes/no")
and score the predicted **probability** of that event. Here the event
definition becomes the critical design parameter — see
[event-based metrics](event-based-metrics.md).

## Why not just one metric?

Every metric rewards certain behavior and ignores other aspects:

- RMSE punishes large errors disproportionately (squared) — good when
  outliers really are bad; bad when robustness is wanted.
- ROC AUC measures only **discrimination**, not the **calibration** of the
  probabilities — a model can discriminate perfectly and still state
  systematically wrong probabilities.
- ACC measures anomaly correlation and therefore depends entirely on the
  climatology used.

The chapters in this section go through the families in detail — each with
formula intuition, pros/cons, and the pitfalls that really occurred in
practice (e.g. in the predecessor prototype, sibling-project-a, recorded as learning
L-001).
