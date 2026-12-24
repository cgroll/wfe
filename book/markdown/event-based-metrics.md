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

## Concrete example: T-007 — member-based Brier for Germany-mean T2M < p10: IFS ENS vs IFS Extended Range

Measured 2026-12-24 (ticket T-007, builds on T-005's event definition and
example year). Setup: **22 common inits** (the Ext-native Mon/Thu 00 UTC
schedule, 2021-02-01..2021-04-15 — the window covers the example year 2021's
below-p10 event season: 31 of its 37 event days fall in Feb–May), **50 members
per model** from the WB2 remote member stores, lead days 1–15 (ENS) and 1–46
(Ext), ERA5 truth on the identical grid. The event is "Germany-mean **daily**
T2M < p10 of the valid day's day-of-year" — the p10 of the spatially
aggregated series (T-005), **not** T-004's grid-point-wise p10; domain AND
weighting match T-005 exactly (full-grid cell-area weights sliced to the box,
L-006). Downloads: **8.30 GB planned** (pre-flight, chunk-exact — transfer
equals plan by construction, not separately measured; ENS 5.18 + Ext 3.08 +
truth 0.04 GB) plus a 0.44 GB protocol probe;
**25 grid/input checks passed before any metric** (L-001), including an
empirical re-verification of both models' lead-day alignments against the
truth. The Ext valid-time convention (undocumented in the store, L-004) was
calibrated empirically against ERA5 before the main download: lead L covers
UTC day init+L−1 (the 24 h mean ENDS at the store's valid_time label); the
raw and daily Ext stores are bit-identical with a lead label shifted by 1.
Full numbers: `output/reports/t007_brier_ens_vs_ext_report.md`; diagrams:
`book/notebooks/02_t007_brier_ens_vs_ext.ipynb`.

**Brier score and BSS vs the climatological reference per lead day**
(forecast probability = fraction of the 50 members below the valid-day p10;
BSS = 1 − BS/BS_ref against the per-day-of-year climatological event
frequency of the T-005 1991–2020 window series):

| lead day | 1 | 5 | 10 | 15 | mean 1–15 | Ext tail mean 16–46 |
|---|---|---|---|---|---|---|
| Brier ENS | 0.0417 | 0.0617 | 0.1623 | 0.2046 | **0.1108** | — |
| Brier Ext | 0.0575 | 0.0622 | 0.1639 | 0.2046 | **0.1117** | 0.2015 |
| BSS ENS | +0.82 | +0.68 | +0.29 | +0.10 | **+0.463** | — |
| BSS Ext | +0.75 | +0.68 | +0.28 | +0.10 | **+0.459** | **+0.138** |
| base rate (both) | 0.27 | 0.23 | 0.27 | 0.27 | 0.245 | 0.282 |

**What the comparison shows (verified against the stored artifacts):**

- **On common lead days 1–15 the two models are statistically
  indistinguishable in this sample**: mean BSS +0.463 (ENS) vs +0.459 (Ext);
  no lead day shows a significant paired Ext−ENS difference (week-block 95%
  bootstrap CI over inits always includes zero; largest point difference at
  day 1: ΔBS +0.016, CI [−0.005, +0.053]).
- **Both models beat the climatological reference on every common lead day**
  (BSS > 0 on all of days 1–15 for both), with skill decaying from ≈ +0.8 at
  day 1 to ≈ +0.1 at day 15.
- **Ext-only tail (days 16–46, no ENS counterpart):** mean BSS +0.138 — skill
  vs climatology persists but is much weaker and **not monotonic** (min −0.150
  at day 30, max +0.327 at day 39; 2/31 days negative). The non-monotonic
  single-day values are consistent with **small-sample noise** (22 inits per
  lead day): raw BS couples strongly to the per-lead-day base rate (r = 0.83)
  and BS_ref perfectly (r = 1.0, by construction), but the BSS ratio largely
  cancels that coupling (corr(tail BSS, base rate) = 0.27) — use the tail
  **mean**, do not over-read single days.
- **Day-1 like-for-like caveat:** ENS lead day 1 includes lead hour 0 (the
  analysis at init time) per the inherited step convention (lead day L = mean
  of lead hours 24(L−1)+{00,06,12,18}), while Ext day 1 is a genuine 24 h
  mean — day-1 scores are **not perfectly like-for-like**.
- **Base-rate caveat (L-005):** the sample base rate (0.245–0.282) is far
  above the climatological 0.10 because the init window was chosen to cover
  the event season — raw BS values across lead days are not comparable; only
  BSS vs the climatological reference ranks the models. Day 2 has BS = 0
  exactly in this sample (all 22 inits correctly extreme) — a small-sample
  artifact, stated loudly in the report.
- **Protocol findings (L-004)** behind the numbers: the Ext store has swapped
  spatial dim order, leads in days (ENS: hours), float32 coordinates, and an
  undocumented valid-time convention — all calibrated/checked empirically
  before metrics; the ENS/ERA5 stores carry ~1e-14 coordinate noise (L-001),
  so box slicing is positional on de-noised coordinates.

```{figure} ../../output/images/02_t007_brier_per_lead_day.png
:name: fig-t007-brier-per-lead
Brier score (left) and observed event base rate vs the climatological
reference (right) per lead day for the Germany-mean daily T2M < p10 event,
IFS ENS (days 1–15) and IFS Extended Range (days 1–46, dashed; shaded =
Ext-only tail), 22 common inits Feb–Apr 2021, WB2 member stores vs ERA5
(T-007).
```

```{figure} ../../output/images/02_t007_bss_per_lead_day.png
:name: fig-t007-bss-per-lead
Brier skill score vs the climatological reference per lead day, both models
(shaded = Ext-only tail days 16–46). The ranking metric (L-005) — raw BS
alone must not rank models across different base rates.
```

```{figure} ../../output/images/02_t007_reliability.png
:name: fig-t007-reliability
Reliability diagrams per model and lead group (numbers = bin counts; small
samples — 22 inits × days per group — so bin frequencies are noisy).
```

## Concrete example: T-009 — ROC-AUC vs Brier score head-to-head (incl. Murphy decomposition)

Measured 2026-12-24 (ticket T-009, on the **same stored T-007 forecasts** —
identical (p, o) pairs, event "Germany-mean daily T2M < p10", 22 common inits,
IFS ENS days 1–15 vs IFS Extended Range days 1–46). The user hypothesis under
test: *"ROC-AUC is a worse measure than the Brier score"* for ensemble event
forecasts (member fraction like 13/50). All numbers below are generated from
the stored artifacts (`data/processed/t009_auc_vs_brier.nc`,
`output/reports/t009_auc_vs_brier_report.md`; notebook
`book/notebooks/02_t009_auc_vs_brier.ipynb`).

**The two metrics see different things.** ROC-AUC measures **discrimination
only**: the probability that a randomly chosen event day gets a higher
forecast probability than a randomly chosen non-event day
(Mann–Whitney U with tie handling; sklearn-free implementation in
`wfe/roc_auc.py`, pinned on hand-computed tiny examples). The Brier score
decomposes exactly (Murphy) over the distinct forecast values:

$$
\mathrm{BS} = \underbrace{\sum_k \tfrac{n_k}{N}(p_k - \bar{o}_k)^2}_{\text{Reliability (calibration)}}
- \underbrace{\sum_k \tfrac{n_k}{N}(\bar{o}_k - \bar{o})^2}_{\text{Resolution (discrimination-like)}}
+ \underbrace{\bar{o}(1-\bar{o})}_{\text{Uncertainty (base rate only)}}
$$

The identity is verified numerically on every computation (residual ≤ 6e-17
in the stored artifact). **AUC relates only to the resolution-like term; it is
blind to reliability, and raw BS couples to the base rate through UNC**
(L-005: only BSS vs a stated reference ranks fairly across base rates).

**Head-to-head on the real forecasts (pooled over init × lead-day pairs;
95% CI = week-block bootstrap over inits, the honest variant for serially
correlated pairs):**

| pool | n pairs | AUC | 95% CI | mean BS | mean BSS |
|---|---|---|---|---|---|
| ENS days 1–15 | 330 | 0.900 | [0.83, 0.96] | 0.111 | +0.463 |
| Ext days 1–15 | 330 | 0.900 | [0.83, 0.96] | 0.112 | +0.459 |
| Ext tail days 16–46 | 682 | 0.586 | [0.49, 0.68] | — | +0.138 |
| Ext days 1–46 | 1012 | 0.716 | [0.66, 0.77] | 0.172 | — |

Both metrics agree: the two models are nearly indistinguishable on common
days 1–15 (consistent with T-007/L-008), both clearly beat climatology
(AUC ≫ 0.5, BSS > 0), and both degrade into the Ext tail. Per lead day,
AUC and BSS agree on the model ranking in **7/15 days** (documented rule:
sign(Ext−ENS) equal in both metrics, exact float ties count as ties — a tie
in one metric and a strict preference in the other is a disagreement; 7 days
have exact AUC ties. Stored per day as `rank_*` variables in
`data/processed/t009_auc_vs_brier.nc`; per-day AUC–BSS correlation r = 0.94).

**The sample-size problem (stated loudly):** the Germany-mean event gives ONE
(p, o) pair per init × lead day → **n = 22 per lead day, only 4–6 of them
events on the common days 1–15** (ENS and Ext have identical occurrences
there; the Ext-only tail 16–46 reaches 4–9). The mean week-block 95% CI width of the per-lead-day AUC is **0.28**
on the [0, 1] scale — a single-lead-day AUC is barely informative (day 14:
AUC 0.65, CI [0.30, 0.95]). Pooling over lead days helps, but the pairs share
valid days, so the week-block CI (not the iid one) is the honest uncertainty.
**Zero-width CIs:** on the perfectly separated days 2–4 (AUC = 1.00) the
bootstrap CI is degenerate [1.00, 1.00] — the bootstrap **cannot express
uncertainty under perfect separation**. The mean CI width is therefore stated
both ways: **0.28 including** those days and **0.35 excluding** them (ENS
days 1–15) — the headline noise figure is not optimistic.

**Murphy decomposition on the same pairs** (pooled groups): ENS days 1–15:
BS 0.1108 = REL 0.0375 − RES 0.1119 + UNC 0.1852; Ext days 1–46:
BS 0.1722 = REL 0.0148 − RES 0.0396 + UNC 0.1970. UNC (base rate only)
*exceeds* the pooled BS itself — raw BS mostly measures how frequent the
event is.

**Demonstrated divergence (labeled synthetic):** strictly monotone
recalibrations of the stored probabilities — `square` (p→p²),
`shrink_to_half` (p→0.5+(p−0.5)/2) and `pow0.8_calibrating` (p→p^0.8) — leave
the ranking unchanged, so **AUC, RES and UNC are exactly invariant** (verified
loudly in the code) while only REL moves, hence BS: ENS days 1–15 pooled AUC
0.9003 → 0.9003 (identical to 1e-12), but BS 0.1108 → 0.1309 (`square`) /
0.1389 (`shrink_to_half`). A constant forecast (p ≡ base rate) has
**AUC = 0.5** (no discrimination at all) but BS = UNC = 0.1852 — exactly the
climatology reference BSS measures against. **The demo is symmetric:**
`pow0.8_calibrating` is a CALIBRATING transform (the stored forecasts
slightly underforecast, mean p 0.226 < base rate 0.245) — it **lowers** BS
(0.1108 → 0.1096 ENS, 0.1117 → 0.1096 Ext) at identical AUC, not only
worsening transforms raise it. AUC cannot distinguish better from worse
calibration in either direction. This is the concrete case where the two
metrics tell different stories: **AUC is calibration-blind.**

**Grid-point-wise variant (clearly labeled — a DIFFERENT event):** grid-point
daily T2M < the Germany-mean p10 threshold gives n = 22 × 54 = 1188 pairs per
lead day; the mean per-lead-day CI width tightens to **0.14** (pooled AUC
0.916 ENS / 0.795 Ext) — but the per-grid-point base rate ranges **0.05–0.45**,
so pooled grid-point AUC mixes spatial climatological contrast into
"discrimination". The event definition changes what AUC can even mean; never
compare the two variants' AUC values directly.

**Verified answer to the user hypothesis: refined — confirmed for this use
case, with one property in AUC's favor.**

*Where the stored numbers support "AUC is worse":* (1) AUC is
calibration-blind (demonstrated above, in both directions): a forecast can
rank days perfectly and still be badly calibrated — BS sees that via REL, AUC
cannot. (2) On the aggregated Germany-mean event, per-lead-day AUC at n = 22
is extremely noisy (CI width 0.28 incl. / 0.35 excl. the zero-width
perfectly-separated days).

*What speaks for AUC:* (3) **base-rate independence**. Raw BS is
base-rate-dominated — measured: UNC (0.1852) exceeds the pooled BS (0.1108)
itself, so raw BS needs the BSS reference for fair ranking (L-005). AUC is
base-rate-independent **by construction — and measured** with the labeled
synthetic base-rate probe (all non-events kept, events thinned to
100/50/25 %, 25 seeded replicates per level; stored `br_probe_*`):

| pool | events kept | base rate | AUC (mean±std) | BS (mean) | UNC (mean) |
|---|---|---|---|---|---|
| ENS days 1–15 | all | 0.245 | 0.900±0.000 | 0.1108 | 0.1852 |
| ENS days 1–15 | half | 0.138 | 0.906±0.012 | 0.0818 | 0.1193 |
| ENS days 1–15 | quarter | 0.074 | 0.897±0.017 | 0.0687 | 0.0688 |
| Ext days 1–15 | all | 0.245 | 0.900±0.000 | 0.1117 | 0.1852 |
| Ext days 1–15 | half | 0.138 | 0.905±0.012 | 0.0808 | 0.1193 |
| Ext days 1–15 | quarter | 0.074 | 0.898±0.017 | 0.0663 | 0.0688 |

AUC stays ~stable (0.900 → 0.906 → 0.897) while the base rate drops
(0.245 → 0.138 → 0.074) and BS follows UNC down (0.185 → 0.119 → 0.069).
Raw BS moves with the base rate; AUC does not.

Practical consequence for the user's question ("do days with higher forecast
fractions actually see more exceedances?"): that is a discrimination question
AUC answers — but only with large samples; for judging the probabilities
themselves, Brier with the Murphy decomposition (and BSS vs a stated
reference) is the more informative measure.

```{figure} ../../output/images/02_t009_auc_per_lead_day.png
:name: fig-t009-auc-per-lead
ROC-AUC per lead day with week-block bootstrap 95% CIs (n = 22 inits; 4–6
events on days 1–15, up to 9 in the Ext tail — read the error bars, not the
markers) vs pooled AUC (dashed), both
models; shaded = Ext-only tail (T-009).
```

```{figure} ../../output/images/02_t009_roc_curves.png
:name: fig-t009-roc-curves
ROC curves pooled over init × lead-day pairs (left) and at single lead days
(right) — the coarse step function at n = 22 is exactly why per-lead-day AUC
is noisy (T-009).
```

```{figure} ../../output/images/02_t009_reliability_murphy.png
:name: fig-t009-reliability-murphy
Reliability diagrams per model and lead group with the exact Murphy
decomposition (BS = REL − RES + UNC) annotated per panel (T-009).
```

```{figure} ../../output/images/02_t009_divergence_demo.png
:name: fig-t009-divergence-demo
Labeled synthetic demonstration: strictly monotone recalibration of the
stored probabilities keeps AUC exactly invariant while BS moves (via REL);
a constant forecast has AUC = 0.5 but BS = UNC (T-009).
```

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
