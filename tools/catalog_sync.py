#!/usr/bin/env python3
"""Catalog cloud sync (ticket T-002) — push/pull/status against a local directory stand-in.

Usage (from the project root):
    uv run python tools/catalog_sync.py status [--cloud-root DIR]
    uv run python tools/catalog_sync.py push <dataset> [--cloud-root DIR]
    uv run python tools/catalog_sync.py pull <dataset> [--cloud-root DIR]

The "cloud" is a plain local directory (default: data/cloud/, gitignored) that
stands in for the future gs:// bucket — same folder structure, plain rsync
(ADR-002/ADR-003). Real cloud uploads need user approval and are out of scope
for T-002; datasets with a gs:// cloud_path are reported as remote-unsupported.

push verifies the local fingerprint against the catalog before uploading;
pull verifies the pulled data against the catalog afterwards. Sync is
additive (no --delete). The logic lives in wfe/catalog_sync.py.
"""

from __future__ import annotations

import argparse
import sys

from wfe.catalog import CatalogError
from wfe.catalog_sync import pull_dataset, push_dataset, status_report


def _print_status(rows: list[dict]) -> None:
    if not rows:
        print("no datasets registered in the catalog")
        return
    width = max(len(r["name"]) for r in rows)
    print(f"{'DATASET':<{width}}  {'LOCAL':<14} {'CLOUD':<20} CLOUD PATH")
    for r in rows:
        print(f"{r['name']:<{width}}  {r['local_state']:<14} {r['cloud_state']:<20} {r['cloud_path']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd, help_text in (
        ("status", "show local vs cloud state of all catalog datasets"),
        ("push", "copy local data to the cloud stand-in (verified against the catalog first)"),
        ("pull", "copy cloud data back to the local catalog path (verified afterwards)"),
    ):
        p = sub.add_parser(cmd, help=help_text)
        if cmd in ("push", "pull"):
            p.add_argument("dataset", help="catalog dataset name")
        p.add_argument(
            "--cloud-root",
            default=None,
            help="local directory standing in for the cloud bucket (default: data/cloud/)",
        )
    args = parser.parse_args(argv)

    try:
        if args.command == "status":
            _print_status(status_report(cloud_root=args.cloud_root))
        elif args.command == "push":
            dst = push_dataset(args.dataset, cloud_root=args.cloud_root)
            print(f"pushed {args.dataset!r} -> {dst}")
        elif args.command == "pull":
            path = pull_dataset(args.dataset, cloud_root=args.cloud_root)
            print(f"pulled {args.dataset!r} -> {path} (fingerprint verified against catalog)")
    except CatalogError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
