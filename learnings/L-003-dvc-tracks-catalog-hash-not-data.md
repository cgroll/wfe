---
id: L-003
date: 2026-12-23
type: main
status: assessed
workstream: "main — T-002 data catalog setup (DVC stage download_catalog_demo)"
tickets: ["T-002"]
tags: [dvc, data-catalog, change-detection, sha256, zarr, fingerprint, persist, sync-safety, rsync, adr-003]
milestone: "M1"
outcome: "worked"
context: "T-002 implemented the ADR-002/ADR-003 catalog pattern: wfe/catalog.py (register/get/verify/refresh/resolve + fingerprints), wfe/catalog_sync.py + tools/catalog_sync.py (push/pull/status against a local directory as cloud stand-in), demo DVC stage download_catalog_demo (pipeline/01_download_catalog_demo.py, deterministic synthetic Zarr stand-in, no network); 34 tests in tests/test_catalog.py; independent review 2026-12-23 (finding F4 led to the staging + verify-before-replace pull fix)."
why: "Measured (dvc status / dvc repro runs on the demo stage 2026-12-23 by implementer and reviewer, tests/test_catalog.py — 34 tests, re-run for this learning: 34 passed): flipping one hex char in the catalog.yaml sha256 makes DVC report changed deps and re-run the stage; an unchanged fingerprint leaves the catalog file untouched (save-only-on-change) so DVC sees no change; persist: true on data outs is technically necessary because DVC deletes outs before a re-run otherwise, which would defeat the stage's skip-check; pull verifies the staged copy before replacing local data (F4 fix, tested); the manifest fingerprint is deterministic, mtime-insensitive (rsync-safe) and sensitive to content/rename/add/delete. Presumed: that the same mechanism re-triggers downstream evaluation stages automatically (no downstream stage consumes the catalog yet — proof expected in T-003); behavior at real WB2 subset scale (1–10 GB, ADR-002) not measured."
revisit_if: "When T-003 wires the first downstream (evaluation) stage to data/catalog.yaml: re-check that a data change re-runs the downstream stage automatically (the half of ADR-003 not yet proven) and that check_data_access no longer goes stale (L-002 revisit_if). Also revisit if real gs:// sync is approved — the staging + verify-before-replace pattern must carry over to gsutil."
---

# L-003: DVC tracks the catalog hash, not the data — change detection proven for the download stage, pulls verify before they replace

> **Cockpit one-liner:** the ADR-003 core mechanism is proven (measured): one
> changed hex char in `data/catalog.yaml` makes `dvc status`/`dvc repro`
> re-run the stage; an unchanged fingerprint leaves the file untouched and DVC
> idle. Data outs need `persist: true` so the stage's skip-check survives, and
> pulls must verify the staged copy before replacing local data (review F4).
> Caveat: no downstream stage consumes the catalog yet — "downstream re-runs
> automatically" is proven only for the download stage itself; real proof
> arrives with T-003.

## 1. Hypothesis
We believed (ADR-003, building on ADR-002) that DVC pipeline stages can depend
on the small Git-tracked `data/catalog.yaml` **instead of the data itself**:
when a download changes the data's SHA256 fingerprint, the catalog entry
changes, DVC sees a changed dependency and re-runs the stage — and all
downstream stages with it — without DVC ever copying the multi-GB data into
its cache (`cache: false`). We further believed that a manifest fingerprint
over a Zarr store gives a stable, rsync-safe identity for directory-shaped
data, and that explicit push/pull sync against a cloud stand-in is safe to
automate. T-002 had to prove this mechanics end to end before T-003 builds the
real WB2 downloads on top of it.

## 2. Experiment
Setup: implemented `wfe/catalog.py` (`register_dataset`, `get_path`,
`verify_checksum`, `refresh_checksum`, `resolve`; `compute_fingerprint` /
`zarr_fingerprint`), `wfe/catalog_sync.py` + CLI `tools/catalog_sync.py`
(`push` / `pull` / `status`, local directory as cloud stand-in, rsync when
available), and the demo stage `pipeline/01_download_catalog_demo.py` wired as
DVC stage `download_catalog_demo` (deps: `data/catalog.yaml` + code; out:
`data/raw/demo_synthetic_t2m.zarr` with `cache: false`, `persist: true`).
Data: a deterministic synthetic Zarr store (fixed seed 42) as download
stand-in — stable fingerprint across runs, so skip-check and change detection
behave realistically; a local directory simulates the cloud bucket.
Metric: `dvc status` / `dvc repro` behavior on hash change vs. no change;
fingerprint stability/sensitivity; sync safety on stale/corrupt cloud copies;
34 tests (`tests/test_catalog.py`).
Success criterion (written before, T-002): a new dataset can be registered,
downloaded, checksummed, and synced to a local "cloud" directory and pulled
back on a "fresh" checkout — all via the catalog helpers, with zero hardcoded
paths in stage scripts. Folder: `wfe/`, `tools/`, `pipeline/`, `tests/`,
`data/`.

## 3. Result
Success criterion **met** (measured): register → download → checksum → push →
pull on a fresh checkout works end to end via the catalog helpers
(`test_push_pull_status_end_to_end_fresh_checkout`); 34/34 tests pass
(re-run for this learning on 2026-12-23); independent review 2026-12-23.

**Positive result 1 — DVC change detection via the catalog hash works
(measured).** Flipping one hex char in the `sha256` field of
`data/catalog.yaml` makes `dvc status` report changed deps for
`download_catalog_demo` and `dvc repro` re-run the stage. In the other
direction: when the fingerprint is unchanged, `register_dataset` /
`refresh_checksum` leave the catalog file **untouched** (save-only-on-change;
`test_register_is_idempotent_and_does_not_rewrite_catalog`,
`test_refresh_checksum_updates_only_on_change`) and DVC reports no change —
no re-run. This is the core ADR-003 mechanism, now proven for the download
stage. Note the design detail that makes the "no change" direction hold: the
entry's `downloaded` date is only bumped when the fingerprint actually changes
(verified by inspecting `wfe/catalog.py`), so a re-run cannot manufacture a
spurious dependency change through metadata.

**Positive result 2 — `persist: true` on data outs is technically necessary
(measured; verified by implementer and reviewer).** DVC deletes a stage's outs
before re-running the command. Without `persist: true` on
`data/raw/demo_synthetic_t2m.zarr`, the stage's skip-check ("local data exists
AND fingerprint matches the catalog → skip") would always find missing data
after any re-trigger and re-download every time. With `persist: true`, DVC
leaves the data in place and the skip-check works: unchanged data means no
work. This is a deviation from the ADR-003 sketch, recorded in ADR-003 ("Open
detail") and in the `dvc.yaml` stage comment.

**Negative result 3 — pull-before-verify can destroy a good local copy
(review finding F4; measured via new tests).** The first pull implementation
overwrote the local path with the cloud copy and verified only afterwards: if
the cloud copy was stale or corrupt, the good local copy was already
destroyed before verification could fail. Fixed in `wfe/catalog_sync.py`
(`pull_dataset`): copy to a **staging directory next to the local path**,
verify the staged fingerprint against the catalog, and only then swap via
same-filesystem renames (the previous copy is restored if the swap fails). A
failed verification or copy leaves existing local data untouched and raises
`CatalogError`. Measured by
`test_pull_with_corrupted_cloud_leaves_existing_local_copy_untouched`,
`test_pull_replaces_existing_local_copy_only_after_verification`,
`test_pull_detects_stale_cloud_copy`. The mirror-image guard on push also
holds (measured, `test_push_refuses_local_checksum_mismatch`): never upload
data that does not match the catalog fingerprint.
**Principle: never overwrite local data before the replacement is verified —
and never upload data that fails verification.**

**Fingerprint decision for Zarr stores (measured properties).** Manifest
fingerprint: SHA256 over the sorted `"<relpath>  <file-sha256>"` lines of
**all** files in the tree — chunks **and** metadata (`.zgroup` / `.zattrs` /
`.zarray` / `.zmetadata`); single files get a plain SHA256. The entry field
`hash_method: file|directory` records which was used, and verification checks
the method matches too. Measured by tests: deterministic
(`test_zarr_fingerprint_is_deterministic`), insensitive to mtime — so
rsync/copy preserves fingerprints (`test_zarr_fingerprint_ignores_mtime`),
sensitive to content change (`test_zarr_fingerprint_detects_content_change`)
and to rename/add/delete (`test_zarr_fingerprint_detects_renamed_added_deleted_files`).
A plain hash over concatenated chunk bytes was **rejected**: it loses path
information, so a renamed chunk would hash identically. Including metadata
files is deliberate: a metadata edit changes the fingerprint (conservative,
fails loudly) instead of passing silently.

**Negative result / caveat 4 — no downstream stage consumes the catalog yet
(measured by inspecting `dvc.yaml` on 2026-12-23).** The only stage with
`data/catalog.yaml` as a dep is the download stage itself
(`download_catalog_demo`); `check_data_access` still has code-only deps, so
L-002's stale-report structural finding stands until T-003. The "all
downstream stages re-run automatically" half of ADR-003 is therefore proven
**only for the download stage itself**; the real proof arrives with T-003,
where evaluation stages consume catalog entries.

## 4. Concept explanation (mandatory)
DVC detects dependency changes by **content hash**: for every dep it records a
hash in `dvc.lock` and compares it to the current file on `dvc status` /
`dvc repro`. The catalog pattern exploits this with a **proxy file**:
`data/catalog.yaml` is small, Git-tracked, and its content *embeds* the data's
SHA256 fingerprint. The data files themselves are never DVC-tracked
(`cache: false`) — DVC only ever hashes the tiny catalog. The causal chain:

```mermaid
flowchart LR
    A[data changes<br/>e.g. new download] --> B[new SHA256 fingerprint]
    B --> C{fingerprint changed?}
    C -->|no| D[catalog.yaml untouched<br/>save-only-on-change]
    C -->|yes| E[catalog.yaml updated<br/>hash + downloaded date]
    D --> F[DVC dep hash unchanged<br/>dvc status clean — no re-run]
    E --> G[DVC dep hash changed<br/>dvc repro re-runs the stage]
```

Two mechanisms make both directions reliable. **Save-only-on-change**
(`register_dataset` / `refresh_checksum` rewrite the file only when the entry
actually changed) guarantees the proxy changes *if and only if* the
fingerprint changed — in particular the `downloaded` date is bumped only on a
real fingerprint change, so routine re-runs cannot manufacture spurious dep
changes. **`persist: true`** on the data out counteracts DVC's default of
deleting outs before a re-run: the stage's skip-check ("data exists AND
fingerprint matches → do nothing") needs the data to still be there when the
stage is re-triggered for another reason (code change, `--force`); without
persist the check would always find missing data and re-download.

For sync, the same fingerprint enables **verify-before-replace**: a pull copies
the cloud copy into a staging directory first, hashes it, and only swaps it in
when it matches the catalog — so a stale or corrupt cloud copy can never
destroy a good local copy (review F4):

```mermaid
flowchart LR
    A[cloud copy] --> B[copy to staging dir<br/>next to local path]
    B --> C{staged fingerprint<br/>matches catalog?}
    C -->|no| D[raise CatalogError<br/>local data untouched]
    C -->|yes| E[rename swap<br/>previous copy restorable]
```

Why the manifest fingerprint behaves this way in our case: a Zarr store is a
directory tree, not a file, so it has no single byte stream to hash. Hashing
the sorted `"<relpath>  <file-sha256>"` lines of every file makes the
fingerprint a function of *paths + contents only* — deterministic across runs,
insensitive to mtimes and permissions (rsync/copy-safe), but sensitive to any
content edit, rename, addition or deletion, including metadata edits. That is
exactly the identity a catalog needs for change detection and for verifying
sync copies.

## 5. Assessment and consequence
Progress: the catalog infrastructure works and the ADR-003 core mechanism is
proven for the download stage — promoted with 34 tests and independent review
(2026-12-23); book page `book/markdown/data-catalog-explained.md` documents
the pattern. Dead end (kept in section 3): pull-before-verify (data-destroying
on stale/corrupt cloud copies) and hash-over-concatenated-chunk-bytes
(loses path information). Consequences:
1. Every download stage follows the demo pattern: `data/catalog.yaml` as dep,
   data outs with `cache: false` **and** `persist: true`, fingerprint update
   via `refresh_checksum` only on change, skip-check before downloading.
2. Never overwrite local data before the replacement is verified — pulls stage
   + verify first; this principle must carry over to any future sync tool,
   including real `gs://` sync (needs approval).
3. The fingerprint method is part of the entry (`hash_method`); verification
   checks method and hash.
4. Downstream stages only get automatic re-runs once they list
   `data/catalog.yaml` as a dep — T-003 must wire this; until then
   `check_data_access` reports can still go stale (L-002 consequence 5
   stands).
Decision records affected: ADR-003 (open detail resolved: manifest
fingerprint, `persist: true` deviation, explicit push via `catalog_sync.py`;
schema validation still open). ADR-002 unchanged.
- [ ] Dead end: archived, learning kept
- [x] Progress: promoted with tests and independent review
- [ ] Updated: `PROJECT.md` · decision record · `pm/transfer.md` · cockpit

## 6. Open questions
- T-003 must prove the downstream half of ADR-003: does a data change re-run
  an evaluation stage automatically via the catalog dep (see `revisit_if`)?
  And does `check_data_access` get wired to the catalog so L-002's stale-report
  risk finally closes?
- Catalog schema validation (CI check or pre-commit) is still open (ADR-003);
  schema v1 lives only in the `data/catalog.yaml` header rewritten by
  `wfe/catalog.py`.
- Real `gs://` push/pull needs user approval + credentials; when approved, does
  the staging + verify-before-replace pattern carry over to `gsutil rsync`
  (staging on the same filesystem/bucket)? Not measured here.
- `status_report` verifies by hashing the full data — fine at stand-in scale,
  but for 1–10 GB WB2 subsets (ADR-002) a full `status` hashes everything;
  performance at real scale not measured.
- Fingerprint cost on large Zarr stores: every `verify_checksum` / `resolve`
  re-hashes all chunks; acceptable for the demo, unmeasured for the real
  subsets — a cached-fingerprint strategy may be needed (T-003 will show).
