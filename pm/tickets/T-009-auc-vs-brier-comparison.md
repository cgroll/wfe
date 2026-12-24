---
id: T-009
title: "Metric comparison on real data: ROC-AUC vs Brier score (incl. Murphy decomposition)"
state: done
milestone: M3
change: ""
learning: "L-005, L-008, L-009"
stream: main
---

# T-009: ROC-AUC vs Brier score — head-to-head on the T-007 example data

> **One-liner for the cockpit (L1):** when this is done, we have ROC-AUC and
> Brier score computed on the SAME real forecasts (T-007 member data, DE-mean
> T2M < p10, 2021) plus a Murphy decomposition of the Brier score — and a
> numbered, evidence-backed answer to the user's hypothesis "AUC is a worse
> measure than Brier" (confirmed, refined, or refuted).

## Context
User hypothesis (2026-12-23): for an event like "Germany-mean T2M below p10",
an ensemble gives a member fraction (e.g. 13 of 50 members below threshold).
One can ask whether days with higher forecast fractions actually see more real
exceedances — "something like area under the curve". User's gut feeling: AUC
is a worse measure than the Brier score; both should be tried and compared on
example data.

This is the classic discrimination-vs-overall-skill question:
- **ROC-AUC** measures *discrimination* only: does a randomly chosen event day
  get a higher forecast probability than a randomly chosen non-event day?
  It ignores calibration entirely — a forecast of "always 0.9" and a perfectly
  calibrated forecast can share the same AUC.
- **Brier score** measures overall probabilistic accuracy (calibration +
  discrimination + base rate), and decomposes via **Murphy**:
  BS = Reliability − Resolution + Uncertainty.

**Data (already local, no downloads):** T-007 member stores
(`data/raw/wb2_ifs_ens_t2m_members_de_2021feb_apr.zarr`,
`..._ifs_ext_...zarr`), truth store, T-005 p10 climatology, and the stored
T-007 artifacts (`data/processed/t007_*.nc` with per-init probabilities and
occurrences). Both models (ENS days 1–15, Ext days 1–46).

## Task
1. Compute **ROC-AUC** for the event DE-mean daily T2M < p10 from the stored
   T-007 member-fraction probabilities and occurrences:
   - per lead day (over the 22 inits) **with uncertainty** (bootstrap; state
     loudly how few samples that is), and
   - pooled over init × lead-day pairs (larger sample),
   - for both models, on common leads and the Ext tail.
   Address the **sample-size problem** explicitly: Germany-mean gives one
   value per init × lead day (22 inits) — AUC per lead day is extremely noisy.
   Optionally add a grid-point-wise variant (many more samples, but a
   *different event* — not Germany-mean) clearly labeled as such, to show how
   the event definition changes what AUC can even mean.
2. Compute the **Murphy decomposition** of the Brier score on the same data
   (Reliability, Resolution, Uncertainty per lead group) — this shows exactly
   which component AUC-like discrimination captures and which it misses.
3. **Head-to-head comparison:** per lead day and pooled, tabulate AUC vs BS
   vs BSS for both models. Construct/demonstrate at least one concrete case
   where the two metrics **disagree or tell different stories** (e.g. a
   recalibrated/bias-shifted version of the same forecast with identical AUC
   but different BS — a small controlled transformation of the stored
   probabilities is enough, labeled as synthetic demonstration).
4. Written answer to the user's hypothesis, verified against stored numbers
   (L-005): where AUC and Brier agree, where they diverge, and why
   (calibration blindness of AUC; base-rate dependence of BS; sample-size
   demands of AUC on aggregated events).
5. Book: notebook + figures (ROC curve, reliability diagram with the Murphy
   components annotated) + chapter section in `event-based-metrics.md` or
   `probabilistic-metrics.md`.

## Success criterion (proposal; written before building)
AUC and Brier (with Murphy decomposition) computed on identical real
forecasts, with a verified written comparison that confirms/refines/refutes
"AUC is worse than Brier" — including at least one demonstrated case where
the two metrics tell different stories, and an explicit statement of what
each metric can and cannot see.

## Acceptance criteria
- [ ] ROC-AUC per lead day (with uncertainty + sample-size caveat) and pooled, both models
- [ ] Murphy decomposition (Reliability/Resolution/Uncertainty) on the same data
- [ ] Head-to-head table AUC vs BS vs BSS + at least one demonstrated divergence case (labeled synthetic transformation)
- [ ] Written answer to the user hypothesis, verified against stored outputs
- [ ] Book notebook + figures + chapter section; tests (AUC against hand-computed small examples, e.g. sklearn-free implementation checked on tiny cases)
- [x] Paths via `wfe/paths.py`; grid checks where spatial aggregation is touched

## Review result (2026-12-23, reviewer agent, independent recomputation)
All numbers independently reproduced exactly (pooled AUC bit-identical
0.9002925281 ENS / 0.9000942040 Ext; Murphy residual <=5.6e-17; divergence
demo reproduced with own code). Follow-ups fixed and re-verified (5/5 PASS):
zero-width CI caveat + mean width stated incl (0.28) and excl (0.35);
base-rate probe measured (AUC stable 0.900->0.906->0.897 while BS follows
UNC) with precise labeling; pro-AUC content in own subsection; t009 stages
locked in dvc.lock with download skip confirmed; bidirectional divergence
demo (calibrating pow0.8 lowers BS 0.1108->0.1096 at identical AUC).
280/280 tests green. Answer to user hypothesis: refined — confirmed for this
use case (calibration blindness + noise on aggregated events) with one
genuine pro-AUC property (base-rate independence, by construction and
measured). Learning L-009. Feeds T-010 (Teacher explainer).

## Post-completion correction (2026-12-24, surfaced by T-010 Teacher)
Two report statistics were wrong and are corrected: ranking agreement AUC vs
BSS is **7/15** (not 10/15 — exact float ties in AUC were miscounted; now a
documented sign-rule with the statistic stored as auditable variables
`rank_agree_count=7`), and events per lead day are **4-6** for days 1-15
(4-9 only in the Ext tail). Report, book, notebook and artifact attrs
updated; 280/280 tests still green.

## References
- User request 2026-12-23; T-007 (data + probabilities), T-004 (Brier/BSS
  machinery `wfe/probabilistic_metrics.py`), T-005 (p10 event)
- Learnings L-005 (base rates/rankings), L-008 (indistinguishability,
  small-sample caveats)
- Feeds T-010 (Teacher explanation) and M3 (own-metric design)

## Constraints
No downloads (all data local). Writes only in this repo.

## Out of scope
- The Teacher-facing explanation artifact (T-010)
- Designing the own metric (M3) — this ticket is the evidence base
- Grid-point-wise events as the primary analysis (optional labeled variant only)
