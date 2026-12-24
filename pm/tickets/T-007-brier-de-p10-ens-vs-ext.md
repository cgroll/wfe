---
id: T-007
title: "Brier for DE mean T2M < p10: IFS ENS vs IFS Extended Range (member-based, WB2)"
state: done
milestone: M2
change: ""
learning: "L-004, L-005, L-008"
stream: main
---

# T-007: Brier for Germany-mean daily T2M < p10 — IFS ENS vs IFS Extended Range
> **One-liner for the cockpit (L1):** when this is done, we have member-based
> Brier scores (plus reliability + BSS) for the event "Germany-mean daily T2M
> below its p10 climatology" for BOTH IFS ENS and IFS Extended Range over a
> sensible example year (from T-005) — and know which model is better calibrated
> for cold spells in Germany, per lead day.

## Context
User question (2026-12-23): Brier score for IFS Extended Range AND IFS ENS
for Germany-mean daily temperature < p10, over an example year that makes
sense (chosen in T-005). Local holdings have **no ensemble members**
(control/mean/std only) → member-based Brier requires **WB2 remote member
data** (both models available 2018–2022, `number` dimension).
**Source decision 2026-12-23 (user): WB2 member path confirmed** — the
mean/std Gaussian approximation on local data is not pursued unless the WB2
path fails.

**Depends on T-005:** p10 definition of the Germany-mean daily T2M
(day-of-year climatology, reference window) + example-year recommendation.
**Depends on T-004 practice:** Brier/reliability/BSS machinery
(`wfe/probabilistic_metrics.py`, `wfe/climatology.py`).

## Task
1. **Pre-flight transfer planning is mandatory** (`wfe/transfer_plan.py`
   incl. chunk-geometry assert): WB2 chunks span the global grid (L-005) —
   a Germany subset does NOT reduce transfer. Scope via **init count ×
   lead selection × members**, and get the planned total under the ~10 GB
   envelope BEFORE downloading; if not achievable, stop and report with
   options (as T-004 did successfully).
2. Download member-level T2M for both models (IFS ENS + IFS Extended Range,
   WB2 Zarr, partial reads) for the T-005 example year/period + ERA5 truth;
   catalog-register with fingerprints (ADR-003 pattern).
3. Event: Germany-mean daily T2M < p10 (T-005 climatology), evaluated at
   valid time; forecast probability = **member fraction** (per init/lead).
   Grid checks before metrics; Germany-mean aggregation with latitude
   weights; document grid/representativity handling.
   **Hard requirement (from T-005 review F1):** the Germany-mean aggregation
   must match the T-005 p10 definition in BOTH domain AND weighting scheme
   (full-grid cos(lat) area weights, then slice — T-003 practice). A mismatch
   shifts the winter threshold by ~1.6 K and silently changes the event.
4. Compute per model: **Brier per lead day**, **reliability diagrams**
   (lead groups), **BSS vs climatological reference** (T-004 practice —
   raw BS alone must not rank the models, L-005). Lead range: ENS days
   1–15, Ext days 1–46; direct comparison on the common range, Ext-only
   tail labeled.
5. Written comparison: which model is better for German cold-spell
   probabilities, where (lead days), with the base-rate caveats; every
   claim verified against stored outputs (L-005 rule).
6. Book: notebook + figures + chapter section.

## Success criterion (proposal; written before building)
Member-based Brier + reliability + BSS for DE-mean T2M < p10 for both
models over the T-005 example year, downloaded within the transfer budget
(pre-flight planned), with a verified written statement of model differences
per lead day.

## Acceptance criteria
- [ ] Pre-flight transfer plan ≤ ~10 GB documented before any download (or stop+report)
- [ ] Member data for both models + truth catalog-registered with fingerprints
- [ ] Brier per lead day for both models, grid-checked, member-fraction probabilities
- [ ] Reliability diagrams + BSS for both models (base-rate caveats stated)
- [ ] Written model comparison verified against stored numbers
- [x] Book notebook + figures + chapter; tests; paths via `wfe/paths.py`

## Review result (2026-12-23, reviewer agent, independent recomputation)
Every headline number independently reproduced with own code to 0.0 diff
(Brier/BSS/probabilities/series); pre-flight total re-summed from remote
listings exactly (8.741 GB); T-005 hard requirement (domain AND weighting)
verified end-to-end (weights diff 0.0, p10 match 1.1e-13 K); valid-time
convention independently confirmed; indistinguishability claim survives
falsification (own bootstrap, t-test, headline CI [-0.002, +0.005]).
Follow-ups fixed and re-verified: F1 tail framed as small-sample noise
(r=0.27 BSS vs r=0.83 raw BS, computed from artifacts); plan JSON relabeled
(post_download_record, not measured bytes); lead-hour-0 like-for-like note;
stale docstring fixed; knife-edge CI sentence; network dependency recorded
as known limitation → follow-up ticket T-008. 252/252 tests green.
Key result: ENS vs Ext statistically indistinguishable for DE cold-event
probabilities on days 1-15 (Brier 0.1108 vs 0.1117; BSS +0.463 vs +0.459);
Ext-only tail days 16-46 mean BSS +0.138. Learning L-008.

## References
- User request 2026-12-23; T-005 (event definition + example year),
  T-004 (Brier/BSS machinery), T-006 (deterministic counterpart)
- Learnings L-004 (WB2 protocol calibration caution — check whether WB2
  Ext/ENS stores need similar calibration), L-005 (chunk geometry, base rates)

## Constraints
Anonymous gs://weatherbench2 reads allowed; writes only in this repo;
~10 GB transfer envelope (pre-flight enforced); no real cloud push.

## Out of scope
- Local mean/std Gaussian-approximation Brier (fallback only, separate
  decision if WB2 path fails)
- CRPS (candidate follow-up ticket T-008)
- Grid-point-wise events (Germany mean only)
- Wind (ws10) — possible follow-up
