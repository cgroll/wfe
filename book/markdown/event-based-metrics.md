---
title: Event-based metrics
---

# Event-based metrics: Brier score, events and the threshold problem

Event-based metrics answer a binary question: **"how likely is a specific
event, and how well was that probability predicted?"** Example event:
*"the 2-m temperature is below −5 °C"*.

## Step 1: define the event — the real design problem

Before any metric is computed, the **event** must be fixed. Formally: a
threshold $s$ such that $o = \mathbb{1}[x \geq s]$ (or $\leq$) makes the
observed event binary. The forecast side provides a probability
$p \in [0,1]$ for the same event (e.g. the share of ensemble members above
the threshold).

**Two schools of threshold choice:**

| | Absolute threshold (e.g. T2M < −5 °C) | Climatological quantile (e.g. coldest 10 %) |
|---|---|---|
| **Definition** | fixed physical value | quantile of the climatology per grid point × day-of-year × hour |
| **Pro** | application-near (frost, icing, other impact thresholds); physically interpretable | comparable across space and season; "unusual" is relative to the location |
| **Con** | a different event in southern than in northern Germany; practically never met in summer → degenerate events | needs a climatology with quantiles (not just means!); more abstract |
| **Tool** | own `Threshold` class | WB2: `thresholds.QuantileThreshold` / `GaussianQuantileThreshold` |

**Important:** the public WB2 climatology (`era5-hourly-climatology`) contains
**only means** for temperature & co. — no standard deviations, no quantiles.
For quantile-based events the climatology statistics must be **computed from
ERA5 ourselves** (period e.g. 1979–2019 or 1990–2019). Methodology template:
`sibling-project-d` (p5/p10/p90/p95 thresholds, validated against known
extreme events such as the 1987 cold wave or the 2003/2018/2019/2020 heatwaves).

## Step 2: Brier score

$$
\mathrm{BS} = \frac{1}{N}\sum_{i=1}^{N} (p_i - o_i)^2
$$

Mean squared deviation between predicted probability $p$ and observed event
$o \in \{0,1\}$. **Lower is better.**

| Pro | Con |
|---|---|
| Proper score: honest probabilities are rewarded | Depends entirely on the event definition (threshold!) |
| Decomposable into reliability − resolution + uncertainty (Murphy) | Rare events → many $o=0$, score dominated by non-events |
| Directly computable from ensemble members (share above threshold) | One score per threshold; multiple thresholds = multiple scores |

**Brier skill score:** BS relative to a reference forecast (typically the
climatological event probability). BSS > 0 means: better than climatology.

## Step 3: why ROC AUC alone is not enough

**ROC AUC** (area under the ROC curve) measures **discrimination**: how well
the forecast separates events from non-events across all thresholds.

**The problem: AUC does not reward calibration.** Example:

- Forecast A always says $p = 0.3$ for real events and $p = 0.1$ for
  non-events → **perfect AUC = 1.0**, but the probabilities are systematically
  far too low.
- Forecast B produces the same ranking but calibrated values (e.g. 0.8 /
  0.05) → **same AUC**, but a much better Brier score.

Two forecasts with identical AUC can therefore have very different
probability quality. **Consequence:** always report AUC together with a
calibrating score (Brier) and a **reliability diagram** (predicted vs.
observed frequency, ideal: diagonal). The Murphy decomposition of the Brier
score makes reliability and resolution explicit.

## SEEPS — the precipitation special case

For precipitation (where "how much" hardly makes sense), WB2 uses **SEEPS**
(Stable Equitable Error in Probability Space): an event-based score with
three categories (dry / light rain / heavy rain). The required thresholds
(`*_seeps_threshold`, `*_seeps_dry_fraction`) — unlike for temperature —
**are already in the public WB2 climatology store**. Implementation:
`weatherbench2.metrics.SEEPS` / `SpatialSEEPS`.

## Open design questions for this project

Tracked as tickets in `pm/tickets/` (first: T-001). Current proposals:

- [ ] Which event first? (proposal: T2M below a climatological p10 quantile,
      Germany, as a frost-near quantity)
- [ ] Absolute vs. quantile threshold — or both in parallel as sensitivity?
- [ ] Brier directly over ensemble members (GenCast/IFS ENS, 50 members)
      instead of Gaussian approximation (WB2's `GaussianBrierScore` targets
      mean+std models)
- [ ] Reliability diagrams + Brier skill score against a climatology reference
      as standard output of every event analysis
