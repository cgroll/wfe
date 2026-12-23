---
id: T-002
title: "Set up data catalog: schema, helpers, sync script"
state: done
milestone: M1
change: ""
learning: "L-003"
stream: main
---

# T-002: Set up data catalog — schema, helpers, sync script

> **One-liner for the cockpit (L1):** when this is done, every dataset has a
> Git-tracked catalog entry (name → path → SHA256) and a `catalog_sync.py`
> push/pull/status — data stays standalone-usable, DVC tracks only the catalog.

## Context
ADR-002 (readable data catalog) and ADR-003 (DVC ↔ catalog integration) define
the pattern: data lives as normal files at readable paths; `data/catalog.yaml`
(Git-tracked) maps names → paths → SHA256 checksums; DVC stages depend on the
catalog entry, not the data (`cache: false`). Cloud sync is explicit and
decoupled via `catalog_sync.py` (plain rsync/gsutil). Book page
`book/markdown/data-catalog-explained.md` explains the flow to the user.

## Task
Implement the catalog infrastructure:
1. `data/catalog.yaml` schema + initial entry pattern (see ADR-003 for the schema)
2. Helper functions in `wfe/catalog.py`: `register_dataset()`, `get_path()`,
   `verify_checksum()`, `resolve()` — used by all pipeline stages
3. `tools/catalog_sync.py` with `push` / `pull` / `status` subcommands
   (local ↔ cloud via rsync; cloud path optional per dataset)
4. Fingerprint function for Zarr stores (hash over sorted chunk list — see
   ADR-003 "Open detail"; pick the simplest correct approach and document it)
5. Wire into T-001's download stage pattern: after download, compute SHA256,
   update catalog entry

## Success criterion (proposal; written before building)
A new dataset can be registered, downloaded, checksummed, and synced to a
local "cloud" directory (simulating GCS) and pulled back on a "fresh" checkout
— all via the catalog helpers, with zero hardcoded paths in stage scripts.

## Acceptance criteria
- [ ] `data/catalog.yaml` exists with schema + at least one example entry
- [ ] `wfe/catalog.py` with register/get/verify/resolve + tests
- [ ] `tools/catalog_sync.py` push/pull/status works against a local directory as stand-in cloud
- [ ] Zarr fingerprint function documented + tested
- [ ] T-001's stage (or a demo stage) updates the catalog after download
- [x] Book: update `data-catalog-explained.md` if implementation differs from concept

## Review result (2026-12-23, reviewer agent + fix verification)
All 6 ACs verified met; success criterion reproduced independently end-to-end
(register → download → push → fresh-checkout → pull, identical fingerprints).
ADR-003 change detection verified live in both directions. 58/58 tests pass.
Review findings F1–F7 fixed and re-verified (F4 pull-risk resolved via staging
+ verify-before-replace, with tests). Deliberately left open (minor,
documented): F3 `zarr_fingerprint` only used in tests (same hash behavior for
directories; Zarr-v2 validation not in production flow); one stale CLI
docstring line. Real GCS upload remains out of scope (approval needed).

## References
- ADRs: ADR-002, ADR-003
- Files to touch: `data/catalog.yaml`, `wfe/catalog.py` (new), `tools/catalog_sync.py` (new), `wfe/paths.py`
- Depends on: T-001 (paths module, stage pattern)

## Constraints
Guardrails per `project.yaml`: writes only in this repo; no real cloud upload
without approval (local directory as cloud stand-in is fine). uv installs allowed.

## Out of scope
- Real GCS bucket setup (needs user approval + credentials)
- Migrating existing sibling data into the catalog (read-only access stays)
- Actual WB2 downloads (that is T-003)
