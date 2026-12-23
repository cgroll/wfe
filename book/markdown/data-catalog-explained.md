---
title: Data catalog + DVC explained
---

# Data catalog + DVC: how they work together
*Concept: ADR-003 · builds on ADR-002 (readable data catalog)*

## THE PROBLEM
Raw downloads are **tens of GB**; we only need a **small subset** (partial Zarr read).
Wanted: **local cache + cloud backup + automatic re-runs** on data change — but the data is **too big for DVC** to track.

## THE IDEA
**DVC tracks the catalog entry, not the data** — a small Git-tracked YAML (`data/catalog.yaml`) holding the data's **SHA256**.
Data itself lives as **normal files** at readable paths — never DVC-tracked, never in DVC's cache (`cache: false`).
**Hash change = catalog change = DVC re-runs** all downstream stages automatically.

## THE FLOW
1. Download stage reads the `catalog.yaml` entry.
2. Local file exists **and** hash matches? → **skip** — nothing to do.
3. Else → download **subset only** (partial Zarr read).
4. Compute **SHA256** of the result.
5. Hash changed → **update `catalog.yaml`** (Git tracks this small diff).
6. DVC sees changed dep → **downstream stages re-run automatically**.

## EXAMPLE — 50 GB source, 3 GB needed
Source: ~50 GB WB2 IFS ENS on GCS · needed: **3 GB T2M Europe** subset.
- **First run:** fetch 3 GB → SHA256 → new catalog entry → downstream stages run.
- **Re-run, same data:** hash matches → **skip download**, no catalog change → **nothing re-runs** (0 GB transferred).
- **Re-run, source changed:** re-fetch 3 GB → new hash → catalog updated → **only downstream stages re-run**. The 50 GB are never downloaded.

## COMMANDS
Cloud commands run as `uv run python tools/catalog_sync.py …` — **explicit**, decoupled from DVC.

| Command | What it does |
|---|---|
| `dvc repro` | re-runs stages whose deps changed (incl. catalog hash) |
| `dvc repro --force download_catalog_demo` | re-runs the demo stage command (the script's skip-check still applies) |
| `uv run python pipeline/01_download_catalog_demo.py --force` | **force re-download** — bypasses the script's skip-check (ADR-003 re-trigger) |
| `catalog_sync.py push <dataset>` | local → **cloud backup** (plain rsync) |
| `catalog_sync.py pull <dataset>` | cloud → local (**new machine:** clone → pull → `dvc repro`); staged + verified before it replaces local data |
| `catalog_sync.py status` | what's local vs cloud-only |

## ACTION REQUIRED
**Does this flow match how you want to work?**

---

## IMPLEMENTATION STATUS (T-002, 2026-12-23)

The concept above is implemented and tested. What exists now:

| Piece | File | State |
|---|---|---|
| Catalog manifest | `data/catalog.yaml` (Git-tracked) | schema v1 + 2 example entries: `demo_synthetic_t2m` (working demo) and `wb2_ifs_ens_t2m_2022` (placeholder for T-003, not downloaded) |
| Catalog helpers | `wfe/catalog.py` | `register_dataset()`, `get_entry()`, `get_path()`, `verify_checksum()`, `refresh_checksum()`, `resolve()`, `zarr_fingerprint()` |
| Sync logic + CLI | `wfe/catalog_sync.py` + `tools/catalog_sync.py` | `push` / `pull` / `status` against a local directory stand-in |
| Demo download stage | `pipeline/01_download_catalog_demo.py` + DVC stage `download_catalog_demo` | implements the flow above end to end |
| Tests | `tests/test_catalog.py` | 31 tests incl. the full register→download→push→fresh-checkout→pull cycle |

```bash
uv run python pipeline/01_download_catalog_demo.py          # download + checksum + catalog update
uv run python tools/catalog_sync.py status                  # local vs cloud state
uv run python tools/catalog_sync.py push demo_synthetic_t2m # local -> cloud stand-in
uv run python tools/catalog_sync.py pull demo_synthetic_t2m # cloud -> local (fresh checkout)
uv run pytest tests/test_catalog.py -v --basetemp=.pytest-tmp
```

### Decisions and deviations from the concept above (documented per ticket)

1. **Zarr fingerprint (ADR-003 "open detail" — resolved):** single files get a
   plain SHA256; directories/Zarr stores get a **manifest fingerprint** —
   SHA256 over the sorted `"<relpath>  <file-sha256>"` lines of **all** files
   in the tree (chunks *and* metadata like `.zgroup`/`.zattrs`). Deterministic,
   sensitive to content/add/delete/**rename**, insensitive to mtimes (rsync
   preserves it). The entry records `hash_method: file|directory`; the catalog
   carries a `schema_version: 1`. Rationale in the `wfe/catalog.py` docstring.
2. **`persist: true` on the data out** (the sketch above shows only
   `cache: false`): without it DVC deletes the output before re-running the
   stage, and the skip-check in step 2 could never see existing data. With
   `persist: true` the data survives and the skip-check works.
3. **Cloud push is not automatic in the stage.** The ADR-003 script sketch
   (step 6) conflicts with its own section 4 ("data push is explicit, not
   automatic") — section 4 wins: push/pull happen only via
   `tools/catalog_sync.py`.
4. **Re-trigger needs a script flag.** `dvc repro --force` only re-runs the
   command; the script's skip-check would still skip. The demo stage therefore
   has `--force` to bypass the skip-check (ADR-003 "Re-trigger download").
5. **Cloud = local directory stand-in** (`data/cloud/`, gitignored, default
   `--cloud-root`; mirrors the repo-relative `local_path`, same structure ADR-002
   describes for `gs://<bucket>/wfe/`). `gs://` cloud_path values are rejected
   with a clear error — real uploads need user approval + credentials. Copying
   uses `rsync -a` when available (else shutil), additive only, never `--delete`.
6. **Demo data is synthetic and deterministic** (fixed seed → stable
   fingerprint, no network). The real WB2 subset download is T-003; the
   `wb2_ifs_ens_t2m_2022` placeholder entry shows the target pattern.
7. **Sync logic lives in `wfe/catalog_sync.py`**, `tools/catalog_sync.py` is a
   thin CLI — so the push/pull/status behavior is unit-testable.

### Still open (not part of T-002)

- Catalog schema validation as CI/pre-commit check (ADR-003 open detail).
- Real GCS bucket + `gs://` sync (needs user approval + credentials).
- Actual WB2 downloads (T-003); migrating sibling holdings into the catalog.

