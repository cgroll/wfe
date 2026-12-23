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

**In flight:** none. **M1 reached (2026-12-23).** Next: M2 (own metric) —
not yet specified; propose after user reviews M1 results. Or commit the
session's work (all uncommitted, user decision).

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
1. **User reviews M1 results** (book: `project-overview.md`,
   `data-catalog-explained.md`, WB2 replication + Brier notebooks).
2. **Commit decision:** all of T-001–T-004 + ADRs/decisions/learnings are
   uncommitted in the working tree (single template commit as baseline).
   Commit only when the user asks.
3. **M2 (own metric):** specify after M1 review — T-004's BSS vs raw-BS
   ranking reversal is direct input for metric design.
4. Fix the open longitude bug in `sibling-project-a` (separate task) so its
   Pangu-2022 comparison is clean again.

## Open decisions
| Question | Working assumption | Verify by |
|---|---|---|
| Event definition for Brier metrics: absolute threshold vs. climatological quantile | **resolved 2026-12-23 (D-001):** climatological p10 quantile of T2M + sensitivity run with absolute threshold built into T-004 | T-004 done: raw BS favors p10, BSS favors frost — revisit clause evidence exists; decision unchanged pending user review |
| Region definitions: own bounding boxes vs. WB2 regions | **resolved 2026-12-23 (T-003):** adopt WB2 regions (`wfe/regions.py`); 12 public boxes + 5 empirically calibrated boxes + boolean `lsm>0` land mask, all matching the published reference at ~1e-15 | done — see `output/reports/wb2_replication_report.md` |
| Longitude bug in `sibling-project-a` (ACC on 19/37 longitudes) | separate fix task outside this repo | re-run Pangu-2022 comparison after fix |
| Init-time set behind published WB2 reference files | **resolved for ens_mean_vs_era5_240x121_2022.nc (T-003):** 698 inits 2022-01-01 00:00..2022-12-15 12:00 (calibrated, 1.6e-14); other files unverified | re-run EXP-003 scan per reference file |

## Waiting on the user
- None blocking. Cockpit review rhythm assumed "end of each session"
  (not explicitly decided).

## Lessons Learned (dated, append only)
- **2026-12-23 — L-001:** xarray arithmetic joins inner and float-exact;
  mismatched grid coordinates disappear silently. In `sibling-project-a` the
  ACC ran on 19/37 longitudes (missing normalization + float noise).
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
