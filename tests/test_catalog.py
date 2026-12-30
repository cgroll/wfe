"""Tests for wfe/catalog.py + wfe/catalog_sync.py — ticket T-002.

Covers the T-002 success criterion end to end (register -> "download" ->
checksum -> push to a local cloud stand-in -> pull back on a simulated fresh
checkout, all via the catalog helpers, zero hardcoded paths) plus the Zarr
fingerprint decision (ADR-003 "Open detail"): deterministic, sensitive to
content/paths, insensitive to mtimes.

All tests use temporary project roots — the real data/catalog.yaml is never
touched (the only exception is the read-only CLI status smoke test).

Run: uv run pytest tests/test_catalog.py -v --basetemp=.pytest-tmp
     (--basetemp inside the project per the guardrail "writes only inside
     the project folder"; .pytest-tmp/ is gitignored)
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from wfe.catalog import (
    CatalogError,
    compute_fingerprint,
    external_source_path,
    get_entry,
    get_external_entry,
    get_path,
    list_datasets,
    list_external_datasets,
    load_catalog,
    refresh_checksum,
    register_dataset,
    register_external_dataset,
    resolve,
    verify_checksum,
    verify_external_checksum,
    zarr_fingerprint,
)
from wfe.catalog_sync import (
    pull_dataset,
    push_dataset,
    resolve_cloud_path,
    status_report,
    sync_path,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------- #
# helpers / fixtures                                                            #
# --------------------------------------------------------------------------- #


def make_zarr(store: Path, *, seed: int = 42, value_offset: float = 0.0) -> Path:
    """Small deterministic Zarr v2 store for fingerprint tests."""
    rng = np.random.default_rng(seed)
    ds = xr.Dataset(
        {
            "t2m": (
                ("time", "latitude", "longitude"),
                280.0 + value_offset + 10.0 * rng.standard_normal((2, 3, 4)).astype("float32"),
            )
        },
        coords={
            "time": np.array(["2022-01-01", "2022-01-02"], dtype="datetime64[D]"),
            "latitude": np.array([35.0, 45.0, 55.0]),
            "longitude": np.array([-12.0, 0.0, 12.0, 24.0]),
        },
    )
    store.parent.mkdir(parents=True, exist_ok=True)
    ds.to_zarr(store, mode="w", consolidated=True)
    return store


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    """A fake project root with its own catalog file (never the real one)."""
    root = tmp_path / "project"
    root.mkdir()
    return root


def catalog_of(root: Path) -> Path:
    return root / "data" / "catalog.yaml"


# --------------------------------------------------------------------------- #
# register / get                                                                #
# --------------------------------------------------------------------------- #


def test_register_creates_entry_for_file(project: Path):
    data = project / "data" / "raw" / "file.nc"
    data.parent.mkdir(parents=True)
    data.write_bytes(b"synthetic netcdf bytes")

    entry = register_dataset(
        "my_file",
        local_path="data/raw/file.nc",
        root=project,
        source="synthetic://test",
        description="a file dataset",
    )

    assert entry["local_path"] == "data/raw/file.nc"
    assert entry["hash_method"] == "file"
    assert entry["size_bytes"] == len(b"synthetic netcdf bytes")
    assert entry["sha256"] == compute_fingerprint(data).sha256
    assert entry["downloaded"]  # ISO date set
    assert entry["source"] == "synthetic://test"
    # catalog file written with header + schema version
    text = catalog_of(project).read_text(encoding="utf-8")
    assert text.startswith("# data/catalog.yaml")
    assert load_catalog(root=project)["schema_version"] == 1
    assert list_datasets(root=project) == ["my_file"]


def test_register_zarr_store_uses_directory_fingerprint(project: Path):
    store = make_zarr(project / "data" / "raw" / "demo.zarr")
    entry = register_dataset("demo", local_path="data/raw/demo.zarr", root=project)
    assert entry["hash_method"] == "directory"
    assert entry["sha256"] == zarr_fingerprint(store)
    assert entry["size_bytes"] == sum(p.stat().st_size for p in store.rglob("*") if p.is_file())


def test_register_without_data_records_null_fingerprint(project: Path):
    entry = register_dataset("not_yet", local_path="data/raw/not_yet.zarr", root=project)
    assert entry["sha256"] is None
    assert entry["hash_method"] is None
    assert entry["downloaded"] is None
    assert verify_checksum("not_yet", root=project) is False


def test_register_is_idempotent_and_does_not_rewrite_catalog(project: Path):
    data = project / "data" / "raw" / "file.nc"
    data.parent.mkdir(parents=True)
    data.write_bytes(b"bytes")
    register_dataset("f", local_path="data/raw/file.nc", root=project)
    before = catalog_of(project).read_bytes()

    # same data, same metadata -> no rewrite (DVC must see no change)
    register_dataset("f", local_path="data/raw/file.nc", root=project)
    assert catalog_of(project).read_bytes() == before

    # changed data -> rewrite with new fingerprint
    data.write_bytes(b"other bytes")
    register_dataset("f", local_path="data/raw/file.nc", root=project)
    after = catalog_of(project).read_bytes()
    assert after != before
    assert get_entry("f", root=project)["sha256"] == compute_fingerprint(data).sha256


def test_register_rejects_absolute_path_outside_root(project: Path, tmp_path: Path):
    outside = tmp_path / "elsewhere" / "data.nc"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(b"x")
    with pytest.raises(CatalogError):
        register_dataset("bad", local_path=outside, root=project)


def test_register_absolute_path_inside_root_is_stored_relative(project: Path):
    data = project / "data" / "raw" / "file.nc"
    data.parent.mkdir(parents=True)
    data.write_bytes(b"bytes")
    entry = register_dataset("f", local_path=data, root=project)
    assert entry["local_path"] == "data/raw/file.nc"


def test_get_path_and_unknown_dataset(project: Path):
    register_dataset("f", local_path="data/raw/file.nc", root=project)
    assert get_path("f", root=project) == project / "data" / "raw" / "file.nc"
    with pytest.raises(CatalogError):
        get_entry("nope", root=project)
    with pytest.raises(CatalogError):
        get_path("nope", root=project)


# --------------------------------------------------------------------------- #
# verify / refresh / resolve                                                    #
# --------------------------------------------------------------------------- #


def test_verify_checksum_detects_missing_changed_and_matching(project: Path):
    data = project / "data" / "raw" / "file.nc"
    data.parent.mkdir(parents=True)
    data.write_bytes(b"v1")
    register_dataset("f", local_path="data/raw/file.nc", root=project)
    assert verify_checksum("f", root=project) is True

    data.write_bytes(b"v2")  # changed content
    assert verify_checksum("f", root=project) is False

    data.unlink()  # missing
    assert verify_checksum("f", root=project) is False


def test_refresh_checksum_updates_only_on_change(project: Path):
    store = make_zarr(project / "data" / "raw" / "demo.zarr")
    register_dataset("demo", local_path="data/raw/demo.zarr", root=project)
    assert refresh_checksum("demo", root=project) is False  # unchanged

    make_zarr(store, value_offset=1.0)  # changed content
    assert refresh_checksum("demo", root=project) is True
    entry = get_entry("demo", root=project)
    assert entry["sha256"] == zarr_fingerprint(store)
    assert refresh_checksum("demo", root=project) is False  # converged


def test_refresh_checksum_raises_on_missing_data(project: Path):
    register_dataset("demo", local_path="data/raw/demo.zarr", root=project)
    with pytest.raises(CatalogError):
        refresh_checksum("demo", root=project)


def test_resolve_returns_verified_path_and_writes_pointer(project: Path):
    store = make_zarr(project / "data" / "raw" / "demo.zarr")
    register_dataset("demo", local_path="data/raw/demo.zarr", root=project)

    resolved = resolve("demo", root=project)
    assert resolved == store
    pointer = project / "data" / "raw" / ".latest" / "demo.path"
    assert pointer.read_text(encoding="utf-8").strip() == str(store)


def test_resolve_raises_on_missing_data_with_pull_hint(project: Path):
    register_dataset("demo", local_path="data/raw/demo.zarr", root=project)
    with pytest.raises(CatalogError, match="catalog_sync.py pull"):
        resolve("demo", root=project)


def test_resolve_raises_on_checksum_mismatch(project: Path):
    data = project / "data" / "raw" / "file.nc"
    data.parent.mkdir(parents=True)
    data.write_bytes(b"v1")
    register_dataset("f", local_path="data/raw/file.nc", root=project)
    data.write_bytes(b"v2")
    with pytest.raises(CatalogError, match="fails checksum verification"):
        resolve("f", root=project)


# --------------------------------------------------------------------------- #
# Zarr fingerprint (ADR-003 open detail, resolved in T-002)                     #
# --------------------------------------------------------------------------- #


def test_zarr_fingerprint_is_deterministic(project: Path):
    a = make_zarr(project / "a.zarr")
    b = make_zarr(project / "b.zarr")
    assert zarr_fingerprint(a) == zarr_fingerprint(b)
    # and identical to the generic directory fingerprint
    assert compute_fingerprint(a).sha256 == zarr_fingerprint(a)
    assert compute_fingerprint(a).method == "directory"


def test_zarr_fingerprint_detects_content_change(project: Path):
    store = make_zarr(project / "demo.zarr")
    before = zarr_fingerprint(store)
    make_zarr(store, value_offset=1.0)
    assert zarr_fingerprint(store) != before


def test_zarr_fingerprint_detects_renamed_added_deleted_files(project: Path):
    store = make_zarr(project / "demo.zarr")
    before = zarr_fingerprint(store)

    chunks = sorted(
        p for p in store.rglob("*")
        if p.is_file() and p.name not in (".zgroup", ".zattrs", ".zarray", ".zmetadata")
    )
    victim = chunks[0]
    renamed = store / "renamed_chunk"
    victim.rename(renamed)  # rename: same bytes, different path
    assert zarr_fingerprint(store) != before
    renamed.rename(victim)  # restore
    assert zarr_fingerprint(store) == before

    extra = store / "extra_file"
    extra.write_bytes(b"extra")
    assert zarr_fingerprint(store) != before
    extra.unlink()
    assert zarr_fingerprint(store) == before

    victim.unlink()
    assert zarr_fingerprint(store) != before


def test_zarr_fingerprint_ignores_mtime(project: Path):
    store = make_zarr(project / "demo.zarr")
    before = zarr_fingerprint(store)
    for p in store.rglob("*"):
        if p.is_file():
            os.utime(p, (0, 0))
    assert zarr_fingerprint(store) == before


def test_zarr_fingerprint_rejects_non_stores(project: Path):
    plain = project / "plain_dir"
    plain.mkdir()
    (plain / "file.txt").write_bytes(b"x")
    with pytest.raises(CatalogError):
        zarr_fingerprint(plain)
    with pytest.raises(CatalogError):
        zarr_fingerprint(project / "missing.zarr")


def test_compute_fingerprint_file_vs_directory(project: Path):
    f = project / "f.nc"
    f.write_bytes(b"abc")
    fp = compute_fingerprint(f)
    assert fp.method == "file" and fp.size_bytes == 3
    d = project / "d"
    d.mkdir()
    (d / "x").write_bytes(b"abc")
    assert compute_fingerprint(d).method == "directory"
    with pytest.raises(CatalogError):
        compute_fingerprint(project / "missing")


# --------------------------------------------------------------------------- #
# sync: push / pull / status                                                    #
# --------------------------------------------------------------------------- #


def test_sync_path_copies_files_and_directories(project: Path):
    src_file = project / "a.txt"
    src_file.write_bytes(b"hello")
    dst_file = project / "out" / "a.txt"
    sync_path(src_file, dst_file)
    assert dst_file.read_bytes() == b"hello"

    src_dir = make_zarr(project / "s.zarr")
    dst_dir = project / "out" / "s.zarr"
    sync_path(src_dir, dst_dir)
    assert zarr_fingerprint(dst_dir) == zarr_fingerprint(src_dir)
    # additive re-sync over an existing destination works
    sync_path(src_dir, dst_dir)
    assert zarr_fingerprint(dst_dir) == zarr_fingerprint(src_dir)


def test_push_pull_status_end_to_end_fresh_checkout(project: Path, tmp_path: Path):
    """T-002 success criterion: register -> 'download' -> checksum -> push to a
    local cloud stand-in -> pull back on a simulated fresh checkout — all via
    the catalog helpers, zero hardcoded paths."""
    cloud = tmp_path / "cloud"  # stand-in bucket outside the project root

    # 1. register (no data yet)
    entry = register_dataset(
        "demo",
        local_path="data/raw/demo.zarr",
        root=project,
        source="synthetic://test",
        description="e2e demo",
    )
    assert entry["sha256"] is None

    # 2. "download" = create the data at the catalog path
    store = get_path("demo", root=project)
    make_zarr(store)

    # 3. checksum -> catalog update; resolve verifies + writes the pointer
    assert refresh_checksum("demo", root=project) is True
    entry = get_entry("demo", root=project)
    assert entry["sha256"] and entry["hash_method"] == "directory"
    assert verify_checksum("demo", root=project) is True
    assert resolve("demo", root=project) == store
    assert (project / "data" / "raw" / ".latest" / "demo.path").exists()

    # 4. push to the local cloud stand-in (mirror of the repo-relative path)
    dst = push_dataset("demo", root=project, cloud_root=cloud)
    assert dst == cloud / "data" / "raw" / "demo.zarr"
    assert zarr_fingerprint(dst) == entry["sha256"]

    rows = status_report(root=project, cloud_root=cloud)
    assert rows[0]["local_state"] == "verified"
    assert rows[0]["cloud_state"] == "present"

    # 5. simulated fresh checkout: a new root with ONLY the catalog file
    fresh = tmp_path / "fresh"
    (fresh / "data").mkdir(parents=True)
    shutil.copy2(catalog_of(project), fresh / "data" / "catalog.yaml")
    fresh_catalog = fresh / "data" / "catalog.yaml"
    assert not get_path("demo", root=fresh, catalog_path=fresh_catalog).exists()

    rows = status_report(root=fresh, catalog_path=fresh_catalog, cloud_root=cloud)
    assert rows[0]["local_state"] == "missing"
    assert rows[0]["cloud_state"] == "present"

    # 6. pull back on the "fresh" checkout -> verified against the catalog
    pulled = pull_dataset("demo", root=fresh, catalog_path=fresh_catalog, cloud_root=cloud)
    assert pulled == fresh / "data" / "raw" / "demo.zarr"
    assert verify_checksum("demo", root=fresh, catalog_path=fresh_catalog) is True
    assert zarr_fingerprint(pulled) == entry["sha256"]
    assert resolve("demo", root=fresh, catalog_path=fresh_catalog) == pulled


def test_push_refuses_local_checksum_mismatch(project: Path, tmp_path: Path):
    data = project / "data" / "raw" / "f.nc"
    data.parent.mkdir(parents=True)
    data.write_bytes(b"v1")
    register_dataset("f", local_path="data/raw/f.nc", root=project)
    data.write_bytes(b"corrupted")
    with pytest.raises(CatalogError, match="refusing to push"):
        push_dataset("f", root=project, cloud_root=tmp_path / "cloud")


def test_push_without_local_data_raises(project: Path, tmp_path: Path):
    register_dataset("f", local_path="data/raw/f.nc", root=project)
    with pytest.raises(CatalogError, match="nothing to push"):
        push_dataset("f", root=project, cloud_root=tmp_path / "cloud")


def test_pull_without_cloud_copy_raises(project: Path, tmp_path: Path):
    store = make_zarr(project / "data" / "raw" / "demo.zarr")
    register_dataset("demo", local_path="data/raw/demo.zarr", root=project)
    with pytest.raises(CatalogError, match="no cloud copy"):
        pull_dataset("demo", root=project, cloud_root=tmp_path / "empty-cloud")


def test_pull_detects_stale_cloud_copy(project: Path, tmp_path: Path):
    cloud = tmp_path / "cloud"
    store = make_zarr(project / "data" / "raw" / "demo.zarr")
    register_dataset("demo", local_path="data/raw/demo.zarr", root=project)
    push_dataset("demo", root=project, cloud_root=cloud)
    # cloud copy is replaced by different data (simulated corruption/staleness)
    make_zarr(cloud / "data" / "raw" / "demo.zarr", value_offset=5.0)
    shutil.rmtree(store)
    with pytest.raises(CatalogError, match="does NOT match the catalog"):
        pull_dataset("demo", root=project, cloud_root=cloud)


def test_pull_with_corrupted_cloud_leaves_existing_local_copy_untouched(project: Path, tmp_path: Path):
    """Review F4: a bad/partial pull must never destroy a good local copy —
    the pull is staged and verified against the catalog BEFORE the local path
    is replaced; on mismatch the existing local data stays untouched."""
    cloud = tmp_path / "cloud"
    store = make_zarr(project / "data" / "raw" / "demo.zarr")
    register_dataset("demo", local_path="data/raw/demo.zarr", root=project)
    push_dataset("demo", root=project, cloud_root=cloud)

    good_fingerprint = zarr_fingerprint(store)
    make_zarr(cloud / "data" / "raw" / "demo.zarr", value_offset=5.0)  # corrupt cloud copy

    with pytest.raises(CatalogError, match="does NOT match the catalog"):
        pull_dataset("demo", root=project, cloud_root=cloud)

    # the existing good local copy is untouched and still verifies
    assert zarr_fingerprint(store) == good_fingerprint
    assert verify_checksum("demo", root=project) is True
    # no staging leftovers behind
    assert not list((project / "data" / "raw").glob(".pull-staging-*"))


def test_pull_replaces_existing_local_copy_only_after_verification(project: Path, tmp_path: Path):
    """A verified pull replaces an existing (stale) local copy via the staging
    rename swap; a stale local copy must not survive a good cloud copy."""
    cloud = tmp_path / "cloud"
    store = make_zarr(project / "data" / "raw" / "demo.zarr")
    register_dataset("demo", local_path="data/raw/demo.zarr", root=project)
    push_dataset("demo", root=project, cloud_root=cloud)
    expected = zarr_fingerprint(store)

    make_zarr(store, value_offset=9.0)  # local copy becomes stale vs catalog
    assert verify_checksum("demo", root=project) is False

    pulled = pull_dataset("demo", root=project, cloud_root=cloud)
    assert pulled == store
    assert zarr_fingerprint(pulled) == expected
    assert verify_checksum("demo", root=project) is True
    assert not list((project / "data" / "raw").glob(".pull-staging-*"))


def test_sync_path_wraps_rsync_failure_into_catalog_error(project: Path, monkeypatch):
    """Review F5: an rsync failure surfaces as a clean, actionable CatalogError
    (exit code + rsync stderr + hint), not a raw CalledProcessError."""
    import subprocess as sp

    import wfe.catalog_sync as cs

    src = project / "a.txt"
    src.write_bytes(b"hello")

    def fake_run(argv, **kwargs):
        raise sp.CalledProcessError(
            23, argv, output="", stderr="rsync: write failed: No space left on device"
        )

    monkeypatch.setattr(cs.subprocess, "run", fake_run)
    monkeypatch.setattr(cs.shutil, "which", lambda cmd: "/usr/bin/rsync" if cmd == "rsync" else None)

    with pytest.raises(CatalogError) as excinfo:
        sync_path(src, project / "out" / "a.txt")
    msg = str(excinfo.value)
    assert "rsync failed" in msg
    assert "exit 23" in msg
    assert "No space left on device" in msg
    # the source is untouched and no partial destination was left behind
    assert src.read_bytes() == b"hello"


def test_gs_cloud_path_is_rejected(project: Path, tmp_path: Path):
    store = make_zarr(project / "data" / "raw" / "demo.zarr")
    register_dataset(
        "demo",
        local_path="data/raw/demo.zarr",
        root=project,
        cloud_path="gs://some-bucket/wfe/raw/demo.zarr",
    )
    with pytest.raises(CatalogError, match="not enabled"):
        resolve_cloud_path("demo", root=project, cloud_root=tmp_path / "cloud")
    with pytest.raises(CatalogError, match="not enabled"):
        push_dataset("demo", root=project, cloud_root=tmp_path / "cloud")
    rows = status_report(root=project, cloud_root=tmp_path / "cloud")
    assert rows[0]["cloud_state"] == "remote-unsupported"
    assert rows[0]["cloud_path"] == "gs://some-bucket/wfe/raw/demo.zarr"


def test_local_cloud_path_override(project: Path, tmp_path: Path):
    """A local cloud_path in the entry wins over the --cloud-root mirror."""
    store = make_zarr(project / "data" / "raw" / "demo.zarr")
    register_dataset(
        "demo",
        local_path="data/raw/demo.zarr",
        root=project,
        cloud_path="my-cloud/demo.zarr",  # relative to the project root
    )
    dst = push_dataset("demo", root=project, cloud_root=tmp_path / "ignored")
    assert dst == project / "my-cloud" / "demo.zarr"
    assert zarr_fingerprint(dst) == zarr_fingerprint(store)


def test_status_reports_never_downloaded_and_missing(project: Path, tmp_path: Path):
    register_dataset("never", local_path="data/raw/never.zarr", root=project)
    store = make_zarr(project / "data" / "raw" / "gone.zarr")
    register_dataset("gone", local_path="data/raw/gone.zarr", root=project)
    shutil.rmtree(store)  # registered but locally deleted

    rows = {r["name"]: r for r in status_report(root=project, cloud_root=tmp_path / "cloud")}
    assert rows["never"]["local_state"] == "not-downloaded"
    assert rows["never"]["cloud_state"] == "missing"
    assert rows["gone"]["local_state"] == "missing"


# --------------------------------------------------------------------------- #
# CLI smoke test (read-only) + catalog file format                              #
# --------------------------------------------------------------------------- #


def test_cli_status_smoke_read_only():
    """The CLI runs against the real project root; status is read-only."""
    result = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "tools" / "catalog_sync.py"), "status"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "DATASET" in result.stdout or "no datasets" in result.stdout


def test_cli_rejects_unknown_dataset():
    result = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "tools" / "catalog_sync.py"), "push", "nope"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "unknown dataset" in result.stderr


def test_saved_catalog_has_header_and_schema_version(project: Path):
    register_dataset("f", local_path="data/raw/f.nc", root=project)
    text = catalog_of(project).read_text(encoding="utf-8")
    assert text.startswith("# data/catalog.yaml — Git-tracked data catalog")
    assert "schema_version: 1" in text
    assert "datasets:" in text
    # round-trip: load what was saved
    assert list_datasets(root=project) == ["f"]


# --------------------------------------------------------------------------- #
# Hardened inside-root guard (review follow-up on T-006)                        #
# --------------------------------------------------------------------------- #


def test_register_rejects_relative_parent_escape(project: Path, tmp_path: Path):
    """A relative '../' path must NOT bypass the outside-root guard (it used to)."""
    outside = tmp_path / "elsewhere" / "data.nc"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(b"x")
    with pytest.raises(CatalogError, match="outside the project root"):
        register_dataset("bad", local_path="../elsewhere/data.nc", root=project)


def test_register_rejects_nested_relative_escape(project: Path):
    with pytest.raises(CatalogError, match="outside the project root"):
        register_dataset("bad", local_path="data/../../outside.nc", root=project)
    with pytest.raises(CatalogError, match="outside the project root"):
        register_dataset("bad", local_path="./../outside.nc", root=project)


def test_register_rejects_symlink_escape(project: Path, tmp_path: Path):
    """A symlink inside the root pointing outside must be caught by resolving."""
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "data.nc").write_bytes(b"x")
    link = project / "data" / "link.nc"
    link.parent.mkdir(parents=True)
    link.symlink_to(outside / "data.nc")
    with pytest.raises(CatalogError, match="outside the project root"):
        register_dataset("bad", local_path="data/link.nc", root=project)


def test_register_relative_inside_root_still_works(project: Path):
    """The hardened guard must not reject legitimate repo-relative paths."""
    data = project / "data" / "raw" / "file.nc"
    data.parent.mkdir(parents=True)
    data.write_bytes(b"bytes")
    entry = register_dataset("f", local_path="data/raw/file.nc", root=project)
    assert entry["local_path"] == "data/raw/file.nc"
    entry2 = register_dataset("g", local_path="./data/raw/../raw/file.nc", root=project)
    assert entry2["local_path"] == "data/raw/file.nc"  # normalized through resolve()


# --------------------------------------------------------------------------- #
# External read-only references (outside-root holdings, T-006)                  #
# --------------------------------------------------------------------------- #


def test_register_external_dataset_read_only_reference(project: Path, tmp_path: Path):
    """Outside-root holdings are registered read-only, with NO local_path."""
    outside = tmp_path / "sibling" / "holding"
    outside.mkdir(parents=True)
    (outside / "a.nc").write_bytes(b"aaa")
    (outside / "b.nc").write_bytes(b"bbb")
    rel = os.path.relpath(outside, project)
    entry = register_external_dataset("ext_holdings", source_path=rel, root=project,
                                      description="read-only sibling holding")
    assert entry["read_only"] is True
    assert "local_path" not in entry and "cloud_path" not in entry  # no write semantics
    assert entry["hash_method"] == "directory"
    assert entry["sha256"] == compute_fingerprint(outside).sha256
    assert verify_external_checksum("ext_holdings", root=project)
    assert external_source_path(entry, root=project) == outside.resolve()
    # external entries are invisible to the regular dataset operations
    assert "ext_holdings" in list_external_datasets(root=project)
    assert "ext_holdings" not in list_datasets(root=project)
    with pytest.raises(CatalogError):
        get_entry("ext_holdings", root=project)
    # idempotent: no rewrite when nothing changed
    before = catalog_of(project).read_bytes()
    register_external_dataset("ext_holdings", source_path=rel, root=project,
                              description="read-only sibling holding")
    assert catalog_of(project).read_bytes() == before


def test_register_external_refuses_inside_root(project: Path):
    """Project-internal data must go through register_dataset, not external."""
    data = project / "data" / "raw" / "file.nc"
    data.parent.mkdir(parents=True)
    data.write_bytes(b"bytes")
    with pytest.raises(CatalogError, match="INSIDE the project root"):
        register_external_dataset("bad", source_path="data/raw/file.nc", root=project)
    with pytest.raises(CatalogError, match="INSIDE the project root"):
        register_external_dataset("bad", source_path=data, root=project)


def test_external_checksum_detects_change(project: Path, tmp_path: Path):
    outside = tmp_path / "sibling"
    outside.mkdir()
    target = outside / "a.nc"
    target.write_bytes(b"v1")
    register_external_dataset("ext", source_path=os.path.relpath(outside, project), root=project)
    assert verify_external_checksum("ext", root=project)
    target.write_bytes(b"v2-changed")
    assert not verify_external_checksum("ext", root=project)


def test_external_unknown_name_raises(project: Path):
    with pytest.raises(CatalogError, match="unknown external dataset"):
        get_external_entry("nope", root=project)
    assert list_external_datasets(root=project) == []


def test_catalog_roundtrip_with_external_section(project: Path, tmp_path: Path):
    """load/save preserves the external_datasets section; invalid shape raises."""
    outside = tmp_path / "sibling"
    outside.mkdir()
    (outside / "a.nc").write_bytes(b"x")
    register_external_dataset("ext", source_path=os.path.relpath(outside, project), root=project)
    loaded = load_catalog(root=project)
    assert "ext" in loaded["external_datasets"]
    # invalid shape (list instead of mapping) must raise CatalogError, not parse silently
    catalog_of(project).write_text("schema_version: 1\ndatasets: {}\nexternal_datasets: []\n")
    with pytest.raises(CatalogError, match="external_datasets"):
        load_catalog(root=project)


# --------------------------------------------------------------------------- #
# External references via logical keys (external://<key> + local config, T-011) #
# --------------------------------------------------------------------------- #


def _write_local_config(root: Path, mapping: dict[str, Path]) -> Path:
    """Write a gitignored-style local external-paths config into a fake root."""
    config = root / "wfe" / "external_paths.local.yaml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        "\n".join(f"{k}: {v}" for k, v in mapping.items()) + "\n", encoding="utf-8"
    )
    return config


def test_external_scheme_resolves_via_local_config(project: Path, tmp_path: Path):
    """external://<key> sources resolve through the gitignored local config;
    the tracked catalog stores only the logical key, never the real path."""
    outside = tmp_path / "sibling" / "holding"
    outside.mkdir(parents=True)
    (outside / "a.nc").write_bytes(b"aaa")
    _write_local_config(project, {"my_holding": outside})
    entry = register_external_dataset(
        "ext", source_path="external://my_holding", root=project,
        description="read-only external holding via logical key",
    )
    assert entry["source"] == "external://my_holding"
    assert str(outside) not in catalog_of(project).read_text(encoding="utf-8")
    assert entry["read_only"] is True
    assert "local_path" not in entry
    assert external_source_path(entry, root=project) == outside.resolve()
    assert verify_external_checksum("ext", root=project)
    # fingerprint matches a direct path registration of the same holding
    assert entry["sha256"] == compute_fingerprint(outside).sha256


def test_external_scheme_missing_config_or_key_raises_loudly(project: Path, tmp_path: Path):
    """No silent fallback: missing local config or missing key -> CatalogError."""
    outside = tmp_path / "sibling"
    outside.mkdir()
    (outside / "a.nc").write_bytes(b"x")
    # no local config at all
    with pytest.raises(CatalogError, match="external-paths config missing"):
        register_external_dataset("ext", source_path="external://nope", root=project)
    # config present, key missing
    _write_local_config(project, {"other_key": outside})
    with pytest.raises(CatalogError, match="not found"):
        register_external_dataset("ext", source_path="external://nope", root=project)
    with pytest.raises(CatalogError, match="not found"):
        external_source_path({"source": "external://nope"}, root=project)


def test_external_scheme_refuses_inside_root(project: Path):
    """A logical key pointing INSIDE the project root is refused (loud)."""
    data = project / "data" / "raw" / "file.nc"
    data.parent.mkdir(parents=True)
    data.write_bytes(b"bytes")
    _write_local_config(project, {"inside_key": data})
    with pytest.raises(CatalogError, match="INSIDE the project root"):
        register_external_dataset("bad", source_path="external://inside_key", root=project)
