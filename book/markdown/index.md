---
title: Welcome
---

# Weather Forecast Evaluation

What this project investigates: how to evaluate weather forecasts ourselves,
how to hold our results up against Google WeatherBench 2, and how evaluation
metrics actually work — their pros, cons and pitfalls.

- **Understanding metrics:** [metric map](metrics-overview.md) ·
  [deterministic metrics](deterministic-metrics.md) ·
  [probabilistic metrics](probabilistic-metrics.md) ·
  [event-based metrics](event-based-metrics.md) — how each metric family
  works, what data it needs, and where it misleads.
- **Data & framework:** [data requirements](data-requirements.md) ·
  [data inventory](data-inventory.md) ·
  [WB2 comparison](wb2-benchmark.md).
- **Learnings:** what was tried, whether it worked, why, and under which
  conditions. Source: `learnings/` (synced into the book by `make book-sync`).
- **Analysis:** executed notebooks from the DVC pipeline.

Guiding principles:

- **The metric must fit the question.** "Which model is closest on average?"
  is a different question than "how well does the ensemble predict a frost
  event?" — different questions need different metrics.
- **Every number needs its data basis.** Anomalies need a climatology, events
  need a threshold, probability statements need an ensemble. Each chapter
  states what is needed and where it comes from.
- **Pitfalls are named explicitly.** The predecessor prototype
  (sibling-project-a) showed how silently data can be lost (longitude
  conventions, float precision, inner joins — see learning L-001). Grid
  assertions are built in from the start here.
