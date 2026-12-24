---
id: L-009
date: 2026-12-24
type: main
status: assessed
workstream: "main — T-009 ROC-AUC vs Brier head-to-head on the STORED T-007 member-fraction probabilities (event Germany-mean daily T2M < p10; IFS ENS days 1-15 vs IFS Extended Range days 1-46; 22 common inits 2021-02-01..2021-04-15; sklearn-free wfe/roc_auc.py pinned by tests/test_t009_roc_auc.py on hand-computed tiny examples; 26 grid/input checks ALL PASS before any metric; labeled synthetic divergence and base-rate probes; report generated from re-opened stored artifacts; independent review)"
tickets: ["T-009"]
tags: [roc-auc, brier, bss, murphy-decomposition, reliability, resolution, uncertainty, discrimination, calibration, calibration-blindness, monotone-invariance, mann-whitney, base-rate, base-rate-independence, subsampling-probe, bootstrap-ci, week-block, perfect-separation, degenerate-ci, small-sample, spatial-aggregation, germany-mean, p10, model-comparison, statistical-indistinguishability, negative-result, synthetic-demonstration, labeled-synthetic, grid-point-variant, different-event, dvc, stage-locking, fingerprint-verification, offline-reproduction, sidecar, l-005, l-008, t-008]
milestone: "M3"
outcome: "worked"
context: "T-009 computed ROC-AUC (Mann-Whitney U with average-rank tie handling), bootstrap 95% CIs (percentile, 5000 replicates, seed 20261224; iid over pairs AND Monday-aligned week-block over inits — the honest one for pooled init x lead-day pairs sharing valid days; single-class replicates discarded and counted, too few valid replicates raise loudly), the exact Murphy decomposition over distinct forecast values (identity BS = REL - RES + UNC verified numerically on every call, raises on violation), head-to-head AUC/BS/BSS per lead day and pooled, a LABELED SYNTHETIC monotone-recalibration divergence demo (strict monotonicity and AUC/RES/UNC invariance verified loudly in code, not assumed), a LABELED SYNTHETIC base-rate subsampling probe (all non-events kept, events thinned to 100/50/25 %, 25 seeded replicates per level), and a clearly-labeled grid-point-wise variant (DIFFERENT event) — all from the re-opened stored artifacts (data/processed/t009_auc_vs_brier.nc, t007_*.nc), no downloads. 26 grid/input checks ALL PASS before any metric, including raw-store reproduction of the stored probabilities (max |diff| 0.0). Process (review finding): the t009 evaluation initially ran OUTSIDE DVC; the stages (t009_evaluate, t009_notebook) were locked into dvc.yaml afterwards."
why: "Measured (stored artifacts, report generated from re-opened files): strictly monotone transformations of the stored probabilities leave AUC exactly invariant (0.9003 -> 0.9003, verified to 1e-12) while BS moves in BOTH directions — worsening transforms raise BS (0.1108 -> 0.1309 square / 0.1389 shrink_to_half), a CALIBRATING transform (pow0.8) lowers BS (0.1108 -> 0.1096) at identical AUC; only the Murphy REL term moves, RES and UNC are invariant; per-lead-day AUC on the Germany-mean event rests on n = 22 pairs with only 4-9 events, mean week-block CI width 0.28 (0.35 excluding the perfectly separated days [2, 3, 4], where the bootstrap CI degenerates to [1.00, 1.00] and cannot express uncertainty); the base-rate probe leaves AUC stable (0.900 -> 0.906 -> 0.897) while the base rate drops 0.245 -> 0.138 -> 0.074 and BS follows UNC (0.1852 -> 0.1193 -> 0.0688; BS 0.1108 -> 0.0818 -> 0.0687); the Murphy identity holds to residual <= 6e-17 on every stored group (ENS days 1-15: BS 0.1108 = REL 0.0375 - RES 0.1119 + UNC 0.1852); ENS vs Ext are indistinguishable on common days 1-15 in AUC (pooled 0.900 vs 0.900), BS (0.1108 vs 0.1117) and BSS (+0.463 vs +0.459); Ext tail pooled AUC 0.586; per-day AUC-BSS correlation r = 0.94 with the same per-day model ranking on 10/15 days; a constant forecast (p = base rate) gives AUC 0.500 and BS = UNC = 0.1852; the grid-point variant gives pooled AUC 0.916 (ENS days 1-15) with mean CI width 0.14 but per-grid-point base rates 0.05..0.45 (a different event). Presumed: that AUC's calibration blindness and base-rate independence generalize to other events and forecast systems (the invariance itself is by construction and was verified numerically here on one event only); that the per-lead-day AUC noise at n = 22 generalizes to other spatially aggregated events; that the stored forecasts' slight underforecasting (mean p 0.226 < base rate 0.245) is real rather than small-sample noise; that more inits would tighten per-lead-day AUC CIs enough to be informative (power not quantified)."
revisit_if: "Whenever the event definition changes (different region, threshold, variable or spatial aggregation — the grid-point variant showed the event definition changes what AUC even means); when more init years or seasons are added (the n = 22 noise limits and CI widths change); before teaching AUC vs Brier in the book (T-010); when another metric joins the comparison (the Murphy bridge extends to any proper score); when the offline-evaluation follow-up (T-008) removes the preflight's remote-metadata reads via the sidecar approach; if WB2 republishes the underlying stores (re-run the T-007 protocol calibration first, L-008)."
---

# L-009: ROC-AUC sees only the ranking — calibration-blind (demonstrated bidirectionally) and extremely noise-prone on spatially aggregated events, but base-rate-independent; the Murphy decomposition BS = REL − RES + UNC is the bridge that names exactly what AUC captures (RES) and what it cannot see (REL)

> **Cockpit one-liner:** on the same real forecasts, ROC-AUC and Brier tell
> different stories exactly where theory says they must: monotone
> recalibrations of the stored probabilities leave AUC *exactly* invariant
> (0.9003) while BS moves in both directions (0.1108 → 0.1309 worsening,
> 0.1108 → 0.1096 calibrating) — only the Murphy REL term moves. AUC per lead
> day on a Germany-mean event is barely informative (n = 22, 4–9 events, mean
> bootstrap CI width 0.28; degenerate [1,1] on perfectly separated days).
> AUC's one genuine advantage is base-rate independence (measured: AUC stable
> 0.900 → 0.906 → 0.897 while base rate drops 0.245 → 0.074 and BS follows
> UNC). User hypothesis "AUC is worse than Brier": **refined — confirmed for
> this use case, with base-rate independence in AUC's favor**. Model
> comparison is robust across all three metrics (ENS vs Ext indistinguishable
> on days 1–15). Process: DVC stages must be locked before main-stream runs
> (t009 initially ran outside DVC); offline reproduction needs the T-008
> sidecar approach.

## 1. Hypothesis
We believed (user hypothesis, 2026-12-23): for an ensemble event forecast
(member fraction like 13/50 below threshold), **ROC-AUC is a worse measure
than the Brier score** — both should be tried and compared head-to-head on
example data. We wanted to test this because the two metrics answer different
questions (discrimination vs overall probabilistic accuracy) and the user's
gut feeling needed a numbered, evidence-backed answer, not an opinion.
Success criterion (written before building, T-009): AUC and Brier with Murphy
decomposition computed on **identical real forecasts** (the stored T-007
member-fraction probabilities, event Germany-mean daily T2M < p10), with a
verified written comparison that confirms/refines/refutes the hypothesis —
including at least one **demonstrated** case where the two metrics tell
different stories, and an explicit statement of what each metric can and
cannot see. Implicit in the setup was an assumption worth testing: that AUC
per lead day is a usable metric on a spatially aggregated event at all.

## 2. Experiment
Setup (DVC stages `t009_evaluate`, `t009_notebook` — locked into `dvc.yaml`
after the review found the evaluation had initially run outside DVC; script
`pipeline/01_t009_auc_vs_brier.py`; numeric core `wfe/roc_auc.py`,
sklearn-free, pinned by `tests/test_t009_roc_auc.py` on hand-computed tiny
examples; book notebook `02_t009_auc_vs_brier`):

1. **Grid/input checks BEFORE any metric** (`output/reports/t009_grid_checks.md`:
   26 checks, ALL PASS) — including recomputation of the stored probabilities
   from the raw member stores (max |diff| 0.0) and of occurrences from stored
   truth + valid days + p10 thresholds, pinning box/weights/alignment/offset.
2. **ROC-AUC** per lead day (n = 22 inits, with bootstrap 95% CIs, iid +
   Monday-aligned week-block over inits, 5000 replicates, seed 20261224) and
   pooled over init × lead-day pairs, both models, common leads 1–15 and the
   Ext-only tail 16–46. Single-class bootstrap replicates are discarded and
   counted, never silently averaged; too few valid replicates raise loudly.
3. **Murphy decomposition** of the Brier score on the same pairs, per T-007
   lead group — exact form over the distinct forecast values, identity
   verified numerically on every call (raises on violation, L-006 rule).
4. **Head-to-head table** AUC vs BS vs BSS per lead day and pooled.
5. **Labeled synthetic divergence demo:** strictly monotone transformations
   of the STORED probabilities (`square` p→p², `shrink_to_half`,
   `pow0.8_calibrating` p→p^0.8) plus a constant forecast — with loud
   in-code verification that strict monotonicity holds and that AUC/RES/UNC
   are invariant (not assumed).
6. **Labeled synthetic base-rate probe:** all non-events kept, events thinned
   to 100/50/25 % (25 seeded replicates per level) — measured base-rate
   dependence of AUC vs BS.
7. **Clearly-labeled grid-point-wise variant** (DIFFERENT event: grid-point
   daily T2M < the Germany-mean p10 threshold; 22 × 54 pairs per lead day).
8. **Written answer** to the user hypothesis, generated from the RE-OPENED
   stored artifacts (L-005 rule) — `output/reports/t009_auc_vs_brier_report.md`.

Data: stored T-007/T-005 artifacts only, **no downloads**. Independent review
covered the result; its process findings are recorded in Result 7.

## 3. Result
**Result 1 — AUC is calibration-blind, demonstrated BIDIRECTIONALLY
(MEASURED; labeled synthetic transformation of stored probabilities, not new
forecasts).** Strictly monotone recalibrations of the stored ENS days 1–15
probabilities leave AUC **exactly** invariant (0.9003 → 0.9003, verified to
1e-12 in code) while BS moves — in **both** directions:

| case | AUC | BS | REL | RES | UNC |
|---|---|---|---|---|---|
| identity (stored) | 0.9003 | 0.1108 | 0.0375 | 0.1119 | 0.1852 |
| square (worsening) | 0.9003 | 0.1309 | 0.0576 | 0.1119 | 0.1852 |
| shrink_to_half (worsening) | 0.9003 | 0.1389 | 0.0656 | 0.1119 | 0.1852 |
| pow0.8 (CALIBRATING) | 0.9003 | 0.1096 | 0.0363 | 0.1119 | 0.1852 |
| constant = base rate | 0.5000 | 0.1852 | 0.0000 | 0.0000 | 0.1852 |

Only the Reliability component moves; Resolution and Uncertainty are
invariant. The stored forecasts slightly **under**forecast (mean p 0.226 <
base rate 0.245), so `pow0.8` is a calibrating transform: it **lowers** BS
(0.1108 → 0.1096; Ext 0.1117 → 0.1096) at identical AUC (Ext 0.9001 →
0.9001). AUC cannot distinguish better from worse calibration in either
direction — only BS moves, via REL. A constant forecast has AUC = 0.50 (no
discrimination at all) but BS = UNC = 0.1852 — exactly the climatology
reference BSS measures against. **AUC measures ranking/discrimination only.**
![Divergence demo](../output/images/02_t009_divergence_demo.png)

**Result 2 — AUC is extremely noise-prone on the spatially aggregated event
(MEASURED; explicit negative result: per-lead-day AUC is barely informative
on its own).** The Germany-mean event gives ONE (p, o) pair per init × lead
day: **n = 22 pairs per lead day, of which only 4–9 are events**. Mean
week-block 95% CI width per lead day: **0.28** (ENS and Ext days 1–15) on the
[0, 1] scale. On the perfectly separated days [2, 3, 4] (both models) AUC =
1.00 and the bootstrap CI **degenerates to [1.00, 1.00], width 0 — the
bootstrap cannot express uncertainty under perfect separation** (every
two-class resample also separates perfectly; single-class resamples are
discarded). Mean CI width is therefore stated both ways: **0.28 including /
0.35 excluding** those days — headline widths including them are optimistic.
BS per lead day is a mean over the same 22 pairs and — unlike AUC — is
defined even when a lead day has few or no events (AUC raises loudly on
single-class days). Pooling over lead days raises n (330 pairs, 81 events,
pooled AUC 0.900, week-block CI [0.830, 0.960]) but the pairs are serially
correlated (shared valid days), so the week-block CI, not the iid one
([0.866, 0.930]), is the honest uncertainty.
![AUC per lead day](../output/images/02_t009_auc_per_lead_day.png)

**Result 3 — AUC's one genuine advantage: base-rate independence, by
construction AND measured (labeled synthetic subsampling probe).** Raw BS is
base-rate-dominated — UNC (base rate only) = 0.1852 **exceeds** the ENS
pooled BS 0.1108 itself. The probe (all non-events kept, events thinned;
stored `br_probe_*`) measures:

| pool | base rate | AUC (mean±std) | BS (mean) | UNC (mean) |
|---|---|---|---|---|
| ens days 1–15, all events | 0.245 | 0.900±0.000 | 0.1108 | 0.1852 |
| ens days 1–15, half thinned | 0.138 | 0.906±0.012 | 0.0818 | 0.1193 |
| ens days 1–15, quarter thinned | 0.074 | 0.897±0.017 | 0.0687 | 0.0688 |

AUC stays stable (0.900 → 0.906 → 0.897) while the base rate drops
0.245 → 0.138 → 0.074 and BS follows UNC (0.1852 → 0.1193 → 0.0688). Raw BS
moves with the base rate; AUC does not. Consequence (L-005 confirmed again):
**fair BS-based rankings need BSS vs a stated reference**; raw BS must never
rank across events/leads with different base rates.

**Result 4 — the Murphy decomposition is the bridge between the metrics
(MEASURED; identity residual ≤ 6e-17 on every stored group).** BS = REL −
RES + UNC over the distinct forecast values shows exactly which component
AUC-like discrimination captures and which AUC cannot see. ENS days 1–15
pooled: **BS 0.1108 = REL 0.0375 − RES 0.1119 + UNC 0.1852**. Per lead
group (ENS): days 1–5: 0.0284 = 0.0284 − 0.1852 + 0.1852; days 6–10: 0.1219
= 0.0734 − 0.1367 + 0.1852; days 11–15: 0.1822 = 0.0859 − 0.0889 + 0.1852 —
**RES collapses with lead time while UNC stays fixed** (same valid-day mix).
Ext days 1–46 pooled: BS 0.1722 = REL 0.0148 − RES 0.0396 + UNC 0.1970 — in
the tail, resolution is nearly gone and the deceptively small REL only
reflects forecasts clustering near the base rate. RES is the
discrimination-like term AUC relates to; REL is the calibration term AUC
cannot see; UNC is base rate only (the climatology-constant forecast score).
![Reliability with Murphy components](../output/images/02_t009_reliability_murphy.png)

**Result 5 — model comparison is consistent across metrics (MEASURED;
explicit negative result: no metric divergence on the model question).** On
common days 1–15 ENS vs Ext are indistinguishable in **AUC (pooled 0.900 vs
0.900), BS (mean 0.1108 vs 0.1117) and BSS (+0.463 vs +0.459)** — a robust
conclusion, consistent with T-007/L-008. Across the 15 common lead days, AUC
and BSS agree on the per-day model ranking in 10/15 days; per-day AUC–BSS
correlation r = 0.94 (both models). Both metrics see skill vs climatology
(pooled AUC 0.900 ≫ 0.5; mean BSS +0.463 > 0) and both degrade into the
Ext-only tail (pooled tail AUC **0.586**, week-block CI [0.486, 0.680];
per-day tail AUC mean 0.587, range 0.219..0.849; mean tail BSS +0.138).
![ROC curves](../output/images/02_t009_roc_curves.png)

**Result 6 — the grid-point-wise variant tightens CIs but is a DIFFERENT
event (MEASURED; labeled; explicit negative result: it does not solve the
aggregated event's sample-size problem).** Grid-point daily T2M < the
Germany-mean p10 threshold gives n = 22 × 54 = 1188 pairs per lead day; mean
per-lead-day week-block CI width 0.14 (vs 0.28), pooled AUC 0.916 (ENS days
1–15) / 0.795 (Ext days 1–46). But the per-grid-point base rate ranges
**0.05..0.45**, so pooled grid-point AUC partly measures **spatial
climatological contrast, not forecast discrimination**. gp_* AUC values must
never be compared with Germany-mean AUC values as if they measured the same
thing. The small-sample problem of the aggregated event is addressed by
pooling lead days on the SAME event (with week-block CIs) or by more inits —
not by switching events.

**Result 7 — process: DVC stages must be locked before main-stream work
(review finding; process, not a metric result).** The t009 evaluation
initially ran **outside DVC**; the stages (`t009_evaluate`, `t009_notebook`)
were locked into `dvc.yaml` afterwards — main-stream results must be
reproducible from locked stages, not from ad-hoc runs. On re-runs, download
stages **skip via fingerprint verification** (no bulk re-download), but the
preflight **still reads remote metadata** — offline reproduction therefore
needs the sidecar approach (follow-up T-008).

**Written answer to the user hypothesis (verified against stored numbers):
REFINED — confirmed for this use case, with one property in AUC's favor.**
Where the numbers support "AUC is worse": (1) calibration blindness,
demonstrated bidirectionally (Result 1); (2) extreme noise on the aggregated
event (Result 2). What speaks for AUC: (3) base-rate independence (Result 3).
Where they agree: model ranking and skill-vs-climatology (Result 5). AUC is
not "wrong", it is **incomplete**: it answers only "do event days get higher
probabilities than non-event days?", not "how good are the probabilities?".
For the user's original question (do days with higher forecast fractions
actually see more exceedances?) — that is a discrimination question AUC
answers, but on a Germany-mean event only with large samples; for judging the
probabilities themselves, Brier with the Murphy decomposition and BSS vs a
stated reference is the more informative measure.

## 4. Concept explanation (mandatory)
**Concept A — why AUC is calibration-blind: it is a function of the ORDER of
the probabilities only.** AUC = P(p_event > p_nonevent) + ½·P(tie) over all
event×non-event pairs (Mann-Whitney U with average-rank ties). Replace every
probability by any strictly monotone function of it and every pairwise
comparison comes out the same — so AUC is *exactly* invariant, while
calibration (do the values themselves match observed frequencies?) is
destroyed or improved arbitrarily. That is why the demo works in both
directions: worsening transforms and a calibrating transform alike leave AUC
at 0.9003 and move only BS. The code verifies the invariance loudly (a
transform claiming strict monotonicity that changed AUC would raise), so the
blindness is pinned by test, not asserted.

```mermaid
flowchart LR
    A[Stored probabilities p<br/>member fractions 0..50/50] --> B{Strictly monotone<br/>transform p' = f(p)}
    B --> C[Ranking of pairs UNCHANGED<br/>same order, same ties]
    C --> D[AUC EXACTLY invariant<br/>0.9003 -> 0.9003, verified to 1e-12]
    B --> E[Values CHANGED<br/>calibration better or worse]
    E --> F[Only Murphy REL moves<br/>BS 0.1108 -> 0.1309 worsening<br/>BS 0.1108 -> 0.1096 calibrating]
    D --> G[AUC cannot see calibration<br/>in EITHER direction]
    F --> G
```

**Concept B — the Murphy decomposition is the bridge: BS = REL − RES + UNC
names the term each metric sees.** Grouping pairs by their distinct forecast
values k (for 50-member fractions: at most 51 groups), with group observed
frequency ō_k and overall base rate ō: UNC = ō·(1−ō) is the score of the
constant climatological forecast (base rate only); REL = Σ_k (n_k/N)(p_k −
ō_k)² measures calibration; RES = Σ_k (n_k/N)(ō_k − ō)² measures how far the
groups' observed frequencies spread from the base rate — the
discrimination-like term. A strictly monotone recalibration maps distinct
values to distinct values, so the **groups are unchanged**: RES and UNC are
invariant and only REL moves — which is precisely why AUC (a RES-like,
ranking-only quantity) stays fixed while BS moves. AUC ≈ sees RES; it is
blind to REL; BS sees all three terms. The identity is verified numerically
on every call (residual ≤ 6e-17 here) and raises on violation.

```mermaid
flowchart TB
    A[Pairs grouped by distinct forecast value k<br/>n_k, p_k, observed frequency o_k] --> B[Murphy decomposition<br/>BS = REL - RES + UNC, verified on every call]
    B --> C[UNC = o_bar(1-o_bar)<br/>base rate only - the climatology-constant score]
    B --> D[RES = sum_k w_k (o_k - o_bar)^2<br/>discrimination-like - WHAT AUC SEES]
    B --> E[REL = sum_k w_k (p_k - o_k)^2<br/>calibration - WHAT AUC CANNOT SEE]
    D --> F[AUC: ranking only<br/>monotone-invariant, base-rate-independent]
    E --> G[BS: sees REL + RES + UNC<br/>moves under recalibration AND base-rate shifts]
    C --> G
```

**Concept C — why raw BS is base-rate-dominated and AUC is not.** UNC =
ō·(1−ō) enters BS **additively**, so raw BS scales with how frequent the
event is — measured directly: thinning events drops the base rate
0.245 → 0.138 → 0.074 and BS follows UNC (0.1852 → 0.1193 → 0.0688), with
UNC alone exceeding the pooled BS itself. AUC is a probability **conditional
on the two classes** (event vs non-event pairs); the class counts cancel out
of the U-statistic by construction, so the base rate cannot move it —
measured: AUC stable 0.900 → 0.906 → 0.897 under the same thinning. BSS =
1 − BS/BS_ref divides one base-rate-coupled quantity by another and cancels
the shared factor to first order (L-005/L-008) — that is why BSS, not raw BS,
ranks models across windows, and why AUC needs no reference at all: its one
genuine advantage is comparability across base rates.

```mermaid
flowchart TB
    A[Base rate drops<br/>0.245 -> 0.138 -> 0.074<br/>events thinned, non-events kept] --> B[UNC = o_bar(1-o_bar) drops<br/>0.1852 -> 0.1193 -> 0.0688]
    B --> C[Raw BS follows UNC additively<br/>0.1108 -> 0.0818 -> 0.0687<br/>base-rate-dominated]
    A --> D[AUC: class-conditional U-statistic<br/>base rate cancels BY CONSTRUCTION]
    D --> E[AUC stable<br/>0.900 -> 0.906 -> 0.897<br/>base-rate-independent - measured]
    C --> F[BSS = 1 - BS/BS_ref<br/>ratio cancels the shared factor - L-005]
    E --> G[AUC needs no reference;<br/>BS rankings need BSS vs a stated reference]
    F --> G
```

**Concept D — why the bootstrap CI degenerates under perfect separation, and
why n = 22 per lead day is barely informative.** AUC is a U-statistic over
event×non-event pairs: with 4–9 events and ~13–18 non-events only ~52–162
pairs contribute, and the resampling distribution is discrete and coarse.
Under **perfect separation** every resample that keeps both classes also
separates perfectly, so every valid replicate gives AUC = 1 and the
percentile CI collapses to **[1, 1], width 0** — the bootstrap literally
cannot express uncertainty there (single-class resamples are discarded and
counted, which truncates the distribution further). A zero-width CI on such a
day is an artifact, not certainty; that is why mean CI widths are stated
including (0.28) AND excluding (0.35) the perfectly separated days [2, 3, 4].
BS per lead day, a simple mean over the same 22 pairs, has no such
degeneracy and remains defined on single-class days where AUC raises loudly.

```mermaid
flowchart LR
    A[n = 22 pairs per lead day<br/>only 4-9 events] --> B[AUC = U-statistic over<br/>event x non-event pairs<br/>~52-162 pairs contribute]
    B --> C{Perfectly separated day?<br/>days 2, 3, 4}
    C -->|yes| D[Every two-class resample<br/>also separates perfectly]
    D --> E[CI degenerates to [1.00, 1.00]<br/>width 0 - bootstrap CANNOT express<br/>uncertainty here; artifact, not certainty]
    C -->|no| F[Discrete, coarse CI<br/>mean width 0.28 incl. / 0.35 excl.<br/>separated days]
    A --> G[BS per lead day = plain mean<br/>defined even with 0 events<br/>no degeneracy]
```

Why it behaved this way in our case: the event is a **spatially aggregated**
one (Germany-mean), so each init × lead day contributes exactly one pair —
the sample size is fixed by the init count, not by the grid. The stored
forecasts are 50-member fractions (≤ 51 distinct values), which makes the
Murphy decomposition exact (unbinned) and the monotone-transform demo clean:
regrouping cannot occur. And the event-season window (base rate 0.245 vs
climatological 0.100, L-008) is exactly the regime where raw BS's base-rate
coupling bites hardest — which is why the base-rate probe and the BSS rule
matter here more than in a neutral season.

## 5. Assessment and consequence
Progress: T-009 works end to end — 26 grid checks before any metric,
sklearn-free AUC/Murphy core pinned by tests on hand-computed tiny examples,
per-lead-day and pooled AUC with honest week-block CIs, exact Murphy
decomposition, head-to-head tables, labeled synthetic divergence and
base-rate probes, a labeled different-event variant, and a written answer
generated from re-opened stored artifacts; independently reviewed (process
findings in Result 7). The answer to the user hypothesis is **refined**
(confirmed for this use case, base-rate independence in AUC's favor) — not a
dead end, but several interpretive dead ends were measured and are kept
explicit in section 3: reading per-lead-day AUC at n = 22 as informative;
trusting zero-width bootstrap CIs on perfectly separated days as certainty;
comparing grid-point-variant AUC with Germany-mean AUC (different event);
ranking models by raw BS across different base rates; running main-stream
stages outside DVC. Consequences:
1. **AUC may be used only for discrimination questions, never for
   calibration** — any AUC statement on aggregated events carries its
   bootstrap CI and sample size, with mean CI widths stated including AND
   excluding perfectly separated days (degenerate [1,1] CIs reported as
   artifacts).
2. **The Murphy decomposition is mandatory whenever AUC and BS are compared**
   — it names the term each metric sees (RES vs REL vs UNC) and turns "AUC is
   worse" from opinion into arithmetic.
3. **Model rankings only via BSS vs a stated reference** (L-005 confirmed
   again); raw BS never across events/leads with different base rates
   (measured: UNC 0.1852 > pooled BS 0.1108).
4. **AUC's base-rate independence is its one genuine advantage** (by
   construction AND measured) — it needs no reference forecast, which BSS
   does; where no trustworthy reference exists, AUC is the comparable metric,
   with its noise caveats attached.
5. **Model-comparison verdicts are robust when all metrics agree** (ENS vs
   Ext indistinguishable in AUC, BS and BSS on days 1–15 — consistent with
   L-008); single-metric verdicts are not.
6. **Process: DVC stages locked before main-stream runs** (t009 initially ran
   outside DVC; stages added afterwards); download stages skip via
   fingerprint verification but preflight still reads remote metadata —
   offline reproduction follows the T-008 sidecar approach.
Decision records affected: none changed.
- [x] Dead end: archived, learning kept (interpretive dead ends listed above)
- [x] Progress: promoted with tests and independent review
- [ ] Updated: `PROJECT.md` · decision record · `pm/transfer.md` · cockpit

## 6. Open questions
- **Power:** how many inits make per-lead-day AUC informative on a
  Germany-mean event? CI width scales roughly with 1/√n; not quantified here
  (n = 22 gives 0.28).
- **Base-rate probe realism:** the probe thins events synthetically; does
  AUC's base-rate independence survive *dependent* base-rate shifts (real
  climate/season changes, where the forecast distribution shifts too)?
- **Underforecasting:** is the slight underforecast (mean p 0.226 < base rate
  0.245) real or small-sample? `pow0.8` lowers BS only slightly
  (0.1108 → 0.1096) — would a stronger recalibration matter, and is it
  legitimate to apply post hoc?
- **Tail discrimination:** does Ext tail AUC (pooled 0.586; per-day range
  0.219..0.849) decay monotonically with lead, or is the non-monotonicity
  small-sample noise (L-008's tail question, now with an AUC view)?
- **Spatially pooled events:** can an event be defined that keeps many pairs
  (grid-point-like n) WITHOUT mixing spatial climatological contrast into
  "discrimination" (e.g. per-grid-point anomalies)? The gp_* variant showed
  the problem, not the solution.
- **Process:** when does T-008 remove the preflight's remote-metadata
  dependency (sidecar approach), making t009 stages fully offline-reproducible?
- **Teaching:** T-010 (Teacher explainer) builds on this learning — the
  book chapter must present the Murphy bridge and the degenerate-CI caveat,
  not just "AUC vs Brier".
