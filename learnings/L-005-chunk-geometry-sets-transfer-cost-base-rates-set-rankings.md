---
id: L-005
date: 2026-12-23
type: main
status: assessed
workstream: "main — T-004 Brier p10-quantile vs absolute-frost sensitivity (IFS ENS members vs ERA5, WB2 europe box)"
tickets: ["T-004"]
tags: [weatherbench2, zarr, chunk-geometry, transfer-planning, budget-guard, brier-score, brier-skill-score, base-rate, event-definition, reliability-diagram, climatology, quantile, review-follow-up, d-001]
milestone: "M1"
outcome: "worked"
context: "T-004 built the first probabilistic/event-based evaluation: own p10 quantile climatology from ERA5 1991–2020 (wfe/climatology.py, canonical leap-aligned day-of-year x synoptic hour groups), member-level IFS ENS subset (20 daily 00 UTC inits Jan 1–20 2022, 61 leads, 50 members, WB2 europe box) downloaded under the strict ~10 GB envelope with pre-flight transfer planning (wfe/transfer_plan.py: metadata-only remote chunk listings, exact byte sums, BudgetExceededError guard), Brier score + Brier Skill Score vs climatological reference + reliability diagrams for two event variants (p10 quantile per D-001; absolute frost 273.15 K sensitivity), grid assertions before any metric (26 checks passed, output/reports/t004_grid_checks.md). Measured 2026-12-23 by the implementer; independent review same day: reviewer recomputed the metrics with own code and raised follow-ups F2 (written report claims contradicted by the pipeline's own stored outputs), F3 (count-weighted calibration gap not base-rate-normalized), F4a (planner must assert .zarray chunk geometry in all dims — implemented as assert_chunk_geometry / RemoteLayoutError in wfe/transfer_plan.py)."
why: "Measured (implementer 2026-12-23; reviewer independently same day): (1) WB2 Zarr chunks span the GLOBAL spatial grid (ifs_ens member T2M chunks [1, 50, 8, 240, 121]; ERA5 T2M chunks [8, 240, 121], from remote chunk listings), so regional partial reads transfer global chunks whole and do NOT reduce transfer — only time/lead/member subsetting does; (2) the pre-flight plan summed from remote chunk object sizes matched actual transfer exactly (8.074 GB planned = actual) and BudgetExceededError stopped a 10.667 GB plan before any byte moved; (3) raw BS ranking (p10 0.0596 vs frost 0.0684) REVERSES under BSS vs the climatological reference (p10 +0.229 vs frost +0.358) because base rates differ (0.084 vs 0.363) — raw BS and the count-weighted calibration gap are base-rate-dependent, skill scores are the fair cross-event comparison; (4) the p10 base rate 0.084 instead of construction-expected ~0.10 is real meteorology, not a defect: in-sample climatology exceedance exactly 0.100, Jan 2022 area-weighted warm anomaly +0.57 K vs 1991–2020, corr(anomaly, freq map) = -0.66. Presumed: that remote chunk geometry stays stable (guarded by assert_chunk_geometry, which raises RemoteLayoutError on re-chunking — stability itself not guaranteed); that BSS vs the per-grid-point x day-of-year x hour climatological frequency is the right reference for all future cross-event comparisons (a coarser reference gives different numbers; definition stated in output attrs)."
revisit_if: "When WB2 re-chunks its stores (assert_chunk_geometry raises RemoteLayoutError — re-plan before any download); when the ~10 GB envelope or the required period changes (budget from chunk geometry, never region size); when D-001 is revisited per its own clause (the BSS evidence base now exists — e.g. application use cases that care about absolute frost); when a smoothed quantile climatology or a _land region variant is built (follow-ups named in the T-004 report); before any future cross-event comparison (always normalize by a stated reference, never compare raw BS across base rates)."
---

# L-005: Transfer cost follows Zarr chunk geometry, not region size — and cross-event metric rankings follow base rates, so only skill scores compare fairly

> **Cockpit one-liner:** two measured corrections to our assumptions. (1) WB2
> stores chunk across the **global** grid, so the europe-box subset transferred
> global chunks whole — regional subsetting does **not** reduce transfer, only
> time/lead/member subsetting does; pre-flight planning from remote chunk
> listings is exact (8.074 GB planned = actual) and the budget guard stopped a
> 10.667 GB plan before any byte moved. (2) The event definition decides the
> metric ranking: raw Brier score favors the p10 event (0.0596 vs 0.0684 frost)
> but Brier Skill Score vs climatology **reverses** it (+0.229 vs +0.358) —
> raw scores across different base rates (0.084 vs 0.363) are not comparable.
> The p10 base rate 0.084 instead of ~0.10 is **not a defect** (Jan 2022 was
> +0.57 K warm; in-sample exceedance exactly 0.100). Process: the reviewer
> caught report claims contradicted by our own stored outputs — every written
> interpretation is now checked against stored numbers before book publication.

## 1. Hypothesis
We believed (T-004 scope decision, building on D-001): (a) a regional partial
Zarr read (WB2 `europe` box) would transfer only the region's data, keeping the
member-level download inside the ~10 GB envelope; (b) the p10-quantile event
would behave "as constructed" — observed base rate ≈ 0.10 — and raw Brier
scores would let us compare the two event definitions (p10 vs absolute frost)
directly; (c) the strict stop rule ("if a download exceeds the envelope: stop
and report, do not work around") needed a mechanical form to be reliable.
Success criterion (written before building, T-004): Brier score per lead time
+ reliability diagrams end to end for both event variants, grid checks first,
downloads within ~10 GB or stop and report.

## 2. Experiment
Setup (DVC stages per ADR-003, `make run` reproduces end to end):
`pipeline/01_download_t004_subsets.py` with pre-flight transfer planning
(`wfe/transfer_plan.py` — metadata-only `fs.ls` chunk listings, exact byte sums
per planned subset, `check_transfer_budget` raising `BudgetExceededError`
BEFORE any data bytes move); quantile-climatology stage (`wfe/climatology.py` —
leap-aligned canonical day-of-year × synoptic-hour groups, numpy linear
quantile, loud validation); event-definition stage (p10 threshold looked up per
valid time; frost = 273.15 K absolute); evaluation stage
(`wfe/probabilistic_metrics.py` — 50-member event fractions, `(p − o)²`,
latitude-weighted spatial mean per init then mean over inits, BSS = 1 −
BS/BS_ref against the climatological event frequency per grid point ×
day-of-year × hour, reliability binning). Data: IFS ENS members (20 inits, Jan
2022), ERA5 truth at all valid times, ERA5 1991–2020 climatology subset.
Independent review (2026-12-23): reviewer recomputed the metrics with own code
(confirming result 3) and raised follow-ups F2, F3, F4a (see results 2, 3, 5).
Reports: `output/reports/t004_brier_report.md`,
`output/reports/t004_grid_checks.md` (26 checks passed before any metric).

## 3. Result
**Result 1 — WB2 chunks span the GLOBAL grid; region size does not set transfer
(measured, from remote chunk listings).** `ifs_ens` member T2M chunks are
`[1, 50, 8, 240, 121]` (1 init × 50 members × 8 leads × global 240×121); ERA5
T2M chunks are `[8, 240, 121]` (8 time steps × global grid). A partial Zarr
read transfers every **intersecting chunk whole**, so the europe-box subset
transferred global chunks: measured 235.1 MB per IFS ENS init (all 61 leads ×
50 members) and 3.36 GB for the ERA5 1991–2020 6-hourly range (5,479 chunks) —
independent of any intra-range time subsampling. **Negative result (explicit):**
the scope assumption "region = europe box keeps the download small" is false at
the transfer level. Only time/lead/member subsetting reduces transfer; budget
planning must use chunk geometry, not region size.

**Result 2 — pre-flight transfer planning is exact and the guard stops breaches
before any byte moves (measured).** The plan summed from remote chunk object
sizes matched actual transfer exactly: **8.074 GB planned = 8.074 GB actual**.
The full-January plan measured **10.667 GB > 10 GB envelope** →
`BudgetExceededError` fired with **0 bytes transferred** (the strict rule worked
mechanically; the CA then chose N=20 inits). Review follow-up **F4a** (added
after review): the chunk-key planners assume index 0 for single-chunk dims and
one init per chunk — a remote re-chunking (e.g. members split into two chunks)
would silently MISS chunks and UNDERESTIMATE the plan. `assert_chunk_geometry`
now asserts the `.zarray` geometry in **all** dims (dim order, single-chunk
dims, unit-chunk dims) and raises `RemoteLayoutError` in the pre-flight, before
any transfer.

**Result 3 — the event definition changes metric rankings; only skill scores
compare across events (measured, independently confirmed by the reviewer).**
Mean over leads: raw BS **p10 0.0596 vs frost 0.0684** (raw ranking favors p10),
but BSS vs the climatological reference **reverses the ranking: p10 +0.229 vs
frost +0.358**. Reason (measured): the base rates differ — **0.084 (p10) vs
0.363 (frost)** — and raw BS contains the uncertainty term
base_rate·(1−base_rate), alone **0.0771 (p10) vs 0.2311 (frost)**: raw BS mostly
measures how frequent the event is. Per lead: frost is more skillful at short
leads (0 h: +0.707 vs +0.527); **both variants drop below climatology at 360 h**
(p10 −0.150, frost −0.022); negative-skill leads p10 16/61, frost 3/61; mean
BS_ref p10 0.0774, frost 0.1066. The count-weighted calibration gap is likewise
base-rate-dependent (reviewer **F3**): it mechanically favors events whose
probability mass sits in the extreme bins 0/9, where p ≈ o ≈ 0 or p ≈ o ≈ 1
score ~0 trivially — the averaged gap 0.0474 (p10) vs 0.0260 (frost) cannot rank
calibration across events and is only reported together with the bin-mass table.

**Result 4 — p10 base rate 0.084 instead of ~0.10 is NOT a defect (measured).**
In-sample climatology exceedance is **exactly 0.100** (reference base rate
0.1000 at every lead) — the construction is correct. January 2022 was **warm**
vs 1991–2020 over the box: area-weighted anomaly **+0.57 K** (box means 275.83 K
vs 275.26 K), and **corr(anomaly, freq map) = −0.66** — grid points with
stronger warm anomaly fire less often. Per grid point the p10 frequency ranges
0.00–0.47 (median 0.06; 12% of points never fire); the frost event is **bimodal**
(median 0.42; 27% never fire, 14% fire in ≥90% of all init×lead pairs). Event
frequency maps reflect real meteorology, not a construction bug.

**Result 5 — process negative result (explicit, reviewer F2): written
interpretations contradicted the pipeline's own stored outputs.** An earlier
report draft claimed frost was "rare at most grid points" with p10 "spreading
mass across more bins" — the stored frequency maps and bin counts show the
**reverse** (frost bimodal, median 0.42, 37% of 0–72 h mass in bin 9; p10
concentrated in bin 0, 84%). The reviewer caught the contradiction before
publication. Lesson: every written interpretation must be checked against the
stored numbers before publishing to the book — the book teaches these claims.

## 4. Concept explanation (mandatory)
**Concept A — chunk geometry vs region size.** A Zarr store is a set of
fixed-size chunk objects; a partial read transfers every intersecting chunk
**whole**. The region exists only *inside* the chunks, not in the object
layout — so when chunks span the global grid, selecting a region costs the same
bytes as selecting the globe. The transfer budget is the sum of intersecting
chunk sizes, computable from metadata listings before any data moves:

```mermaid
flowchart TB
    A[Partial read request<br/>europe box x 20 inits] --> B{Which chunk objects<br/>intersect the selection?}
    B --> C[WB2 chunks span the GLOBAL grid<br/>ifs_ens: 1 init x 50 members x 8 leads x 240x121<br/>ERA5: 8 time steps x 240x121]
    C --> D[Every intersecting chunk transferred WHOLE<br/>the region lives only INSIDE the chunk]
    D --> E[Transfer = f(time / lead / member subset)<br/>NOT f(region size)<br/>plan from listings = exact byte sum]
```

**Concept B — base rate and why raw BS does not compare across events.** The
Brier score mean (p − o)² contains an uncertainty term
base_rate·(1−base_rate) that depends only on *how often the event happens*, not
on forecast quality. An event firing 36% of the time has an uncertainty floor of
0.231; one firing 8% has 0.077 — raw BS mostly measures event frequency. BSS =
1 − BS/BS_ref divides by a reference forecast (here the climatological event
frequency per grid point × day-of-year × hour), removing the base-rate scale.
The same trap hits the count-weighted calibration gap: extreme bins score ~0
trivially, so the gap favors whichever event piles mass into bins 0/9.

![Brier score and Brier Skill Score per lead time: raw BS favors p10, BSS reverses the ranking](../output/images/02_t004_brier_per_lead.png)

```mermaid
flowchart LR
    A[Raw BS = mean of p-o^2<br/>contains uncertainty base_rate x 1-base_rate] --> B{Compare two events<br/>with different base rates?}
    B -->|raw BS or count-weighted gap| C[Ranking mostly measures<br/>event frequency / bin mass - NOT comparable]
    B -->|BSS = 1 - BS/BS_ref<br/>reference = climatological frequency| D[Base-rate scale removed<br/>fair cross-event comparison]
    D --> E[Ranking can REVERSE<br/>raw: p10 0.0596 < frost 0.0684<br/>BSS: p10 +0.229 < frost +0.358]
```

Why it behaves this way in our case: WB2 chose global spatial chunks (one chunk
per init × lead-chunk holding all 50 members and the whole 240×121 globe) — a
layout optimized for global reads, not regional ones. And January 2022 was
genuinely warm over Europe, so a p10 event constructed on 1991–2020 fires less
often in Jan 2022 — the climatology is doing its job; the frequency maps are
meteorology, and the frost event's bimodality (median 0.42) is the real spatial
structure of an absolute threshold in winter.

## 5. Assessment and consequence
Progress: T-004 works end to end (`make run`; evaluation stage 4.0 s), with
grid assertions first, independently reviewed (reviewer recomputation
confirming the BSS reversal; F2/F3/F4a folded in). Dead end (kept in section 3):
region-size-based transfer budgeting and raw-score cross-event comparison —
both plausible-looking, both wrong. Consequences:
1. Budget planning uses **chunk geometry** (`wfe/transfer_plan.py`), never
   region size; `assert_chunk_geometry` (F4a) guards every pre-flight against
   silent underestimation after a remote re-chunking.
2. Cross-event comparisons use **BSS vs a stated reference**, never raw BS; the
   count-weighted calibration gap is reported only with its bin-mass table and
   base-rate caveat (F3).
3. D-001 now has its evidence base: raw BS favors p10, BSS favors frost — the
   ranking depends on the reference, which is exactly what D-001's revisit
   clause asks for (e.g. some applications care about absolute frost).
4. Process rule (F2): written interpretations are verified against stored
   outputs before book publication — the book teaches these claims.
5. Frequency maps are checked against meteorological reality (anomaly
   correlation) before being read as defects.
Decision records affected: D-001 (evidence base for its revisit clause now
exists; the decision itself is unchanged). ADR-002/ADR-003 unchanged (the
download-stage pattern held under the strict envelope).
- [ ] Dead end: archived, learning kept
- [x] Progress: promoted with tests and independent review
- [ ] Updated: `PROJECT.md` · decision record · `pm/transfer.md` · cockpit

## 6. Open questions
- Will WB2 ever re-chunk (e.g. spatially tiled chunks)? `assert_chunk_geometry`
  raises `RemoteLayoutError` until the planner is updated — stability is
  presumed, not guaranteed.
- Does the BSS ranking (frost > p10) hold for other months/years and for a
  `_land` variant? Measured for 20 January-2022 inits over the full europe box
  only; grid points are spatially correlated, so effective sample sizes are
  smaller than bin counts suggest.
- Smoothed quantile climatology (named follow-up): each (day-of-year, hour)
  group has n=30 yearly samples (Feb 29: n=8), no window smoothing — threshold
  and reference-frequency sampling noise (p10 reference ranges 0.067–0.125
  around 0.10).
- Which BSS reference do future cross-event comparisons standardize on? The
  per-grid-point × day-of-year × hour frequency used here vs a coarser reference
  gives different numbers — the definition is stated in the output attrs.
- Do other WB2 stores (other variables/models) share the global-chunk layout?
  Measured for `ifs_ens` member T2M and ERA5 T2M only.
