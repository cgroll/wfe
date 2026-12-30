# Project state

Read this first. The Chief Architect updates it at the end of every session.

## Goals
See `project.yaml` (filled at onboarding, 2026-12-23).

## Now
Onboarding done (2026-12-23). Project instantiated from `agentic-lab-template`
(DVC + MyST + jupytext, publishing local per ADR-001). Book chapters drafted
in English (metric pedagogy, data requirements, data inventory, WB2
comparison). Learning L-001 recorded (longitude/inner-join bug investigation).

**2026-12-23 (session 2):** Data strategy decided with user — ADR-002 (readable
data catalog, NOT DVC hash storage; user rejected cryptic hash paths) and
ADR-003 (DVC tracks catalog entry + SHA256, not data; hash change triggers
 downstream re-runs). Milestones restructured: M1 = WB2 replication, M2 = own
metric. Book pages: `project-overview.md` (dashboard style per user feedback),
`data-catalog-explained.md`. Teacher agent iterated 4× on user communication.

**In flight:** none. **Public checkpoint pushed (2026-12-24):** repo
`cgroll/wfe` (public) after T-011 privacy cleanup — external paths
externalized to a gitignored local config, private names neutralized,
history rewritten (author identity sanitized to noreply), final scans clean,
283/283 tests green. Next: M3 own-metric design (with user) or T-008
(offline evaluation stages, drafted). **Done since last commit:** M2 complete (T-005/T-006/T-007,
learnings L-006..L-008) + T-009 (ROC-AUC vs Brier head-to-head on real data:
pooled AUC 0.900 both models days 1-15, Ext tail 0.586; Murphy BS 0.1108 =
REL 0.0375 - RES 0.1119 + UNC 0.1852; divergence demo AUC invariant at
0.9003 while BS moves; user hypothesis 'AUC worse than Brier' refined -
confirmed for this use case with pro-AUC base-rate independence measured).
280/280 tests. Uncommitted: everything since M1 commit 3d84ee4.
**Done since last commit:** T-005 p10 Germany-mean analysis — done, reviewed.
MAJOR review finding F1 (pole-extended weights on cut grid, ~87% on edge row)
fixed via full-grid cos(lat) weights; final p10: Jan 15 = 272.14K (-1.01 degC),
Jul 15 = 287.19K; below-p10 in EVERY month (summer largest); example year
2021 (secondary 2022) for T-007. Learning L-006 (full-grid-weights-then-slice;
shared-helper self-checks are blind to systematic errors). 199/199 tests.
**M2 scoped (2026-12-23, user request):** Germany use cases — T-005 p10
understanding (local data 1979–2022 + 2018–2026, no downloads), T-006 IFS
ENS vs Extended Range RMSE (local holdings 2020–2026, no downloads), T-007
member-based Brier DE<p10 for both models (WB2 remote 2018–2022; user
confirmed WB2 member path over local mean/std approximation). M2 own-metric
moved to M3. Key constraint found: local IFS holdings have NO ensemble
members (control/mean/std only) → member-based scores need WB2.

**Done this session (2026-12-23):**
- T-001 data access layer + grid checks + longitude test cases — done, reviewed
  (independent re-measurement confirmed 19/37 L-001 reproduction, loud FAILED).
  Learning L-002 (allclose not enough; simulate exact join).
- T-002 data catalog (catalog.yaml, wfe/catalog.py, catalog_sync.py, Zarr
  manifest fingerprint, DVC change detection via catalog hash) — done, reviewed,
  review findings F1–F7 fixed and re-verified (F4 pull-risk → staging +
  verify-before-replace). Learning L-003 (DVC tracks catalog hash, not data).
- 96/96 tests green after T-003; 166/166 after T-004.
- **T-004 Brier use case — done, reviewed (CA judgment: keep):** event =
  climatological p10 quantile (D-001, user decision) + frost-threshold
  sensitivity run. Own p10 quantile climatology from ERA5 1991–2020
  (1464/1464 day-hour groups). Downloads 8.074 GB planned=actual (pre-flight
  transfer guard stopped a 10.667 GB plan at 0 bytes; CA scoped to N=20
  inits). Brier + reliability + BSS for both variants, all numbers
  independently recomputed by reviewer (≤7e-17). **Key result: raw Brier
  favors p10 (0.0596 vs 0.0684) but BSS vs climatological reference reverses
  it (p10 +0.229 vs frost +0.358)** — event definition changes metric
  rankings; raw scores across base rates not comparable. Reviewer found
  report/book claims contradicted by stored data (F2) — fixed; rule: verify
  every interpretation against stored outputs before teaching. Learning L-005
  (chunk geometry sets transfer cost; base rates set rankings).
- **T-003 WB2 replication — done, reviewed (CA judgment: keep):** our pipeline
  reproduces the published `ens_mean_vs_era5_240x121_2022.nc` reference curve
  at **max rel dev 1.645e-14 over all 34 regions × 61 leads** (float noise),
  **independently recomputed by the reviewer with own code: 1.663e-14**;
  negative controls prove sensitivity (wrong protocol → 1e-5…1e-1). Downloads
  via partial Zarr reads (~3.4 GB total, catalog-fingerprinted); grid
  assertions before metrics (26 checks, all PASS). Protocol choices behind the
  published file are not public and were calibrated empirically (EXP-003):
  init set 2022-01-01..2022-12-15 12:00 (698 inits), 5 non-public region boxes,
  boolean `lsm>0` land mask, WB2 `_mean.zarr` ens-mean store as input
  (bit-exact vs member mean, ~258 GB transfer saved). Review follow-ups fixed
  and verified: numeric regression test pinning RMSE vs reference (1e-12),
  applicability guard for calibrated constants, doc-bug land mask, notebook
  paths via `wfe/paths.py`. ADR-003 downstream change detection proven live
  (catalog hash flip re-triggers download + evaluation). New modules:
  `wfe/regions.py`, `wfe/wb2_metrics.py`. Learning L-004 (final, Archivist).

## Next
1. **M3 (own metric):** specify with user — inputs ready: T-004 ranking
   reversal (raw BS vs BSS), T-006 representativity decomposition, T-007
   indistinguishability, T-009 AUC-vs-Brier evidence (calibration blindness,
   base-rate independence, Murphy bridge) + T-010 teaching chapter.
2. **T-008 (drafted):** offline evaluation stages (sidecar metadata).
3. Fix the open longitude bug in the predecessor prototype (sibling-project-a;
   separate task outside this repo).
4. Commits so far: `41a4e83` template → `3d84ee4` M1 → `bb1e1a9` M2 +
   M3 groundwork. Push only on user request (no remote configured).

## Open decisions
| Question | Working assumption | Verify by |
|---|---|---|
| Event definition for Brier metrics: absolute threshold vs. climatological quantile | **resolved 2026-12-23 (D-001):** climatological p10 quantile of T2M + sensitivity run with absolute threshold built into T-004 | T-004 done: raw BS favors p10, BSS favors frost — revisit clause evidence exists; decision unchanged pending user review |
| Region definitions: own bounding boxes vs. WB2 regions | **resolved 2026-12-23 (T-003):** adopt WB2 regions (`wfe/regions.py`); 12 public boxes + 5 empirically calibrated boxes + boolean `lsm>0` land mask, all matching the published reference at ~1e-15 | done — see `output/reports/wb2_replication_report.md` |
| Longitude bug in the predecessor prototype (sibling-project-a; ACC on 19/37 longitudes) | separate fix task outside this repo | re-run Pangu-2022 comparison after fix |
| Init-time set behind published WB2 reference files | **resolved for ens_mean_vs_era5_240x121_2022.nc (T-003):** 698 inits 2022-01-01 00:00..2022-12-15 12:00 (calibrated, 1.6e-14); other files unverified | re-run EXP-003 scan per reference file |

## Waiting on the user
- None blocking. Cockpit review rhythm assumed "end of each session"
  (not explicitly decided).

## Lessons Learned (dated, append only)
- **2026-12-23 — L-001:** xarray arithmetic joins inner and float-exact;
  mismatched grid coordinates disappear silently. In the predecessor
  prototype (sibling-project-a) the ACC ran on 19/37 longitudes (missing
  normalization + float noise).
  Consequence: grid assertions before every evaluation (T-001).
- **2026-12-23 — L-002:** `allclose` is not enough for grid safety — float
  noise passes tolerance checks while the exact inner join silently drops
  points. Detection requires simulating the exact join. Two independent L-001
  causes pinned separately (float noise vs domain truncation). See
  `learnings/L-002-*.md`.
- **2026-12-23 — L-003:** DVC change detection works via catalog hash, not
  data: save-only-on-change catalog + SHA256 fingerprint means hash change =
  DVC re-run, unchanged hash = no re-run. `persist: true` is technically
  necessary for the skip-check pattern. Never overwrite local data before the
  replacement is verified (pull staging). See `learnings/L-003-*.md`.
- **2026-12-23 — L-004 (final):** published benchmark curves embed
  undocumented protocol choices (init-time set, region boxes, land-mask
  semantics, input product, float32 accumulation). Calibrate them empirically
  against the reference curve itself — a float-noise match (1.6e-14) is proof;
  percent-level mismatches are named, findable causes. Partially circular:
  calibrated components reproduce the reference partly because we calibrated
  on it; constants do not generalize (applicability guard added). See
  `learnings/L-004-*.md`.
- **2026-12-23 — L-005:** WB2 chunk geometry (global grid) sets transfer
  cost, not region size; pre-flight transfer planning from chunk listings is
  exact (planned = actual). Base rates set metric rankings: raw Brier and
  calibration gaps are base-rate-dependent — only skill scores (BSS) compare
  across events; event definition reversed our ranking (raw BS → p10, BSS →
  frost). Written interpretations must be verified against stored outputs
  before teaching them in the book. See `learnings/L-005-*.md`.
- **2026-12-23 — L-006:** never apply pole-extended latitude weights to cut
  grids (~87% weight on edge row; winter p10 shifted 1.6 K). Compute cos(lat)
  weights on the full grid, then slice. Self-checks with shared helpers are
  blind to systematic errors — independence must extend to the helpers.
  See `learnings/L-006-*.md`.
- **2026-12-23 — L-007:** different grids are not the same quantity; model
  comparisons need identical grids or an explicit representativity
  decomposition (headline vs same-grid can have opposite signs). Era/period
  confounds in local holdings (member count 51→101, schedule changes) must be
  carried as sensitivities. See `learnings/L-007-*.md`.
- **2026-12-23 — L-008:** WB2 store protocols are calibrated empirically,
  never assumed (dim-order swap, days vs hours, valid-time convention decided
  by RMSE margin); remote coordinate noise requires positional de-noised
  slicing. ENS vs Ext statistically indistinguishable for DE cold-event
  probabilities on days 1-15 (BSS +0.463 vs +0.459); Ext tail = small-sample
  noise, not base-rate-driven for BSS. See `learnings/L-008-*.md`.
