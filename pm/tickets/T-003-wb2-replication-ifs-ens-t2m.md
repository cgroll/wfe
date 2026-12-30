---
id: T-003
title: "WB2 replication: IFS ENS T2M 2022 reference curve"
state: done
milestone: M1
change: ""
learning: "L-001, L-002, L-004"
stream: main
---

# T-003: WB2 replication — IFS ENS T2M 2022 reference curve

> **One-liner for the cockpit (L1):** when this is done, our own pipeline
> reproduces Google's published WB2 RMSE curve for IFS ENS T2M 2022, with
> every deviation from the reference explained — the first proof the
> framework evaluates correctly.

## Context
Milestone M1's first use case. Google WB2 publishes precomputed benchmark
results (`gs://weatherbench2/benchmark_results/`, 377 NetCDFs) — our yardstick.
T-001 built the checked data access path (grid safety, L-001/L-002); T-002
built the data catalog (ADR-002/003). This ticket wires them together into the
first real evaluation: download the needed subsets through the catalog,
compute RMSE per lead time, compare against the published reference curve.

Book chapter `book/markdown/wb2-benchmark.md` describes the WB2 naming scheme
and reference data. `book/markdown/data-requirements.md` lists sources.

## Task
1. Register the needed datasets in `data/catalog.yaml` (fills the
   `wb2_ifs_ens_t2m_2022` placeholder from T-002): IFS ENS T2M 2022 forecasts
   (WB2 Zarr, partial read) + ERA5 truth 2022 on the same grid + the published
   reference result NetCDF.
2. Download stage(s) per ADR-003 pattern: partial Zarr reads only (subset:
   T2M, 2022, the WB2 evaluation grid 240x121), catalog update with
   fingerprint after download.
3. Evaluation stage: compute RMSE per lead time (valid_time = init + lead;
   grid assertions via `wfe/data_access.py` BEFORE any metric — L-001 rule),
   ensemble mean first (deterministic metric on ens mean, matching the WB2
   `ens_mean_vs_era5` reference).
4. Comparison stage/notebook: our curve vs published reference curve;
   quantify and **explain** every deviation (region definitions, climatology,
   grid subsets). Adopt WB2 region definitions (`weatherbench2.regions`) per
   working assumption in PROJECT.md.
5. Book: analysis notebook (02_* jupytext) with the comparison figure +
   short chapter update.

## Success criterion (proposal; written before building)
Our pipeline produces an RMSE-vs-lead-time curve for IFS ENS T2M 2022 that
matches the published WB2 reference curve within stated, explained tolerances;
any deviation beyond tolerance is documented with its cause, not waved through.
Grid checks run before metrics and pass (or fail loudly).

## Acceptance criteria
- [x] Catalog entries for forecast + truth + reference, downloaded via partial Zarr reads, fingerprints registered
- [x] RMSE per lead time computed with grid assertions first (T-001 checks wired in)
- [x] Comparison against published reference: numeric deviation per lead time + written explanation of causes
- [x] WB2 region definitions used (or deviation documented)
- [x] DVC stages wired per ADR-003 (catalog dep → change detection works); `make run` reproduces end to end
- [x] Book: notebook with comparison figure + chapter update
- [x] Paths only via `wfe/paths.py` + catalog; no hardcoded absolute paths

## Review result (2026-12-23, reviewer agent, independent recomputation)
Success criterion met and independently confirmed: reviewer recomputed RMSE
with own code from raw data — max rel deviation 1.663e-14 (claim 1.645e-14)
across 34 regions x 61 lead times; negative controls prove sensitivity (wrong
protocol -> 1e-5…1e-1). All 7 ACs met; 93/93 tests self-run. Review findings
fixed and re-verified: doc-bug (boolean land mask), numeric regression test
pinning RMSE vs reference within 1e-12 (tests/test_wb2_replication.py),
applicability guard for calibrated constants (wfe/regions.py
check_calibrated_constants_applicable), notebook path via wfe/paths.py.
96/96 tests green. Calibrated protocol decisions (init cutoff 2022-12-15,
5 region boxes, boolean land mask, float32 ensemble mean) documented as
undocumented-in-WB2 discoveries with honest circularity limitation → L-004.

## References
- ADRs: ADR-002, ADR-003; learnings L-001, L-002
- Tickets: builds on T-001 (data access), T-002 (catalog)
- Book: `wb2-benchmark.md`, `data-requirements.md`, `data-inventory.md`
- Reference data: `gs://weatherbench2/benchmark_results/` (naming per wb2-benchmark.md)

## Constraints
Guardrails per `project.yaml`: anonymous gs://weatherbench2 reads allowed;
sibling data read-only; writes only in this repo. Downloads of the needed
subsets are expected to be ~1–10 GB (ADR-002 data size reference) — allowed
without per-action approval. Real cloud push (gs://) still needs approval;
local cloud stand-in is fine.

## Out of scope
- Probabilistic/event-based metrics (that is T-004, after the event-definition
  decision)
- Fixing the longitude bug inside the predecessor prototype (sibling-project-a; separate task)
- Quantile climatology computation (needed for T-004)
- Real GCS backup upload (approval needed)

---

## Result (implementer, 2026-12-23) — awaiting review

**Success criterion met:** our pipeline reproduces the published WB2 reference
curve `ens_mean_vs_era5_240x121_2022.nc` at **max relative deviation 1.645e-14
over all 34 regions × 61 lead times** (float noise; grid assertions ran before
any metric and passed — 26 checks). Numeric tables:
`output/reports/wb2_replication_report.md`; grid report:
`output/reports/wb2_replication_grid_checks.md`; notebook:
`book/notebooks/02_wb2_replication.ipynb` (+ 3 figures in `output/images/`).

**Built**
- `wfe/regions.py` — WB2 region definitions + latitude weights (semantics
  adopted from `weatherbench2/regions.py`/`metrics.py`/`scripts/evaluate.py`,
  Apache-2.0, attribution in the module docstring). 12 public boxes + 5
  empirically calibrated boxes + `_land` variants = the reference file's 34
  regions; calibrated boolean `lsm > 0` land mask (`land_threshold=0.0`).
- `wfe/wb2_metrics.py` — WB2-exact spatial averaging (xarray reference path +
  verified fast numpy path), per-init streaming MSE with loud availability
  masking. Published `rmse.* == sqrt(mse.*)` verified exactly (sqrt AFTER time
  averaging).
- `wfe/data_access.py` — `open_local` now dispatches the NetCDF engine on magic
  bytes (classic NetCDF-3 benchmark files need the netcdf4 engine; h5netcdf
  cannot open them). `netcdf4` added to pyproject (uv install, allowed).
- `wfe/paths.py` — path properties for all new artifacts (no hardcoded paths).
- `pipeline/01_download_wb2_subset.py` — ADR-003 download stage: partial Zarr
  reads only, staging + atomic replace, skip-if-fingerprint-matches, catalog
  update on change, `.latest` pointers. Datasets: `wb2_ifs_ens_t2m_2022`
  (fills the T-002 placeholder; source changed to the WB2-published
  `_mean.zarr` store — see deviation note), `wb2_era5_t2m_2022` (T2M +
  land_sea_mask), `wb2_ref_ens_mean_vs_era5_240x121_2022`.
- `pipeline/01_evaluate_wb2_replication.py` — evaluation stage: grid assertions
  FIRST (assert_grid + lead alignment + per-region coverage), then RMSE per
  lead time (ens mean first, WB2 weights/regions, mean over inits, sqrt after),
  comparison vs reference with per-region/per-lead deviations + written
  explanations.
- `pipeline/02_wb2_replication_comparison.py` — jupytext analysis notebook
  (executed by DVC into `book/notebooks/02_wb2_replication.ipynb`).
- `experiments/EXP-003-wb2-protocol-calibration/` — calibration evidence
  (init-range scan over all 266,815 contiguous ranges; exhaustive box search
  for the 5 non-public regions; land-mask A/B tests).
- `dvc.yaml` (3 new stages), `book/myst.yml` (notebook in toc),
  `book/markdown/wb2-benchmark.md` (replication status + open points),
  `pm/transfer.md`, `PROJECT.md`, learning `L-004` (draft).
- Tests: `tests/test_regions.py`, `tests/test_wb2_metrics.py`, 3 new tests in
  `tests/test_data_access.py` — **93/93 green** (was 58).

**Run (actual output)**
- Download: forecast subset 3323.8 MB in 448.6 s (7.4 MB/s, 16 workers);
  ERA5 subset 115.2 MB in 16.7 s; reference 2.18 MB. Total ~3.44 GB — inside
  the 1–10 GB envelope. Fingerprint of the 3.3 GB store: ~2–3 s (L-003 cost
  question measured). `make run` end-to-end exit 0; download stage skips on
  verified fingerprints.
- Evaluation: 730 inits × 61 leads × 34 regions in ~130 s; 100 init/lead pairs
  without truth (last 10 inits at long leads) recorded loudly as NaN, excluded
  from aggregation. Result: **max |rel diff| 1.645e-14** over all 34 regions ×
  61 leads. Samples (ours vs ref, K): global 0 h 1.0530/1.0530, 120 h
  1.3740/1.3740, 360 h 2.4299/2.4299; europe 360 h 2.9746/2.9746; global_land
  0 h 1.5673/1.5673.
- ADR-003 downstream change detection proven live: one flipped hex char in
  `data/catalog.yaml` → `dvc status` reports `download_wb2_subset` AND
  `evaluate_wb2_replication` changed deps; restore → up to date. (Closes L-003's
  open question.)

**Calibrated protocol (deviations from public docs, all explained)**
1. Init-time set: published reference averages exactly 2022-01-01 00:00 ..
   2022-12-15 12:00 (698 inits) — exhaustive scan: 1.6e-14 vs next-best ~2e-3.
   Not data-availability-driven; presumably `time_stop=2022-12-15` or a store
   ending there (not distinguishable from artifacts).
2. Region boxes: 5 of 17 not public anywhere in the WB2 repo history —
   identified by exhaustive box search, unique candidates, ~4–8e-16 match,
   `_land` cross-checks ~4–6e-16. Bounds in `wfe/regions.py`
   (`EMPIRICAL_BOX_SLICES`).
3. `_land` mask: boolean `lsm > 0` matches at ~1e-15; the public script's
   fractional default deviates ~10–20% (not used for the published files).
4. Ensemble mean: taken from WB2's published `_mean.zarr` store (spot-check:
   bit-exact vs the 50-member mean) — the same input the published
   `ens_mean_vs_era5` reference used. Computing the mean from all 50 members
   ourselves would need ~258 GB transfer (envelope: 1–10 GB). This is the one
   deliberate deviation from the placeholder's source URL; documented in the
   catalog entry, report, book chapter and L-004.

**Missing / open**
- Independent review (this section is the implementer's report; AC checkboxes
  and ticket state left for the reviewer).
- Whether the 2022-12-15 init cutoff was a `time_stop` flag or a store ending
  there — not distinguishable from the artifacts.
- Other reference files (2018/2020, other models/grids) not yet calibrated
  (EXP-003 pattern re-runs per file).
- `make book` (MyST build) run successfully: `book/_build/html/notebooks/wb2-replication/`
  built with all 3 figures; chapter page shows the replication-status section;
  L-004 appears in the learnings toc.
- Real gs:// push not done (needs approval; local stand-in only, per ticket).
- Probabilistic/event metrics (T-004) out of scope; they need member-level
  data (~258 GB question returns then).
