"""Download stage T-004: member-level IFS ENS + ERA5 subsets via partial Zarr reads, wired through the catalog.

Implements the ADR-003 download-stage logic for the three datasets of the
Brier use case (decision D-001: p10-quantile event + absolute-frost
sensitivity run — this ticket needs MEMBER-LEVEL data, not the ens-mean store):

| catalog name | source (anonymous gs://weatherbench2) | subset |
|---|---|---|
| ``wb2_ifs_ens_t2m_members_europe_2022m01`` | ``ifs_ens/2018-2022-240x121_...zarr`` (member store) | ``2m_temperature``, daily 00 UTC inits of the chosen 2022 subset period, all 61 leads (0..360 h), all 50 members, WB2 ``europe`` box |
| ``wb2_era5_t2m_europe_2022m01_truth`` | ``era5/1959-2023_01_10-6h-240x121_...zarr`` | ``2m_temperature`` over the valid-time range (first init .. last init + max lead), europe box |
| ``wb2_era5_t2m_europe_clim_1991_2020`` | same ERA5 store | ``2m_temperature`` 1991-01-01 00:00..2020-12-31 18:00 (WMO 1991–2020 window), europe box — input for the own p10 quantile climatology |

**Scope decisions (T-004):** region = WB2 ``europe`` box only
(``wfe/regions.py``); period = a subset of 2022 inits — the ticket proposal
was one winter month of daily 00 UTC inits (31 inits), **reduced to 20 inits
(2022-01-01..2022-01-20) by Chief Architect decision 2026-12-23 (Option A)**
because the proposal totals 10.667 GB together with the mandatory climatology
subset (> ~10 GB envelope, strict rule); trade-off 20 vs 31 inits of temporal
coverage, recorded here and in the catalog entry; quantile climatology window
= 1991–2020 (``CLIM_WINDOW``). All subsets are cut with
``wfe/regions.cut_box_subset``: WB2 SliceRegion semantics, longitudes
normalized to -180..180 (sorted, de-noised — L-001), latitude de-noised, and
the latitude weights attached (computed on the FULL grid, sliced to the box —
WB2 semantics; attached by position, never by coordinate alignment).

**Measured chunk geometry (2026-12-23) — why the pre-flight guard exists:**
both stores chunk across the FULL global spatial grid (member
``2m_temperature`` chunks ``[1, 50, 8, 240, 121]`` ≈ 30.7 MB compressed per
chunk; ERA5 ``[8, 240, 121]`` ≈ 0.61 MB). A partial Zarr read transfers every
intersecting chunk WHOLE, so the europe box does **not** reduce transfer —
only time/lead/member subsetting does. Measured: 235.1 MB per member init
(all 61 leads × 50 members), 3.36 GB for ERA5 1991–2020 6-hourly (5,479
chunks; intra-range time subsampling cannot reduce this — 8-step chunks
intersect every chunk of a spanning selection), ~15 MB truth.

**STRICT RULE (user, 2026-12-23), mechanical form:** before any data bytes
are transferred, this stage lists the remote chunk objects (metadata only),
computes the EXACT planned transfer per dataset (``wfe/transfer_plan.py``)
and aborts with ``BudgetExceededError`` when the total exceeds ``--max-gb``
(default 10.0 GB). On abort: STOP and report to the Chief Architect — no data
was transferred, no workaround applied. Subset further only after reporting
(change ``INIT_DATE_RANGE`` below).

Stage logic (ADR-003): 1. read/register the catalog entry; 2. skip when the
local data exists and its fingerprint matches the catalog (``--force``
bypasses); 3. else download the subset (partial Zarr read — only the needed
chunks are transferred; nothing is mirrored); 4./5. compute the fingerprint
and update ``data/catalog.yaml`` only when it changed; 6. cloud push stays
explicit (``tools/catalog_sync.py push``); 7. ``resolve()`` verifies and
writes ``data/raw/.latest/<name>.path``. Downloads go to a staging directory
next to the target and are moved into place only when complete (a crashed
download never corrupts a previous good copy).

Run: uv run python pipeline/01_download_t004_subsets.py [--force] [--dataset NAME] [--workers N] [--max-gb 10.0]
     (or: dvc repro download_t004_subsets)
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

import numpy as np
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
from wfe.regions import cut_box_subset
from wfe.transfer_plan import (
    assert_chunk_geometry,
    check_transfer_budget,
    list_chunk_sizes,
    n_chunk_blocks,
    plan_member_transfer_bytes,
    plan_timechunk_transfer_bytes,
)

paths = ProjPaths()

DOWNLOAD_SCRIPT = "pipeline/01_download_t004_subsets.py"

# --------------------------------------------------------------------------- #
# Scope decisions (T-004) — change only after reporting (strict rule)          #
# --------------------------------------------------------------------------- #

REGION = "europe"  # WB2 region box (wfe/regions.py PUBLIC_BOX_SLICES)
VARIABLE = "2m_temperature"

IFS_ENS_MEMBER_STORE = (
    "gs://weatherbench2/datasets/ifs_ens/"
    "2018-2022-240x121_equiangular_with_poles_conservative.zarr"
)
ERA5_STORE = (
    "gs://weatherbench2/datasets/era5/"
    "1959-2023_01_10-6h-240x121_equiangular_with_poles_conservative.zarr"
)

# Subset period (T-004 scope decision). Ticket proposal = one winter month of
# 2022, daily 00 UTC inits (31 inits) — that totals 10.667 GB with the
# mandatory climatology subset and EXCEEDS the ~10 GB envelope (strict rule).
# REDUCED to 20 inits (2022-01-01..2022-01-20) by Chief Architect decision
# 2026-12-23 (Option A, ~8.08 GB total, within envelope); trade-off 20 vs 31
# inits of temporal coverage, recorded here and in the catalog entry.
# The pre-flight guard aborts loudly if the planned total exceeds the budget.
INIT_DATE_RANGE = ("2022-01-01", "2022-01-20")  # inclusive dates
INIT_HOUR_UTC = 0

# Quantile climatology window (T-004 scope decision, WMO standard 1991–2020).
CLIM_WINDOW = ("1991-01-01 00:00", "2020-12-31 18:00")  # inclusive, 6-hourly store

# Strict transfer envelope (user rule 2026-12-23): total planned transfer of
# one stage run must not exceed this; the pre-flight guard enforces it.
TOTAL_TRANSFER_BUDGET_GB = 10.0

MEMBER_DATASET = "wb2_ifs_ens_t2m_members_europe_2022m01"
TRUTH_DATASET = "wb2_era5_t2m_europe_2022m01_truth"
CLIM_DATASET = "wb2_era5_t2m_europe_clim_1991_2020"

DATASETS: dict[str, dict] = {
    MEMBER_DATASET: {
        "kind": "member",
        "source": IFS_ENS_MEMBER_STORE,
        "local_path": paths.wb2_ifs_ens_members_europe_store,
        "description": (
            "IFS ENS T2M member-level forecasts (50 members), WB2 240x121 grid, "
            "europe box subset (27 lat x 37 lon = 999 points, lon normalized to "
            "-180..180). Subset: 2m_temperature, daily 00 UTC inits "
            "2022-01-01..2022-01-20 (20 inits), all 61 lead times (0..360 h), all "
            "50 members. Partial Zarr read from the MEMBER store (not the "
            "ens-mean store). TRADE-OFF (recorded per ticket): reduced from the "
            "ticket proposal of 31 inits (full January 2022; 10.667 GB total with "
            "the mandatory climatology subset -> over the ~10 GB envelope) to 20 "
            "inits by Chief Architect decision 2026-12-23 (Option A, ~8.08 GB "
            "total, within envelope); cost = 20 vs 31 inits of temporal coverage, "
            "reliability statistics pool 20 inits x 61 leads x 999 grid points. "
            "Measured chunk geometry 2026-12-23: the store "
            "chunks globally in space ([1,50,8,240,121]), so the europe selection "
            "still transfers whole global chunks (~235 MB per init); the region "
            "scope reduces local storage and the evaluation domain, not transfer. "
            "Transfer is planned exactly pre-flight (wfe/transfer_plan.py) against "
            "the ~10 GB total budget (strict rule, user 2026-12-23)."
        ),
    },
    TRUTH_DATASET: {
        "kind": "era5_truth",
        "source": ERA5_STORE,
        "local_path": paths.wb2_era5_truth_europe_store,
        "description": (
            "ERA5 T2M truth for the T-004 Brier evaluation: 6-hourly "
            "2m_temperature over the valid-time range of the member subset "
            "(2022-01-01 00:00 .. 2022-02-04 00:00 = first init .. last init "
            "2022-01-20 + 360 h), WB2 europe box (999 points), same "
            "grid as the forecast subset. Partial Zarr read; global spatial chunks "
            "([8,240,121]) mean the box does not reduce transfer (~11 MB). "
            "Longitudes normalized to -180..180; latitude_weights attached "
            "(full-grid weights sliced to the box)."
        ),
    },
    CLIM_DATASET: {
        "kind": "era5_clim",
        "source": ERA5_STORE,
        "local_path": paths.wb2_era5_clim_europe_store,
        "description": (
            "ERA5 T2M climatology subset for the own p10 quantile climatology "
            "(decision D-001; the public WB2 climatology is means only): 6-hourly "
            "2m_temperature 1991-01-01 00:00..2020-12-31 18:00 (43,832 steps, WMO "
            "1991-2020 window), WB2 europe box (999 points). Partial Zarr read; "
            "measured transfer 3.36 GB (5,479 global chunks of [8,240,121] — "
            "intra-range subsampling cannot reduce this, chunk geometry). Input to "
            "pipeline/01_compute_p10_climatology.py. Longitudes normalized to "
            "-180..180; latitude_weights attached."
        ),
    },
}


# --------------------------------------------------------------------------- #
# Remote helpers (metadata / coordinates only unless downloading)             #
# --------------------------------------------------------------------------- #


def _open_remote(url: str) -> xr.Dataset:
    import gcsfs

    fs = gcsfs.GCSFileSystem(token="anon")
    return xr.open_zarr(fs.get_mapper(url), consolidated=True)


def _remote_zarray(fs, url: str, variable: str) -> dict:
    """The .zarray metadata of one remote variable (chunk geometry)."""
    raw = fs.cat(f"{url.rstrip('/')}/{variable}/.zarray")
    return json.loads(raw)


def _remote_zattrs(fs, url: str, variable: str) -> dict:
    """The .zattrs metadata of one remote variable (dimension names/order)."""
    raw = fs.cat(f"{url.rstrip('/')}/{variable}/.zattrs")
    return json.loads(raw)


def _init_time_indices(ds: xr.Dataset, date_range: tuple[str, str], hour_utc: int) -> np.ndarray:
    """Integer indices of the daily inits at ``hour_utc`` within the inclusive
    date range. Raises loudly when none are found or the selection is not
    strictly daily."""
    times = ds.time.values
    start = np.datetime64(f"{date_range[0]}T00:00")
    end_exclusive = np.datetime64(date_range[1]) + np.timedelta64(1, "D")
    hour_of_day = (times.astype("datetime64[h]") - times.astype("datetime64[D]")).astype(int)
    mask = (times >= start) & (times < end_exclusive) & (hour_of_day == hour_utc)
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        raise ValueError(
            f"no inits at {hour_utc:02d} UTC within {date_range} — check INIT_DATE_RANGE/INIT_HOUR_UTC"
        )
    day_diffs = np.diff(times[idx].astype("datetime64[D]").astype(int))
    if not (day_diffs == 1).all():
        raise ValueError(f"selected inits are not strictly daily (gaps in day diffs {np.unique(day_diffs)})")
    return idx


def _era5_step_index(ds: xr.Dataset, ts) -> int:
    """Exact time-step index of ``ts`` in the ERA5 time coordinate (loud on miss)."""
    times = ds.time.values
    target = np.datetime64(ts)
    i = int(np.searchsorted(times, target))
    if i >= times.size or times[i] != target:
        raise ValueError(f"{target} is not exactly present in the ERA5 time coordinate (nearest index {i})")
    return i


# --------------------------------------------------------------------------- #
# Download mechanics                                                           #
# --------------------------------------------------------------------------- #


def _write_box_store(sub: xr.Dataset, staging: Path, workers: int, remote_chunks: list[int]) -> None:
    """Rechunk to the local encoding and write the subset store.

    Local chunks = remote chunks with the spatial dims replaced by the box
    sizes (exact 1:1 alignment with the remote chunk grid where the selection
    allows it; dask rechunk handles mid-chunk time cuts). The dask chunks are
    aligned with the zarr encoding so parallel writes cannot overlap
    (the T-003 pattern).
    """
    import dask

    var_dims = sub[VARIABLE].dims
    if len(remote_chunks) != len(var_dims):
        raise ValueError(f"remote chunks {remote_chunks} do not match variable dims {var_dims}")
    local_chunks = tuple(
        sub.sizes[dim] if dim in ("longitude", "latitude") else int(c)
        for dim, c in zip(var_dims, remote_chunks)
    )
    sub = sub.chunk(dict(zip(var_dims, local_chunks)))
    encoding = {
        VARIABLE: {"chunks": local_chunks},
        "latitude_weights": {"chunks": (sub.latitude.size,)},
    }
    with dask.config.set(scheduler="threads", num_workers=workers):
        sub.to_zarr(staging, mode="w", consolidated=True, encoding=encoding)


def _download_member_subset(spec: dict, staging: Path, workers: int, time_indices: np.ndarray, remote_chunks: list[int]) -> float:
    t0 = time.time()
    ds = _open_remote(spec["source"])
    sub = cut_box_subset(ds.isel(time=[int(i) for i in time_indices]), REGION, [VARIABLE])
    print(f"  subset: {dict(sub.sizes)} — writing to staging {staging}", flush=True)
    _write_box_store(sub, staging, workers, remote_chunks)
    return time.time() - t0


def _download_era5_subset(spec: dict, staging: Path, workers: int, time_slice: tuple[str, str], remote_chunks: list[int]) -> float:
    t0 = time.time()
    ds = _open_remote(spec["source"])
    sub = cut_box_subset(ds.sel(time=slice(time_slice[0], time_slice[1])), REGION, [VARIABLE])
    print(f"  subset: {dict(sub.sizes)} — writing to staging {staging}", flush=True)
    _write_box_store(sub, staging, workers, remote_chunks)
    return time.time() - t0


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


def _local_size_bytes(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


# --------------------------------------------------------------------------- #
# ADR-003 stage logic per dataset                                              #
# --------------------------------------------------------------------------- #


def _is_verified(name: str) -> bool:
    try:
        entry = get_entry(name)
    except CatalogError:
        return False
    local = Path(entry["local_path"])
    if not local.is_absolute():
        local = paths.project_path / local
    return local.exists() and verify_checksum(name)


def process_dataset(name: str, *, force: bool, workers: int, runtime: dict) -> None:
    spec = DATASETS[name]
    final = Path(spec["local_path"])
    info = runtime[name]

    # 1. catalog entry — register on first use / on metadata change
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
        print(f"[register] catalog entry for {name!r} created/updated", flush=True)

    # 2. skip when local data exists and matches the catalog fingerprint
    if not force and _is_verified(name):
        print(f"[skip] {name}: local data verified against the catalog — nothing to do", flush=True)
        resolved = resolve(name, verify=False)
        print(f"[resolve] verified local path: {resolved}", flush=True)
        return

    # 3. download to staging, then move into place
    mode = "forced" if force else "stale/missing"
    print(f"[download] {name}: {mode} — partial read from {spec['source']}", flush=True)
    staging = final.parent / f".staging-{final.name}"
    if staging.exists():
        shutil.rmtree(staging) if staging.is_dir() else staging.unlink()
    try:
        if spec["kind"] == "member":
            elapsed = _download_member_subset(spec, staging, workers, info["time_indices"], info["remote_chunks"])
        else:
            elapsed = _download_era5_subset(spec, staging, workers, info["time_slice"], info["remote_chunks"])
        replace_with_staging(staging, final)
    finally:
        if staging.exists():
            shutil.rmtree(staging) if staging.is_dir() else staging.unlink()
    local_bytes = _local_size_bytes(final)
    print(
        f"[download] {name}: done in {elapsed:.1f}s — planned transfer "
        f"{info['planned_bytes'] / 1e9:.3f} GB (exact, from chunk object sizes), "
        f"local store {local_bytes / 1e6:.1f} MB",
        flush=True,
    )

    # 4./5. fingerprint -> update the catalog only when it changed
    t0 = time.time()
    changed = refresh_checksum(name)
    entry = get_entry(name)
    print(
        f"[catalog] sha256={str(entry.get('sha256'))[:16]}… method={entry.get('hash_method')} "
        f"size={entry.get('size_bytes')} bytes catalog-updated={changed} ({time.time() - t0:.1f}s fingerprint)",
        flush=True,
    )

    # 7. verify + resolve (writes data/raw/.latest/<name>.path)
    resolved = resolve(name, verify=False)
    print(f"[resolve] local path: {resolved}", flush=True)
    # 6. cloud push stays explicit (ADR-003 section 4)
    print(f"[sync] cloud push is explicit: uv run python tools/catalog_sync.py push {name}", flush=True)


# --------------------------------------------------------------------------- #
# Main: pre-flight planning (strict budget guard) + downloads                  #
# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="T-004 subset download stage (partial Zarr reads, catalog-wired, pre-flight budget guard)."
    )
    parser.add_argument("--force", action="store_true",
                        help="re-download even when the fingerprint matches the catalog")
    parser.add_argument("--dataset", choices=sorted(DATASETS), default=None,
                        help="process only this dataset (default: all)")
    parser.add_argument("--workers", type=int, default=16,
                        help="parallel download threads for Zarr chunk reads (default 16)")
    parser.add_argument("--max-gb", type=float, default=TOTAL_TRANSFER_BUDGET_GB,
                        help=f"strict total transfer budget in GB for this run (default {TOTAL_TRANSFER_BUDGET_GB})")
    args = parser.parse_args(argv)

    import gcsfs

    fs = gcsfs.GCSFileSystem(token="anon")
    t0 = time.time()
    print("[preflight] opening remote coordinates (metadata only) ...", flush=True)
    mem_ds = _open_remote(IFS_ENS_MEMBER_STORE)
    era_ds = _open_remote(ERA5_STORE)

    # member init selection + lead geometry
    time_indices = _init_time_indices(mem_ds, INIT_DATE_RANGE, INIT_HOUR_UTC)
    init_times = mem_ds.time.values[time_indices]
    leads_attr = mem_ds.prediction_timedelta.attrs.get("units")
    if leads_attr != "hours":
        raise ValueError(f"prediction_timedelta units {leads_attr!r} != 'hours' — refusing to guess (loud)")
    leads_h = mem_ds.prediction_timedelta.values.astype("int64")
    n_leads = int(leads_h.size)
    max_lead_h = int(leads_h.max())
    mem_zarray = _remote_zarray(fs, IFS_ENS_MEMBER_STORE, VARIABLE)
    era_zarray = _remote_zarray(fs, ERA5_STORE, VARIABLE)
    mem_zattrs = _remote_zattrs(fs, IFS_ENS_MEMBER_STORE, VARIABLE)
    era_zattrs = _remote_zattrs(fs, ERA5_STORE, VARIABLE)
    # F4a hardening: assert the remote chunk geometry in ALL dims before
    # planning — a remote re-chunking must fail the pre-flight loudly
    # (RemoteLayoutError) instead of silently underestimating the transfer.
    assert_chunk_geometry(
        mem_zarray, mem_zattrs,
        expected_dims=("time", "number", "prediction_timedelta", "longitude", "latitude"),
        single_chunk_dims=("number", "longitude", "latitude"),
        unit_chunk_dims=("time",),
        label="ifs_ens member store",
    )
    assert_chunk_geometry(
        era_zarray, era_zattrs,
        expected_dims=("time", "longitude", "latitude"),
        single_chunk_dims=("longitude", "latitude"),
        label="ERA5 store",
    )
    print("[preflight] remote chunk geometry asserted in all dims (dim order, single-chunk spatial/member dims, unit init chunks)", flush=True)
    # member store dims: (time, number, prediction_timedelta, longitude, latitude)
    n_lead_chunks = n_chunk_blocks(n_leads, int(mem_zarray["chunks"][2]))
    chunk_steps = int(era_zarray["chunks"][0])  # ERA5 dims: (time, longitude, latitude)

    # truth valid-time range: first init .. last init + max lead
    truth_start = init_times[0]
    truth_end = init_times[-1] + np.timedelta64(max_lead_h, "h")
    truth_steps = (_era5_step_index(era_ds, truth_start), _era5_step_index(era_ds, truth_end))
    clim_steps = (
        _era5_step_index(era_ds, np.datetime64(CLIM_WINDOW[0])),
        _era5_step_index(era_ds, np.datetime64(CLIM_WINDOW[1])),
    )
    print(
        f"[preflight] {time_indices.size} daily {INIT_HOUR_UTC:02d} UTC inits "
        f"{init_times[0]} .. {init_times[-1]}; {n_leads} leads (0..{max_lead_h} h); "
        f"truth steps {truth_steps[0]}..{truth_steps[1]}; clim steps {clim_steps[0]}..{clim_steps[1]} "
        f"({time.time() - t0:.1f}s)",
        flush=True,
    )

    runtime: dict[str, dict] = {
        MEMBER_DATASET: {
            "time_indices": time_indices,
            "remote_chunks": [int(c) for c in mem_zarray["chunks"]],
        },
        TRUTH_DATASET: {
            "time_slice": (str(truth_start), str(truth_end)),
            "steps": truth_steps,
            "remote_chunks": [int(c) for c in era_zarray["chunks"]],
        },
        CLIM_DATASET: {
            "time_slice": CLIM_WINDOW,
            "steps": clim_steps,
            "remote_chunks": [int(c) for c in era_zarray["chunks"]],
        },
    }

    names = [args.dataset] if args.dataset else list(DATASETS)
    needed = [n for n in names if args.force or not _is_verified(n)]
    skipped = [n for n in names if n not in needed]
    for n in skipped:
        print(f"[skip] {n}: local data verified against the catalog — nothing to do", flush=True)

    # ---- pre-flight: exact planned transfer (metadata only) + budget guard ----
    if needed:
        print("[preflight] listing remote chunk objects (metadata only) to plan the exact transfer ...", flush=True)
        listings: dict[str, dict[str, int]] = {}
        plans: dict[str, int] = {}
        for name in needed:
            spec = DATASETS[name]
            key = (spec["source"], VARIABLE)
            if key not in listings:
                listings[key] = list_chunk_sizes(fs, spec["source"], VARIABLE)
            listing = listings[key]
            if spec["kind"] == "member":
                plans[name] = plan_member_transfer_bytes(listing, time_indices, n_lead_chunks)
            else:
                steps = runtime[name]["steps"]
                plans[name] = plan_timechunk_transfer_bytes(listing, steps[0], steps[1], chunk_steps)
            runtime[name]["planned_bytes"] = plans[name]
        print("[preflight] planned transfer (exact, sum of intersecting chunk object sizes):", flush=True)
        for name, b in plans.items():
            print(f"  {name}: {b / 1e9:.3f} GB", flush=True)
        total = check_transfer_budget(plans, int(args.max_gb * 1e9))  # raises BudgetExceededError = loud STOP
        print(f"[guard] planned total {total / 1e9:.3f} GB within budget {args.max_gb:.1f} GB — proceeding", flush=True)

        for name in needed:
            print(f"=== {name} ===", flush=True)
            process_dataset(name, force=args.force, workers=args.workers, runtime=runtime)
        for name in skipped:
            resolved = resolve(name, verify=False)
            print(f"[resolve] {name} (skipped, verified): {resolved}", flush=True)
    else:
        print("[preflight] all datasets verified against the catalog — nothing to download", flush=True)
        for name in names:
            resolved = resolve(name, verify=False)
            print(f"[resolve] {name}: {resolved}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
