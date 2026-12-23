"""Pre-flight transfer-size planning for partial Zarr reads (ticket T-004).

The T-004 strict rule (user, 2026-12-23): *if any download would exceed the
~10 GB total envelope or take too long, STOP and report instead of working
around it.* This module makes the size half of that rule mechanical: before
any data bytes are transferred, the download stage lists the remote Zarr
chunk objects (**metadata only**), computes the EXACT planned transfer size
of every planned subset, and aborts loudly with
:class:`BudgetExceededError` when the total exceeds the budget.

Why exact planning is necessary (measured 2026-12-23 on gs://weatherbench2):
the WB2 stores chunk across the **full global spatial grid** —
``ifs_ens`` member ``2m_temperature`` chunks ``[1, 50, 8, 240, 121]``
(1 init × 50 members × 8 leads × global 240×121) and ERA5 ``2m_temperature``
chunks ``[8, 240, 121]`` (8 time steps × global grid). A partial Zarr read
transfers every **intersecting chunk whole**, so a regional (europe box)
selection does NOT reduce transfer — only time / lead / member subsetting
does. Measured: 235.1 MB per IFS ENS init (all 61 leads × 50 members),
3.36 GB for the ERA5 1991–2020 6-hourly range (5,479 chunks), independent of
any intra-range time subsampling (8-step chunks touch every chunk of a
spanning selection).

Zarr v2 chunk keys are dot-separated chunk indices in dimension order, e.g.
``{time}.{number}.{lead_chunk}.{lon_chunk}.{lat_chunk}`` for the ifs_ens
member store and ``{time_chunk}.{lon_chunk}.{lat_chunk}`` for ERA5. The
planning functions raise loudly when a planned key is missing from the
listing — a changed remote layout fails the pre-flight instead of
transferring the wrong thing.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping


class BudgetExceededError(RuntimeError):
    """Planned transfer exceeds the budget — the T-004 strict-rule stop.

    Raised BEFORE any data bytes are transferred; the message carries the
    per-dataset numbers and the stop-and-report instruction.
    """


class RemoteLayoutError(RuntimeError):
    """Remote Zarr layout changed — the chunk-key planner's assumptions no
    longer hold (F4a hardening). Raised in the pre-flight, BEFORE any data
    transfer, so a remote re-chunking fails loudly instead of silently
    underestimating the planned transfer."""


def parse_chunk_listing(items: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """``{chunk key: size in bytes}`` from a ``fs.ls(..., detail=True)`` listing.

    Metadata entries (``.zarray``/``.zattrs``/``.zgroup``/``.zmetadata``) are
    skipped. Raises loudly when no chunk objects are found.
    """
    out: dict[str, int] = {}
    for it in items:
        name = str(it["name"]).rsplit("/", 1)[-1]
        if name.startswith("."):
            continue
        out[name] = int(it["size"])
    if not out:
        raise ValueError("no chunk objects in the listing — wrong prefix or changed store layout?")
    return out


def list_chunk_sizes(fs: Any, store_url: str, variable: str) -> dict[str, int]:
    """Chunk-key -> compressed-size map for one variable of a remote Zarr store.

    Metadata-only operation (object listing, no data transfer).
    """
    prefix = store_url.rstrip("/") + "/" + variable
    return parse_chunk_listing(fs.ls(prefix, detail=True))


def member_chunk_key(time_index: int, lead_chunk: int, number_chunk: int = 0, lon_chunk: int = 0, lat_chunk: int = 0) -> str:
    """Zarr v2 chunk key of the ifs_ens member store (dims time, number,
    prediction_timedelta, longitude, latitude; chunks [1, 50, 8, 240, 121] —
    all members and the full global grid sit in ONE chunk per
    (init, lead-chunk))."""
    return f"{time_index}.{number_chunk}.{lead_chunk}.{lon_chunk}.{lat_chunk}"


def plan_member_transfer_bytes(
    chunk_sizes: Mapping[str, int], time_indices: Iterable[int], n_lead_chunks: int
) -> int:
    """Exact transfer bytes for reading whole inits (all 50 members, all leads)
    from the ifs_ens member store.

    Every (init, lead-chunk) key ``{time}.0.{lead_chunk}.0.0`` is transferred
    whole (global spatial chunk). Raises :class:`KeyError` listing missing
    keys — a changed remote layout fails loudly in the pre-flight.
    """
    total = 0
    missing: list[str] = []
    for ti in time_indices:
        for lc in range(n_lead_chunks):
            key = member_chunk_key(int(ti), lc)
            if key in chunk_sizes:
                total += chunk_sizes[key]
            else:
                missing.append(key)
    if missing:
        raise KeyError(f"planned member chunks missing from the listing: {missing[:5]}{'...' if len(missing) > 5 else ''}")
    return total


def plan_timechunk_transfer_bytes(
    chunk_sizes: Mapping[str, int], step_start: int, step_end: int, chunk_steps: int
) -> int:
    """Exact transfer bytes for an ERA5-style time range ``[step_start, step_end]``
    (inclusive time-step indices).

    Chunks are ``{chunk_index}.0.0`` covering ``chunk_steps`` consecutive time
    steps; EVERY chunk intersecting the range is transferred whole — including
    chunks cut mid-way by the range edges. Raises :class:`KeyError` on missing
    keys.
    """
    if step_end < step_start:
        raise ValueError(f"empty time range: step_start {step_start} > step_end {step_end}")
    if chunk_steps < 1:
        raise ValueError(f"chunk_steps must be >= 1, got {chunk_steps}")
    c0 = step_start // chunk_steps
    c1 = step_end // chunk_steps
    total = 0
    missing: list[str] = []
    for c in range(c0, c1 + 1):
        key = f"{c}.0.0"
        if key in chunk_sizes:
            total += chunk_sizes[key]
        else:
            missing.append(key)
    if missing:
        raise KeyError(f"planned time chunks missing from the listing: {missing[:5]}{'...' if len(missing) > 5 else ''}")
    return total


def n_chunk_blocks(n_items: int, chunk_size: int) -> int:
    """Number of chunk blocks covering ``n_items`` items of chunk size
    ``chunk_size`` (ceil division)."""
    if chunk_size < 1:
        raise ValueError(f"chunk_size must be >= 1, got {chunk_size}")
    return math.ceil(n_items / chunk_size)


def assert_chunk_geometry(
    zarray: Mapping[str, Any],
    zattrs: Mapping[str, Any],
    *,
    expected_dims: Iterable[str],
    single_chunk_dims: Iterable[str] = (),
    unit_chunk_dims: Iterable[str] = (),
    label: str = "remote store",
) -> None:
    """Fail loudly unless the remote Zarr layout matches what the chunk-key
    planner assumes (F4a hardening, T-004 follow-up).

    The planners (:func:`plan_member_transfer_bytes`,
    :func:`plan_timechunk_transfer_bytes`) build chunk keys of the form
    ``{i0}.{i1}....`` with index 0 for every dim that is stored as a single
    chunk, and one key per init for the member store (time chunk = 1). If the
    remote store is re-chunked (e.g. members split into two chunks, or the
    time dim chunked > 1), those keys would silently miss chunks and
    UNDERESTIMATE the transfer — so the pre-flight asserts the full geometry
    in ALL dims first:

    - ``expected_dims``: exact ``_ARRAY_DIMENSIONS`` order from ``.zattrs``;
    - ``single_chunk_dims``: dims that must be stored as ONE chunk
      (chunk size == dim size) — the key format assumes index 0 for them
      (member store: number, longitude, latitude; ERA5: longitude, latitude);
    - ``unit_chunk_dims``: dims whose chunk size must be exactly 1 (member
      store: time — one init per chunk).

    Raises :class:`RemoteLayoutError` with the offending dim on any mismatch —
    the pre-flight stops and a re-plan is required instead of transferring the
    wrong amount.
    """
    expected_dims = tuple(expected_dims)
    dims = tuple(zattrs.get("_ARRAY_DIMENSIONS") or ())
    if dims != expected_dims:
        raise RemoteLayoutError(
            f"{label}: dimension order {dims} != expected {expected_dims} — the chunk-key "
            "format assumes this order; remote layout changed, re-plan required"
        )
    for d in tuple(single_chunk_dims) + tuple(unit_chunk_dims):
        if d not in dims:
            raise RemoteLayoutError(f"{label}: dim {d!r} not present in {dims} — layout changed, re-plan required")
    try:
        shape = tuple(int(s) for s in zarray["shape"])
        chunks = tuple(int(c) for c in zarray["chunks"])
    except (KeyError, TypeError, ValueError) as e:
        raise RemoteLayoutError(f"{label}: unreadable .zarray shape/chunks: {e}") from e
    if len(shape) != len(dims) or len(chunks) != len(dims):
        raise RemoteLayoutError(
            f"{label}: shape/chunks length {len(shape)}/{len(chunks)} != ndim {len(dims)} — layout changed"
        )
    for d in tuple(single_chunk_dims):
        i = dims.index(d)
        if chunks[i] != shape[i]:
            raise RemoteLayoutError(
                f"{label}: dim {d!r} chunk size {chunks[i]} != dim size {shape[i]} (not single-chunk) — "
                "the planner assumed key index 0 for this dim; remote re-chunking detected, re-plan required"
            )
    for d in tuple(unit_chunk_dims):
        i = dims.index(d)
        if chunks[i] != 1:
            raise RemoteLayoutError(
                f"{label}: dim {d!r} chunk size {chunks[i]} != 1 — the planner assumed one init per chunk; "
                "remote re-chunking detected, re-plan required"
            )


def check_transfer_budget(plans: Mapping[str, int], budget_bytes: int) -> int:
    """Validate the planned total against the budget.

    Returns the planned total in bytes when within budget. Raises
    :class:`BudgetExceededError` — loudly, with the per-dataset numbers and
    the stop-and-report instruction — when the total exceeds ``budget_bytes``.
    This is the mechanical form of the T-004 strict rule; it fires BEFORE any
    data bytes are transferred.
    """
    total = sum(plans.values())
    if total > budget_bytes:
        lines = "\n".join(f"  {name}: {b / 1e9:.3f} GB" for name, b in sorted(plans.items()))
        raise BudgetExceededError(
            f"planned transfer total {total / 1e9:.3f} GB exceeds the budget "
            f"{budget_bytes / 1e9:.3f} GB.\nPer dataset:\n{lines}\n"
            "STOP (T-004 strict rule, user 2026-12-23): report to the Chief "
            "Architect instead of working around the envelope; subset further "
            "only after reporting. No data bytes were transferred."
        )
    return total
