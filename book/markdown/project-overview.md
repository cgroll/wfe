---
title: Project overview
---

# Project overview — dashboard
*2026-12-23 · M0 done (scaffold, onboarding, book builds)*

## MILESTONES
- **M1 (open):** replicate existing WB2 metrics with our own pipeline — reference curve (IFS ENS T2M 2022) + Brier event case, grid safety proven via L-001 tests.
- **M2 (open):** define and evaluate **our own metric** tailored to our use cases (e.g. extended-range / sub-seasonal use cases), documented with pros/cons.

## DATA SIZES
| Data | Size | Where |
|---|---|---|
| WB2 total | ~534 TB | remote GCS — **do not mirror** |
| WB2 subset needed for M1 | ~1–10 GB | remote, partial Zarr reads |
| IFS Extended Range DE | 155 MB | local sibling, read-only |
| IFS ENS DE | 3.5 GB | local sibling, read-only |
| ERA5 DE hourly | 1.3 GB | local sibling, read-only |

## DOWNLOAD EFFORT
**No big downloads for M1.** WB2 Zarr allows **partial reads** (only needed variables/timesteps; subset cached locally after first read). Local sibling data is **already there**, read-only.

## DECISION: local or remote? → **Readable data catalog (ADR-002, revised)**
Data stays as **normal files** in readable folders (`raw/`, `processed/v2026-12-23/`) — **standalone-usable from any project, no tool lock-in**, no cryptic hash paths.
Git-tracked **`data/catalog.yaml`** maps names → paths → **SHA256 checksums**; version history via dated folders. DVC stays for **pipeline orchestration only**, not data storage.
Cloud sync later via plain **`rsync`/`gsutil`** — same folder structure, no new tooling.

## LONGITUDE BUG
T-001 includes **explicit test cases** for the 0–360 vs −180/180 convention, reproducing the L-001 failure mode (ACC on 19/37 longitudes).

Sources: `pm/decisions/ADR-002-data-strategy.md` · `pm/milestones.md` · `book/markdown/data-inventory.md`

## ACTION REQUIRED
**Does this data catalog approach (ADR-002) work for you?**
