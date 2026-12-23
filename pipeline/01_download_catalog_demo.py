"""Demo download stage (ticket T-002) — the catalog-wired download pattern.

Implements the ADR-003 download-stage logic end to end, wired through
``wfe/catalog.py`` — zero hardcoded paths: the dataset's location comes from
``data/catalog.yaml``, not from this script.

1. Read the catalog entry for the dataset (register it on first use).
2. Local data exists AND fingerprint matches the catalog -> skip (nothing to do).
   ``--force`` bypasses this check to re-trigger a download (ADR-003:
   "Re-trigger download"; note that ``dvc repro --force`` alone only re-runs
   the command — the script's skip-check still applies, hence the flag).
3. Else "download" — here: generate a small **deterministic synthetic** Zarr
   store as a stand-in (no network; the real WB2 subset download is T-003).
4. Compute the fingerprint of the result.
5. Fingerprint changed -> update ``data/catalog.yaml`` (Git tracks the small
   diff; unchanged -> file untouched -> DVC sees no change -> no re-runs).
6. Cloud sync is NOT automatic — explicit ``tools/catalog_sync.py push``
   (ADR-003 section 4: "data push is explicit, not automatic").
7. ``resolve()`` verifies the result and writes ``data/raw/.latest/<name>.path``.

Run: uv run python pipeline/01_download_catalog_demo.py [--force]
     (or: dvc repro download_catalog_demo)
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import xarray as xr

from wfe.catalog import (
    CatalogError,
    get_entry,
    get_path,
    refresh_checksum,
    register_dataset,
    resolve,
    verify_checksum,
)
from wfe.paths import ProjPaths

DATASET = "demo_synthetic_t2m"
paths = ProjPaths()


def generate_synthetic_store(store_path: Path) -> None:
    """Write a small deterministic T2M-like Zarr store (fixed seed and
    coordinates -> stable fingerprint across runs, so the skip-check in
    step 2 and the DVC change detection in step 5 behave realistically)."""
    rng = np.random.default_rng(42)
    ds = xr.Dataset(
        {
            "t2m": (
                ("time", "latitude", "longitude"),
                280.0 + 10.0 * rng.standard_normal((4, 3, 4)).astype("float32"),
            )
        },
        coords={
            "time": np.array(
                ["2022-01-01", "2022-01-02", "2022-01-03", "2022-01-04"],
                dtype="datetime64[D]",
            ),
            "latitude": np.array([35.0, 45.0, 55.0]),
            "longitude": np.array([-12.0, 0.0, 12.0, 24.0]),
        },
        attrs={"description": "deterministic synthetic T2M stand-in (T-002 demo, no network)"},
    )
    store_path.parent.mkdir(parents=True, exist_ok=True)
    ds.to_zarr(store_path, mode="w", consolidated=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Demo download stage wired through the data catalog (T-002)."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="bypass the skip-check and regenerate the data even when the "
        "fingerprint matches the catalog (re-trigger download, ADR-003)",
    )
    args = parser.parse_args(argv)

    # 1. catalog entry — the catalog is the source of truth for the path;
    #    register only on first use (default location from wfe/paths.py)
    try:
        get_entry(DATASET)
    except CatalogError:
        register_dataset(
            DATASET,
            local_path=paths.demo_synthetic_t2m_store,
            source="synthetic://pipeline/01_download_catalog_demo.py",
            description=(
                "DEMO (T-002): deterministic synthetic T2M Zarr store; stand-in for "
                "the WB2 IFS ENS T2M 2022 subset (real download = T-003)"
            ),
            download_script="pipeline/01_download_catalog_demo.py",
        )
        print(f"[register] created catalog entry for {DATASET!r}")

    # 2. skip when local data exists and matches the catalog fingerprint
    #    (--force bypasses this to re-trigger the download)
    store = get_path(DATASET)
    if not args.force and store.exists() and verify_checksum(DATASET):
        print(f"[skip] {DATASET}: local data exists and fingerprint matches the catalog — nothing to do")
    else:
        # 3. "download" (synthetic stand-in, no network)
        mode = "forced" if args.force else "stale/missing"
        print(f"[download] {DATASET}: {mode} — generating synthetic stand-in store at {store}")
        generate_synthetic_store(store)

    # 4./5. fingerprint -> update the catalog only when it changed
    changed = refresh_checksum(DATASET)
    entry = get_entry(DATASET)
    print(
        f"[catalog] sha256={str(entry.get('sha256'))[:16]}… method={entry.get('hash_method')} "
        f"size={entry.get('size_bytes')} bytes catalog-updated={changed}"
    )

    # 7. verify + resolve (writes data/raw/.latest/<dataset>.path)
    resolved = resolve(DATASET)
    print(f"[resolve] verified local path: {resolved}")
    # 6. cloud push stays explicit (ADR-003 section 4):
    print(f"[sync] cloud push is explicit: uv run python tools/catalog_sync.py push {DATASET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())