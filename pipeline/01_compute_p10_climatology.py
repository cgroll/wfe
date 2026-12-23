"""Quantile-climatology stage T-004 (task 2): our own p10 of T2M from ERA5.

The public WB2 climatology store contains means only (gap noted in
``book/markdown/data-inventory.md``), so decision D-001's event — the
climatological **p10 quantile of T2M** per grid point × day-of-year × hour —
requires computing the quantile climatology ourselves. This stage reads the
catalog dataset ``wb2_era5_t2m_europe_clim_1991_2020`` (ERA5 6-hourly,
1991–2020 WMO window, WB2 europe box; fingerprint-verified via
``wfe.catalog.resolve``), computes the p10 per grid point × canonical
day-of-year × synoptic hour (``wfe/climatology.py``), and writes the result as
a Zarr store registered in the catalog as
``era5_t2m_p10_climatology_europe_1991_2020`` (ADR-002/003: own catalog entry
with manifest fingerprint).

Conventions (pinned by ``tests/test_climatology.py``): leap-aligned
day-of-year (Feb 29 = day 60, Mar 1 = day 61 in every year), synoptic hours
{0, 6, 12, 18} UTC, numpy linear-interpolation quantile over the yearly
samples of each group (n = 30 for 1991–2020; Feb 29 has n = 8 leap years).
Groups without samples stay NaN and are reported via ``n_samples``; the event
definition stage refuses to look up NaN thresholds loudly.

**Determinism note (ADR-003 save-only-on-change):** the artifact deliberately
contains NO volatile attributes (no generation timestamp) and records the
input dataset's catalog sha256 in its attrs, so an unchanged input reproduces
identical bytes → identical manifest fingerprint → ``data/catalog.yaml`` is
untouched → DVC sees no dependency change. Volatile run information goes to
stdout/the report instead.

Run: uv run python pipeline/01_compute_p10_climatology.py   (or: dvc repro compute_p10_climatology)
"""

from __future__ import annotations

import shutil
import time

import numpy as np
import xarray as xr

from wfe.catalog import get_entry, refresh_checksum, register_dataset, resolve
from wfe.climatology import ALLOWED_SYNOPTIC_HOURS, compute_quantile_climatology
from wfe.data_access import open_local
from wfe.paths import ProjPaths

paths = ProjPaths()

CLIM_SUBSET_DATASET = "wb2_era5_t2m_europe_clim_1991_2020"
P10_DATASET = "era5_t2m_p10_climatology_europe_1991_2020"
VARIABLE = "2m_temperature"
QUANTILE = 0.10
CLIM_WINDOW = ("1991-01-01 00:00", "2020-12-31 18:00")  # must match the download stage
COMPUTE_SCRIPT = "pipeline/01_compute_p10_climatology.py"


def main() -> int:
    t_start = time.time()
    print(f"[resolve] {CLIM_SUBSET_DATASET} (fingerprint-verified) ...", flush=True)
    clim_path = resolve(CLIM_SUBSET_DATASET)
    clim_entry = get_entry(CLIM_SUBSET_DATASET)
    input_sha = str(clim_entry.get("sha256"))
    print(f"  sha256={input_sha[:16]}… size={clim_entry.get('size_bytes')} -> {clim_path}", flush=True)

    ds = open_local(clim_path)
    if VARIABLE not in ds:
        raise KeyError(f"{VARIABLE} not in {clim_path} (have {sorted(ds.data_vars)})")

    # ---- loud input checks (before any computation) ----
    times = ds.time.values
    expected_start = np.datetime64(CLIM_WINDOW[0])
    expected_end = np.datetime64(CLIM_WINDOW[1])
    if times[0] != expected_start or times[-1] != expected_end:
        raise ValueError(
            f"climatology subset time range {times[0]} .. {times[-1]} != expected "
            f"{expected_start} .. {expected_end} — re-run the download stage (loud)"
        )
    step_h = np.unique((np.diff(times).astype("timedelta64[h]")).astype(int))
    if not (step_h == 6).all():
        raise ValueError(f"climatology subset is not strictly 6-hourly (step hours {step_h}) — loud stop")
    hours_of_day = np.unique((times.astype("datetime64[h]") - times.astype("datetime64[D]")).astype(int))
    if not set(hours_of_day.tolist()) <= set(ALLOWED_SYNOPTIC_HOURS):
        raise ValueError(f"unexpected hours of day {hours_of_day} in the climatology subset — loud stop")
    print(f"[check] {times.size} 6-hourly steps {times[0]} .. {times[-1]}, hours {hours_of_day}", flush=True)

    # ---- compute the p10 quantile climatology ----
    t0 = time.time()
    clim = compute_quantile_climatology(ds[VARIABLE], QUANTILE)
    print(f"[compute] p{int(QUANTILE * 100)} per (dayofyear, hour, lat, lon) in {time.time() - t0:.1f}s", flush=True)
    n_samples = clim["n_samples"].values
    present = n_samples[n_samples > 0]
    print(
        f"[compute] groups with samples: {int((n_samples > 0).sum())}/{n_samples.size}; "
        f"samples per group min={int(present.min())} max={int(present.max())} "
        f"(Feb 29 has only the leap years)",
        flush=True,
    )
    q = clim["quantile"]
    finite = np.isfinite(q.values)
    print(
        f"[compute] quantile field {q.shape}: finite fraction {finite.mean():.3f}, "
        f"range {np.nanmin(q.values):.2f}..{np.nanmax(q.values):.2f} K",
        flush=True,
    )

    # ---- write the artifact (deterministic bytes: no volatile attrs) ----
    out = xr.Dataset(
        {
            "t2m_p10": (("dayofyear", "hour", "latitude", "longitude"), q.values),
            "n_samples": (("dayofyear", "hour"), n_samples),
        },
        coords={
            "dayofyear": clim.dayofyear.values,
            "hour": clim.hour.values,
            "latitude": clim.latitude.values,
            "longitude": clim.longitude.values,
        },
        attrs={
            "description": (
                "Own p10 quantile climatology of T2M (decision D-001 event threshold): "
                "per grid point x canonical (leap-aligned) day-of-year x synoptic hour, "
                "computed from the WB2 ERA5 6-hourly store, WMO window 1991-2020, WB2 "
                "europe box. numpy linear interpolation over the yearly samples of each "
                "group (n=30; Feb 29 n=8). Replaces the means-only public WB2 climatology "
                "for quantile-based events."
            ),
            "quantile": QUANTILE,
            "variable": VARIABLE,
            "climatology_window": f"{CLIM_WINDOW[0]} .. {CLIM_WINDOW[1]}",
            "region": "europe (WB2 box, wfe/regions.py)",
            "dayofyear_convention": "leap-aligned (month/day mapped to year 2000): Feb 29 = 60, Mar 1 = 61 in every year",
            "hour_convention": "synoptic hours (0, 6, 12, 18) UTC of the 6-hourly ERA5 store",
            "method": "numpy linear interpolation over yearly samples per (dayofyear, hour) group",
            "source_dataset": CLIM_SUBSET_DATASET,
            "source_sha256": input_sha,
            "computed_by": COMPUTE_SCRIPT,
        },
    )
    final = paths.t004_p10_climatology_store
    staging = final.parent / f".staging-{final.name}"
    if staging.exists():
        shutil.rmtree(staging)
    final.parent.mkdir(parents=True, exist_ok=True)
    try:
        out.to_zarr(staging, mode="w", consolidated=True)
        if final.exists():
            shutil.rmtree(final)
        staging.rename(final)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    print(f"[output] {final} ({sum(f.stat().st_size for f in final.rglob('*') if f.is_file()) / 1e6:.1f} MB)", flush=True)

    # ---- catalog registration (ADR-002/003) ----
    register_dataset(
        P10_DATASET,
        local_path=final,
        source=f"derived from catalog dataset {CLIM_SUBSET_DATASET} (sha256 {input_sha[:16]}…) via {COMPUTE_SCRIPT}",
        description=(
            "Own p10 quantile climatology of T2M (D-001 event threshold), computed from "
            "the ERA5 climatology subset wb2_era5_t2m_europe_clim_1991_2020 (1991-2020, "
            "6-hourly, WB2 europe box): per grid point x canonical day-of-year x synoptic "
            "hour, numpy linear interpolation over yearly samples (n=30; Feb 29 n=8). "
            "Deterministic artifact (no volatile attrs; records the input sha256) so an "
            "unchanged input leaves the catalog fingerprint unchanged (ADR-003)."
        ),
        download_script=COMPUTE_SCRIPT,
    )
    changed = refresh_checksum(P10_DATASET)
    entry = get_entry(P10_DATASET)
    print(
        f"[catalog] {P10_DATASET}: sha256={str(entry.get('sha256'))[:16]}… "
        f"method={entry.get('hash_method')} size={entry.get('size_bytes')} catalog-updated={changed}",
        flush=True,
    )
    resolved = resolve(P10_DATASET, verify=False)
    print(f"[resolve] local path: {resolved}", flush=True)
    print(f"[done] total {time.time() - t_start:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
