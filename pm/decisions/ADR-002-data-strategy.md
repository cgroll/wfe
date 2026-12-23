# ADR-002: Data strategy — readable data catalog, not DVC hash storage

- **Date:** 2026-12-23 (revised same day after user feedback)
- **Need (tool-independent):** reproducible access to forecast/truth data without re-downloading from slow APIs. Data must be usable **standalone** — as normal files with readable paths, accessible from any project, not locked into a tool-specific wrapper. Optional version history, but no cryptic hash paths.
- **Options:** (a) DVC remote with content-addressable storage (hash paths) | (b) DVC with cloud versioning (preserves filenames) | (c) plain file storage with clear folder structure + Git-tracked manifest (paths + SHA256 checksums) | (d) lakeFS/DataLad.
- **Choice:** (c) — plain object storage (local dir first, GCS bucket later) with human-readable paths, plus a Git-tracked `data/catalog.yaml` manifest mapping logical names → paths → checksums. DVC remains only for **pipeline orchestration** (stage dependencies, `dvc repro`), not for data storage.
- **Why:**
  - User feedback 2026-12-23: DVC hash paths are cryptic; data locked into DVC wrapper; needed standalone and across projects.
  - Manifest approach: data files sit as normal NetCDF/Zarr files in a clear structure (`raw/`, `processed/v2026-12-23/`). Any tool, any project can read them directly.
  - Reproducibility comes from the manifest: Git commit pins the catalog state; SHA256 checksums verify integrity; re-running a download script regenerates missing files.
  - Version history via dated folders (`processed/v2026-12-23/`) — optional, explicit, browsable.
  - LakeFS/DataLad rejected: overkill for a single-user research project.
- **What would make us switch:** if multi-user collaboration or branch-like data versioning becomes necessary — then reevaluate lakeFS.

## Data layout

```
`data/`                          # local cache / working copy (gitignored)
├── catalog.yaml                 # Git-tracked manifest: name → path → sha256 → source
├── raw/                         # downloaded subsets, readable names
│   ├── wb2_ifs_ens_t2m_2022.zarr/
│   └── era5_t2m_2022_1.5deg.zarr/
└── processed/                   # evaluation-ready artifacts
    └── v2026-12-23/
        ├── ifs_ens_t2m_rmse.nc
        └── grid_check_report.html
```

Cloud later: same structure under `gs://<user>-weather-data/wfe/` — sync via `rsync`/`gsutil rsync`, manifest paths updated accordingly. No tool lock-in.

## Data size reference (researched 2026-12-23)

| Source | Size | Access | Note |
|---|---|---|---|
| WB2 GCS (total) | ~534 TB | remote, anonymous | Do NOT mirror; partial Zarr reads only |
| WB2 subset needed (IFS ENS T2M 2022 + ERA5 2022) | est. 1–10 GB | remote, partial Zarr | cache locally after first read |
| IFS Extended Range DE (sibling) | 155 MB | local, read-only | 1232 NetCDFs, 2022–2026 |
| IFS ENS DE (sibling) | 3.5 GB | local, read-only | already downloaded |
| ERA5 DE hourly (sibling) | 1.3 GB | local, read-only | 2018–2026 |
| ERA5 Z500 global (sibling) | 472 MB | local, read-only | 1979–2019, climatology period |
| WB2 benchmark results | 377 NetCDFs | remote, anonymous | small, precomputed metrics |

## Consequences for tickets

- T-001 (data access layer) must include: longitude convention normalization (0–360 vs −180–180) with explicit test cases that reproduce the L-001 failure mode; writers must produce the catalog manifest entries alongside data files.
- New ticket needed: set up `data/catalog.yaml` schema + helper functions in `wfe/` (register dataset, verify checksums, resolve paths).
- IFS Extended Range: local holding exists (DE only); for global/other regions, WB2 GCS has IFS Extended Range — same access pattern.
