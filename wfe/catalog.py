"""Data catalog helpers (ticket T-002) — implements ADR-002 / ADR-003.

``data/catalog.yaml`` (Git-tracked) is the single source of truth for "what
data do we have": it maps logical dataset names -> repo-relative paths ->
SHA256 fingerprints. DVC stages depend on the catalog entry, never on the
data itself (``cache: false``); a changed fingerprint changes the catalog
file, which re-triggers downstream stages (ADR-003 change-detection flow).
Data files stay normal files at readable paths — standalone-usable, never
locked into a tool wrapper (ADR-002).

Fingerprint decision (resolves the ADR-003 "Open detail", as delegated by
T-002 — simplest correct approach, documented here and in the book):

- **Single file**: plain SHA256 over the file bytes (streamed).
- **Directory (Zarr store or plain directory)**: *manifest fingerprint* —
  SHA256 over the sorted list of ``"<relpath>  <file-sha256>"`` lines of
  **every** file in the tree (Zarr chunks **and** metadata files such as
  ``.zgroup`` / ``.zattrs`` / ``.zarray`` / ``.zmetadata``).

Why the manifest approach: it is deterministic (sorted), sensitive to
content changes, additions, deletions **and** renames (relative paths are
part of the hash), and insensitive to mtimes/permissions — so rsync/copy
preserves fingerprints. Including the metadata files is deliberate: a
metadata edit changes the fingerprint (conservative, fails loudly) instead
of passing silently. A plain "hash of concatenated chunk bytes" was rejected
because it loses path information (a renamed chunk would hash identically).

All locations are repo-relative and resolved against the project root
(:class:`wfe.paths.ProjPaths`); tests override ``root`` / ``catalog_path``
with temporary directories. No absolute paths are stored in the catalog, so
a fresh checkout on another machine resolves the same locations.
"""

from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

from wfe.paths import ExternalPathsError, ProjPaths, external_path

SCHEMA_VERSION = 1

# Repo-relative default locations. They mirror the ProjPaths properties
# (catalog_path / cloud_mirror_path / latest_pointer_path) for the real
# project root; tests override root/catalog_path with temporary directories.
CATALOG_RELPATH = Path("data") / "catalog.yaml"
CLOUD_MIRROR_RELPATH = Path("data") / "cloud"
LATEST_POINTER_RELPATH = Path("data") / "raw" / ".latest"

# Written on top of the YAML on every save (PyYAML does not preserve
# comments, so the schema documentation lives here and is re-emitted).
CATALOG_HEADER = """\
# data/catalog.yaml — Git-tracked data catalog (ADR-002 / ADR-003, schema v{version}).
# Single source of truth for "what data do we have": logical name -> repo-relative
# path -> SHA256 fingerprint. DVC stages depend on THIS file, never on the data
# (cache: false); a changed fingerprint re-triggers downstream stages.
#
# Per-dataset fields:
#   description      free text
#   source           origin (gs://weatherbench2/..., synthetic://, local path)
#   local_path       repo-relative path of the local data (file or Zarr store)
#   cloud_path       optional cloud copy location. Unset = mirror of local_path
#                    under the catalog_sync.py --cloud-root stand-in (default
#                    data/cloud/). gs:// values are documented but NOT synced in
#                    T-002 (real cloud uploads need user approval).
#   sha256           file SHA256, or — for directories/Zarr stores — the manifest
#                    fingerprint: SHA256 over the sorted "<relpath>  <file-sha256>"
#                    lines of ALL files in the tree (chunks + metadata)
#   hash_method      "file" | "directory" — how sha256 was computed
#   size_bytes       file size, or sum of all file sizes for directories
#   downloaded       ISO date the fingerprint was last computed (null = never)
#   download_script  stage script that (re)produces the local data
#   variants         optional named subsets (own local_path/sha256/parent)
#
# external_datasets  optional second mapping: READ-ONLY references to holdings
#                    OUTSIDE the project root (sibling projects). Fields:
#                      description, source (external://<key> — the logical key
#                      resolves to the real absolute path via the GITIGNORED
#                      local config wfe/external_paths.local.yaml, see
#                      wfe/external_paths.example.yaml; plain relative path
#                      forms resolve against the project root at read time),
#                      sha256, hash_method, size_bytes, fingerprinted (ISO date),
#                      read_only: true. Deliberately NO local_path/cloud_path:
#                      no sync/pull/resolve operation can write to them, so the
#                      inside-root guard for local_path does not apply here.
#                    Register via register_external_dataset(); verify via
#                    verify_external_checksum(). Missing local config or key
#                    fails LOUDLY (CatalogError), never silently.
#
# Guard: local_path values are RESOLVED before the inside-root check — absolute
# paths, relative '..' escapes and symlink escapes all raise (writes must stay
# inside the project folder).
#
# This header is rewritten by wfe/catalog.py on every save. Edit entries via the
# helpers (register_dataset / refresh_checksum / register_external_dataset) or by
# hand; keep field names stable.
"""

# Entry field order for stable, readable Git diffs (ADR-003 schema + hash_method).
ENTRY_FIELD_ORDER = (
    "description",
    "source",
    "local_path",
    "cloud_path",
    "sha256",
    "hash_method",
    "size_bytes",
    "downloaded",
    "download_script",
    "variants",
)

# Field order for READ-ONLY external references (outside-root holdings; see
# register_external_dataset). Deliberately NO local_path/cloud_path: no
# sync/pull/resolve operation can write to an external entry.
EXTERNAL_FIELD_ORDER = (
    "description",
    "source",
    "sha256",
    "hash_method",
    "size_bytes",
    "fingerprinted",
    "read_only",
)

_CHUNK = 1024 * 1024


class CatalogError(Exception):
    """Unknown dataset, missing data, checksum mismatch or invalid catalog —
    always raised with a hint how to fix the situation."""


@dataclass(frozen=True)
class Fingerprint:
    """Content hash of a dataset path plus how it was computed."""

    sha256: str
    method: str  # "file" | "directory"
    size_bytes: int


# --------------------------------------------------------------------------- #
# Location resolution                                                           #
# --------------------------------------------------------------------------- #


def resolve_root(root: str | Path | None = None) -> Path:
    """Project root: explicit ``root`` or :class:`ProjPaths` default."""
    return Path(root) if root is not None else ProjPaths().project_path


def catalog_file(root: str | Path | None = None, catalog_path: str | Path | None = None) -> Path:
    """Catalog file location (default: ``<root>/data/catalog.yaml``)."""
    if catalog_path is not None:
        return Path(catalog_path)
    return resolve_root(root) / CATALOG_RELPATH


def cloud_root_dir(root: str | Path | None = None, cloud_root: str | Path | None = None) -> Path:
    """Cloud stand-in root (default: ``<root>/data/cloud``; relative explicit
    values resolve against the root)."""
    if cloud_root is not None:
        c = Path(cloud_root)
        return c if c.is_absolute() else resolve_root(root) / c
    return resolve_root(root) / CLOUD_MIRROR_RELPATH


def entry_local_path(entry: dict, root: str | Path | None = None) -> Path:
    """Absolute local path of a catalog entry (relative local_path resolves
    against the root)."""
    p = Path(entry["local_path"])
    return p if p.is_absolute() else resolve_root(root) / p


# --------------------------------------------------------------------------- #
# Fingerprinting                                                                #
# --------------------------------------------------------------------------- #


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(_CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def _hash_directory(directory: Path) -> Fingerprint:
    """Manifest fingerprint over all files (see module docstring)."""
    files = sorted(
        (p for p in directory.rglob("*") if p.is_file()),
        key=lambda p: p.relative_to(directory).as_posix(),
    )
    lines = []
    total = 0
    for p in files:
        rel = p.relative_to(directory).as_posix()
        lines.append(f"{rel}  {_hash_file(p)}\n")
        total += p.stat().st_size
    manifest = "".join(lines)
    return Fingerprint(
        hashlib.sha256(manifest.encode("utf-8")).hexdigest(), "directory", total
    )


def compute_fingerprint(path: str | Path) -> Fingerprint:
    """Fingerprint of a file (plain SHA256) or directory (manifest fingerprint)."""
    p = Path(path)
    if not p.exists():
        raise CatalogError(f"cannot fingerprint missing path: {p}")
    if p.is_dir():
        return _hash_directory(p)
    return Fingerprint(_hash_file(p), "file", p.stat().st_size)


def zarr_fingerprint(store_path: str | Path) -> str:
    """Fingerprint of a Zarr v2 store (directory).

    Identical to :func:`compute_fingerprint` on the store directory; validates
    first that the path really is a Zarr store (``.zgroup`` or ``.zmetadata``
    present). Covers chunks **and** metadata files — see module docstring.
    """
    store = Path(store_path)
    if not store.is_dir() or not (
        (store / ".zgroup").exists() or (store / ".zmetadata").exists()
    ):
        raise CatalogError(f"not a Zarr v2 store (no .zgroup/.zmetadata): {store}")
    return _hash_directory(store).sha256


# --------------------------------------------------------------------------- #
# Catalog file load / save                                                      #
# --------------------------------------------------------------------------- #


def _empty_catalog() -> dict:
    return {"schema_version": SCHEMA_VERSION, "datasets": {}}


def load_catalog(*, root: str | Path | None = None, catalog_path: str | Path | None = None) -> dict:
    """Load the catalog; returns an empty skeleton when the file does not exist."""
    path = catalog_file(root, catalog_path)
    if not path.exists():
        return _empty_catalog()
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data is None:
        return _empty_catalog()
    if not isinstance(data, dict) or not isinstance(data.get("datasets"), dict):
        raise CatalogError(
            f"invalid catalog file {path}: expected a mapping with a 'datasets' mapping"
        )
    if "external_datasets" in data and not isinstance(data["external_datasets"], dict):
        raise CatalogError(
            f"invalid catalog file {path}: 'external_datasets' must be a mapping when present"
        )
    data.setdefault("schema_version", SCHEMA_VERSION)
    return data


def save_catalog(catalog: dict, *, root: str | Path | None = None, catalog_path: str | Path | None = None) -> Path:
    """Write the catalog with the documented header (rewritten on every save)."""
    path = catalog_file(root, catalog_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump(catalog, sort_keys=False, allow_unicode=True, default_flow_style=False)
    header = CATALOG_HEADER.replace("{version}", str(catalog.get("schema_version", SCHEMA_VERSION)))
    path.write_text(header + body, encoding="utf-8")
    return path


# --------------------------------------------------------------------------- #
# Entry access                                                                  #
# --------------------------------------------------------------------------- #


def list_datasets(*, root: str | Path | None = None, catalog_path: str | Path | None = None) -> list[str]:
    """Sorted names of all registered datasets."""
    return sorted(load_catalog(root=root, catalog_path=catalog_path)["datasets"])


def get_entry(name: str, *, root: str | Path | None = None, catalog_path: str | Path | None = None) -> dict:
    """The catalog entry for ``name`` (a copy); raises for unknown names."""
    datasets = load_catalog(root=root, catalog_path=catalog_path)["datasets"]
    if name not in datasets:
        raise CatalogError(
            f"unknown dataset {name!r} — registered: {sorted(datasets) or '(none)'}. "
            "Register it with wfe.catalog.register_dataset()."
        )
    return copy.deepcopy(datasets[name])


def get_path(name: str, *, root: str | Path | None = None, catalog_path: str | Path | None = None) -> Path:
    """Absolute local path of a dataset from its catalog entry.

    No existence/checksum check — use :func:`resolve` for a verified path.
    """
    return entry_local_path(get_entry(name, root=root, catalog_path=catalog_path), root)


def _stored_local_path(local_path: str | Path, root: Path) -> str:
    """Normalize a local_path to the repo-relative form stored in the catalog.

    Hardened guard (review follow-up on T-006): the candidate path is RESOLVED
    before the inside-root check, so absolute paths, relative ``..`` escapes
    and symlink escapes are all caught — a relative ``../`` path must not
    bypass the guard. Writes must stay inside the project folder
    (project.yaml guardrails), so anything resolving outside the root raises.
    Read-only references to outside-root holdings belong in the catalog's
    ``external_datasets`` section (:func:`register_external_dataset`), which
    has no ``local_path`` and therefore no write/sync semantics.
    """
    p = Path(local_path)
    root_resolved = Path(root).resolve()
    candidate = (p if p.is_absolute() else root_resolved / p).resolve()
    try:
        return candidate.relative_to(root_resolved).as_posix()
    except ValueError:
        raise CatalogError(
            f"local_path {local_path!r} resolves to {candidate}, outside the project root "
            f"{root_resolved} — catalog local_path values must stay inside the project "
            "(writes must stay inside the project folder; relative '..' escapes and "
            "symlink escapes are rejected too). For read-only references to outside-root "
            "holdings use register_external_dataset() (external_datasets section)."
        ) from None


def _ordered_entry(entry: dict) -> dict:
    """Re-order entry fields per ENTRY_FIELD_ORDER (stable Git diffs)."""
    ordered = {k: entry[k] for k in ENTRY_FIELD_ORDER if k in entry}
    for k, v in entry.items():  # keep unknown/future fields at the end
        if k not in ordered:
            ordered[k] = v
    return ordered


# --------------------------------------------------------------------------- #
# Register / verify / refresh / resolve                                         #
# --------------------------------------------------------------------------- #


def register_dataset(
    name: str,
    *,
    local_path: str | Path,
    root: str | Path | None = None,
    catalog_path: str | Path | None = None,
    source: str | None = None,
    description: str | None = None,
    cloud_path: str | None = None,
    download_script: str | None = None,
) -> dict:
    """Create or update the catalog entry for ``name``.

    When data exists at ``local_path``, the entry records the current on-disk
    fingerprint (``sha256`` / ``hash_method`` / ``size_bytes`` / ``downloaded``).
    The catalog file is rewritten **only when the entry actually changed** — an
    unchanged fingerprint leaves the file untouched so DVC sees no dependency
    change (ADR-003). Fields passed as ``None`` keep their existing values.

    ``local_path`` must be repo-relative (absolute paths inside the root are
    converted; paths outside the root are rejected).

    Returns a copy of the entry.
    """
    root = resolve_root(root)
    path = catalog_file(root, catalog_path)
    catalog = load_catalog(root=root, catalog_path=path)
    datasets = catalog["datasets"]
    existing = datasets.get(name, {})
    entry = copy.deepcopy(existing)

    rel = _stored_local_path(local_path, root)
    if entry.get("local_path") != rel:
        entry["local_path"] = rel
    for key, value in (
        ("description", description),
        ("source", source),
        ("cloud_path", cloud_path),
        ("download_script", download_script),
    ):
        if value is not None and entry.get(key) != value:
            entry[key] = value

    data_path = entry_local_path(entry, root)
    if data_path.exists():
        fp = compute_fingerprint(data_path)
        if (entry.get("sha256"), entry.get("hash_method"), entry.get("size_bytes")) != (
            fp.sha256,
            fp.method,
            fp.size_bytes,
        ):
            entry["sha256"] = fp.sha256
            entry["hash_method"] = fp.method
            entry["size_bytes"] = fp.size_bytes
            entry["downloaded"] = datetime.now(timezone.utc).date().isoformat()
    else:
        for key in ("sha256", "hash_method", "size_bytes", "downloaded"):
            entry.setdefault(key, None)

    ordered = _ordered_entry(entry)
    if ordered != existing:
        datasets[name] = ordered
        save_catalog(catalog, root=root, catalog_path=path)
    return copy.deepcopy(ordered)


def verify_checksum(name: str, *, root: str | Path | None = None, catalog_path: str | Path | None = None) -> bool:
    """True when the local data exists and its current fingerprint matches the
    catalog entry. False when the data is missing, was never downloaded (no
    ``sha256`` in the entry), or the fingerprint differs."""
    entry = get_entry(name, root=root, catalog_path=catalog_path)
    expected = entry.get("sha256")
    if not expected:
        return False
    data_path = entry_local_path(entry, root)
    if not data_path.exists():
        return False
    fp = compute_fingerprint(data_path)
    if entry.get("hash_method") and fp.method != entry["hash_method"]:
        return False
    return fp.sha256 == expected


def refresh_checksum(name: str, *, root: str | Path | None = None, catalog_path: str | Path | None = None) -> bool:
    """Recompute the fingerprint of a registered dataset from disk and update
    the catalog entry **only if it changed** (ADR-003 download-stage steps
    4–5). Returns True when the catalog file was updated."""
    root = resolve_root(root)
    path = catalog_file(root, catalog_path)
    catalog = load_catalog(root=root, catalog_path=path)
    if name not in catalog["datasets"]:
        raise CatalogError(
            f"unknown dataset {name!r} — register it first with register_dataset()"
        )
    entry = catalog["datasets"][name]
    data_path = entry_local_path(entry, root)
    if not data_path.exists():
        raise CatalogError(f"cannot refresh {name!r}: local data missing at {data_path}")
    fp = compute_fingerprint(data_path)
    if (entry.get("sha256"), entry.get("hash_method"), entry.get("size_bytes")) == (
        fp.sha256,
        fp.method,
        fp.size_bytes,
    ):
        return False
    entry["sha256"] = fp.sha256
    entry["hash_method"] = fp.method
    entry["size_bytes"] = fp.size_bytes
    entry["downloaded"] = datetime.now(timezone.utc).date().isoformat()
    catalog["datasets"][name] = _ordered_entry(entry)
    save_catalog(catalog, root=root, catalog_path=path)
    return True


def resolve(
    name: str,
    *,
    root: str | Path | None = None,
    catalog_path: str | Path | None = None,
    verify: bool = True,
    write_pointer: bool = True,
) -> Path:
    """Resolve a dataset to its verified local path for reading.

    Raises :class:`CatalogError` with a fix-hint when the data is missing
    locally (run ``tools/catalog_sync.py pull <name>``) or fails verification
    against the catalog. With ``write_pointer=True`` (default) writes
    ``data/raw/.latest/<name>.path`` containing the resolved path
    (ADR-003 download-stage step 7).
    """
    root = resolve_root(root)
    entry = get_entry(name, root=root, catalog_path=catalog_path)
    data_path = entry_local_path(entry, root)
    if not data_path.exists():
        cloud_hint = (
            f"cloud_path is set to {entry['cloud_path']!r}; "
            if entry.get("cloud_path")
            else ""
        )
        raise CatalogError(
            f"dataset {name!r} is not available locally at {data_path}. {cloud_hint}"
            f"run `uv run python tools/catalog_sync.py pull {name}` to restore it "
            "from the cloud copy, or re-run its download stage."
        )
    if verify and not verify_checksum(name, root=root, catalog_path=catalog_path):
        raise CatalogError(
            f"dataset {name!r} at {data_path} fails checksum verification against "
            "the catalog — re-run its download stage or `catalog_sync.py pull` "
            "to restore a matching copy."
        )
    if write_pointer:
        pointer_dir = root / LATEST_POINTER_RELPATH
        pointer_dir.mkdir(parents=True, exist_ok=True)
        (pointer_dir / f"{name}.path").write_text(str(data_path) + "\n", encoding="utf-8")
    return data_path


# --------------------------------------------------------------------------- #
# External read-only references (outside-root holdings, e.g. sibling projects) #
# --------------------------------------------------------------------------- #
#
# External entries live in the catalog's top-level 'external_datasets' mapping
# and deliberately have NO local_path/cloud_path: no sync/pull/resolve operation
# iterates them (list_datasets/get_entry only see 'datasets'), so nothing can
# write outside the project root through them. The inside-root guard for
# local_path therefore does not apply here by design — this is the sanctioned
# way to catalog-reference read-only sibling holdings (T-006).


def _ordered_external_entry(entry: dict) -> dict:
    """Re-order an external entry per EXTERNAL_FIELD_ORDER (stable Git diffs)."""
    ordered = {k: entry[k] for k in EXTERNAL_FIELD_ORDER if k in entry}
    for k, v in entry.items():
        if k not in ordered:
            ordered[k] = v
    return ordered


def list_external_datasets(*, root: str | Path | None = None, catalog_path: str | Path | None = None) -> list[str]:
    """Sorted names of all registered external (read-only, outside-root) references."""
    catalog = load_catalog(root=root, catalog_path=catalog_path)
    return sorted(catalog.get("external_datasets", {}))


def get_external_entry(name: str, *, root: str | Path | None = None, catalog_path: str | Path | None = None) -> dict:
    """The external entry for ``name`` (a copy); raises for unknown names."""
    catalog = load_catalog(root=root, catalog_path=catalog_path)
    external = catalog.get("external_datasets", {})
    if name not in external:
        raise CatalogError(
            f"unknown external dataset {name!r} — registered external: "
            f"{sorted(external) or '(none)'}. Register it with register_external_dataset()."
        )
    return copy.deepcopy(external[name])


def external_source_path(entry: dict, *, root: str | Path | None = None) -> Path:
    """Absolute path of an external entry's source.

    ``external://<key>`` sources resolve to the real absolute path via the
    gitignored local config (:func:`wfe.paths.external_path`) — loud
    :class:`CatalogError` when the config or key is missing. Plain
    relative/absolute path sources resolve against the project root as
    before.
    """
    root = resolve_root(root)
    src = str(entry["source"])
    if src.startswith("external://"):
        key = src[len("external://"):]
        try:
            return external_path(key, root=root)
        except ExternalPathsError as e:
            raise CatalogError(str(e)) from e
    src_path = Path(src)
    return (src_path if src_path.is_absolute() else root / src_path).resolve()


def register_external_dataset(
    name: str,
    *,
    source_path: str | Path,
    root: str | Path | None = None,
    catalog_path: str | Path | None = None,
    description: str | None = None,
) -> dict:
    """Register a READ-ONLY reference to a holding OUTSIDE the project root.

    The source is fingerprinted read-only (file SHA256 / directory manifest) and
    stored in the catalog's 'external_datasets' section with ``read_only: true``
    and NO local_path — nothing can write to it through the catalog.

    Source forms:
    - ``external://<key>`` (recommended): the logical key resolves to the real
      absolute path via the GITIGNORED local config
      ``wfe/external_paths.local.yaml`` (:func:`wfe.paths.external_path`), so
      no local path is stored in the tracked catalog. Missing config or key
      fails loudly (CatalogError).
    - plain relative/absolute paths (e.g. '../sibling/data'): stored as given,
      relative forms resolve against the project root at read time.

    Refuses sources that resolve INSIDE the project root (those must be regular
    datasets via :func:`register_dataset`) — loud, no guessing. The catalog file
    is rewritten only when the entry actually changed (ADR-003 save-only-on-change).
    """
    root = resolve_root(root)
    path = catalog_file(root, catalog_path)
    catalog = load_catalog(root=root, catalog_path=path)
    source_str = str(source_path)
    if source_str.startswith("external://"):
        key = source_str[len("external://"):]
        try:
            resolved = external_path(key, root=root).resolve()
        except ExternalPathsError as e:
            raise CatalogError(str(e)) from e
    else:
        resolved = Path(source_str)
        resolved = (resolved if resolved.is_absolute() else root / resolved).resolve()
    if resolved.is_relative_to(root.resolve()):
        raise CatalogError(
            f"external source {source_path!r} resolves to {resolved}, INSIDE the project root "
            f"{root.resolve()} — project-internal data must be registered with "
            "register_dataset() (local_path), not as an external reference"
        )
    external = catalog.setdefault("external_datasets", {})
    existing = external.get(name, {})
    entry = copy.deepcopy(existing)
    entry["source"] = source_str
    if description is not None and entry.get("description") != description:
        entry["description"] = description
    entry["read_only"] = True
    if resolved.exists():
        fp = compute_fingerprint(resolved)
        if (entry.get("sha256"), entry.get("hash_method"), entry.get("size_bytes")) != (
            fp.sha256, fp.method, fp.size_bytes,
        ):
            entry["sha256"] = fp.sha256
            entry["hash_method"] = fp.method
            entry["size_bytes"] = fp.size_bytes
            entry["fingerprinted"] = datetime.now(timezone.utc).date().isoformat()
    else:
        for key in ("sha256", "hash_method", "size_bytes", "fingerprinted"):
            entry.setdefault(key, None)
    ordered = _ordered_external_entry(entry)
    if ordered != existing:
        external[name] = ordered
        save_catalog(catalog, root=root, catalog_path=path)
    return copy.deepcopy(ordered)


def verify_external_checksum(name: str, *, root: str | Path | None = None, catalog_path: str | Path | None = None) -> bool:
    """True when the external source exists and matches its stored fingerprint."""
    entry = get_external_entry(name, root=root, catalog_path=catalog_path)
    expected = entry.get("sha256")
    if not expected:
        return False
    src = external_source_path(entry, root=root)
    if not src.exists():
        return False
    fp = compute_fingerprint(src)
    if entry.get("hash_method") and fp.method != entry["hash_method"]:
        return False
    return fp.sha256 == expected
