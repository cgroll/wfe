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

## Concrete example: T-004 — p10-quantile vs absolute frost (IFS ENS members vs ERA5)

Measured 2026-12-23 (ticket T-004, decision D-001). Setup: **20 daily 00 UTC
inits** (2022-01-01..2022-01-20), 61 lead times (0–360 h), **50 IFS ENS
members**, WB2 `europe` box (27×37 = 999 grid points), ERA5 truth at every
valid time. The event threshold for the p10 variant comes from **our own
quantile climatology** (ERA5 1991–2020, WMO window, per grid point × canonical
day-of-year × synoptic hour, n=30 samples per group, Feb 29 n=8) — computed
because the public WB2 climatology is means only (gap noted above); it is
registered as the catalog artifact `era5_t2m_p10_climatology_europe_1991_2020`.
Downloads: 8.07 GB total via partial Zarr reads with a pre-flight budget
guard; **grid assertions (26 checks) passed before any metric** (L-001 rule).
Full numbers: `output/reports/t004_brier_report.md`; diagrams:
`book/notebooks/02_brier_event_definition.ipynb`.

**Brier score, skill score and base rate per lead time** (forecast probability
= fraction of the 50 members below the threshold; observed event = ERA5 below
the same threshold; spatial latitude-weighted mean per init, then mean over
inits; BSS = 1 − BS/BS_ref against the climatological reference frequency per
grid point × day-of-year × hour, gathered at valid times):

| lead [h] | 0 | 24 | 72 | 120 | 240 | 360 | mean over leads |
|---|---|---|---|---|---|---|---|
| Brier p10 | 0.0360 | 0.0314 | 0.0449 | 0.0533 | 0.0763 | 0.0749 | **0.0596** |
| Brier frost | 0.0334 | 0.0292 | 0.0390 | 0.0521 | 0.0938 | 0.1037 | **0.0684** |
| BSS p10 | +0.53 | +0.60 | +0.45 | +0.39 | +0.09 | −0.15 | **+0.23** |
| BSS frost | +0.71 | +0.74 | +0.65 | +0.54 | +0.15 | −0.02 | **+0.36** |
| base rate p10 | 0.083 | 0.086 | 0.090 | 0.097 | 0.092 | 0.069 | 0.084 |
| base rate frost | 0.349 | 0.358 | 0.373 | 0.390 | 0.405 | 0.407 | 0.363 |

(The mean-over-leads column for the BSS rows is the ratio of lead-means,
1 − mean(BS)/mean(BS_ref), not the plain mean of the per-lead BSS.)

```{figure} ../../output/images/02_t004_brier_per_lead.png
:name: fig-t004-brier-per-lead
Brier score (left), Brier skill score vs the climatological reference
frequency (middle, dashed line = climatology) and observed event base rate
(right) per lead time for the p10-quantile event (blue) and the
absolute-frost event (red), IFS ENS 50 members vs ERA5, WB2 europe box,
January 2022 (T-004).
```

**What the event definition changes (measured):**

- **Base rate and spatial structure.** The p10 event fires with mean frequency
  **0.084** over leads — below the 0.10 expected by construction, and **not**
  spatially uniform: per grid point the observed frequency ranges **0.00–0.47**
  with median **0.06** (12 % of grid points never fire, 82 % exceed 1 %). The
  frost event fires with mean frequency **0.363** and is **bimodal**: median
  grid-point frequency **0.42**, **27 % of grid points never fire** and
  **13.5 % fire in ≥90 %** of all init×lead pairs. This heterogeneity is real
  meteorology, not an artifact: January 2022 was **+0.57 K warmer** than the
  1991–2020 January climatology over the box (latitude-weighted box means
  275.83 K vs 275.26 K), which depresses both event frequencies below their
  climatological references (mean reference probability at the valid times:
  p10 0.100, frost 0.357). "Unusually cold *for this place and day*" vs
  "below 0 °C" are different events per location.
- **Where the probability mass sits.** In the 0–72 h group the p10 mass is
  **more concentrated in the lowest bin** (84 % in bin 0, 6 % in bin 9, 10 %
  in mid bins), while the frost mass is **bimodal across the extreme bins**
  (54 % in bin 0 **and** 37 % in bin 9, 8 % mid) — matching the bimodal
  frequency map. With lead time the p10 mass spreads into mid bins (57 % mid
  in 246–360 h) while frost keeps 53 % in the extreme bins.
- **Brier level — with the base-rate caveat made explicit.** Mean over leads:
  p10 **0.0596** vs frost **0.0684**, but raw Brier scores of events with
  different base rates are **not directly comparable**: the uncertainty term
  base_rate·(1−base_rate) alone is 0.077 (p10) vs 0.231 (frost). At long leads
  (240–360 h) the frost Brier exceeds the p10 Brier (0.094–0.104 vs
  0.075–0.076); at short leads it is lower.
- **Brier skill score vs climatology — reverses the raw-BS ranking.** Against
  the climatological reference frequency (per grid point × canonical
  day-of-year × synoptic hour, ERA5 1991–2020, gathered at valid times;
  BSS = 1 − BS/BS_ref per lead, mean over leads as ratio of lead-means): p10
  **+0.23** vs frost **+0.36**. Frost is the more skillful forecast despite
  the higher raw BS — the raw-BS ranking reverses once the base rate is
  normalized out. Per lead, frost has higher skill at short leads (0 h: +0.71
  vs +0.53; 120 h: +0.54 vs +0.39) and **both variants drop below climatology
  at 360 h** (p10 −0.15, frost −0.02); negative-skill leads: p10 16/61,
  frost 3/61. This directly informs D-001's revisit clause: the ranking
  depends on the reference, which is exactly the evidence an
  absolute-threshold use case (e.g. frost-sensitive applications) needs.
- **Reliability** (mean |mean forecast probability − observed frequency| over
  non-empty bins, pooled per lead-time group): frost shows the smaller
  count-weighted gap on average (**0.026** vs **0.047** for p10; per group
  0–72 h: 0.021 vs 0.027, 246–360 h: 0.036 vs 0.082). **Caveat (base-rate
  dependence, same as for raw BS):** this count-weighted gap is **not**
  base-rate-normalized — it mechanically favors the more degenerate event,
  because bins 0/9 score ~0 trivially (p ≈ o ≈ 0 or p ≈ o ≈ 1). Both variants
  are extreme-bin dominated (0–72 h: p10 90 % of mass in bins 0+9, frost
  92 %), so the gap mostly reflects mid-bin behavior and the raw gap
  comparison alone cannot rank calibration across events; the BSS above is
  the fairer cross-event comparison. At long leads both variants overforecast
  the event in the low probability bins, more strongly for p10 (246–360 h,
  bin 0.1–0.2: mean forecast 0.14 vs observed 0.05).

```{figure} ../../output/images/02_t004_reliability_diagrams.png
:name: fig-t004-reliability
Reliability diagrams per lead-time group (columns) for the p10 event (top row)
and the frost event (bottom row). Diagonal = perfect calibration; point size
scales with bin count. Pooled over inits and grid points (spatially
correlated — effective n smaller than the counts).
```

```{figure} ../../output/images/02_t004_threshold_maps.png
:name: fig-t004-threshold-maps
What the event definition changes spatially: p10 threshold field at a sample
valid time (top left), p10 minus frost threshold (top right), observed event
frequency per grid point for both variants (bottom row).
```

**Caveats (loud):** 20 daily inits of one winter month (sampling noise;
grid points spatially correlated in the pooled bins); p10 groups have n=30
yearly samples without window smoothing (the reference frequencies inherit
the same noise: p10 reference ranges 0.067–0.125 around 0.10); the full
europe box includes sea points (a `_land` variant is a follow-up); raw Brier
scores **and** the count-weighted calibration gap are base-rate-dependent
across variants with different base rates — the BSS vs the climatological
reference is the comparable quantity (its own reference definition is stated
in the output attrs; a coarser reference would give different numbers).

## Open design questions for this project

Tracked as tickets in `pm/tickets/`. Status after T-004 (2026-12-23):

- [x] Which event first? — **resolved by D-001**: climatological p10 quantile
      of T2M (WB2 europe box in T-004; see the concrete example above)
- [x] Absolute vs. quantile threshold — or both in parallel as sensitivity? —
      **both in parallel** (D-001): p10 main event + absolute frost 273.15 K
      sensitivity run, measured above
- [x] Brier directly over ensemble members (GenCast/IFS ENS, 50 members)
      instead of Gaussian approximation — **done in T-004**: member fraction
      below the threshold (50 IFS ENS members)
- [x] Reliability diagrams + Brier skill score against a climatology reference
      as standard output — **both done in T-004**: reliability diagrams per
      lead-time group for both variants, and BSS vs the per-grid-point ×
      day-of-year × hour climatological reference frequency (p10 +0.23,
      frost +0.36 mean over leads; reverses the raw-BS ranking)
