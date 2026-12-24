---
title: "Brier score vs ROC-AUC: intuition from our own ensemble data"
---

# Brier score vs ROC-AUC — built from one real ensemble init

**Why this matters.** You think in *"13 of 50 members below the threshold"*.
Two metrics claim to score that probability forecast — the Brier score (BS)
and ROC-AUC. Your working hypothesis: *"AUC is a worse measure than Brier."*
This chapter lets you judge that **from our own stored numbers**, not from
authority. Every value below comes from our real T-007/T-009 artifacts:
IFS ENS and IFS Extended Range, event = Germany-mean daily T2M below the
day's climatological p10, Feb–Apr 2021, 22 inits, 50 members.

**The setup in one block:**

- **Event:** Germany-mean daily T2M < p10 of the valid day (1991–2020 climatology).
- **Probability forecast:** fraction of the 50 ensemble members below that threshold.
- **Truth:** ERA5 Germany-mean daily T2M → outcome **o = 1** if the event happened, else **0**.
- **Sample:** 22 inits × lead days 1–15 = **330 (p, o) pairs** per model.

## 1. The ensemble picture: one real init

**One idea:** a member fraction *is* a probability forecast — and both metrics
get nothing else as input.

Real case, IFS ENS **init 2021-02-04, lead day 11 → valid 2021-02-14**,
50 members, Germany-mean daily T2M in kelvin:

```text
  264.55 ┃  coldest member
     …   ┃  13 members BELOW the threshold
  269.93 ┃  13th member
 ────────╂──────────  p10 threshold = 270.04 K
  270.30 ┃  14th member
     …   ┃  37 members above
  280.59 ┃  warmest member

  → forecast probability  p = 13/50 = 0.26
  → truth (ERA5) 268.60 K < 270.04 K  →  event occurred:  o = 1
```

This is a real "**13 of 50**" moment from our stored data — not a constructed
example. Hold onto this day; it reappears in both metrics below.

## 2. Brier score, step by step

**One idea:** the squared error of the probability, averaged over days.

```text
BS = mean over all (p, o) pairs of (p − o)²        → 0 is perfect, 1 is worst
```

Five real days from the same init 2021-02-04 (stored per-day contributions):

| valid day | lead | members below | p | o | (p − o)² |
|---|---|---|---|---|---|
| 2021-02-05 | 2 | 0/50 | 0.00 | 0 | **0.0000** — confident, correct |
| 2021-02-08 | 5 | 11/50 | 0.22 | 0 | 0.0484 — near miss: truth 270.02 K vs p10 269.90 K (0.12 K!) |
| 2021-02-10 | 7 | 31/50 | 0.62 | 1 | 0.1444 — good day: high p, event happened |
| 2021-02-14 | 11 | 13/50 | 0.26 | 1 | **0.5476** — our flagship day: event happened, but only 13/50 saw it |
| 2021-02-16 | 13 | 14/50 | 0.28 | 0 | 0.0784 — moderate p, no event: small penalty |

**What a good vs bad day looks like:** confident correct days score ~0; a
surprising event at low p costs the most (0.5476). Single days are noisy —
that is why we average: this init's 15-day mean is 0.1759 (worked example on
stored contributions), and over all 330 pairs the stored **BS = 0.1108**
(ENS, days 1–15). Per lead day, stored BS goes from 0.0417 (day 1) to
0.2046 (day 15) — endpoints of a **non-monotonic** series (day 2 is exactly
0.0000; see figure).

```{figure} ../../output/images/02_t007_brier_per_lead_day.png
:name: fig-intuition-brier-lead
Stored Brier score per lead day, both models (T-007): skill decays with lead
time; day 2 is exactly 0 — a 22-init small-sample artifact, not perfect forecasts.
```

**Why the base rate matters:** a p10 event happens ~10% of days
climatologically; our init window covers the event season, so the sample base
rate is **0.245**. Always forecasting the base rate already scores
**BS = UNC = 0.1852**. Raw BS therefore mostly measures *how frequent the
event is* — never rank different events by raw BS (learning L-005). The fair
ranking metric is the **Brier skill score vs the climatological reference**:
**BSS = +0.463** (ENS, days 1–15).

## 3. ROC-AUC, step by step — and what it cannot see

**One idea:** only the *ranking* of days matters, never the probability values
themselves.

Same 15 days of init 2021-02-04: **6 event days** (p = 0.26 … 0.62) and
**9 non-event days** (p = 0 … 0.28). The definition:

```text
AUC = P(an event day gets a higher p than a non-event day)  (+ ½ for ties)
```

Counting on our real init: 6 × 9 = **54 pairs → 53 correctly ordered,
1 inverted** — the inversion is precisely our flagship day (event lead 11,
p = 0.26) versus a non-event day (lead 13, p = 0.28). So this init's worked-example
AUC = 53/54 ≈ **0.98**.

**The ROC curve** is the same idea seen as a threshold sweep — "act if p > θ":

| threshold θ | hit rate (events above θ) | false-alarm rate (non-events above θ) |
|---|---|---|
| > 0.00 | 6/6 = 1.00 | 5/9 = 0.56 |
| > 0.25 | 6/6 = 1.00 | 1/9 = 0.11 |
| > 0.35 | 3/6 = 0.50 | 0/9 = 0.00 |
| > 0.65 | 0/6 = 0.00 | 0/9 = 0.00 |

Pooled over all 330 stored pairs, **AUC = 0.900** (ENS, days 1–15):

```{figure} ../../output/images/02_t009_roc_curves.png
:name: fig-intuition-roc
Stored ROC curves (T-009). Left: pooled — ENS and Ext days 1–15 both AUC 0.900,
Ext tail days 16–46 only 0.586. Right: single lead days at n = 22 — the coarse
steps are exactly why per-day AUC is noisy.
```

**What AUC cannot see: calibration.** Stored demonstration (T-009): strictly
*monotone* transforms of the stored probabilities leave the ranking — hence
AUC — **exactly** unchanged, while BS moves via its calibration term REL:

| transform of stored p | AUC | BS | REL |
|---|---|---|---|
| identity (as forecast) | 0.9003 | 0.1108 | 0.0375 |
| p → p² (worsening) | 0.9003 | 0.1309 | 0.0576 |
| p → 0.5 + (p−0.5)/2 (worsening) | 0.9003 | 0.1389 | 0.0656 |
| p → p^0.8 (**calibrating**) | 0.9003 | **0.1096** | 0.0363 |
| constant p = base rate | 0.5000 | 0.1852 | 0.0000 |

```{figure} ../../output/images/02_t009_divergence_demo.png
:name: fig-intuition-divergence
Stored divergence demo (T-009, labeled synthetic): AUC bars are identical across
monotone recalibrations; only the BS bars move — in both directions.
```

Read that table twice: AUC **cannot distinguish better from worse calibration
in either direction**. A forecast can rank days near-perfectly and still state
systematically wrong probabilities.

## 4. Side by side — and where AUC lives in the Brier picture

| question | Brier score | ROC-AUC |
|---|---|---|
| What it asks | How close are the probabilities to the outcomes? | Do event days get higher p than non-event days? |
| Our value (ENS days 1–15, 330 pairs) | BS 0.1108, BSS +0.463 | AUC 0.900 |
| Sees calibration? | **Yes** (REL = 0.0375) | **No** — AUC stays 0.9003 under recalibration |
| Base-rate dependence | **Strong** — UNC = 0.1852; probe: BS 0.1108 → 0.0687 | **None by construction** — probe: AUC 0.900 → 0.906 → 0.897 |
| Sample hunger | Mean over pairs; defined even on days with no events | n = 22 per lead day → 95% CI width ≈ **0.28–0.35** |

**The Murphy decomposition** shows exactly where AUC lives inside the Brier
picture — stored identity, exact to numerical precision:

```text
BS = REL − RES + UNC
0.1108 = 0.0375 − 0.1119 + 0.1852     (ENS days 1–15, n = 330, base rate 0.245)

REL = calibration penalty   ← AUC is blind here
RES = discrimination reward ← AUC's home: pure ranking
UNC = base-rate term        ← AUC is independent of this by construction
```

```{figure} ../../output/images/02_t009_reliability_murphy.png
:name: fig-intuition-murphy
Stored reliability diagrams with the Murphy decomposition annotated per panel
(T-009): points on the diagonal = calibrated; BS = REL − RES + UNC per group.
```

So AUC is not *wrong* — it is **incomplete**: it answers only the ranking
question, while BS contains calibration + discrimination + base rate.

## 5. Pros and cons — each tied to a real number

**AUC — pro: base-rate independence (measured).** In the stored base-rate
probe (labeled synthetic: events thinned to 100/50/25%), the base rate drops
0.245 → 0.138 → 0.074 while **AUC stays stable: 0.900 → 0.906 → 0.897** and
BS follows the base rate down: 0.1108 → 0.0818 → 0.0687 (UNC: 0.185 → 0.119 →
0.069). Comparing *different* events fairly is AUC's home turf.

**AUC — con: calibration blindness (demonstrated).** Section 3: AUC 0.9003 →
0.9003 while BS moves 0.1108 → 0.1309 (worse) or → 0.1096 (better).

**AUC — con: sample-size hunger (measured).** Per lead day there are only
**n = 22 pairs, 4–6 of them events**; the mean week-block 95% CI width is
**0.28** on the [0,1] scale — **0.35** excluding days 2–4, where perfect
separation makes the bootstrap CI degenerate to [1.00, 1.00]. Example: day 15
AUC = 0.635 with CI [0.41, 0.90] — barely informative alone.

```{figure} ../../output/images/02_t009_auc_per_lead_day.png
:name: fig-intuition-auc-noise
Stored per-lead-day AUC with week-block 95% CIs (T-009): read the error bars,
not the markers; dashed = pooled AUC.
```

**BS — pro:** sees calibration (above), decomposes into REL/RES/UNC, and is
defined per lead day even when a day has few or no events.

**BS — con: base-rate dominated raw value.** UNC = 0.1852 *exceeds* our pooled
BS 0.1108 itself — raw BS comparisons across events or windows are meaningless
(L-005); always use BSS against a stated reference.

**Both — con: small-sample noise.** BS is exactly 0 on lead day 2 (a 22-init
artifact); the Ext-only tail BSS jumps between −0.150 (day 30) and +0.327
(day 39) — use means, not single days.

**Where they agree (verified):** per-day AUC–BSS correlation **r = 0.94**;
both rank the two models as indistinguishable on days 1–15 (BS 0.1108 vs
0.1117; AUC 0.900 vs 0.900); both degrade into the Ext tail (AUC 0.586, BSS
+0.138).

**So is AUC "worse"?** The stored numbers support a refined answer: for
judging the *probabilities themselves*, Brier (with Murphy + BSS) is the more
informative measure — it sees calibration, which AUC provably cannot. AUC's
one strong property is base-rate independence, and it answers the pure
discrimination question — but on an aggregated event like ours only with large
samples. You be the judge, from the numbers above.

## Caveats, sources, and how the numbers were checked

- **Worked examples vs stored metrics:** the single-init walkthrough (13/50,
  the (p−o)² contributions, the 53/54 pair count, the threshold sweep) is
  arithmetic on the *stored* per-init pairs (`prob_ens`, `occ_ens`,
  `contrib_ens`); every pooled and head-to-head number is read directly from
  the stored artifacts (L-005 rule), not recomputed.
- **Labeled synthetic:** the divergence demo and the base-rate probe are
  transformations/subsampling of stored probabilities — not new forecasts.
- **Assumptions/caveats:** single year (2021), event-season window (sample
  base rate 0.245 vs climatological 0.100), 22 Mon/Thu inits with serial
  correlation (week-block CIs are the honest ones), ENS day 1 includes the
  analysis hour.
- **Sources:** `data/processed/t007_germany_mean_member_series.nc`,
  `t007_brier_per_lead_day.nc`, `t007_reliability_bins.nc`,
  `t009_auc_vs_brier.nc`; reports `output/reports/t007_brier_ens_vs_ext_report.md`,
  `t009_auc_vs_brier_report.md`; figures `output/images/02_t007_*`,
  `02_t009_*`. Full results chapter: [event-based metrics](event-based-metrics.md).
- **Fact-check pass:** run on 2026-12-24 by the fact-checker agent — every
  quantitative claim in this chapter verified against the stored artifacts
  and raw data (including the 13-of-50 example re-derived from the raw member
  data; max diff 0.0). One meta-claim was corrected by that pass: the previous
  version of this sentence wrongly stated that no fact-check had run. The
  genuine limitations listed above (single year, small sample, labeled-synthetic
  demos) stand — verification confirms the arithmetic matches the artifacts,
  not the representativeness of the underlying data.

## Check question

**A colleague recalibrates every forecast probability with p → p^0.8 — a
strictly monotone transform, so the ranking of days is untouched. Before
scrolling up: what do you expect to happen to (a) ROC-AUC and (b) the Brier
score?**

```{admonition} Answer — check against the stored demo table
:class: dropdown

(a) **AUC stays exactly 0.9003** — monotone transforms cannot change a ranking
metric. (b) **BS improves from 0.1108 to 0.1096** — because our stored
forecasts slightly *underforecast* (mean p = 0.226 < observed frequency
0.245), and p^0.8 pushes probabilities up toward the observations. Only the
Murphy REL term moves (0.0375 → 0.0363). If you expected both metrics to move
— or both to stay — re-read section 3: that divergence is the whole point.
```
