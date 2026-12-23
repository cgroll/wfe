---
id: T-004
title: "Event-based use case: Brier score + reliability diagrams (p10 quantile + sensitivity)"
state: done
milestone: M1
change: ""
learning: "L-001, L-002, L-005"
stream: main
---

# T-004: Brier score + reliability diagrams — p10 quantile event + sensitivity run

> **One-liner for the cockpit (L1):** when this is done, our pipeline computes
> a Brier score with reliability diagrams for a defined event (locally unusual
> cold, p10 quantile) plus a sensitivity run with an absolute threshold — the
> second M1 use case and the base for M2 (own metric).

## Context
Decision D-001 (2026-12-23, user): event = **climatological p10 quantile of
T2M** per grid point × day-of-year × hour, plus a **sensitivity run with an
absolute threshold**. T-003 proved deterministic replication; this ticket is
the first *probabilistic/event-based* evaluation and needs **member-level**
IFS ENS data (50 members), not the ens-mean store. Two prerequisites that do
not exist yet: (a) our own **quantile climatology** from ERA5 (public WB
climatology is means only — gap in `data-inventory.md`); (b) a member-data
subset small enough to download (all 50 members globally ≈ 258 GB — far outside
the 1–10 GB envelope, see L-004).

Built on: T-001 (grid-checked access), T-002 (catalog), T-003 (regions,
WB2 metric semantics, download-stage pattern). Book chapters
`event-based-metrics.md` and `probabilistic-metrics.md` describe the metric
family.

## Scope decision (written before building — keep the download small)
- **Region:** WB2 `europe` box only (from `wfe/regions.py`) — not global.
- **Period:** subscribe to a subset of 2022 inits (proposal: one winter month,
  e.g. 2022-01 or 2022-12, daily inits) — enough for reliability statistics,
  small enough to download. If member data for even this subset exceeds
  ~10 GB, reduce init count further and document the trade-off.
- **Quantile climatology:** compute p10 of T2M from WB2 ERA5 (partial Zarr
  reads, europe box) over a stated climatology window (proposal: 1991–2020,
  WMO standard; daily values to keep it small). Register as its own catalog
  entry with fingerprint. Methodology template: `sibling-project-d`.
- **Absolute threshold for sensitivity run:** T2M < 273.15 K (frost).

## Scope refinement (2026-12-23, CA decision after implementer pre-flight)
Implementer measured exact transfer from GCS chunk listings BEFORE downloading
(new `wfe/transfer_plan.py` + `BudgetExceededError` guard — strict rule worked
mechanically, 0 bytes transferred on breach). Key finding: WB2 stores chunk
across the **global** spatial grid, so regional subsets do NOT reduce transfer;
only time/lead/member subsetting does. Full-January proposal measured
10.667 GB > 10 GB envelope. **CA chose option A: N=20 daily 00 UTC inits,
Jan 1–20 2022 → ~8.08 GB total** (climatology 1991–2020 6-hourly kept at
3.364 GB; full 6-hourly kept at zero extra transfer cost). Trade-off
20-vs-31 inits to be documented in catalog entry + report.

## Task
1. Catalog entries + download stages (ADR-003 pattern) for: IFS ENS
   **member-level** T2M subset (europe, chosen period), ERA5 truth subset,
   ERA5 climatology subset for the quantile computation.
2. Quantile-climatology stage: compute p10 of T2M per grid point × day-of-year
   from the ERA5 climatology subset; store as catalog-registered artifact.
3. Event definition stage: event = T2M < p10 climatology (per grid point ×
   day × hour); sensitivity variant = T2M < 273.15 K.
4. Evaluation stage: **Brier score per lead time** (ensemble member
   fraction vs. event occurrence in ERA5 truth) for both event variants;
   grid assertions via `wfe/data_access.py` BEFORE any metric (L-001 rule).
5. **Reliability diagrams** (forecast probability bins vs. observed frequency)
   per lead-time group, for both variants; plus a short comparison of what the
   two event definitions change.
6. Book: jupytext analysis notebook (figures via MyST `{figure}`) + update
   `event-based-metrics.md` with the concrete example.

## Success criterion (proposal; written before building)
Brier score per lead time + reliability diagrams run end to end for the p10
quantile event on the europe subset, with the absolute-threshold sensitivity
run alongside; grid checks pass (or fail loudly) before metrics; the book
explains what the event definition changes in the result.

## Acceptance criteria
- [x] Catalog entries + fingerprints for member forecast, truth, climatology subsets; downloads via partial reads within ~10 GB total (if not achievable: stop and report, do not work around)
- [x] Quantile climatology (p10) computed from ERA5 and catalog-registered
- [x] Brier score per lead time for both event variants, grid assertions first
- [x] Reliability diagrams for both variants
- [x] Short written comparison: what changes between p10-quantile and absolute-threshold events
- [x] DVC stages per ADR-003; `make run` reproduces end to end
- [x] Book: notebook + chapter update; paths only via `wfe/paths.py` + catalog

## Review result (2026-12-23, reviewer agent, independent recomputation)
All numbers independently verified (Brier/base rates ≤7e-17 over all 61 leads,
thresholds diff 0.0, reliability bins exact, fingerprints 8/8, transfer plan
8.074 GB confirmed live). Success criterion met. Review follow-ups fixed and
re-verified: F2 report/book claims corrected to match stored data; F3
base-rate caveat added; BSS implemented end-to-end (p10 +0.229 vs frost
+0.358 — reverses raw-BS ranking; matches reviewer's independent measurement
to ≤4.4e-16); F6a regression test pinning Brier/BSS numbers (1e-12); F4a
chunk-geometry guard asserts all dims; F5 pipeline converged. 166/166 tests
green, `dvc status` clean. Key process learning: written interpretations must
be verified against stored outputs before teaching them in the book → L-005.

## References
- Decision: D-001; ADRs: ADR-002, ADR-003; learnings L-001, L-002, L-004
- Book: `event-based-metrics.md`, `probabilistic-metrics.md`, `data-inventory.md` (quantile gap)
- Reusable: T-003 download/eval stage pattern, `wfe/regions.py`, `wfe/wb2_metrics.py`

## Constraints
Guardrails per `project.yaml`: anonymous gs://weatherbench2 reads allowed;
writes only in this repo; no real cloud push. **If any download exceeds the
~10 GB envelope or takes too long: stop and report to the Chief Architect
instead of working around it** (subset further only after reporting).

## Out of scope
- Global or full-year member downloads
- Other event variables (wind, precipitation) — T2M only
- M2 own-metric design (later, informed by this use case)
- CRPS / other probabilistic scores (possible follow-up ticket)
