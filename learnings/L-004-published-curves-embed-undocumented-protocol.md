---
id: L-004
date: 2026-12-23
type: main
status: assessed
workstream: "main — T-003 WB2 replication (IFS ENS T2M 2022)"
tickets: ["T-003"]
tags: [weatherbench2, replication, benchmark-results, protocol-calibration, region-definitions, land-sea-mask, init-time, ensemble-mean, float32, rmse, latitude-weights, negative-controls, circularity, applicability-guard, adr-003]
milestone: "M1"
outcome: "worked"
context: "T-003 replicated Google WB2's published reference curve ens_mean_vs_era5_240x121_2022.nc (IFS ENS ensemble-mean T2M 2022 vs ERA5) with our own DVC pipeline: partial Zarr reads from gs://weatherbench2 (~3.4 GB: WB2-published ensemble-mean store subset, ERA5 truth + land-sea mask, reference NetCDF), grid assertions before any metric (L-001 rule, 26 checks passed), WB2 latitude weights and region semantics. All protocol choices behind the published file were calibrated empirically against the reference curves themselves (experiments/EXP-003-wb2-protocol-calibration/). Measured 2026-12-23 by the implementer; independent review 2026-12-23: reviewer recomputed the comparison with own code (1.663e-14), ran negative controls (deliberately wrong protocol choices), proved ADR-003 downstream change detection live with the real consumer, and added the applicability guard as a review follow-up."
why: "Measured (implementer 2026-12-23; independent reviewer same day with own code): after calibration our RMSE curve matches the published reference at max relative deviation 1.645e-14 / 1.663e-14 over all 34 regions x 61 lead times (float noise), and negative controls prove the match is sensitive, not vacuous (wrong init range 5.2e-3, shifted init range 1.1e-5, shifted region box 1.7e-2, fractional land mask 1.07e-1 — all orders of magnitude above float noise). The published file embeds four protocol decisions NOT documented in the public WB2 repo (checked all commits/branches of scripts/evaluate.py and weatherbench2/regions.py, the paper arXiv:2308.15560, readthedocs, the WB2 website), identified by calibration against the reference file itself: (1) the init set ends 2022-12-15 12:00 (698 of 730 inits; exhaustive scan over all 266,815 contiguous ranges, next-best ~2e-3); (2) 5 of 17 region boxes differ from the public definitions; (3) the _land mask is boolean lsm>0, not the public script's fractional default; (4) the ensemble mean was accumulated in float32 — the published _mean.zarr store has dtype <f4 (measured) and is bit-exact vs remote (measured spot check, max abs diff 0.0); that WB2's accumulation arithmetic itself was float32 is inferred from the store, not directly observed (presumed). Also verified on the reference file: published rmse.* == sqrt(mse.*) exactly (sqrt AFTER time averaging). Presumed: that the init cutoff was a time_stop=2022-12-15 flag or a forecast store ending there (not distinguishable from the artifacts). Honest limitation (measured which components were calibrated vs public): the calibrated components are partially circular — we reproduce the reference partly BECAUSE we calibrated on it; the reference file is the only instrument. The constants do NOT generalize to other years/models/grids; an applicability guard (wfe/regions.py check_calibrated_constants_applicable, added after review) raises on mismatch."
revisit_if: "When WB2 publishes its evaluation configs or the benchmark_results files are regenerated (re-run the EXP-003 calibration scans and re-verify every calibrated constant); when replicating a different model/year/grid (the constants are specific to ens_mean_vs_era5_240x121_2022.nc — the applicability guard raises until recalibrated); when T-004 needs probabilistic metrics (member-level data required, the ~258 GB question returns); if an independent instrument for the protocol appears (would resolve the circularity caveat)."
---

# L-004: Published WB2 reference curves embed undocumented protocol decisions — calibration against the reference reproduces it at float noise (1.6e-14, independently confirmed), but the match is partly circular and the constants do not generalize

> **Cockpit one-liner:** our pipeline reproduces Google WB2's published IFS ENS
> T2M 2022 reference curve at **max relative deviation 1.645e-14 (implementer) /
> 1.663e-14 (independent reviewer, own code)** over all 34 regions × 61 lead
> times — float noise — and negative controls (wrong init range 5.2e-3, shifted
> range 1.1e-5, shifted box 1.7e-2, fractional land mask 1.07e-1) prove the
> match is sensitive, not vacuous. The price: four protocol decisions are
> **undocumented in the public WB2 repo** and had to be calibrated against the
> reference file itself (init set ends 2022-12-15 12:00 = 698 of 730 inits; 5
> region boxes; boolean `lsm > 0` land mask; float32-accumulated ensemble
> mean) — so the match is **partly circular**, the constants are guarded to
> this one reference file, and future replications must budget for calibration.
> Side results: using WB2's `_mean.zarr` store saved ~258 GB of transfer
> (bit-exact vs remote), and ADR-003 change detection is now proven end to end
> (a catalog hash flip re-triggers download AND evaluation).

## 1. Hypothesis
We believed (ticket T-003, building on the WB2 book chapter) that the published
reference curve could be replicated from public documentation: the WB2 repo's
`scripts/evaluate.py` region definitions, the paper's metric formulas
(arXiv:2308.15560), and the public Zarr stores. We expected small deviations
(float noise, maybe init-range ambiguity) that would be explainable from the
docs. Success criterion (written before building): our RMSE-vs-lead-time curve
matches the published reference within stated, explained tolerances; any
deviation beyond tolerance is documented with its cause, not waved through;
grid checks run before metrics and pass or fail loudly.

## 2. Experiment
Setup: `pipeline/01_download_wb2_subset.py` (ADR-003 download stage, partial
Zarr reads only, ~3.4 GB total, catalog-fingerprinted, staging + atomic
replace, skip-if-fingerprint-matches), `pipeline/01_evaluate_wb2_replication.py`
(grid assertions FIRST — 26 checks — then WB2-semantics RMSE: ensemble mean
first, per-init spatial latitude-weighted MSE, mean over inits, sqrt after),
comparison against `ens_mean_vs_era5_240x121_2022.nc`
(`output/reports/wb2_replication_report.md`). Data: IFS ENS T2M 2022 subset
(730 inits, 61 leads, 240x121 grid), ERA5 T2M 2022 + land_sea_mask, the 2.2 MB
reference NetCDF. When the first comparison showed systematic deviations (land
regions ~10–20%, non-land ~0.1–3%), calibration experiments ran in
`experiments/EXP-003-wb2-protocol-calibration/`: (01) exhaustive scan over all
266,815 contiguous init ranges scored against the reference over 61 leads ×
fingerprint regions; (02) per-gridpoint MSE map + exhaustive lat/lon box search
(prefix-sum box queries, all 61 leads) for the 5 non-public regions, with
`_land` cross-checks; plus direct A/B tests of land-mask semantics (fractional
vs `>0` vs `>0.5`) and of xarray's `weighted().mean()` alignment semantics.
Independent review (2026-12-23): the reviewer recomputed the full comparison
with own code, ran negative controls (deliberately wrong protocol choices) to
test sensitivity, verified ADR-003 change detection live with the real
consumer, and added the applicability guard as follow-up. Tests: 93/93 green
(was 58), including `tests/test_wb2_replication.py` pinning the claim at 1e-12
relative (~60× margin over the measured 1.663e-14).

## 3. Result
**Positive result 1 — float-noise replication, independently confirmed
(measured).** Max |rel diff| over all 34 regions × 61 lead times:
**1.645e-14** (implementer) / **1.663e-14** (reviewer, own code) — float noise
(float32 error fields, float64 accumulation, summation order vs WB2's beam
pipeline). Grid assertions ran before any metric and passed (26 checks);
100 init/lead pairs without ERA5 truth (last 10 inits at long leads, store ends
2023-01-10 18:00) are NaN in the per-init output and excluded from aggregation
— recorded loudly, not silently dropped (L-001 rule). Samples (ours vs ref, K):
global 0 h 1.0530/1.0530, 360 h 2.4299/2.4299; europe 360 h 2.9746/2.9746;
global_land 0 h 1.5673/1.5673. Full tables:
`output/reports/wb2_replication_report.md`.

**Positive result 2 — negative controls prove the match is sensitive, not
vacuous (measured, reviewer).** Deliberately wrong protocol choices degrade the
match by orders of magnitude: wrong init range → **5.2e-3**, shifted init range
→ **1.1e-5**, shifted region box → **1.7e-2**, fractional land mask →
**1.07e-1**. Even a shifted init range sits ~9 orders of magnitude above the
1.6e-14 match. A float-noise match is therefore a strong signal: any real
protocol error would show up loudly.

**Result 3 — the published file embeds four UNDOCUMENTED protocol decisions
(identified by calibration against the reference file itself; not in the public
WB2 repo — checked all commits/branches of `scripts/evaluate.py` and
`weatherbench2/regions.py`, the paper, readthedocs, the WB2 website):**
1. **Init period ends 2022-12-15 12:00 (698 of 730 inits)** — exhaustive scan:
   1.6e-14 vs next-best ~2e-3 (11 orders of magnitude separation). Not
   data-availability-driven (later inits still have truth with the current
   store). Presumed cause: `time_stop=2022-12-15` or a forecast store ending
   there — not distinguishable from the artifacts.
2. **5 region boxes differ from the public definitions** (`northern-africa`,
   `southern-africa`, `south-america`, `west-asia`, `south-east-asia`) — not
   public anywhere in the repo history; identified by exhaustive box search as
   unique candidates at ~4–8e-16 max rel dev over all 61 leads, `_land`
   cross-checks ~4–6e-16. Bounds in `wfe/regions.py` (`EMPIRICAL_BOX_SLICES`)
   with match quality recorded. The 12 public boxes verify at ~1e-15..1e-14
   without calibration.
3. **Land mask is boolean `lsm > 0`, not fractional** — boolean matches at
   ~1e-15; the public script's fractional default deviates ~10–20%
   (implementer A/B; reviewer negative control: 1.07e-1); `>0.5` deviates
   ~14–21%. The published files did not use the public default.
4. **Ensemble mean accumulated in float32** — the input behind the reference is
   WB2's published `_mean.zarr` store (dtype `<f4` measured; bit-exact vs
   remote, spot check max abs diff 0.0). That WB2's accumulation arithmetic
   itself was float32 is inferred from the store and its public production
   script, not directly observed (presumed). Only the same store (or the same
   arithmetic) reproduces the reference's last bits.

Also verified on the reference file (measured): published `rmse.* == sqrt(mse.*)`
exactly (sqrt AFTER time averaging, not before); xarray's
`data.weighted(w).mean()` inner-joins BOTH numerator and denominator to the
data coordinates (so a `LandRegion` after a `SliceRegion` effectively slices
the mask to the box) — pinned by tests for the fast numpy path.

**Negative result 4 (explicit) — with the public defaults the replication
looks plausible but is wrong.** Fractional land mask + full-year init range
produce curves that "look right" while deviating 0.1–20% depending on region —
the L-001 lesson (silent data loss looks plausible) at the protocol level.
Plausibility of a curve is not evidence of correctness.

**Honest limitation 5 — the calibrated match is partially circular
(measured/presumed split per template).** Measured: which components were
calibrated on the reference (init range, 5 boxes, mask semantics, mean store)
and which were not (12 public boxes, negative controls, bit-exact store check,
sqrt-after-averaging verified on the file). The calibrated components reproduce
the reference partly BECAUSE we calibrated on them; the reference file is the
only instrument — no independent protocol documentation exists to check against.
What the 1.6e-14 match proves: the chain (data product, time alignment,
weights, region semantics, aggregation order) is identical to the publisher's
GIVEN the calibrated choices — consistency, not independent verification of the
protocol. What is NOT circular: the negative controls (a wrong choice would not
match), the non-calibrated public boxes, and the bit-exact store check. The
constants do NOT generalize to other years/models/grids; an applicability guard
(`wfe/regions.py` `check_calibrated_constants_applicable`, added after review)
now raises `ApplicabilityError` for any other reference, called by the eval
stage before any metric.

**Practitioner note 6 — the `_mean.zarr` store saved ~258 GB (measured).**
Using WB2's published ensemble-mean store instead of computing the 50-member
mean ourselves: 3.3 GB transferred instead of ~258 GB (730 inits × 61 leads ×
50 members × 240x121 float32) — inside the ticket's 1–10 GB envelope; verified
bit-exact vs remote (and vs the 50-member mean, spot check). Documented in the
catalog entry, report and book chapter. For member-level (probabilistic)
metrics, member data will be needed (T-004) — the ~258 GB question returns then.

**Positive result 7 — ADR-003 change detection proven end to end with a real
consumer (measured, reviewer).** One flipped hex char in `data/catalog.yaml` →
`dvc status` reports BOTH `download_wb2_subset` AND `evaluate_wb2_replication`
as changed deps; restore → up to date. This closes L-003's open question (the
downstream half of ADR-003). Also measured at real scale: fingerprint of the
3.3 GB Zarr store takes ~2–3 s (L-003's fingerprint-cost question); `make run`
reproduces end to end, download stage skips on verified fingerprints.

## 4. Concept explanation (mandatory)
A published benchmark file is the *output of a protocol* (init-time set, region
definitions, mask semantics, input product, aggregation order), not just of
data. When the protocol is undocumented, the output curve itself becomes the
measurement instrument: because MSE is linear in the per-gridpoint squared
errors, any candidate protocol choice can be scored against all 61 reference
values cheaply (prefix sums make each box query O(1) per lead), and the correct
choice separates from wrong ones by many orders of magnitude (1e-14 vs
1e-5..1e-1 — the negative controls). A match at float-noise level is proof that
every link in the chain is identical to the publisher's, given the choices.

![Init-range sensitivity: only the calibrated range matches the reference at float noise](../output/images/02_wb2_init_range_sensitivity.png)

```mermaid
flowchart LR
    A[Published reference curve<br/>34 regions x 61 leads] --> B{Candidate protocol choice<br/>init range / box / mask / input store}
    B --> C[Compute our curve<br/>same data + weights]
    C --> D{Score vs reference<br/>over all leads x regions}
    D -->|~1e-14 float noise| E[Protocol identified<br/>match = proof of identical chain]
    D -->|1e-5 .. 1e-1| F[Wrong choice - keep searching<br/>negative control]
    F --> B
```

The circularity caveat, made explicit: calibration uses the only available
instrument (the reference file) as both teacher and judge. The match is
therefore partly circular for the calibrated components — and genuinely
independent only where nothing was calibrated:

```mermaid
flowchart TB
    R[Published reference file<br/>the only instrument] --> C[Calibrated on it:<br/>init range, 5 boxes, mask, mean store]
    R --> N[Negative controls:<br/>deliberately wrong choices]
    C -->|reproduce BECAUSE calibrated| M[Match 1.6e-14<br/>partly circular: consistency<br/>GIVEN the choices]
    N -->|wrong choices deviate<br/>1e-5 .. 1e-1| S[Sensitivity proven<br/>not circular]
    P[Not calibrated: 12 public boxes,<br/>bit-exact store check, sqrt-after] --> M
```

Why the residual is 1.6e-14 and not 0 in our case: the stores hold float32
data; error fields are squared in float32, spatial means accumulated in
float64, and the summation order differs from WB2's beam pipeline — last-bit
noise. The float32 ensemble-mean accumulation is a protocol decision of the
same kind: summing 50 members in float32 rounds at every addition, and the
published `_mean.zarr` store embeds exactly that rounding (dtype `<f4`), so only
the same store — or the same arithmetic — reproduces the reference's last bits.
Using the published store is thus both a ~258 GB cost saving and a
protocol-fidelity requirement.

## 5. Assessment and consequence
Progress: the M1 replication use case works end to end (`make run`), with every
deviation named and quantified, independently reviewed (reviewer recomputation
1.663e-14, negative controls, ADR-003 downstream proof) and promoted with 93
tests. Dead end (kept in section 3): replicating from public docs alone —
plausible-looking but wrong by 0.1–20%. Consequences:
1. `wfe/regions.py` carries the calibrated constants with match quality
   recorded, plus the applicability guard (review follow-up): the eval stage
   calls `check_calibrated_constants_applicable` before any metric and raises
   `ApplicabilityError` for any reference other than
   `ens_mean_vs_era5_240x121_2022` — calibrated constants never silently apply
   to a different year/model/grid.
2. Future replications start from the EXP-003 calibration pattern, not from the
   public docs alone; budget calibration time and report which components were
   calibrated vs public.
3. Every replication report should include negative controls — a float-noise
   match without them could be vacuous; with them it is a sensitivity-proven
   signal.
4. Claims stay honest about circularity: say "consistent with the reference
   given the calibrated protocol", not "independently verified protocol", until
   an independent instrument (e.g. published WB2 eval configs) exists.
5. The ens-mean store decision (documented in catalog entry, report, book
   chapter) keeps downloads inside the 1–10 GB envelope; T-004 probabilistic
   metrics need member-level data (~258 GB question returns).
6. ADR-003's downstream half is now proven with a real consumer — L-003's
   `revisit_if` is resolved; the download-stage pattern (`persist: true`,
   save-only-on-change, skip-if-fingerprint-matches) works at real scale
   (3.3 GB store, fingerprint ~2–3 s).
Decision records affected: ADR-003 (downstream change detection proven end to
end; schema validation still open). ADR-002 unchanged.
- [ ] Dead end: archived, learning kept
- [x] Progress: promoted with tests and independent review
- [ ] Updated: `PROJECT.md` · decision record · `pm/transfer.md` · cockpit

## 6. Open questions
- Was the 2022-12-15 init cutoff a `time_stop` flag or a forecast store ending
  there? Not distinguishable from the artifacts (presumed; both hypotheses
  documented in the replication report).
- Do the other benchmark files (2018/2020, other models/grids) use the same
  constants? Unverified — the constants are not expected to generalize; re-run
  EXP-003 per file (the applicability guard blocks until recalibrated).
- The 5 identified boxes are exact grid-point *selections*; the publisher's
  original "nice" bound values (e.g. 5 vs 5.25) are not recoverable — canonical
  half-step bounds are stored, which reproduce the selection exactly.
- Circularity: is there any independent instrument that could confirm the
  calibrated protocol (WB2 publishing its evaluation configs)? Until then the
  float-noise match is consistency, not independent verification.
- Would a self-computed float64-accumulated ensemble mean deviate measurably
  from the published float32 store? Not tested (needs the ~258 GB member
  download); presumed last-bits only.
- T-004 probabilistic/event metrics need member-level data — the ~258 GB
  transfer question (envelope/approval) returns then.
- Real `gs://` push not done (needs approval; local stand-in only).
