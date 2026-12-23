# ADR-003: DVC ↔ Data Catalog integration pattern

- **Date:** 2026-12-23
- **Need (tool-independent):** large raw downloads (tens of GB) where only a subset is needed; results must be cached locally, syncable to cloud, re-triggerable, and DVC pipeline stages must re-run automatically when underlying data changes — without checking the data itself into DVC.
- **Context:** complements ADR-002 (readable data catalog). This ADR defines the mechanics of how DVC stages consume catalog entries and how change detection works.

## Core principle

**DVC tracks the catalog entry, not the data.** The catalog entry (small YAML) contains the SHA256 of the data. When the hash changes, DVC sees a changed dependency and re-runs downstream stages. The data files themselves live as normal files in `data/raw/` (gitignored) and are never DVC-tracked.

## Components

### 1. Data catalog (`data/catalog.yaml`, Git-tracked)

```yaml
# data/catalog.yaml — the single source of truth for "what data do we have"
datasets:
  wb2_ifs_ens_t2m_2022:
    description: "IFS ENS T2M forecasts 2022, WB2 240x121 subset"
    source: "gs://weatherbench2/datasets/ifs_ens/2022_t2m_240x121.zarr"
    local_path: "data/raw/wb2_ifs_ens_t2m_2022.zarr"
    cloud_path: "gs://<user>-weather-data/wfe/raw/wb2_ifs_ens_t2m_2022.zarr"  # optional
    sha256: "abc123..."           # of the local data; updated on each download
    size_bytes: 3200000000
    downloaded: "2026-12-23"
    download_script: "pipeline/01_download_wb2_subset.py"
    variants:                   # optional: subsets extracted from this raw set
      t2m_europe:
        local_path: "data/processed/v2026-12-23/t2m_europe.zarr"
        sha256: "def456..."
        parent: "wb2_ifs_ens_t2m_2022"
```

### 2. Download stage (first DVC stage)

```yaml
# dvc.yaml excerpt
stages:
  download_wb2_subset:
    cmd: uv run python pipeline/01_download_wb2_subset.py --dataset wb2_ifs_ens_t2m_2022
    deps:
      - data/catalog.yaml          # DVC tracks THIS file, not the data
      - pipeline/01_download_wb2_subset.py
    outs:
      - data/raw/wb2_ifs_ens_t2m_2022.zarr:   # cache: false — too big for DVC cache
          cache: false
    params:
      - download.force_redownload  # optional: set true to re-trigger
```

The script logic:
```
1. Read catalog.yaml → entry for dataset
2. If local_path exists AND sha256(local) == catalog.sha256 → skip (nothing to do)
3. Else → download subset from source (partial Zarr read)
4. Compute sha256 of result
5. If hash != catalog.sha256 → update catalog.yaml (new hash, new date)
6. If cloud_path set → rsync to cloud
7. Write data/raw/.latest/<dataset>.path containing the resolved local path
```

### 3. Downstream stages consume via catalog

```yaml
# dvc.yaml excerpt
stages:
  compute_rmse:
    cmd: uv run python pipeline/02_compute_rmse.py --dataset wb2_ifs_ens_t2m_2022
    deps:
      - data/catalog.yaml          # changing hash here triggers re-run
      - data/raw/wb2_ifs_ens_t2m_2022.zarr  # cache: false
      - pipeline/02_compute_rmse.py
    outs:
      - data/processed/v2026-12-23/rmse.nc:
          cache: false
```

### 4. Upload / cloud sync (decoupled)

```bash
# Separate command, not a DVC stage — data push is explicit, not automatic
uv run python tools/catalog_sync.py push wb2_ifs_ens_t2m_2022   # local → cloud
uv run python tools/catalog_sync.py pull wb2_ifs_ens_t2m_2022   # cloud → local (new machine)
uv run python tools/catalog_sync.py status                       # what's local? what's cloud-only?
```

## Change detection flow

```
User edits download script OR re-triggers download OR source data changed
        │
        ▼
Download stage runs → new SHA256 computed
        │
        ├── hash unchanged → catalog.yaml untouched → DVC sees no change → done
        │
        └── hash CHANGED → catalog.yaml updated (Git tracks this diff)
                │
                ▼
           DVC detects changed dep (catalog.yaml)
                │
                ▼
           All downstream stages re-run automatically
```

## Why this works

| Requirement | How it's met |
|---|---|
| Data too big for DVC | `cache: false` on data outs; DVC never copies data into its cache |
| Hash known after download | Script computes SHA256, writes to catalog.yaml |
| Re-trigger download | `dvc repro --force download_wb2_subset` or `params: download.force_redownload: true` |
| Downstream re-runs on new data | catalog.yaml is a DVC dep; hash change = file change = re-run |
| Cloud backup | Explicit `catalog_sync.py push` — same folder structure, plain rsync |
| New machine setup | `git clone` → `catalog_sync.py pull` → data appears at catalog paths → `dvc repro` works |
| Standalone data access | Files are normal NetCDF/Zarr at readable paths — any tool reads them directly |

## Open detail (for T-001 or a new ticket)

- ~~SHA256 of a Zarr store = hash over all chunk files? Or a manifest-of-chunks hash?~~
  **Resolved 2026-12-23 (T-002):** manifest fingerprint — SHA256 over the sorted
  `"<relpath>  <file-sha256>"` lines of *all* files in the store (chunks + metadata);
  single files get a plain SHA256. Entry field `hash_method: file|directory` records
  which was used. Implemented in `wfe/catalog.py` (`zarr_fingerprint()`,
  `compute_fingerprint()`); rationale in its module docstring and in
  `book/markdown/data-catalog-explained.md`. Two further deviations decided in T-002:
  `persist: true` on data outs (DVC must not delete data before the stage's
  skip-check) and cloud push realized as explicit `catalog_sync.py push` only
  (section 4 above wins over the step-6 sketch).
- Catalog schema validation (CI check or pre-commit). **Still open** — schema v1
  is documented in the `data/catalog.yaml` header (rewritten by
  `wfe/catalog.py` on every save); automated validation is future work.
