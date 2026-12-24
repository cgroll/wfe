---
id: T-010
title: "Teacher explainer: how Brier score and ROC-AUC work — with our real data"
state: done
milestone: M3
change: ""
learning: "L-009"
stream: main
---

# T-010: Teacher explainer — Brier score vs ROC-AUC on real data

> **One-liner for the cockpit (L1):** when this is done, the book contains a
> teaching artifact that shows, on OUR OWN forecast data, how the Brier score
> and ROC-AUC each work step by step (starting from "13 of 50 members below
> threshold"), what each one measures, and their respective strengths and
> failure modes — so the user can choose metrics independently (learning goal).

## Context
User request (2026-12-23): ask the explanation agent (Teacher) to produce a
representation of both metrics using examples from real data, clearly showing
how both work and their pros/cons. User's intuition to be examined: "AUC is a
worse measure than Brier" — the artifact should let the reader judge that
themselves from concrete numbers, not from authority.

**Depends on T-009** (AUC + Murphy decomposition computed on the T-007 data):
the Teacher builds on those stored numbers and artifacts, not on re-computation.

**Audience:** the project owner, who thinks in ensemble member fractions
("13 of 50 members") and wants to choose/design/critique metrics independently
(project.yaml learning goal). Prior knowledge: weather data pipelines, ERA5,
WB2 prototype; new territory: formal probabilistic metric design.

## Task (Teacher role per agents/teacher.md)
Produce a self-contained teaching chapter `book/markdown/metric-intuition-brier-vs-auc.md`
(registered in `book/myst.yml`) that:
1. **Starts from the concrete ensemble picture:** one real init from our T-007
   data — show the 50 members, the p10 threshold, how many fall below
   (the "13 of 50" moment, with the real number from our data), and how that
   fraction becomes a probability forecast for one day.
2. **Brier score step by step** on a few real days: squared difference between
   forecast probability and outcome (0/1), averaged; what a good vs bad day
   looks like numerically; why base rate matters (link to T-004/T-007
   caveats).
3. **ROC-AUC step by step** on the same real days: what the ROC curve is
   (hit rate vs false-alarm rate across probability thresholds), what the area
   means (probability that an event day outranks a non-event day), and what it
   *cannot* see (calibration) — demonstrate with the T-009 divergence case
   (same AUC, different Brier after recalibration).
4. **Side-by-side on our data:** the T-009 head-to-head table, plus the Murphy
   decomposition shown visually (which part of Brier is "calibration",
   which is "discrimination" — and where AUC lives in that picture).
5. **Pros/cons and failure modes, each tied to a real number from our data:**
   e.g. AUC's calibration blindness; Brier's base-rate dependence (why raw BS
   must not rank different events — L-005); AUC's sample-size hunger on
   aggregated events (22 inits per lead day — T-009 caveat); small-sample
   noise in both.
6. **End with a check question** for the reader (Teacher convention), e.g.
   asking them to predict which metric changes under a described
   recalibration, answered from the artifact's own numbers.

Style per Teacher role: lead with why it matters; one idea per block; a
diagram and a concrete example per concept; keep sources, decisions and
assumptions apart; English; no implementation detail unless needed. Use real
figures from `output/images/` (T-007/T-009) via MyST `{figure}` directives;
if a new diagram is needed, produce it as part of this ticket (script in
`pipeline/` or a static figure with source noted).

## Success criterion (proposal; written before building)
A reader who knows only "13 of 50 members" can finish the chapter and
explain: what each metric computes, what each cannot see, and when they would
disagree — with every claim traceable to our stored real-data numbers.

## Acceptance criteria
- [ ] Chapter registered in myst.yml and builds with `make book` warning-free
- [ ] Real-data walkthrough: member fraction → probability → both metrics on the same days
- [ ] ROC curve + reliability/Murphy visuals from our stored artifacts
- [ ] Pros/cons each tied to a concrete number from our data
- [ ] T-009 divergence case (same AUC, different Brier) demonstrated
- [x] Ends with a check question; sources/assumptions separated
- [x] All numbers verified against stored artifacts (L-005 rule); fact-check
      pass run (fact-checker agent, 2026-12-24)

## Completion note (2026-12-24)
Chapter built by Teacher agent on stored T-007/T-009 artifacts (no metric
recomputation). Real "13 of 50" worked example found in the data (init
2021-02-04, lead day 11: 13 members below p10 = 270.04 K, truth 268.60 K,
o=1, p=0.26). Fact-checker pass: every quantitative claim verified against
stored artifacts/raw data (max diff 0.0 on all 330 prob/occ pairs; base-rate
probe reproduced bit-for-bit); one meta-claim corrected (the chapter now
records that the fact-check ran). Teacher also surfaced two T-009 report
discrepancies, fixed by the implementer: ranking agreement is 7/15 (tie-handling
rule documented, statistic now stored as auditable variable) and event ranges
4-6 (days 1-15) / 4-9 (Ext tail). `make book` clean.

## References
- T-009 (AUC + Murphy + divergence case), T-007 (member data, Brier/BSS),
  T-004 (reliability practice), L-005/L-008 (caveats)
- agents/teacher.md (role conventions)

## Constraints
Writes only in this repo; no downloads; build on stored artifacts, do not
re-derive metrics with new code (that is T-009's job).

## Out of scope
- Computing AUC/Brier itself (T-009)
- Own-metric design (M3)
