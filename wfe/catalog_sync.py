"""Cloud sync for catalog datasets (ticket T-002) — local directory stand-in.

Implements the explicit, decoupled push/pull/status of ADR-003 section 4
against a **local directory** that stands in for the cloud bucket. Real gs://
uploads need user approval + credentials (project.yaml guardrails) and are
out of scope for T-002; ``gs://`` cloud_path values are therefore rejected
with a clear error instead of being silently ignored.

Cloud location resolution per dataset:

- ``cloud_path`` set in the catalog entry: used as-is (absolute, or relative
  to the project root). Any ``scheme://`` value (e.g. ``gs://``) is rejected.
- ``cloud_path`` unset: ``<cloud-root>/<local_path>`` — the same folder
  structure ADR-002 describes for ``gs://<bucket>/wfe/``. Default cloud-root:
  ``data/cloud/`` inside the project (gitignored).

Copying uses ``rsync -a`` when available (ADR-003: "plain rsync"), otherwise
shutil. Syncing is additive only — never ``--delete`` (destructive operations
need approval per project.yaml).

The CLI lives in ``tools/catalog_sync.py``; this module holds the logic so it
is unit-testable. All locations come from :mod:`wfe.catalog` / ``wfe/paths.py``.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from wfe.catalog import (
    CatalogError,
    cloud_root_dir,
    compute_fingerprint,
    entry_local_path,
    get_entry,
    list_datasets,
    resolve_root,
    verify_checksum,
)


def resolve_cloud_path(
    name: str,
    *,
    root: str | Path | None = None,
    catalog_path: str | Path | None = None,
    cloud_root: str | Path | None = None,
) -> Path:
    """Cloud copy location of a dataset (see module docstring for the rules)."""
    root = resolve_root(root)
    entry = get_entry(name, root=root, catalog_path=catalog_path)
    cloud_path = entry.get("cloud_path")
    if cloud_path:
        if "://" in str(cloud_path):
            raise CatalogError(
                f"dataset {name!r} has cloud_path {cloud_path!r} — real cloud sync "
                "(gs://) is not enabled in T-002 (needs user approval + credentials, "
                "see project.yaml guardrails). Use a local directory stand-in: pass "
                "--cloud-root to catalog_sync.py or set cloud_path to a local path."
            )
        p = Path(cloud_path)
        return p if p.is_absolute() else root / p
    return cloud_root_dir(root, cloud_root) / entry["local_path"]


def sync_path(src: str | Path, dst: str | Path) -> Path:
    """Copy a file or directory tree from ``src`` to ``dst`` (additive, never
    deletes). Uses ``rsync -a`` when available, otherwise shutil. rsync
    failures are wrapped in a :class:`CatalogError` with an actionable message.
    """
    src, dst = Path(src), Path(dst)
    if not src.exists():
        raise CatalogError(f"sync source does not exist: {src}")
    if src.is_file() and dst.is_dir():
        raise CatalogError(f"cannot sync file {src} onto existing directory {dst}")
    if src.is_dir() and dst.exists() and not dst.is_dir():
        raise CatalogError(f"cannot sync directory {src} onto existing file {dst}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    rsync = shutil.which("rsync")
    if rsync:
        argv = (
            [rsync, "-a", f"{src}/", f"{dst}/"]
            if src.is_dir()
            else [rsync, "-a", str(src), str(dst)]
        )
        try:
            subprocess.run(argv, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            detail = (e.stderr or e.stdout or "").strip() or "no output"
            raise CatalogError(
                f"rsync failed (exit {e.returncode}) while syncing {src} -> {dst}: "
                f"{detail} — check that the destination is writable and that there "
                "is enough disk space, then retry; the source was not modified"
            ) from e
    else:
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dst)
    return dst


def push_dataset(
    name: str,
    *,
    root: str | Path | None = None,
    catalog_path: str | Path | None = None,
    cloud_root: str | Path | None = None,
) -> Path:
    """Copy local data to the cloud stand-in (local -> cloud).

    Refuses to push when the local data is missing or does not match the
    catalog fingerprint (never upload corrupted data). Returns the destination.
    """
    root = resolve_root(root)
    entry = get_entry(name, root=root, catalog_path=catalog_path)
    src = entry_local_path(entry, root)
    if not src.exists():
        raise CatalogError(
            f"nothing to push for {name!r}: local data missing at {src} — "
            "run its download stage first"
        )
    if entry.get("sha256") and not verify_checksum(name, root=root, catalog_path=catalog_path):
        raise CatalogError(
            f"refusing to push {name!r}: local data at {src} does not match the "
            "catalog fingerprint — re-run the download stage or pull a verified "
            "copy first"
        )
    dst = resolve_cloud_path(name, root=root, catalog_path=catalog_path, cloud_root=cloud_root)
    sync_path(src, dst)
    return dst


def pull_dataset(
    name: str,
    *,
    root: str | Path | None = None,
    catalog_path: str | Path | None = None,
    cloud_root: str | Path | None = None,
) -> Path:
    """Copy cloud data back to the local catalog path (cloud -> local, e.g. on
    a fresh checkout).

    Safety: the pull goes to a **staging directory next to the local path
    first** and the staged fingerprint is verified against the catalog
    **before** the local path is touched. Only a verified pull replaces the
    local data (same-filesystem renames, atomic-ish; the previous copy is
    restored if the swap fails). A failed verification or a failed copy leaves
    any existing local data untouched and raises :class:`CatalogError`.
    Returns the local path.
    """
    root = resolve_root(root)
    entry = get_entry(name, root=root, catalog_path=catalog_path)
    src = resolve_cloud_path(name, root=root, catalog_path=catalog_path, cloud_root=cloud_root)
    if not src.exists():
        raise CatalogError(
            f"no cloud copy for {name!r} at {src} — push it first from a machine "
            "that has the data"
        )
    dst = entry_local_path(entry, root)
    dst.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".pull-staging-", dir=dst.parent))
    staged = staging / dst.name
    try:
        sync_path(src, staged)
        expected = entry.get("sha256")
        if expected:
            fp = compute_fingerprint(staged)
            method_ok = not entry.get("hash_method") or fp.method == entry["hash_method"]
            if fp.sha256 != expected or not method_ok:
                raise CatalogError(
                    f"pulled data for {name!r} does NOT match the catalog fingerprint "
                    f"— existing local data at {dst} left untouched; the cloud copy at "
                    f"{src} is stale or corrupt — re-push from a verified local copy"
                )
        # verified (or no catalog fingerprint to verify against): replace the
        # local path via same-filesystem renames
        previous = staging / (dst.name + ".previous")
        had_previous = dst.exists()
        if had_previous:
            dst.rename(previous)
        try:
            staged.rename(dst)
        except OSError:
            if had_previous and previous.exists() and not dst.exists():
                previous.rename(dst)  # restore the previous local copy
            raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return dst


def status_report(
    *,
    root: str | Path | None = None,
    catalog_path: str | Path | None = None,
    cloud_root: str | Path | None = None,
) -> list[dict]:
    """Per-dataset local vs cloud state.

    Each row: ``name``, ``local_path``, ``cloud_path`` (None when unresolvable,
    e.g. gs://), ``local_state`` (``verified`` | ``mismatch`` | ``missing`` |
    ``not-downloaded``), ``cloud_state`` (``present`` | ``missing`` |
    ``remote-unsupported``), ``sha256``. Note: verifying large stores hashes
    the full data — fine at stand-in scale.
    """
    root = resolve_root(root)
    rows = []
    for name in list_datasets(root=root, catalog_path=catalog_path):
        entry = get_entry(name, root=root, catalog_path=catalog_path)
        local = entry_local_path(entry, root)
        if not entry.get("sha256"):
            local_state = "not-downloaded"
        elif not local.exists():
            local_state = "missing"
        elif verify_checksum(name, root=root, catalog_path=catalog_path):
            local_state = "verified"
        else:
            local_state = "mismatch"
        try:
            cloud = resolve_cloud_path(name, root=root, catalog_path=catalog_path, cloud_root=cloud_root)
            cloud_state = "present" if cloud.exists() else "missing"
            cloud_str = str(cloud)
        except CatalogError:
            cloud_state = "remote-unsupported"
            cloud_str = str(entry.get("cloud_path"))
        rows.append(
            {
                "name": name,
                "local_path": str(local),
                "cloud_path": cloud_str,
                "local_state": local_state,
                "cloud_state": cloud_state,
                "sha256": entry.get("sha256"),
            }
        )
    return rows
