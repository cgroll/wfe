"""Event-definition stage T-004 (task 3, decision D-001).

Builds the event threshold fields for both event variants on the member
forecast subset's init × lead × grid-point space:

- variant ``p10`` (D-001 main event): **T2M < climatological p10 quantile**,
  looked up per valid time (init + lead) from the catalog-registered own
  quantile climatology ``era5_t2m_p10_climatology_europe_1991_2020`` — per grid
  point × canonical day-of-year × synoptic hour ("locally unusually cold"),
- variant ``frost`` (D-001 sensitivity run): **T2M < 273.15 K** (absolute
  threshold).

Grid assertions (``wfe/data_access.assert_grid``, L-001 rule) run BEFORE the
thresholds are built: member subset vs p10 climatology — same europe-box grid,
coordinate lengths, allclose, exact inner-join simulation, and region coverage
of the WB2 europe box (``wfe/regions.EUROPE_BOX_BOUNDS``). Any mismatch raises
``GridMismatchError`` loudly; no threshold is built on a mismatched grid.

Output: ``data/processed/t004_event_thresholds_europe_2022m01.nc`` (DVC out;
path via ``wfe/paths.py``) with ``threshold_p10`` / ``threshold_frost`` per
(init_time, lead_time, latitude, longitude), float64 (float32 source values
upcast exactly; 273.15 K stays exact).

Run: uv run python pipeline/01_define_t004_events.py   (or: dvc repro define_t004_events)
"""

from __future__ import annotations

import shutil
import time
from datetime import datetime, timezone

import numpy as np
import xarray as xr

from wfe.catalog import get_entry, resolve
from wfe.climatology import compute_event_frequency, lookup_quantile_thresholds
from wfe.data_access import assert_grid, open_local
from wfe.paths import ProjPaths
from wfe.regions import EUROPE_BOX_BOUNDS

paths = ProjPaths()

MEMBER_DATASET = "wb2_ifs_ens_t2m_members_europe_2022m01"
P10_DATASET = "era5_t2m_p10_climatology_europe_1991_2020"
CLIM_DATASET = "wb2_era5_t2m_europe_clim_1991_2020"
VARIABLE = "2m_temperature"
FROST_THRESHOLD_K = 273.15  # D-001 sensitivity variant: absolute frost threshold
DEFINE_SCRIPT = "pipeline/01_define_t004_events.py"


def main() -> int:
    t_start = time.time()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    print(f"T-004 event definition started {now}", flush=True)

    # ---- resolve + open through the checked access path ----
    fc_path = resolve(MEMBER_DATASET)
    p10_path = resolve(P10_DATASET)
    clim_path = resolve(CLIM_DATASET)
    for name, p in ((MEMBER_DATASET, fc_path), (P10_DATASET, p10_path), (CLIM_DATASET, clim_path)):
        e = get_entry(name)
        print(f"  {name}: sha256={str(e.get('sha256'))[:16]}… -> {p}", flush=True)
    fc = open_local(fc_path)
    p10 = open_local(p10_path)
    clim = open_local(clim_path)

    # ---- GRID ASSERTIONS BEFORE building any threshold (L-001) ----
    print("[grid] assert_grid member forecast vs p10 climatology (L-001 rule) ...", flush=True)
    report = assert_grid(
        f"member forecast ({MEMBER_DATASET})", fc,
        f"p10 climatology ({P10_DATASET})", p10,
        expect="same",
        region=EUROPE_BOX_BOUNDS,
    )
    report_clim = assert_grid(
        f"member forecast ({MEMBER_DATASET})", fc,
        f"ERA5 climatology subset ({CLIM_DATASET})", clim,
        expect="same",
        region=EUROPE_BOX_BOUNDS,
        check_lead_time=False,
    )
    n_warn = len(report.warned) + len(report_clim.warned)
    print(f"[grid] OK ({len(report.checks) + len(report_clim.checks)} checks, {n_warn} expected warnings: "
          f"ensemble dim only on the forecast side)", flush=True)
    for c in list(report.warned) + list(report_clim.warned):
        print(f"  warn: {c.name}: {c.message}", flush=True)

    # ---- time conventions ----
    leads_attr = fc.prediction_timedelta.attrs.get("units")
    if leads_attr != "hours":
        raise ValueError(f"prediction_timedelta units {leads_attr!r} != 'hours' — refusing to guess (loud)")
    init_times = fc.time.values
    leads_h = fc.prediction_timedelta.values.astype("int64")
    leads_td = leads_h.astype("timedelta64[h]")
    valid_times = init_times[:, None] + leads_td[None, :]  # (n_inits, n_leads)
    print(f"[time] {init_times.size} inits x {leads_h.size} leads -> valid times "
          f"{valid_times.min()} .. {valid_times.max()}", flush=True)

    # ---- event thresholds ----
    t0 = time.time()
    thr_p10 = lookup_quantile_thresholds(p10["t2m_p10"], valid_times)  # (init, lead, lat, lon) float64
    thr_frost = np.full(thr_p10.shape, FROST_THRESHOLD_K, dtype="float64")
    print(f"[event] thresholds built in {time.time() - t0:.1f}s: p10 range "
          f"{thr_p10.min():.2f}..{thr_p10.max():.2f} K; frost constant {FROST_THRESHOLD_K} K", flush=True)

    # ---- BSS reference: climatological event frequency per (grid, doy, hour) ----
    # Reference forecast for the Brier Skill Score (reviewer follow-up): the
    # climatological probability of each event, computed from the stored
    # 1991-2020 ERA5 climatology subset — per grid point x canonical day-of-year
    # x synoptic hour, looked up at valid times in the evaluation stage.
    t0 = time.time()
    clim_da = clim[VARIABLE]
    freq_p10 = compute_event_frequency(clim_da, p10["t2m_p10"])       # threshold = p10 field
    freq_frost = compute_event_frequency(clim_da, FROST_THRESHOLD_K)   # threshold = 273.15 K
    ref_p10 = freq_p10["event_frequency"].values
    ref_frost = freq_frost["event_frequency"].values
    print(f"[bss-ref] reference event frequencies built in {time.time() - t0:.1f}s: "
          f"p10 mean={np.nanmean(ref_p10):.4f} range={np.nanmin(ref_p10):.3f}..{np.nanmax(ref_p10):.3f}; "
          f"frost mean={np.nanmean(ref_frost):.4f} range={np.nanmin(ref_frost):.3f}..{np.nanmax(ref_frost):.3f} "
          f"(annual; January values are higher)", flush=True)

    out = xr.Dataset(
        {
            "threshold_p10": (("init_time", "lead_time", "latitude", "longitude"), thr_p10),
            "threshold_frost": (("init_time", "lead_time", "latitude", "longitude"), thr_frost),
            "ref_freq_p10": (("dayofyear", "hour", "latitude", "longitude"), ref_p10),
            "ref_freq_frost": (("dayofyear", "hour", "latitude", "longitude"), ref_frost),
        },
        coords={
            "init_time": init_times,
            "lead_time": leads_h,
            "dayofyear": freq_p10.dayofyear.values,
            "hour": freq_p10.hour.values,
            "latitude": fc.latitude.values,
            "longitude": fc.longitude.values,
        },
        attrs={
            "description": (
                "T-004 event definition (decision D-001): threshold fields per init x lead x "
                "grid point for both event variants, plus the BSS reference fields. "
                "p10: T2M < climatological p10 quantile looked up per valid time (init+lead) "
                "from the own quantile climatology era5_t2m_p10_climatology_europe_1991_2020 "
                "(per grid point x canonical day-of-year x synoptic hour). frost (sensitivity): "
                "T2M < 273.15 K absolute. ref_freq_*: climatological event frequency per grid "
                "point x canonical day-of-year x synoptic hour from the ERA5 1991-2020 subset "
                "(fraction of yearly samples below the event threshold) — the reference "
                "forecast for the Brier Skill Score (BSS = 1 - BS/BS_ref), gathered at valid "
                "times in the evaluation stage."
            ),
            "event_p10": "T2M < p10 climatology (D-001 main event, 'locally unusually cold')",
            "event_frost": f"T2M < {FROST_THRESHOLD_K} K (D-001 sensitivity run, absolute frost)",
            "p10_source_dataset": P10_DATASET,
            "climatology_subset_dataset": CLIM_DATASET,
            "member_dataset": MEMBER_DATASET,
            "bss_reference": "ref_freq_* = climatological event frequency per grid point x canonical day-of-year x synoptic hour (ERA5 1991-2020 subset); BSS = 1 - BS/BS_ref",
            "region": "europe (WB2 box)",
            "grid_checks": "assert_grid passed before thresholds were built (L-001 rule)",
            "generated": now,
            "computed_by": DEFINE_SCRIPT,
        },
    )
    out["lead_time"].attrs["units"] = "hours"
    out["lead_time"].attrs["long_name"] = "forecast lead time"

    final = paths.t004_event_thresholds_nc
    staging = final.parent / f".staging-{final.name}"
    final.parent.mkdir(parents=True, exist_ok=True)
    if staging.exists():
        staging.unlink()
    try:
        out.to_netcdf(staging)
        if final.exists():
            final.unlink()
        staging.rename(final)
    finally:
        if staging.exists():
            staging.unlink()
    print(f"[output] {final} ({final.stat().st_size / 1e6:.1f} MB)", flush=True)
    print(f"[done] total {time.time() - t_start:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
