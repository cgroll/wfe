"""Download stage T-003: WB2 subsets via partial Zarr reads, wired through the catalog.

Implements the ADR-003 download-stage logic for the three datasets of the
WB2 replication use case (IFS ENS T2M 2022 vs published reference):

| catalog name | source (anonymous gs://weatherbench2) | subset |
|---|---|---|
| ``wb2_ifs_ens_t2m_2022`` | ``ifs_ens/2018-2022-240x121_..._mean.zarr`` | ``2m_temperature``, init times 2022-01-01..2022-12-31 (730 inits, 00+12 UTC), all 61 lead times, full 240x121 grid (~3.4 GB compressed locally) |
| ``wb2_era5_t2m_2022`` | ``era5/1959-2023_01_10-6h-240x121_...zarr`` | ``2m_temperature`` + ``land_sea_mask``, 2022-01-01 00:00 .. store end 2023-01-10 18:00 (1500 times; covers init + max lead where available) (~120 MB) |
| ``wb2_ref_ens_mean_vs_era5_240x121_2022`` | ``benchmark_results/ens_mean_vs_era5_240x121_2022.nc`` | the published reference file (2.2 MB, NetCDF-3) |

**Ensemble-mean decision (documented deviation from the placeholder's
source):** the forecast subset is read from WB2's published *ensemble-mean*
store (``..._mean.zarr``), not from the 50-member store. Computing the mean
ourselves from all members would require ~258 GB of transfer (730 inits x 61
leads x 50 members x 240x121 float32) — far outside the ticket's 1-10 GB
envelope. The mean store was verified bit-exact against the member mean
(spot check 2026-12-23: max |mean(members) - mean_store| = 0.0), and the
published ``ens_mean_vs_era5_*`` reference was computed from this same mean
store (WB2 ``scripts/compute_ensemble_mean.py`` produces the ``_mean.zarr``
stores). "Ensemble mean first" is therefore preserved exactly.

Stage logic (ADR-003): 1. read/register the catalog entry; 2. skip when the
local data exists and its fingerprint matches the catalog (``--force``
bypasses); 3. else download the subset (partial Zarr read — only the needed
variable/time chunks are transferred; nothing is mirrored); 4./5. compute the
fingerprint and update ``data/catalog.yaml`` only when it changed; 6. cloud
push stays explicit (``tools/catalog_sync.py push``); 7. ``resolve()``
verifies and writes ``data/raw/.latest/<name>.path``.

Downloads go to a staging directory next to the target and are moved into
place only when complete (a crashed download never corrupts a previous good
copy; the previous copy is restored if the swap fails).

Run: uv run python pipeline/01_download_wb2_subset.py [--force] [--dataset NAME] [--workers N]
     (or: dvc repro download_wb2_subset)
"""

from __future__ import annotations

import argparse
import shutil
import time
from pathlib import Path

import xarray as xr

from wfe.catalog import (
    CatalogError,
    get_entry,
    refresh_checksum,
    register_dataset,
    resolve,
    verify_checksum,
)
from wfe.paths import ProjPaths

paths = ProjPaths()

DOWNLOAD_SCRIPT = "pipeline/01_download_wb2_subset.py"

# Remote sources (anonymous reads; registered in wfe/data_access.py style).
IFS_ENS_MEAN_STORE = (
    "gs://weatherbench2/datasets/ifs_ens/"
    "2018-2022-240x121_equiangular_with_poles_conservative_mean.zarr"
)
ERA5_6H_STORE = (
    "gs://weatherbench2/datasets/era5/"
    "1959-2023_01_10-6h-240x121_equiangular_with_poles_conservative.zarr"
)
REFERENCE_NC = "gs://weatherbench2/benchmark_results/ens_mean_vs_era5_240x121_2022.nc"

DATASETS: dict[str, dict] = {
    "wb2_ifs_ens_t2m_2022": {
        "kind": "zarr",
        "source": IFS_ENS_MEAN_STORE,
        "local_path": paths.wb2_ifs_ens_t2m_2022_store,
        "variables": ["2m_temperature"],
        # inclusive partial-date slice: all 730 init times of 2022 (00+12 UTC)
        "time_slice": ("2022-01-01", "2022-12-31"),
        "chunks": {"2m_temperature": (1, 8, 240, 121)},
        "description": (
            "IFS ENS T2M forecasts 2022, WB2 240x121 grid, ensemble mean "
            "(WB2-published _mean.zarr store; verified bit-exact vs the 50-member "
            "mean on 2026-12-23). Subset: 2m_temperature, init times "
            "2022-01-01..2022-12-31 (730 inits, 00+12 UTC), all 61 lead times "
            "(0..360 h). Partial Zarr read — the full store is never mirrored. "
            "Fills the T-002 placeholder; source changed from the member store "
            "to the mean store because computing the mean from 50 members would "
            "need ~258 GB transfer (ticket envelope: 1-10 GB)."
        ),
    },
    "wb2_era5_t2m_2022": {
        "kind": "zarr",
        "source": ERA5_6H_STORE,
        "local_path": paths.wb2_era5_t2m_2022_store,
        "variables": ["2m_temperature", "land_sea_mask"],
        # truth buffer: 2022 + max lead (360 h) where the store allows;
        # the store ends 2023-01-10 18:00, so the last ~10 init times of 2022
        # have no truth at the longest leads (handled loudly in evaluation)
        "time_slice": ("2022-01-01 00:00", None),  # None = store end (dynamic)
        "chunks": {"2m_temperature": (8, 240, 121), "land_sea_mask": (240, 121)},
        "description": (
            "ERA5 truth for the WB2 IFS ENS T2M 2022 replication: 2m_temperature "
            "6-hourly 2022-01-01 00:00 .. store end (2023-01-10 18:00; covers "
            "valid_time = init + lead where available) plus the static "
            "land_sea_mask needed for the WB2 '_land' regions. Same 240x121 "
            "grid as the forecast subset. Partial Zarr read."
        ),
    },
    "wb2_ref_ens_mean_vs_era5_240x121_2022": {
        "kind": "file",
        "source": REFERENCE_NC,
        "local_path": paths.wb2_reference_nc,
        "description": (
            "Published WB2 reference result for IFS ENS ensemble mean vs ERA5, "
            "240x121 grid, year 2022 (NetCDF-3 classic; 34 regions x 61 lead "
            "times; rmse.* == sqrt(mse.*) verified). The yardstick for the "
            "T-003 replication."
        ),
    },
}


# --------------------------------------------------------------------------- #
# Download mechanics                                                           #
# --------------------------------------------------------------------------- #


def _open_remote_zarr(url: str) -> xr.Dataset:
    import gcsfs

    fs = gcsfs.GCSFileSystem(token="anon")
    return xr.open_zarr(fs.get_mapper(url), consolidated=True)


def download_zarr_subset(spec: dict, staging: Path, workers: int) -> None:
    """Partial Zarr read: only the needed variable/time chunks are transferred."""
    import dask

    t0 = time.time()
    ds = _open_remote_zarr(spec["source"])
    start, end = spec["time_slice"]
    if end is None:
        end = str(ds.time.values[-1])
    sub = ds[spec["variables"]].sel(time=slice(start, end))
    print(f"  subset: {dict(sub.sizes)} — writing to staging {staging}")
    # Rechunk to the target local chunking so Dask chunks align exactly with
    # the Zarr encoding (a time slice can cut remote chunks mid-way, which
    # xarray refuses to write in parallel — "would overlap multiple Dask
    # chunks"). Dimension chunks are consistent across our variables.
    dim_chunks: dict[str, int] = {}
    for var, chunks in spec["chunks"].items():
        if var in sub:
            for dim, c in zip(sub[var].dims, chunks):
                if dim in dim_chunks and dim_chunks[dim] != c:
                    raise ValueError(f"inconsistent chunk size for dim {dim!r}: {dim_chunks[dim]} vs {c}")
                dim_chunks[dim] = c
    sub = sub.chunk(dim_chunks)
    encoding = {
        var: {"chunks": chunks} for var, chunks in spec["chunks"].items() if var in sub
    }
    with dask.config.set(scheduler="threads", num_workers=workers):
        sub.to_zarr(staging, mode="w", consolidated=True, encoding=encoding)
    size = sum(f.stat().st_size for f in staging.rglob("*") if f.is_file())
    print(f"  downloaded {size / 1e6:.1f} MB in {time.time() - t0:.1f}s "
          f"({size / 1e6 / max(time.time() - t0, 1e-9):.1f} MB/s)")


def download_file(spec: dict, staging: Path) -> None:
    import gcsfs

    t0 = time.time()
    fs = gcsfs.GCSFileSystem(token="anon")
    staging.parent.mkdir(parents=True, exist_ok=True)
    fs.get(spec["source"], str(staging))
    size = staging.stat().st_size
    print(f"  downloaded {size / 1e6:.2f} MB in {time.time() - t0:.1f}s")


def replace_with_staging(staging: Path, final: Path) -> None:
    """Move a completed staging path into place, restoring the previous copy on failure."""
    final.parent.mkdir(parents=True, exist_ok=True)
    backup = final.parent / (final.name + ".previous")
    if backup.exists():
        shutil.rmtree(backup) if backup.is_dir() else backup.unlink()
    had_previous = final.exists()
    if had_previous:
        final.rename(backup)
    try:
        staging.rename(final)
    except OSError:
        if had_previous and backup.exists() and not final.exists():
            backup.rename(final)
        raise
    if backup.exists():
        shutil.rmtree(backup) if backup.is_dir() else backup.unlink()


# --------------------------------------------------------------------------- #
# ADR-003 stage logic per dataset                                              #
# --------------------------------------------------------------------------- #


def process_dataset(name: str, *, force: bool, workers: int) -> None:
    spec = DATASETS[name]
    final = Path(spec["local_path"])

    # 1. catalog entry — register on first use (paths from wfe/paths.py);
    #    only re-register when metadata actually changed (register_dataset
    #    re-fingerprints existing data, which costs a full hash pass at GB
    #    scale — measured and reported in the T-003 result / learning L-003
    #    revisit_if)
    try:
        entry = get_entry(name)
    except CatalogError:
        entry = None
    if (
        entry is None
        or entry.get("source") != spec["source"]
        or entry.get("description") != spec["description"]
        or entry.get("download_script") != DOWNLOAD_SCRIPT
        or entry.get("local_path") != final.relative_to(paths.project_path).as_posix()
    ):
        register_dataset(
            name,
            local_path=final,
            source=spec["source"],
            description=spec["description"],
            download_script=DOWNLOAD_SCRIPT,
        )
        print(f"[register] catalog entry for {name!r} created/updated")

    # 2. skip when local data exists and matches the catalog fingerprint
    t0 = time.time()
    if not force and final.exists() and verify_checksum(name):
        print(f"[skip] {name}: local data verified against the catalog "
              f"({time.time() - t0:.1f}s fingerprint check) — nothing to do")
        # fingerprint is current by construction; refresh would be a no-op
        resolved = resolve(name, verify=False)
        print(f"[resolve] verified local path: {resolved}")
        return

    # 3. download to staging, then move into place (never corrupts a good copy)
    mode = "forced" if force else "stale/missing"
    print(f"[download] {name}: {mode} — partial read from {spec['source']}")
    staging = final.parent / f".staging-{final.name}"
    if staging.exists():
        shutil.rmtree(staging) if staging.is_dir() else staging.unlink()
    try:
        if spec["kind"] == "zarr":
            download_zarr_subset(spec, staging, workers)
        else:
            download_file(spec, staging)
        replace_with_staging(staging, final)
    finally:
        if staging.exists():
            shutil.rmtree(staging) if staging.is_dir() else staging.unlink()

    # 4./5. fingerprint -> update the catalog only when it changed
    t0 = time.time()
    changed = refresh_checksum(name)
    entry = get_entry(name)
    print(f"[catalog] sha256={str(entry.get('sha256'))[:16]}… "
          f"method={entry.get('hash_method')} size={entry.get('size_bytes')} bytes "
          f"catalog-updated={changed} ({time.time() - t0:.1f}s fingerprint)")

    # 7. verify + resolve (writes data/raw/.latest/<name>.path)
    resolved = resolve(name, verify=False)  # refresh_checksum just hashed these bytes
    print(f"[resolve] local path: {resolved}")
    # 6. cloud push stays explicit (ADR-003 section 4)
    print(f"[sync] cloud push is explicit: uv run python tools/catalog_sync.py push {name}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="T-003 WB2 subset download stage (partial Zarr reads, catalog-wired)."
    )
    parser.add_argument("--force", action="store_true",
                        help="re-download even when the fingerprint matches the catalog")
    parser.add_argument("--dataset", choices=sorted(DATASETS), default=None,
                        help="process only this dataset (default: all)")
    parser.add_argument("--workers", type=int, default=16,
                        help="parallel download threads for Zarr chunk reads (default 16)")
    args = parser.parse_args(argv)

    names = [args.dataset] if args.dataset else list(DATASETS)
    for name in names:
        print(f"=== {name} ===")
        process_dataset(name, force=args.force, workers=args.workers)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
