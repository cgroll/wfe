"""T-006 stage: IFS ENS vs IFS Extended Range — paired RMSE on Germany-mean daily T2M.

Answers the user question (2026-12-23): does IFS Extended Range (Ext) deviate
from IFS ENS? With PAIRED RMSE per lead day on identical init/valid-time
samples, from the three LOCAL read-only holdings (no downloads):

- ``ifs_ens_de/``   — IFS ENS DE, 2081 daily inits 2020-10-15..2026-06-26, leads
  0..360 h (3-hourly 0..144 h = days 1..6, then 6-hourly 150..360 h = days 7..15;
  instantaneous), 35x37 grid (47-55.5 N, 6-15 E, 0.25 deg),
  t2m_control/t2m_mean/t2m_std in degC, 51 members in the mean throughout.
- ``ifs_ext_de/``   — IFS Extended Range DE, 1232 inits 2022-03-07..2026-06-26,
  leads 24..1104 h daily = lead days 1..46, 6x7 grid (48-55.5 N, 6-15 E, 1.5 deg,
  an exact subset of the ENS/ERA5 grid points), t2m as the native S2S daily-mean
  product ("mean over the 24 h ending at lead_hours_t2m"), degC. Member count
  switches 51 -> 101 on 2023-06-28 (documented inhomogeneity).
- ``era5_de_6h.nc`` — ERA5 DE truth, 6-hourly 2018-10..2026-07, 35x37 grid, degC.

Conventions (pinned by tests/test_forecast_eval.py + the grid checks below):

- **Lead day L** (1-based) = the L-th 24 h period after init = UTC day
  ``init + (L-1)`` for 00 UTC inits. Ext native lead ``24*L`` h is the 24 h mean
  ending at ``init + 24*L`` h = the mean of that UTC day (verified empirically
  in the grid checks: valid day init+L-1 gives the clear RMSE minimum against
  ERA5 vs the +/-1 day alternatives). ENS lead day L = mean of the four synoptic
  steps {00,06,12,18} UTC of that day (leads 24*(L-1)+{0,6,12,18}); days 1..15
  are fully covered (day 15 needs leads 336..354 h; day 16 would need 366 h).
- **Germany mean**: area-weighted spatial mean with the T-005 full-grid-
  equivalent cell-area weights (wfe/germany_mean.regional_cell_area_weights —
  L-006 rule: never pole-extended weights on cut grids), each dataset on its own
  native grid; the different grids (35x37 vs 6x7) are compared as Germany-mean
  SERIES, with the residual representativity difference quantified explicitly
  (ERA5 truth aggregated on both grids; ENS additionally aggregated on the Ext
  6x7 points for an identical-grid sensitivity).
- **Paired comparison**: both models vs the same ERA5 truth on identical
  (init, valid-day) samples; the Ext - ENS difference per lead day gets a paired
  bootstrap CI over inits (iid + calendar-month blocks; consecutive inits
  overlap in valid time, so the block variant is the honest one at long leads).
- **Grid checks BEFORE any metric** (L-001 rule), written to
  ``output/reports/t006_grid_checks.md``; the report is generated from the
  STORED artifacts (L-005 rule).

Run: uv run python pipeline/01_t006_ens_vs_ext_rmse.py
     (or: dvc repro t006_ens_vs_ext_rmse)
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import numpy as np
import xarray as xr

from wfe.catalog import register_external_dataset
from wfe.data_access import (
    GridMismatchError,
    GridReport,
    inner_join_survivors,
    open_local,
    summarize_dataset,
)
from wfe.forecast_eval import (
    DEFAULT_N_BOOT,
    DEFAULT_SEED,
    SYNOPTIC_STEPS_H,
    THREE_HOURLY_STEPS_H,
    lead_day_means_from_instantaneous,
    lead_day_values_from_daily,
    month_block_ids,
    paired_rmse_diff_with_ci,
    rmse_per_lead,
    step_lead_hours,
    valid_day_for_lead_day,
)
from wfe.germany_mean import (
    area_weighted_spatial_mean,
    daily_means,
    denoise_spatial_coordinates,
    to_kelvin,
)
from wfe.paths import ProjPaths

paths = ProjPaths()

LEAD_DAYS_PAIRED = list(range(1, 16))          # ENS fully covered: days 1..15
LEAD_DAYS_EXT = list(range(1, 47))             # Ext native: days 1..46
ALIGN_SAMPLE_MAX_INITS = 60                     # inits for the empirical alignment check
ALIGN_LEAD_DAYS = [1, 2, 3, 4, 5]
ALIGN_OFFSETS = (-1, 0, 1)
ALIGN_PASS_RATIO = 0.8                         # offset-0 RMSE must be <= 0.8x the best alternative
N_BOOT = DEFAULT_N_BOOT
SEED = DEFAULT_SEED
SCRIPT = "pipeline/01_t006_ens_vs_ext_rmse.py"
MONTHU_WEEKDAYS = (0, 3)                        # Mon/Thu (ticket's assumed Ext schedule)

EXT_LEAD_HOURS_T2M_EXPECTED = list(range(24, 1105, 24))


# --------------------------------------------------------------------------- #
# Step 0: catalog registration (task 1) — read-only entries for the holdings   #
# --------------------------------------------------------------------------- #


def register_external_holdings() -> dict:
    """Register the three local read-only external holdings in data/catalog.yaml.

    The holdings live OUTSIDE this repo (sibling-project-b). They are
    registered as READ-ONLY EXTERNAL references (catalog 'external_datasets'
    section via register_external_dataset): the source is stored as
    ``external://<key>`` — the logical key resolves to the real absolute path
    via the GITIGNORED local config wfe/external_paths.local.yaml (same
    resolution the wfe/paths.py external_* properties use), so no local path
    is stored in the tracked catalog. External entries have NO local_path, so
    no sync/pull/resolve operation can write outside the project root — the
    hardened inside-root guard for regular datasets is not bypassed.
    Fingerprints are computed read-only (file SHA256 / directory manifest).
    """
    root = paths.project_path
    holdings = [
        (
            "external_ifs_ens_de",
            "ifs_ens_de",
            "IFS ENS DE (read-only external holding, sibling-project-b): one NetCDF per init "
            "2020-10-15..2026-06-26 daily, leads 0-360 h (3-hourly to 144 h, then 6-hourly; "
            "instantaneous), 35x37 grid (47-55.5 N, 6-15 E), t2m_control/t2m_mean/t2m_std in degC, "
            "51 members in the mean. Used by T-006 (paired RMSE vs IFS Extended Range). "
            "Never written by this repo.",
        ),
        (
            "external_ifs_ext_de",
            "ifs_ext_de",
            "IFS Extended Range DE (read-only external holding, sibling-project-b): one NetCDF "
            "per init 2022-03-07..2026-06-26 (Mon/Thu until 2023-06, daily since 2023-07), t2m leads "
            "24-1104 h daily = lead days 1-46 as the native S2S 24 h mean ending at lead_hours_t2m, "
            "6x7 grid (48-55.5 N, 6-15 E, subset of the ENS grid points), degC; member count 51 until "
            "2023-06-26, 101 from 2023-06-28. Used by T-006. Never written by this repo.",
        ),
        (
            "external_era5_de_6h",
            "era5_de_6h",
            "ERA5 DE truth (read-only external holding, sibling-project-b): 6-hourly t2m/ws10 "
            "2018-10..2026-07, 35x37 grid (47-55.5 N, 6-15 E), degC. Truth for T-005 and T-006. "
            "Never written by this repo.",
        ),
    ]
    entries = {}
    for name, key, description in holdings:
        entries[name] = register_external_dataset(
            name, source_path=f"external://{key}", root=root, description=description,
        )
        print(f"[catalog] {name} (external, read-only): sha256={str(entries[name].get('sha256'))[:16]}... "
              f"method={entries[name].get('hash_method')} size={entries[name].get('size_bytes')}", flush=True)
    return entries


# --------------------------------------------------------------------------- #
# Step 1: grid / input checks BEFORE any metric (L-001 rule)                   #
# --------------------------------------------------------------------------- #


def _scan_ens_headers(report: GridReport, files: list) -> dict:
    """Header scan of ALL ENS files: grid, leads, units, init/valid-time consistency."""
    grids, leadsets, units, members = {}, {}, {}, {}
    n_init_ok = 0
    problems = []
    ref_lat = ref_lon = None
    for f in files:
        try:
            with open_local(f) as ds:
                key = (tuple(np.round(ds["latitude"].values, 9)), tuple(np.round(ds["longitude"].values, 9)))
                grids[key] = grids.get(key, 0) + 1
                ls = tuple(int(h) for h in ds["lead_hours"].values)
                leadsets[ls] = leadsets.get(ls, 0) + 1
                u = (ds["t2m_mean"].attrs.get("units"), ds["t2m_mean"].attrs.get("step_type"))
                units[u] = units.get(u, 0) + 1
                m = int(ds.attrs.get("members_in_mean", -1))
                members[m] = members.get(m, 0) + 1
                it = ds["init_time"].values
                if str(it)[:10] != f.stem or str(it)[11:16] != "00:00":
                    problems.append(f"{f.name}: init_time {it} != filename date 00 UTC")
                else:
                    n_init_ok += 1
                vt = ds["valid_time"].values
                if not bool((vt == it + ds["lead_hours"].values.astype("timedelta64[h]")).all()):
                    problems.append(f"{f.name}: valid_time != init_time + lead_hours")
                if ref_lat is None:
                    ref_lat, ref_lon = ds["latitude"].values, ds["longitude"].values
        except Exception as e:  # noqa: BLE001 — reported loudly below
            problems.append(f"{f.name}: open failed: {e}")
    if len(grids) != 1:
        report.add("ens_grid_uniform", "fail", f"ENS holding has {len(grids)} distinct grids: {list(grids.values())}")
    else:
        report.add("ens_grid_uniform", "pass", f"all {len(files)} ENS files share one grid "
                                               f"({len(ref_lat)} lat x {len(ref_lon)} lon)")
    if len(leadsets) != 1:
        report.add("ens_leads_uniform", "fail", f"ENS lead sets differ across files: {[(len(k), v) for k, v in leadsets.items()]}")
    else:
        leads = list(list(leadsets)[0])
        steps = np.unique(np.diff(leads))
        # actual pattern of the holding (ticket said "3 h steps" throughout — verified:
        # 3-hourly 0..144 h, then 6-hourly 150..360 h)
        diffs = np.diff(leads)
        change = np.flatnonzero(diffs != 3)
        three_h_upto = int(leads[change[0]]) if change.size else int(leads[-1])
        report.add("ens_leads_uniform", "pass" if set(steps.tolist()) <= {3, 6} else "warn",
                   f"all {len(files)} ENS files share one lead set (n={len(leads)}, {leads[0]}..{leads[-1]} h): "
                   f"steps {sorted(int(s) for s in steps)} h — 3-hourly up to {three_h_upto} h "
                   f"(lead days 1..{three_h_upto // 24}), then 6-hourly. "
                   f"NOTE: the ticket said '3 h steps' throughout; the holding is 3-hourly only to {three_h_upto} h — "
                   f"the 4-synoptic-step daily mean is unaffected (all multiples of 6 h exist to 360 h), the 8-step "
                   f"sensitivity is restricted to the 3-hourly days (documented)")
    if set(units) != {("degC", "instant")}:
        report.add("ens_units", "fail", f"unexpected ENS t2m units/step_type: {units}")
    else:
        report.add("ens_units", "pass", "all ENS t2m vars: units degC, step_type instant (converted to K via to_kelvin)")
    if problems:
        report.add("ens_init_valid_time", "fail", f"{len(problems)} files with init/valid-time problems, e.g. {problems[:3]}")
    else:
        report.add("ens_init_valid_time", "pass", f"all {n_init_ok} ENS files: init_time == filename 00 UTC and valid_time == init + lead_hours (exact)")
    report.add("ens_members", "pass" if set(members) == {51} else "warn",
               f"ENS members_in_mean distribution: {members} (51 throughout expected)")
    return {"grids": grids, "members": members, "ref_lat": ref_lat, "ref_lon": ref_lon}


def _scan_ext_headers(report: GridReport, files: list) -> dict:
    """Header scan of ALL Ext files: grid, t2m leads, units/comment, member counts."""
    grids, leadsets, units, members = {}, {}, {}, {}
    problems = []
    ref_lat = ref_lon = None
    for f in files:
        try:
            with open_local(f) as ds:
                key = (tuple(np.round(ds["latitude"].values, 9)), tuple(np.round(ds["longitude"].values, 9)))
                grids[key] = grids.get(key, 0) + 1
                ls = tuple(int(h) for h in ds["lead_hours_t2m"].values)
                leadsets[ls] = leadsets.get(ls, 0) + 1
                u = (ds["t2m_mean"].attrs.get("units"), ds["t2m_mean"].attrs.get("comment"))
                units[u] = units.get(u, 0) + 1
                m = int(ds.attrs.get("members_t2m", -1))
                members[m] = members.get(m, 0) + 1
                if ref_lat is None:
                    ref_lat, ref_lon = ds["latitude"].values, ds["longitude"].values
        except Exception as e:  # noqa: BLE001
            problems.append(f"{f.name}: open failed: {e}")
    if len(grids) != 1:
        report.add("ext_grid_uniform", "fail", f"Ext holding has {len(grids)} distinct grids")
    else:
        report.add("ext_grid_uniform", "pass", f"all {len(files)} Ext files share one grid ({len(ref_lat)} lat x {len(ref_lon)} lon)")
    if len(leadsets) != 1 or list(leadsets)[0] != tuple(EXT_LEAD_HOURS_T2M_EXPECTED):
        report.add("ext_leads_uniform", "fail", f"Ext t2m lead sets differ or unexpected: {[(len(k), v) for k, v in leadsets.items()]}")
    else:
        report.add("ext_leads_uniform", "pass", f"all Ext files: t2m leads 24..1104 h daily = lead days 1..46 (n={len(EXT_LEAD_HOURS_T2M_EXPECTED)})")
    expected_comment = "mean over the 24 h ending at lead_hours_t2m"
    if set(units) != {("degC", expected_comment)}:
        report.add("ext_units", "fail", f"unexpected Ext t2m units/comment: {units}")
    else:
        report.add("ext_units", "pass", f"all Ext t2m_mean: units degC, comment {expected_comment!r} (native S2S daily-mean product)")
    if problems:
        report.add("ext_open", "fail", f"{len(problems)} Ext files failed to open, e.g. {problems[:3]}")
    # member-count inhomogeneity: documented, not failed (mean RMSE stays comparable,
    # but the ensemble mean is over 51 vs 101 members — quantified in the report era split)
    if len(members) > 1:
        report.add("ext_members", "warn",
                   f"Ext members_t2m is NOT uniform: {members} — the ensemble mean is over different "
                   f"member counts across the record (ECMWF upgrade); quantified via the era split in the report")
    else:
        report.add("ext_members", "pass", f"Ext members_t2m uniform: {members}")
    return {"grids": grids, "members": members, "ref_lat": ref_lat, "ref_lon": ref_lon}


def _schedule_analysis(report: GridReport, ext_dates: list[str]) -> dict:
    """Actual Ext init schedule vs the ticket's Mon/Thu assumption (L-005: verify claims)."""
    import collections
    import datetime as _dt

    by_month: dict[tuple[int, int], set[int]] = collections.defaultdict(set)
    for d in ext_dates:
        dt = _dt.date.fromisoformat(d)
        by_month[(dt.year, dt.month)].add(dt.weekday())
    mon_thu_only = sorted(k for k, v in by_month.items() if v <= {0, 3})
    daily = sorted(k for k, v in by_month.items() if len(v) == 7)
    other = sorted(set(by_month) - set(mon_thu_only) - set(daily))
    if daily:
        report.add("ext_schedule", "warn",
                   f"Ext init schedule is NOT Mon/Thu throughout (ticket assumption): Mon/Thu-only months "
                   f"{mon_thu_only[0] if mon_thu_only else '-'}..{mon_thu_only[-1] if mon_thu_only else '-'} "
                   f"({len(mon_thu_only)}), fully daily months {daily[0]}..{daily[-1]} ({len(daily)}), "
                   f"transition {other}. ECMWF moved the extended range to daily runs in 2023. Main sample = "
                   f"ALL common init days; a Mon/Thu-only sensitivity is stored alongside.")
    else:
        report.add("ext_schedule", "pass", "Ext inits are Mon/Thu only, as the ticket assumes")
    return {"mon_thu_only_months": mon_thu_only, "daily_months": daily, "transition_months": other}


def _era5_daily_series(era: xr.Dataset, lat_sel=None, lon_sel=None) -> xr.DataArray:
    """ERA5 Germany-mean daily T2M (K) on the full grid or a lat/lon subset."""
    erac = denoise_spatial_coordinates(era)
    da = to_kelvin(erac["t2m"])
    if lat_sel is not None:
        da = da.sel(latitude=np.asarray(lat_sel), longitude=np.asarray(lon_sel))
    gm6h = area_weighted_spatial_mean(da)
    return daily_means(gm6h)


def run_grid_checks(ens_files: list, ext_files: list, common_dates: list[str]) -> tuple[GridReport, dict]:
    """All grid/input checks; returns (report, context dict for the compute phase)."""
    report = GridReport(title="T-006 grid/input checks — IFS ENS DE vs IFS Ext DE vs ERA5 DE (BEFORE any metric, L-001 rule)")
    ctx: dict = {}

    # -- inventories -----------------------------------------------------------
    ens_dates = [f.stem for f in ens_files]
    ext_dates = [f.stem for f in ext_files]
    report.add("inventory_ens", "pass", f"{len(ens_files)} ENS init files {min(ens_dates)}..{max(ens_dates)}")
    report.add("inventory_ext", "pass", f"{len(ext_files)} Ext init files {min(ext_dates)}..{max(ext_dates)}")
    non_nc = [p.name for p in sorted(paths.external_ifs_ext_de.iterdir()) if p.suffix != ".nc"]
    if non_nc:
        report.add("inventory_ext_non_nc", "warn", f"non-NetCDF entries in ifs_ext_de (ignored by the *.nc glob): {non_nc}")
    if not common_dates:
        report.add("common_inits", "fail", "no common init dates between ENS and Ext — cannot pair")
        return report, ctx
    report.add("common_inits", "pass",
               f"{len(common_dates)} common init days {common_dates[0]}..{common_dates[-1]} "
               f"(all Ext inits have an ENS counterpart: {set(ext_dates) <= set(ens_dates)})")
    ctx["schedule"] = _schedule_analysis(report, ext_dates)

    # -- header scans (all files) ------------------------------------------------
    ens_info = _scan_ens_headers(report, ens_files)
    ext_info = _scan_ext_headers(report, ext_files)
    ctx["ens_members"] = ens_info["members"]
    ctx["ext_members"] = ext_info["members"]

    # -- grid relations (raw + de-noised exact-join simulation, L-001/L-002) ------
    with open_local(ens_files[0]) as ens0, open_local(ext_files[0]) as ext0, open_local(paths.external_era5_de_6h) as era:
        report.summaries = [
            summarize_dataset("ifs_ens_de[0]", ens0),
            summarize_dataset("ifs_ext_de[0]", ext0),
            summarize_dataset("era5_de_6h", era),
        ]
        enc, erc, exc = (denoise_spatial_coordinates(d) for d in (ens0, era, ext0))
        raw_lat = inner_join_survivors(ens0["latitude"].values, era["latitude"].values)
        raw_lon = inner_join_survivors(ens0["longitude"].values, era["longitude"].values)
        den_lat = inner_join_survivors(enc["latitude"].values, erc["latitude"].values)
        den_lon = inner_join_survivors(enc["longitude"].values, erc["longitude"].values)
        n_lat, n_lon = enc.sizes["latitude"], enc.sizes["longitude"]
        if (raw_lat, raw_lon, den_lat, den_lon) == (n_lat, n_lon, n_lat, n_lon):
            report.add("grid_ens_vs_era5", "pass",
                       f"ENS and ERA5 share the identical 35x37 grid (exact inner join keeps all {n_lat} lat / {n_lon} lon, raw and de-noised)")
        else:
            report.add("grid_ens_vs_era5", "fail",
                       f"ENS vs ERA5 grid join drops points (raw {raw_lat}/{n_lat} lat, {raw_lon}/{n_lon} lon; "
                       f"de-noised {den_lat}/{n_lat}, {den_lon}/{n_lon}) — L-001 silent data loss")
        sub_lat = inner_join_survivors(exc["latitude"].values, enc["latitude"].values)
        sub_lon = inner_join_survivors(exc["longitude"].values, enc["longitude"].values)
        e_lat, e_lon = exc.sizes["latitude"], exc.sizes["longitude"]
        if (sub_lat, sub_lon) == (e_lat, e_lon):
            report.add("grid_ext_subset_of_ens", "pass",
                       f"Ext 6x7 grid points are an exact subset of the ENS/ERA5 35x37 grid points "
                       f"({sub_lat}/{e_lat} lat, {sub_lon}/{e_lon} lon survive the exact join) — the coarse-grid "
                       f"sensitivity (ENS and ERA5 aggregated on the Ext points) is well-defined")
        else:
            report.add("grid_ext_subset_of_ens", "fail",
                       f"Ext grid is NOT an exact subset of the ENS grid ({sub_lat}/{e_lat} lat, {sub_lon}/{e_lon} lon)")
        report.add("grids_differ_between_models", "warn",
                   "ENS/ERA5 use the 35x37 (0.25 deg) grid, Ext the 6x7 (1.5 deg) grid — the models are compared as "
                   "Germany-mean SERIES (each aggregated on its own native grid with the T-005 full-grid-equivalent "
                   "cell-area weights, L-006 rule); the residual representativity difference is quantified in the "
                   "report (ERA5 on both grids + identical-grid sensitivity), not ignored")
        lat_orders = []
        for label, d in (("ens", ens0), ("ext", ext0), ("era5", era)):
            v = d["latitude"].values
            lat_orders.append(f"{label}={'asc' if np.all(np.diff(v) > 0) else 'desc'}")
        report.add("latitude_order", "warn" if len(set(lat_orders)) > 1 else "pass",
                   f"latitude storage order: {lat_orders} — handled by explicit sortby in denoise_spatial_coordinates "
                   f"(never joined raw)")
        box_attr = ext0.attrs.get("box", "")
        actual = f"lat {float(ext0['latitude'].values.min())}-{float(ext0['latitude'].values.max())}"
        if "47.0" in str(box_attr) and "48.0" in actual:
            report.add("ext_box_attr", "warn",
                       f"Ext file attr 'box: {box_attr}' says lat 47.0-55.5 but the actual grid starts at 48.0 N "
                       f"({actual}) — attribute inconsistent with the grid; the actual grid coordinates are used "
                       f"(documented in the sibling project's ADR 0013 as decision DO-1/DW-1)")
        ctx["ext_lat"] = np.sort(exc["latitude"].values)
        ctx["ext_lon"] = np.sort(exc["longitude"].values)

        # -- ERA5 input checks ----------------------------------------------------
        t = era["time"].values
        steps_h = np.unique(np.diff(t).astype("timedelta64[h]").astype(int))
        if not (steps_h == 6).all():
            report.add("era5_six_hourly", "fail", f"ERA5 not strictly 6-hourly: {steps_h.tolist()}")
        else:
            report.add("era5_six_hourly", "pass", f"ERA5 strictly 6-hourly ({t.size} steps {t[0]}..{t[-1]})")
        hours = np.unique((t.astype("datetime64[h]") - t.astype("datetime64[D]")).astype(int))
        if set(hours.tolist()) != {0, 6, 12, 18}:
            report.add("era5_synoptic_hours", "fail", f"ERA5 hours of day {hours.tolist()} != [0, 6, 12, 18]")
        else:
            report.add("era5_synoptic_hours", "pass", "ERA5 hours of day exactly [0, 6, 12, 18]")
        if era["t2m"].attrs.get("units") is None:
            report.add("era5_units", "fail", "ERA5 t2m has no units attribute")
        else:
            report.add("era5_units", "pass", f"ERA5 t2m units {era['t2m'].attrs.get('units')!r} (converted to K via to_kelvin)")

        # -- lead coverage assertions --------------------------------------------------
        ens_leads = set(int(h) for h in ens0["lead_hours"].values)
        missing_ens = [h for L in LEAD_DAYS_PAIRED for h in step_lead_hours(L, SYNOPTIC_STEPS_H) if h not in ens_leads]
        if missing_ens:
            report.add("ens_lead_coverage", "fail", f"ENS synoptic leads missing for lead days 1..15: {missing_ens[:5]}")
        else:
            report.add("ens_lead_coverage", "pass",
                       "ENS leads cover the four synoptic steps {00,06,12,18} UTC of every lead day 1..15 "
                       "(day 15 needs leads 336..354 h <= 360 h; day 16 would need 366 h — not available, hence days 1..15)")
        # 8-step (3-hourly) sensitivity coverage: only the lead days whose full
        # 3-hourly step set exists in the holding (3-hourly only to 144 h -> days 1..6)
        days_8step = [L for L in LEAD_DAYS_PAIRED
                      if all(h in ens_leads for h in step_lead_hours(L, THREE_HOURLY_STEPS_H))]
        ctx["days_8step"] = days_8step
        if days_8step != LEAD_DAYS_PAIRED:
            report.add("ens_8step_coverage", "warn",
                       f"the 8-step (3-hourly) ENS daily-mean sensitivity exists only for lead days {days_8step} "
                       f"(the holding is 3-hourly only to 144 h, then 6-hourly) — stored as NaN beyond; the main "
                       f"4-synoptic-step convention is unaffected")
        else:
            report.add("ens_8step_coverage", "pass", "8-step (3-hourly) coverage for all lead days 1..15")
        ext_leads = set(int(h) for h in ext0["lead_hours_t2m"].values)
        missing_ext = [24 * L for L in LEAD_DAYS_EXT if 24 * L not in ext_leads]
        if missing_ext:
            report.add("ext_lead_coverage", "fail", f"Ext t2m leads missing for lead days 1..46: {missing_ext[:5]}")
        else:
            report.add("ext_lead_coverage", "pass", "Ext t2m leads cover lead days 1..46 (24..1104 h daily)")

        # -- empirical valid-time alignment check (BEFORE any metric) ------------------
        # Ext lead 24L is labeled "24 h mean ending at lead_hours_t2m"; the candidate
        # valid days are init+L-1+offset. The correct offset must show the clear RMSE
        # minimum against the ERA5 daily truth (the sibling project's ADR 0013 uses the
        # same value-based convention check).
        truth_daily = _era5_daily_series(era)
        ctx["truth_daily_fine"] = truth_daily
        truth_index = {str(d)[:10]: i for i, d in enumerate(truth_daily["time"].values)}
        step = max(1, len(common_dates) // ALIGN_SAMPLE_MAX_INITS)
        sample_dates = common_dates[::step][:ALIGN_SAMPLE_MAX_INITS]
        sse = {off: 0.0 for off in ALIGN_OFFSETS}
        ens_ext_sse = {off: 0.0 for off in ALIGN_OFFSETS}
        ens_ext_n = {off: 0 for off in ALIGN_OFFSETS}
        n_align = 0
        for d in sample_dates:
            init = np.datetime64(d)
            with open_local(paths.external_ifs_ext_de / f"{d}.nc") as ext, open_local(paths.external_ifs_ens_de / f"{d}.nc") as ens:
                extc = denoise_spatial_coordinates(ext)
                g = area_weighted_spatial_mean(to_kelvin(extc["t2m_mean"]).rename({"lead_hours_t2m": "lead"}), time_dim="lead")
                ext_leads_arr = [int(h) for h in ext["lead_hours_t2m"].values]
                ensc = denoise_spatial_coordinates(ens)
                gens = area_weighted_spatial_mean(to_kelvin(ensc["t2m_mean"]).rename({"lead_hours": "lead"}), time_dim="lead")
                ens_leads_arr = [int(h) for h in ens["lead_hours"].values]
                for L in ALIGN_LEAD_DAYS:
                    ext_val = float(g.values[ext_leads_arr.index(24 * L)])
                    for off in ALIGN_OFFSETS:
                        day = valid_day_for_lead_day(init, L) + np.timedelta64(off, "D")
                        key = str(day)[:10]
                        if key in truth_index:
                            tv = float(truth_daily.values[truth_index[key]])
                            sse[off] += (ext_val - tv) ** 2
                        # cross-check: Ext lead day L vs the ENS daily mean of the
                        # SHIFTED lead day L+off (offset 0 = same valid day)
                        L_ens = L + off
                        if 1 <= L_ens <= max(LEAD_DAYS_PAIRED):
                            ens_val_off = float(lead_day_means_from_instantaneous(gens.values, ens_leads_arr, [L_ens])[0])
                            ens_ext_sse[off] += (ens_val_off - ext_val) ** 2
                            ens_ext_n[off] += 1
                    n_align += 1
    rmse_off = {off: float(np.sqrt(sse[off] / max(n_align, 1))) for off in ALIGN_OFFSETS}
    rmse_ens_ext = {off: float(np.sqrt(ens_ext_sse[off] / max(ens_ext_n[off], 1))) for off in ALIGN_OFFSETS}
    best_alt = min(rmse_off[o] for o in ALIGN_OFFSETS if o != 0)
    if rmse_off[0] <= ALIGN_PASS_RATIO * best_alt and rmse_off[0] == min(rmse_off.values()):
        report.add("valid_time_alignment", "pass",
                   f"Ext lead 24L == 24 h mean of UTC day init+L-1 CONFIRMED empirically ({n_align} samples, "
                   f"{len(sample_dates)} inits x leads {ALIGN_LEAD_DAYS}): RMSE vs ERA5 daily at offset 0 = "
                   f"{rmse_off[0]:.3f} K vs offset -1 = {rmse_off[-1]:.3f} K, offset +1 = {rmse_off[+1]:.3f} K "
                   f"(clear minimum at offset 0)")
    else:
        report.add("valid_time_alignment", "fail",
                   f"valid-time alignment NOT confirmed: RMSE vs ERA5 at offsets {ALIGN_OFFSETS} = "
                   f"{[round(rmse_off[o], 3) for o in ALIGN_OFFSETS]} K — do not compute metrics")
    report.add("valid_time_alignment_ens_crosscheck", "pass" if rmse_ens_ext[0] == min(rmse_ens_ext.values()) else "warn",
               f"cross-check Ext lead day L vs the ENS daily mean of the shifted lead day L+offset: RMSE at offset 0 "
               f"(same valid day) = {rmse_ens_ext[0]:.3f} K vs -1 = {rmse_ens_ext[-1]:.3f} K, +1 = {rmse_ens_ext[+1]:.3f} K "
               f"(same model family; informational — n per offset {ens_ext_n})")
    ctx["alignment_rmse"] = rmse_off
    ctx["alignment_rmse_ens_ext"] = rmse_ens_ext
    ctx["alignment_n"] = n_align

    # -- truth coverage of the needed valid days ------------------------------------
    last_truth_day = str(truth_daily["time"].values[-1])[:10]
    n_missing_by_lead = {}
    for L in LEAD_DAYS_EXT:
        n_miss = sum(1 for d in common_dates if str(valid_day_for_lead_day(np.datetime64(d), L))[:10] > last_truth_day)
        if n_miss:
            n_missing_by_lead[L] = n_miss
    if n_missing_by_lead:
        worst = max(n_missing_by_lead)
        report.add("truth_coverage", "warn",
                   f"ERA5 truth ends {last_truth_day}; late inits lose their longest leads (samples per lead day "
                   f"stored as n): e.g. lead day {worst} misses {n_missing_by_lead[worst]} of {len(common_dates)} "
                   f"inits. Days 1..15 fully covered: {all(L not in n_missing_by_lead for L in LEAD_DAYS_PAIRED)}.")
    else:
        report.add("truth_coverage", "pass", f"ERA5 truth covers all needed valid days (ends {last_truth_day})")
    ctx["n_missing_by_lead"] = n_missing_by_lead

    report.notes.append(
        "Lead-day convention: lead day L = the L-th 24 h period after init = UTC day init+(L-1) (00 UTC inits). "
        "Ext native lead 24L h = the S2S 24 h mean ending at init+24L h = the mean of that UTC day; ENS lead day L = "
        "mean of the four synoptic steps {00,06,12,18} UTC of that day (leads 24(L-1)+{0,6,12,18}); truth = ERA5 "
        "Germany-mean daily mean (T-005 daily_means) of that UTC day."
    )
    report.notes.append(
        "The two models are NEVER combined grid-point-wise: each is aggregated on its own native grid first "
        "(area_weighted_spatial_mean, full-grid-equivalent weights); the comparison happens on the resulting 1D "
        "Germany-mean daily series, paired per (init, valid day)."
    )
    return report, ctx


# --------------------------------------------------------------------------- #
# Step 2: compute the Germany-mean daily series per init and lead day           #
# --------------------------------------------------------------------------- #


def compute_series(common_dates: list[str], ctx: dict) -> dict:
    """Build all per-init per-lead-day Germany-mean series (loud on any defect)."""
    ext_lat, ext_lon = ctx["ext_lat"], ctx["ext_lon"]
    truth_daily_fine = ctx["truth_daily_fine"]
    with open_local(paths.external_era5_de_6h) as era:
        truth_daily_coarse = _era5_daily_series(era, lat_sel=ext_lat, lon_sel=ext_lon)
    truth_index = {str(d)[:10]: i for i, d in enumerate(truth_daily_fine["time"].values)}
    truth_coarse_values = truth_daily_coarse.values

    n_init = len(common_dates)
    n_lead = len(LEAD_DAYS_EXT)
    shape = (n_init, n_lead)
    out = {
        "ens_mean_fine": np.full(shape, np.nan),
        "ens_ctrl_fine": np.full(shape, np.nan),
        "ens_mean_coarse": np.full(shape, np.nan),
        "ens_ctrl_coarse": np.full(shape, np.nan),
        "ens_mean_fine_8step": np.full(shape, np.nan),
        "ext_mean": np.full(shape, np.nan),
        "ext_ctrl": np.full(shape, np.nan),
        "truth_fine_sample": np.full(shape, np.nan),
        "truth_coarse_sample": np.full(shape, np.nan),
    }
    members_ens = np.zeros(n_init, dtype=np.int64)
    members_ext = np.zeros(n_init, dtype=np.int64)
    weekdays = np.zeros(n_init, dtype=np.int64)
    n15 = len(LEAD_DAYS_PAIRED)
    days_8step = ctx.get("days_8step", LEAD_DAYS_PAIRED)
    idx_8step = [L - 1 for L in days_8step]  # 0-based lead_day indices

    t0 = time.time()
    for i, d in enumerate(common_dates):
        init = np.datetime64(d)
        weekdays[i] = (init.astype("datetime64[D]").astype(int) + 3) % 7  # 1970-01-01 was a Thursday (Mon=0)
        # -- truth samples for all lead days -------------------------------------
        for j, L in enumerate(LEAD_DAYS_EXT):
            key = str(valid_day_for_lead_day(init, L))[:10]
            if key in truth_index:
                k = truth_index[key]
                out["truth_fine_sample"][i, j] = float(truth_daily_fine.values[k])
                out["truth_coarse_sample"][i, j] = float(truth_coarse_values[k])
        # -- ENS -------------------------------------------------------------------
        with open_local(paths.external_ifs_ens_de / f"{d}.nc") as ens:
            members_ens[i] = int(ens.attrs.get("members_in_mean", -1))
            ensc = denoise_spatial_coordinates(ens)
            ens_leads = [int(h) for h in ens["lead_hours"].values]
            for src, dst in (("t2m_mean", "ens_mean_fine"), ("t2m_control", "ens_ctrl_fine")):
                da = to_kelvin(ensc[src]).rename({"lead_hours": "lead"})
                gm = area_weighted_spatial_mean(da, time_dim="lead")
                vals4 = lead_day_means_from_instantaneous(gm.values, ens_leads, LEAD_DAYS_PAIRED, steps=SYNOPTIC_STEPS_H)
                out[dst][i, :n15] = vals4
                if src == "t2m_mean" and idx_8step:
                    # 8-step (3-hourly) sensitivity — only where the holding is 3-hourly
                    out["ens_mean_fine_8step"][i, idx_8step] = lead_day_means_from_instantaneous(
                        gm.values, ens_leads, days_8step, steps=THREE_HOURLY_STEPS_H)
                # coarse variant: same field on the Ext 6x7 points, same weights Ext uses
                da_c = da.sel(latitude=ext_lat, longitude=ext_lon)
                if da_c.sizes["latitude"] != ext_lat.size or da_c.sizes["longitude"] != ext_lon.size:
                    raise ValueError(f"ENS coarse selection at {d} returned {da_c.sizes} — expected "
                                     f"{ext_lat.size}x{ext_lon.size} (loud)")
                gm_c = area_weighted_spatial_mean(da_c, time_dim="lead")
                out[dst.replace("_fine", "_coarse")][i, :n15] = lead_day_means_from_instantaneous(
                    gm_c.values, ens_leads, LEAD_DAYS_PAIRED, steps=SYNOPTIC_STEPS_H)
        # -- Ext -------------------------------------------------------------------
        with open_local(paths.external_ifs_ext_de / f"{d}.nc") as ext:
            members_ext[i] = int(ext.attrs.get("members_t2m", -1))
            extc = denoise_spatial_coordinates(ext)
            ext_leads = [int(h) for h in ext["lead_hours_t2m"].values]
            for src, dst in (("t2m_mean", "ext_mean"), ("t2m_control", "ext_ctrl")):
                da = to_kelvin(extc[src]).rename({"lead_hours_t2m": "lead"})
                gm = area_weighted_spatial_mean(da, time_dim="lead")
                out[dst][i, :] = lead_day_values_from_daily(gm.values, ext_leads, LEAD_DAYS_EXT)
        if (i + 1) % 200 == 0:
            print(f"[compute] {i + 1}/{n_init} inits ({time.time() - t0:.0f}s)", flush=True)
    out["members_ens"] = members_ens
    out["members_ext"] = members_ext
    out["weekdays"] = weekdays
    out["truth_daily_fine"] = truth_daily_fine
    out["truth_daily_coarse"] = truth_daily_coarse
    return out


def write_series_nc(res: dict, common_dates: list[str]) -> None:
    """Write the per-init per-lead-day series artifact (deterministic)."""
    init_coord = np.array([np.datetime64(d) for d in common_dates], dtype="datetime64[ns]")
    lead_coord = np.array(LEAD_DAYS_EXT, dtype=np.int64)
    truth_t = res["truth_daily_fine"]["time"].values
    ds = xr.Dataset(
        {
            "ens_mean_fine": (("init", "lead_day"), res["ens_mean_fine"]),
            "ens_ctrl_fine": (("init", "lead_day"), res["ens_ctrl_fine"]),
            "ens_mean_coarse": (("init", "lead_day"), res["ens_mean_coarse"]),
            "ens_ctrl_coarse": (("init", "lead_day"), res["ens_ctrl_coarse"]),
            "ens_mean_fine_8step": (("init", "lead_day"), res["ens_mean_fine_8step"]),
            "ext_mean": (("init", "lead_day"), res["ext_mean"]),
            "ext_ctrl": (("init", "lead_day"), res["ext_ctrl"]),
            "truth_fine_sample": (("init", "lead_day"), res["truth_fine_sample"]),
            "truth_coarse_sample": (("init", "lead_day"), res["truth_coarse_sample"]),
            "members_ens": (("init",), res["members_ens"]),
            "members_ext": (("init",), res["members_ext"]),
            "init_weekday": (("init",), res["weekdays"]),
            "truth_fine_daily": (("time",), res["truth_daily_fine"].values),
            "truth_coarse_daily": (("time",), res["truth_daily_coarse"].values),
        },
        coords={
            "init": init_coord,
            "lead_day": lead_coord,
            "time": truth_t,
        },
        attrs={
            "description": (
                "T-006 per-init per-lead-day Germany-mean daily T2M series (K). Lead day L = UTC day init+(L-1) "
                "(the L-th 24 h period after a 00 UTC init). ens_*: IFS ENS t2m_mean/t2m_control aggregated on the "
                "native 35x37 grid ('fine') and on the Ext 6x7 grid points ('coarse', same weights Ext uses), daily "
                "mean = four synoptic steps {00,06,12,18} UTC of the valid day (ens_mean_fine_8step = all eight "
                "3-hourly steps, temporal-sampling sensitivity, lead days 1..6 only — the holding is 3-hourly only "
                "to 144 h, then 6-hourly; NaN beyond); lead days 1..15 only (NaN beyond). ext_*: IFS "
                "Extended Range t2m_mean/t2m_control on the native 6x7 grid, native S2S 24 h mean ending at lead "
                "24L h; lead days 1..46. truth_*_sample: ERA5 Germany-mean daily mean looked up at the valid day "
                "(NaN where the ERA5 record ends); truth_*_daily: the full ERA5 daily record on both grids. "
                "All spatial aggregates use the T-005 full-grid-equivalent cell-area weights (L-006 rule)."
            ),
            "units": "K",
            "lead_day_convention": "lead day L = UTC day init+(L-1); Ext native lead 24L h; ENS leads 24(L-1)+{0,6,12,18} h",
            "source_ens": str(paths.external_ifs_ens_de),
            "source_ext": str(paths.external_ifs_ext_de),
            "source_era5": str(paths.external_era5_de_6h),
            "n_common_inits": len(common_dates),
            "common_init_range": f"{common_dates[0]}..{common_dates[-1]}",
            "computed_by": SCRIPT,
        },
    )
    for v in ds.data_vars:
        if v not in ("members_ens", "members_ext", "init_weekday"):
            ds[v].attrs["units"] = "K"
    ds.to_netcdf(paths.t006_germany_mean_series_nc)
    ds.close()
    print(f"[output] {paths.t006_germany_mean_series_nc}", flush=True)


# --------------------------------------------------------------------------- #
# Step 3: metrics FROM THE STORED series artifact (L-005 rule)                  #
# --------------------------------------------------------------------------- #


def _sq(fc: np.ndarray, truth: np.ndarray) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        return (fc - truth) ** 2


def compute_metrics_from_stored() -> dict:
    """Re-open the stored series artifact and compute every metric from it."""
    ds = xr.open_dataset(paths.t006_germany_mean_series_nc)
    lead_days = ds["lead_day"].values
    i15 = np.flatnonzero(lead_days <= 15)          # paired range indices
    inits = ds["init"].values
    blocks = month_block_ids(inits)
    weekdays = ds["init_weekday"].values
    members_ext = ds["members_ext"].values
    mon_thu = np.isin(weekdays, MONTHU_WEEKDAYS)

    def col(name: str) -> np.ndarray:
        return ds[name].values.astype("float64")

    truth_fine = col("truth_fine_sample")
    truth_coarse = col("truth_coarse_sample")
    sq = {
        "ens_mean_fine": _sq(col("ens_mean_fine"), truth_fine),
        "ens_ctrl_fine": _sq(col("ens_ctrl_fine"), truth_fine),
        "ext_mean_fine": _sq(col("ext_mean"), truth_fine),
        "ext_ctrl_fine": _sq(col("ext_ctrl"), truth_fine),
        "ens_mean_coarse": _sq(col("ens_mean_coarse"), truth_coarse),
        "ens_ctrl_coarse": _sq(col("ens_ctrl_coarse"), truth_coarse),
        "ext_mean_coarse": _sq(col("ext_mean"), truth_coarse),
        "ext_ctrl_coarse": _sq(col("ext_ctrl"), truth_coarse),
    }

    m: dict = {"lead_days": lead_days, "sq": sq, "inits": inits, "members_ext": members_ext}

    # -- main paired comparison, days 1..15, both vs the same (fine) truth --------
    a = sq["ens_mean_fine"][:, i15]
    b = sq["ext_mean_fine"][:, i15]
    m["main_iid"] = paired_rmse_diff_with_ci(a, b, n_boot=N_BOOT, seed=SEED)
    m["main_block"] = paired_rmse_diff_with_ci(a, b, n_boot=N_BOOT, seed=SEED, block_ids=blocks)

    # -- identical-grid sensitivity: both on the Ext 6x7 points vs coarse truth ----
    a_c = sq["ens_mean_coarse"][:, i15]
    b_c = sq["ext_mean_coarse"][:, i15]
    m["samegrid_iid"] = paired_rmse_diff_with_ci(a_c, b_c, n_boot=N_BOOT, seed=SEED)
    m["samegrid_block"] = paired_rmse_diff_with_ci(a_c, b_c, n_boot=N_BOOT, seed=SEED, block_ids=blocks)

    # -- Ext-only curve, days 1..46 (no ENS counterpart beyond day 15) -------------
    m["ext_only_fine"] = rmse_per_lead(sq["ext_mean_fine"])
    m["ext_only_coarse"] = rmse_per_lead(sq["ext_mean_coarse"])
    m["ens_curve_fine"] = rmse_per_lead(sq["ens_mean_fine"])

    # -- control vs mean (ensemble value-add), both models --------------------------
    m["ctrlmean_ens"] = paired_rmse_diff_with_ci(sq["ens_mean_fine"][:, i15], sq["ens_ctrl_fine"][:, i15], n_boot=N_BOOT, seed=SEED)
    m["ctrlmean_ext"] = paired_rmse_diff_with_ci(sq["ext_mean_fine"], sq["ext_ctrl_fine"], n_boot=N_BOOT, seed=SEED)
    m["ctrlmean_ext_block"] = paired_rmse_diff_with_ci(sq["ext_mean_fine"], sq["ext_ctrl_fine"], n_boot=N_BOOT, seed=SEED, block_ids=blocks)
    m["ctrlmean_ens_coarse"] = paired_rmse_diff_with_ci(sq["ens_mean_coarse"][:, i15], sq["ens_ctrl_coarse"][:, i15], n_boot=N_BOOT, seed=SEED)
    m["ctrlmean_ext_coarse"] = paired_rmse_diff_with_ci(sq["ext_mean_coarse"], sq["ext_ctrl_coarse"], n_boot=N_BOOT, seed=SEED)

    # -- era split (Ext member-count inhomogeneity 51 -> 101 on 2023-06-28) ---------
    era51 = members_ext == 51
    era101 = members_ext == 101
    m["ext_era51"] = rmse_per_lead(sq["ext_mean_fine"][era51])
    m["ext_era101"] = rmse_per_lead(sq["ext_mean_fine"][era101])
    m["main_era51"] = paired_rmse_diff_with_ci(a[era51], b[era51], n_boot=N_BOOT, seed=SEED)
    m["main_era101"] = paired_rmse_diff_with_ci(a[era101], b[era101], n_boot=N_BOOT, seed=SEED)

    # -- Mon/Thu-only sensitivity (the ticket's literal sample definition) ----------
    m["main_mon_thu"] = paired_rmse_diff_with_ci(a[mon_thu], b[mon_thu], n_boot=N_BOOT, seed=SEED)
    m["ext_only_mon_thu"] = rmse_per_lead(sq["ext_mean_fine"][mon_thu])

    # -- representativity statistics -------------------------------------------------
    # (a) the Germany-mean QUANTITY itself on the two grids, over the distinct valid
    #     days of the paired days-1..15 sample
    paired_days = np.unique(np.array([valid_day_for_lead_day(init, L) for init in inits for L in range(1, 16)]))
    t_index = {str(d)[:10]: i for i, d in enumerate(ds["time"].values)}
    tf, tc = [], []
    for d in paired_days:
        k = t_index.get(str(d)[:10])
        if k is not None:
            tf.append(float(ds["truth_fine_daily"].values[k]))
            tc.append(float(ds["truth_coarse_daily"].values[k]))
    tf = np.asarray(tf)
    tc = np.asarray(tc)
    d_truth = tc - tf
    m["repr_truth"] = {
        "n_days": int(tf.size),
        "bias": float(d_truth.mean()),
        "std": float(d_truth.std()),
        "rmse": float(np.sqrt((d_truth**2).mean())),
        "min": float(d_truth.min()),
        "max": float(d_truth.max()),
        "corr": float(np.corrcoef(tf, tc)[0, 1]),
    }
    # (b) ENS mean on the two grids over the paired (init, lead day) sample
    ens_f = col("ens_mean_fine")[:, i15]
    ens_c = col("ens_mean_coarse")[:, i15]
    ok = np.isfinite(ens_f) & np.isfinite(ens_c)
    d_ens = ens_c[ok] - ens_f[ok]
    m["repr_ens"] = {
        "n": int(ok.sum()),
        "bias": float(d_ens.mean()),
        "std": float(d_ens.std()),
        "rmse": float(np.sqrt((d_ens**2).mean())),
    }
    # (c) temporal sampling: ENS 8-step vs 4-step daily mean over the paired sample
    e8 = col("ens_mean_fine_8step")[:, i15]
    e4 = col("ens_mean_fine")[:, i15]
    ok8 = np.isfinite(e8) & np.isfinite(e4)
    d8 = np.abs(e8[ok8] - e4[ok8])
    m["repr_8step"] = {"mean_abs": float(d8.mean()), "max_abs": float(d8.max())}
    ds.close()
    return m


def write_metrics_nc(m: dict) -> None:
    """Write the metrics artifact (all curves + per-init squared errors)."""
    lead_days = m["lead_days"]
    i15 = np.flatnonzero(lead_days <= 15)

    def pad15(arr: np.ndarray) -> np.ndarray:
        """Embed a days-1..15 curve into the full 1..46 lead_day axis (NaN beyond)."""
        out = np.full(lead_days.size, np.nan)
        out[i15] = arr
        return out

    main, mainb = m["main_iid"], m["main_block"]
    sg, sgb = m["samegrid_iid"], m["samegrid_block"]
    ce, cx = m["ctrlmean_ens"], m["ctrlmean_ext"]
    cxb = m["ctrlmean_ext_block"]
    cec, cxc = m["ctrlmean_ens_coarse"], m["ctrlmean_ext_coarse"]
    e51, e101 = m["ext_era51"], m["ext_era101"]
    m51, m101 = m["main_era51"], m["main_era101"]
    mmt = m["main_mon_thu"]
    ext_only_f, ext_n_f = m["ext_only_fine"]
    ext_only_c, ext_n_c = m["ext_only_coarse"]
    ens_curve, ens_n = m["ens_curve_fine"]
    ext_mt, ext_mt_n = m["ext_only_mon_thu"]

    ds = xr.Dataset(
        {
            # main paired comparison (both vs the same fine-grid truth), days 1..15
            "rmse_ens_mean": (("lead_day",), pad15(main["rmse_a"])),
            "rmse_ext_mean": (("lead_day",), pad15(main["rmse_b"])),
            "diff_ext_minus_ens": (("lead_day",), pad15(main["diff"])),
            "diff_ci_low_iid": (("lead_day",), pad15(main["ci_low"])),
            "diff_ci_high_iid": (("lead_day",), pad15(main["ci_high"])),
            "diff_ci_low_block": (("lead_day",), pad15(mainb["ci_low"])),
            "diff_ci_high_block": (("lead_day",), pad15(mainb["ci_high"])),
            "n_paired": (("lead_day",), pad15(main["n"])),
            # identical-grid sensitivity (both on the Ext 6x7 points vs coarse truth)
            "rmse_ens_mean_coarse": (("lead_day",), pad15(sg["rmse_a"])),
            "rmse_ext_mean_coarse": (("lead_day",), pad15(sg["rmse_b"])),
            "diff_samegrid": (("lead_day",), pad15(sg["diff"])),
            "diff_samegrid_ci_low": (("lead_day",), pad15(sg["ci_low"])),
            "diff_samegrid_ci_high": (("lead_day",), pad15(sg["ci_high"])),
            "diff_samegrid_ci_low_block": (("lead_day",), pad15(sgb["ci_low"])),
            "diff_samegrid_ci_high_block": (("lead_day",), pad15(sgb["ci_high"])),
            # Ext-only curve days 1..46 (NO ENS counterpart beyond day 15)
            "rmse_ext_mean_1_46": (("lead_day",), ext_only_f),
            "n_ext_1_46": (("lead_day",), ext_n_f),
            "rmse_ext_mean_coarse_1_46": (("lead_day",), ext_only_c),
            "n_ext_coarse_1_46": (("lead_day",), ext_n_c),
            "rmse_ens_mean_1_15": (("lead_day",), ens_curve),
            "n_ens_1_15": (("lead_day",), ens_n),
            # control vs mean (value-add = RMSE_control - RMSE_mean; positive = mean better)
            "rmse_ens_ctrl": (("lead_day",), pad15(ce["rmse_b"])),
            "valueadd_ens_ctrl_minus_mean": (("lead_day",), pad15(ce["diff"])),
            "valueadd_ens_ci_low": (("lead_day",), pad15(ce["ci_low"])),
            "valueadd_ens_ci_high": (("lead_day",), pad15(ce["ci_high"])),
            "rmse_ext_ctrl": (("lead_day",), cx["rmse_b"]),
            "valueadd_ext_ctrl_minus_mean": (("lead_day",), cx["diff"]),
            "valueadd_ext_ci_low": (("lead_day",), cx["ci_low"]),
            "valueadd_ext_ci_high": (("lead_day",), cx["ci_high"]),
            "valueadd_ext_ci_low_block": (("lead_day",), cxb["ci_low"]),
            "valueadd_ext_ci_high_block": (("lead_day",), cxb["ci_high"]),
            "rmse_ens_ctrl_coarse": (("lead_day",), pad15(cec["rmse_b"])),
            "valueadd_ens_coarse": (("lead_day",), pad15(cec["diff"])),
            "rmse_ext_ctrl_coarse": (("lead_day",), cxc["rmse_b"]),
            "valueadd_ext_coarse": (("lead_day",), cxc["diff"]),
            # era split (Ext members 51 vs 101)
            "rmse_ext_mean_era51": (("lead_day",), e51[0]),
            "n_ext_era51": (("lead_day",), e51[1]),
            "rmse_ext_mean_era101": (("lead_day",), e101[0]),
            "n_ext_era101": (("lead_day",), e101[1]),
            "diff_ext_minus_ens_era51": (("lead_day",), pad15(m51["diff"])),
            "diff_ext_minus_ens_era101": (("lead_day",), pad15(m101["diff"])),
            "n_paired_era51": (("lead_day",), pad15(m51["n"])),
            "n_paired_era101": (("lead_day",), pad15(m101["n"])),
            # Mon/Thu-only sensitivity
            "rmse_ens_mean_mon_thu": (("lead_day",), pad15(mmt["rmse_a"])),
            "rmse_ext_mean_mon_thu": (("lead_day",), pad15(mmt["rmse_b"])),
            "diff_ext_minus_ens_mon_thu": (("lead_day",), pad15(mmt["diff"])),
            "diff_mon_thu_ci_low": (("lead_day",), pad15(mmt["ci_low"])),
            "diff_mon_thu_ci_high": (("lead_day",), pad15(mmt["ci_high"])),
            "n_paired_mon_thu": (("lead_day",), pad15(mmt["n"])),
            "rmse_ext_mean_1_46_mon_thu": (("lead_day",), ext_mt),
            "n_ext_1_46_mon_thu": (("lead_day",), ext_mt_n),
            # representativity scalars
            "repr_truth_coarse_minus_fine_bias": ((), m["repr_truth"]["bias"]),
            "repr_truth_coarse_minus_fine_std": ((), m["repr_truth"]["std"]),
            "repr_truth_coarse_minus_fine_rmse": ((), m["repr_truth"]["rmse"]),
            "repr_truth_coarse_minus_fine_min": ((), m["repr_truth"]["min"]),
            "repr_truth_coarse_minus_fine_max": ((), m["repr_truth"]["max"]),
            "repr_truth_coarse_minus_fine_corr": ((), m["repr_truth"]["corr"]),
            "repr_truth_n_days": ((), m["repr_truth"]["n_days"]),
            "repr_ens_coarse_minus_fine_bias": ((), m["repr_ens"]["bias"]),
            "repr_ens_coarse_minus_fine_std": ((), m["repr_ens"]["std"]),
            "repr_ens_coarse_minus_fine_rmse": ((), m["repr_ens"]["rmse"]),
            "repr_ens_n": ((), m["repr_ens"]["n"]),
            "repr_8step_minus_4step_mean_abs": ((), m["repr_8step"]["mean_abs"]),
            "repr_8step_minus_4step_max_abs": ((), m["repr_8step"]["max_abs"]),
            # per-init squared errors (reproducibility of every curve above)
            "sq_ens_mean_fine": (("init", "lead_day"), m["sq"]["ens_mean_fine"]),
            "sq_ext_mean_fine": (("init", "lead_day"), m["sq"]["ext_mean_fine"]),
            "sq_ens_ctrl_fine": (("init", "lead_day"), m["sq"]["ens_ctrl_fine"]),
            "sq_ext_ctrl_fine": (("init", "lead_day"), m["sq"]["ext_ctrl_fine"]),
            "sq_ens_mean_coarse": (("init", "lead_day"), m["sq"]["ens_mean_coarse"]),
            "sq_ext_mean_coarse": (("init", "lead_day"), m["sq"]["ext_mean_coarse"]),
            "members_ext": (("init",), m["members_ext"]),
        },
        coords={
            "lead_day": lead_days,
            "init": m["inits"],
        },
        attrs={
            "description": (
                "T-006 paired RMSE per lead day on Germany-mean daily T2M (K). Main: ENS-mean and Ext-mean vs the "
                "SAME ERA5 fine-grid (35x37) truth on identical (init, valid-day) samples, days 1..15; "
                "diff_ext_minus_ens = RMSE_ext - RMSE_ens with paired bootstrap 95% CIs over inits (iid and "
                "calendar-month blocks). samegrid: identical-grid sensitivity (both models aggregated on the Ext "
                "6x7 points vs the coarse-grid truth) — removes grid representativity; the remaining difference "
                "is a model/product difference (temporal sampling, ensemble size and configuration still bundled). "
                "rmse_ext_mean_1_46: Ext-only curve days 1..46 (NO ENS counterpart beyond day "
                "15). valueadd_*: RMSE_control - RMSE_mean (positive = the ensemble mean beats the control). "
                "era51/era101: split by the Ext member count (51 until 2023-06-26, 101 from 2023-06-28). "
                "mon_thu: sensitivity restricted to Mon/Thu inits (the ticket's assumed Ext schedule). "
                "repr_*: representativity statistics (truth and ENS Germany-mean on the two grids; 8-step vs "
                "4-step temporal sampling). sq_*: per-init squared errors behind every curve (K^2)."
            ),
            "units": "K",
            "n_boot": N_BOOT,
            "seed": SEED,
            "ci_method": "percentile 95% CI of the paired bootstrap over inits (iid rows; block = calendar-month blocks)",
            "lead_day_convention": "lead day L = UTC day init+(L-1); Ext native lead 24L h; ENS 4 synoptic steps",
            "truth": "ERA5 DE Germany-mean daily mean (T-005 daily_means), fine 35x37 grid (main) and coarse 6x7 Ext points (sensitivity)",
            "computed_by": SCRIPT,
        },
    )
    for v in ds.data_vars:
        if v.startswith("sq_"):
            ds[v].attrs["units"] = "K^2"
        elif v.startswith(("rmse", "diff", "valueadd")) or (v.startswith("repr_") and not v.endswith(("_n", "_n_days"))):
            ds[v].attrs["units"] = "K"
    ds.to_netcdf(paths.t006_paired_rmse_nc)
    ds.close()
    print(f"[output] {paths.t006_paired_rmse_nc}", flush=True)


# --------------------------------------------------------------------------- #
# Step 4: report — generated FROM THE STORED artifacts (L-005 rule)             #
# --------------------------------------------------------------------------- #


def _f(x: float, nd: int = 3) -> str:
    return "NaN" if not np.isfinite(x) else f"{x:.{nd}f}"


def generate_report() -> str:
    """Re-open the stored artifacts and build the report from their numbers."""
    m = xr.open_dataset(paths.t006_paired_rmse_nc)
    s = xr.open_dataset(paths.t006_germany_mean_series_nc)
    ld = m["lead_day"].values
    i15 = np.flatnonzero(ld <= 15)
    days15 = ld[i15]

    def curve(name: str) -> np.ndarray:
        return m[name].values.astype("float64")

    diff = curve("diff_ext_minus_ens")[i15]
    lo_b = curve("diff_ci_low_block")[i15]
    hi_b = curve("diff_ci_high_block")[i15]
    lo_i = curve("diff_ci_low_iid")[i15]
    hi_i = curve("diff_ci_high_iid")[i15]
    rmse_ens = curve("rmse_ens_mean")[i15]
    rmse_ext = curve("rmse_ext_mean")[i15]
    n_paired = curve("n_paired")[i15]
    sg_diff = curve("diff_samegrid")[i15]
    sg_lo = curve("diff_samegrid_ci_low_block")[i15]
    sg_hi = curve("diff_samegrid_ci_high_block")[i15]
    sg_ens = curve("rmse_ens_mean_coarse")[i15]
    sg_ext = curve("rmse_ext_mean_coarse")[i15]

    # significant-deviation days (block CI excludes 0)
    sig = [(int(d), float(dd)) for d, dd, l, h in zip(days15, diff, lo_b, hi_b)
           if np.isfinite(dd) and (l > 0 or h < 0)]
    sig_days = [d for d, _ in sig]
    mean_diff = float(np.nanmean(diff))
    mean_sg = float(np.nanmean(sg_diff))
    sg_sig_days = [int(d) for d, dd, l, h in zip(days15, sg_diff, sg_lo, sg_hi)
                   if np.isfinite(dd) and (l > 0 or h < 0)]

    # Ext-only tail
    ext146 = curve("rmse_ext_mean_1_46")
    n146 = curve("n_ext_1_46")
    ext_c146 = curve("rmse_ext_mean_coarse_1_46")

    # control vs mean
    va_ens = curve("valueadd_ens_ctrl_minus_mean")[i15]
    va_ext = curve("valueadd_ext_ctrl_minus_mean")
    va_ext_lo = curve("valueadd_ext_ci_low_block")
    va_ext_hi = curve("valueadd_ext_ci_high_block")
    rmse_ens_ctrl = curve("rmse_ens_ctrl")[i15]
    rmse_ext_ctrl = curve("rmse_ext_ctrl")

    # era split + Mon/Thu
    e51 = curve("rmse_ext_mean_era51")
    e101 = curve("rmse_ext_mean_era101")
    n51 = curve("n_ext_era51")
    n101 = curve("n_ext_era101")
    d51 = curve("diff_ext_minus_ens_era51")[i15]
    d101 = curve("diff_ext_minus_ens_era101")[i15]
    mt_diff = curve("diff_ext_minus_ens_mon_thu")[i15]
    mt_lo = curve("diff_mon_thu_ci_low")[i15]
    mt_hi = curve("diff_mon_thu_ci_high")[i15]
    n_mt = curve("n_paired_mon_thu")[i15]

    # representativity scalars
    rp = {k: float(m[k].values) for k in (
        "repr_truth_coarse_minus_fine_bias", "repr_truth_coarse_minus_fine_std",
        "repr_truth_coarse_minus_fine_rmse", "repr_truth_coarse_minus_fine_min",
        "repr_truth_coarse_minus_fine_max", "repr_truth_coarse_minus_fine_corr",
        "repr_ens_coarse_minus_fine_bias", "repr_ens_coarse_minus_fine_std",
        "repr_ens_coarse_minus_fine_rmse", "repr_8step_minus_4step_mean_abs",
        "repr_8step_minus_4step_max_abs")}
    rp_n_days = int(m["repr_truth_n_days"].values)
    rp_n_ens = int(m["repr_ens_n"].values)

    n_inits = int(s.attrs["n_common_inits"])
    init_range = str(s.attrs["common_init_range"])
    members_ext = s["members_ext"].values
    n_era51 = int((members_ext == 51).sum())
    n_era101 = int((members_ext == 101).sum())
    inits_arr = s["init"].values
    m.close()
    s.close()

    # data-driven helpers for the written answers
    day_pos = {int(d): k for k, d in enumerate(days15)}
    sig_beyond1 = [d for d in sig_days if d != 1]
    remaining_idx = [k for k in range(len(days15)) if int(days15[k]) not in sig_days]
    rem = diff[remaining_idx]
    rem_days = [int(days15[k]) for k in remaining_idx]
    flat_mean = float(np.nanmean(ext146[25:]))  # mean RMSE over days 26..46
    era51_dates = inits_arr[members_ext == 51]
    era101_dates = inits_arr[members_ext == 101]
    era51_range = f"{str(era51_dates.min())[:10]}..{str(era51_dates.max())[:10]}"
    era101_range = f"{str(era101_dates.min())[:10]}..{str(era101_dates.max())[:10]}"
    both_era = np.isfinite(e51) & np.isfinite(e101)
    n_era_lower = int((e101[both_era] < e51[both_era]).sum())
    n_era_higher = int((e101[both_era] > e51[both_era]).sum())
    n_era_both = int(both_era.sum())

    L: list[str] = []
    A = L.append
    A("# T-006 report — IFS ENS vs IFS Extended Range: paired RMSE on Germany-mean daily T2M")
    A("")
    A(f"Generated: {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `{SCRIPT}` "
      "(DVC stage `t006_ens_vs_ext_rmse`). All numbers below are generated from the STORED artifacts "
      "(`data/processed/t006_germany_mean_series.nc`, `data/processed/t006_paired_rmse_per_lead_day.nc`, "
      "re-opened after writing) — L-005 rule. Grid/input checks ran BEFORE any metric "
      "(`output/reports/t006_grid_checks.md`).")
    A("")
    # ---- bottom line (data-driven) ------------------------------------------------
    d1_k = int(np.flatnonzero(days15 == 1)[0])
    d15_k = int(np.flatnonzero(days15 == 15)[0])
    beyond1_txt = ""
    if sig_beyond1:
        beyond1_txt = "; " + "; ".join(
            f"**day {d} is also significant** (Δ = {diff[day_pos[d]]:+.3f} K, block CI "
            f"[{lo_b[day_pos[d]]:+.3f}, {hi_b[day_pos[d]]:+.3f}] — Ext "
            f"{'better' if diff[day_pos[d]] < 0 else 'worse'} there)"
            for d in sig_beyond1
        )
    A("**Bottom line (all numbers from the stored curves, details below):**")
    A("")
    A(f"- **Days 1–15, headline** (both models vs the same fine-grid ERA5 truth, {int(n_paired[0])} paired inits): "
      f"Ext is significantly worse at **day 1** (Δ = {diff[d1_k]:+.3f} K, block 95% CI "
      f"[{lo_b[d1_k]:+.3f}, {hi_b[d1_k]:+.3f}])"
      + beyond1_txt
      + f"; on the remaining {len(remaining_idx)} days (days {min(rem_days)}–{max(rem_days)}) the block-CI includes "
      f"zero (Δ range {np.min(rem):+.3f}..{np.max(rem):+.3f} K, mean {np.mean(rem):+.3f} K).")
    A(f"- **Identical-grid sensitivity** (both models on the same 6x7 Ext points vs the coarse truth): Ext is "
      f"consistently slightly worse — mean Δ = {mean_sg:+.3f} K, block-CI excludes zero on {len(sg_sig_days)} of 15 "
      f"days. This is the model/product difference with grid representativity removed; it still bundles temporal "
      f"sampling (the stored 8-step-vs-4-step ENS sensitivity alone is mean |Δ| "
      f"{rp['repr_8step_minus_4step_mean_abs']:.3f} K, larger than the {mean_sg:+.3f} K residual), ensemble size "
      f"(51 vs 101 members) and model configuration.")
    A(f"- **Grid representativity** (why headline day 1 looks much worse than same-grid day 1: "
      f"{diff[d1_k]:+.3f} vs {sg_diff[d1_k]:+.3f} K): the 6x7 Germany mean differs from the 35x37 one by "
      f"bias {rp['repr_truth_coarse_minus_fine_bias']:+.3f} K / RMSE {rp['repr_truth_coarse_minus_fine_rmse']:.3f} K "
      f"(corr {rp['repr_truth_coarse_minus_fine_corr']:.4f}) — this residual inflates the Ext-vs-fine-truth RMSE at "
      f"short leads and partly cancels the small model/product difference at days 2–15 in the headline evaluation.")
    A(f"- **Days 16–46 (Ext only, no ENS counterpart):** RMSE grows from {_f(ext146[np.flatnonzero(ld == 16)[0]])} K "
      f"(day 16) to {_f(ext146[np.flatnonzero(ld == 46)[0]])} K (day 46), flattening at ≈{flat_mean:.1f} K "
      f"(mean over days 26–46 = {flat_mean:.3f} K).")
    A(f"- **Control vs mean:** the ensemble mean beats the control increasingly with lead time (value-add up to "
      f"{va_ens[d15_k]:+.3f} K ENS / {va_ext[d15_k]:+.3f} K Ext at day 15); at the shortest leads the control is "
      f"marginally better or equal.")
    A("")
    A("## 1. Setup and sample")
    A("")
    A("| aspect | value |")
    A("|---|---|")
    A("| models | IFS ENS (15-day ensemble, instantaneous t2m — 3-hourly to 144 h, then 6-hourly, 35x37 grid) vs IFS Extended Range (46-day, native S2S 24 h mean t2m, 6x7 grid) — local read-only holdings, no downloads |")
    A("| truth | ERA5 DE 6-hourly, Germany-mean daily mean (T-005 `daily_means`, four synoptic steps), fine 35x37 grid (main) and coarse 6x7 Ext points (sensitivity) |")
    A("| aggregation | area-weighted spatial mean with the T-005 full-grid-equivalent cell-area weights (L-006 rule) on each dataset's own native grid; comparison on the resulting Germany-mean daily SERIES |")
    A("| lead day L | UTC day init+(L-1) = the L-th 24 h period after a 00 UTC init; Ext native lead 24L h (24 h mean ending at init+24L h); ENS mean of the four synoptic steps {00,06,12,18} UTC of that day |")
    A(f"| sample | {n_inits} common init days {init_range} (all Ext inits have an ENS counterpart); paired per (init, valid day) |")
    A(f"| Ext member count | 51 members for {n_era51} inits (until 2023-06-26), 101 for {n_era101} inits (from 2023-06-28) — inhomogeneity, quantified in section 6 |")
    A(f"| uncertainty | paired bootstrap over inits, {int(m.attrs['n_boot'])} replicates, seed {int(m.attrs['seed'])}; 95% percentile CI, iid and calendar-month block variants |")
    A("")
    A("**Schedule finding (verified against the holding, L-005):** the Ext inits are NOT Mon/Thu throughout — "
      "Mon/Thu-only until 2023-06, fully daily since 2023-07 (ECMWF moved the extended range to daily runs). "
      "The main sample therefore uses ALL common init days; a Mon/Thu-only sensitivity is stored "
      "(`diff_ext_minus_ens_mon_thu`) and reported in section 7.")
    A("")
    A("## 2. Headline: paired RMSE per lead day, days 1–15 (both models vs the same truth)")
    A("")
    A("Both models evaluated against the SAME ERA5 fine-grid Germany-mean daily truth on identical "
      "(init, valid-day) samples. Δ = RMSE(Ext) − RMSE(ENS); positive = Ext worse. CI = paired bootstrap "
      "95% (block = calendar-month blocks, the honest variant at long leads).")
    A("")
    A("| lead day | n | RMSE ENS [K] | RMSE Ext [K] | Δ Ext−ENS [K] | 95% CI (block) | 95% CI (iid) |")
    A("|---|---|---|---|---|---|---|")
    for k, d in enumerate(days15):
        A(f"| {int(d)} | {int(n_paired[k])} | {_f(rmse_ens[k])} | {_f(rmse_ext[k])} | {_f(diff[k])} | "
          f"[{_f(lo_b[k])}, {_f(hi_b[k])}] | [{_f(lo_i[k])}, {_f(hi_i[k])}] |")
    A("")
    if sig_days:
        other_txt = ""
        if sig_beyond1:
            other_txt = (" and marginally at day(s) " + ", ".join(str(d) for d in sig_beyond1)
                         + " (Δ " + ", ".join(f"{diff[day_pos[d]]:+.3f}" for d in sig_beyond1) + " K)")
        A(f"**Written answer (days 1–15, headline evaluation):** Ext deviates from ENS significantly at "
          f"**day 1** (Δ = {diff[d1_k]:+.3f} K, block CI [{lo_b[d1_k]:+.3f}, {hi_b[d1_k]:+.3f}])"
          + other_txt
          + f"; on the remaining days (days {min(rem_days)}–{max(rem_days)}) the block-CI includes zero "
          f"(Δ range {np.min(rem):+.3f}..{np.max(rem):+.3f} K, mean {np.mean(rem):+.3f} K). "
          f"Whether day 1 reflects model/product differences or grid representativity is answered in section 3.")
    else:
        A(f"**Written answer (days 1–15, headline evaluation):** no statistically significant deviation — the "
          f"paired block-CI includes zero on all 15 lead days (mean Δ = {mean_diff:+.3f} K, range "
          f"{np.nanmin(diff):+.3f}..{np.nanmax(diff):+.3f} K).")
    A("")
    A("## 3. Does the deviation survive on an IDENTICAL grid? (same-grid sensitivity)")
    A("")
    A("The two models natively use different grids (35x37 vs 6x7). To separate a genuine model difference from "
      "grid representativity, both models were additionally aggregated on the SAME 6x7 Ext points (same weights, "
      "same coarse-grid truth, same samples):")
    A("")
    A("| lead day | RMSE ENS (6x7) [K] | RMSE Ext (6x7) [K] | Δ same-grid [K] | 95% CI (block) |")
    A("|---|---|---|---|---|")
    for k, d in enumerate(days15):
        A(f"| {int(d)} | {_f(sg_ens[k])} | {_f(sg_ext[k])} | {_f(sg_diff[k])} | [{_f(sg_lo[k])}, {_f(sg_hi[k])}] |")
    A("")
    A(f"Mean same-grid Δ = {mean_sg:+.3f} K vs mean headline Δ = {mean_diff:+.3f} K; the same-grid block-CI "
      f"excludes zero on {len(sg_sig_days)} of 15 days ({sg_sig_days}).")
    A("")
    if len(sg_sig_days) >= 10 and mean_sg > 0:
        A(f"**Written answer (model difference, identical grids):** on the SAME grid, weights, truth and samples, "
          f"the Ext ensemble mean is consistently slightly WORSE than the ENS mean (mean Δ = {mean_sg:+.3f} K, "
          f"significant on {len(sg_sig_days)}/15 days) — a genuine small model/product difference (the extended-range "
          f"runs are a different IFS configuration than the 15-day ENS). ")
        if abs(diff[d1_k]) > 2 * abs(sg_diff[d1_k]):
            A(f"The headline day-1 difference ({diff[d1_k]:+.3f} K) is therefore **mostly grid representativity, not "
              f"model physics** (same-grid day 1: {sg_diff[d1_k]:+.3f} K): the coarse 6x7 Germany mean differs from "
              f"the fine 35x37 one by bias {rp['repr_truth_coarse_minus_fine_bias']:+.3f} K / RMSE "
              f"{rp['repr_truth_coarse_minus_fine_rmse']:.3f} K, and this residual inflates the Ext-vs-fine-truth "
              f"RMSE at short leads. At days 2–15 the headline Δ ≈ 0 while the same-grid Δ is positive — the "
              f"representativity residual partly CANCELS the small model difference in the headline evaluation. "
              f"Which evaluation is the relevant one depends on the application: a user of the Ext Germany-mean "
              f"value against the actual (fine-scale) Germany mean sees the headline numbers; a model-physics "
              f"comparison sees the same-grid numbers. ")
    elif abs(mean_diff) > 0.05 and abs(mean_sg) < 0.5 * abs(mean_diff):
        A(f"Most of the headline difference is **grid representativity, not model physics**: on identical grids the "
          f"difference shrinks from {mean_diff:+.3f} K to {mean_sg:+.3f} K. ")
    elif abs(mean_diff) > 0.05:
        A(f"The deviation **survives on identical grids** ({mean_sg:+.3f} K vs {mean_diff:+.3f} K headline) — it is "
          f"predominantly a genuine model difference, not a grid artifact. ")
    else:
        A(f"Headline and same-grid differences are both small (mean {mean_diff:+.3f} K / {mean_sg:+.3f} K) — no "
          f"meaningful deviation either way. ")
    A("")
    A("**Representativity quantified** (stored scalars): the Germany-mean quantity itself differs between the two "
      f"grids — ERA5 coarse (6x7) minus fine (35x37) over {rp_n_days} distinct valid days of the paired sample: "
      f"bias {rp['repr_truth_coarse_minus_fine_bias']:+.3f} K, std {rp['repr_truth_coarse_minus_fine_std']:.3f} K, "
      f"RMSE {rp['repr_truth_coarse_minus_fine_rmse']:.3f} K (min {rp['repr_truth_coarse_minus_fine_min']:+.2f}, "
      f"max {rp['repr_truth_coarse_minus_fine_max']:+.2f}, corr {rp['repr_truth_coarse_minus_fine_corr']:.4f}). "
      f"The ENS mean on the two grids differs by bias {rp['repr_ens_coarse_minus_fine_bias']:+.3f} K / std "
      f"{rp['repr_ens_coarse_minus_fine_std']:.3f} K over {rp_n_ens} paired samples. Temporal sampling residual "
      f"(ENS 8-step vs 4-step daily mean, lead days 1–6 where the holding is 3-hourly): mean |Δ| "
      f"{rp['repr_8step_minus_4step_mean_abs']:.3f} K, max {rp['repr_8step_minus_4step_max_abs']:.3f} K.")
    A("")
    A("## 4. Days 16–46: Ext-only skill curve (NO ENS counterpart)")
    A("")
    A("Beyond day 15 the ENS holding does not run (leads end at 360 h) — there is **no ENS comparison** here; "
      "this is the Ext-only RMSE curve against the same truth. n drops for the latest inits because the ERA5 "
      "record ends 2026-07-31.")
    A("")
    A("| lead day | n | RMSE Ext (fine truth) [K] | RMSE Ext (coarse truth) [K] |")
    A("|---|---|---|---|")
    for d in (1, 2, 3, 5, 7, 10, 14, 15, 16, 20, 25, 30, 35, 40, 46):
        k = int(np.flatnonzero(ld == d)[0])
        A(f"| {d} | {int(n146[k])} | {_f(ext146[k])} | {_f(ext_c146[k])} |")
    A("")
    d1 = float(ext146[np.flatnonzero(ld == 1)[0]])
    d16 = float(ext146[np.flatnonzero(ld == 16)[0]])
    d46 = float(ext146[np.flatnonzero(ld == 46)[0]])
    A(f"Ext skill decays from {_f(d1)} K at day 1 to {_f(d16)} K at day 16 and {_f(d46)} K at day 46 "
      f"(factor {d46 / d1:.1f}x day 1; full curve + n per lead day stored in `rmse_ext_mean_1_46`/`n_ext_1_46`). "
      "Where the curve flattens towards the climatological-error level, the Ext product stops adding skill — "
      "read together with the spread (t2m_std; member-based scores are T-007).")
    A("")
    A("## 5. Extra: control vs ensemble mean (what does the ensemble mean add?)")
    A("")
    A("Value-add = RMSE(control) − RMSE(mean); positive = the ensemble mean is better. Paired bootstrap CI.")
    A("")
    A("| lead day | RMSE ENS ctrl [K] | RMSE ENS mean [K] | value-add ENS [K] | RMSE Ext ctrl [K] | RMSE Ext mean [K] | value-add Ext [K] |")
    A("|---|---|---|---|---|---|---|")
    for k, d in enumerate(days15):
        A(f"| {int(d)} | {_f(rmse_ens_ctrl[k])} | {_f(rmse_ens[k])} | {_f(va_ens[k])} | "
          f"{_f(rmse_ext_ctrl[k])} | {_f(rmse_ext[k])} | {_f(va_ext[k])} |")
    A("")
    va_ens_mean = float(np.nanmean(va_ens))
    va_ext_mean_15 = float(np.nanmean(va_ext[i15]))
    va_ext_sig = int(np.flatnonzero((va_ext_lo[i15] > 0) | (va_ext_hi[i15] < 0)).size)
    neg_ens = [int(d) for d, v in zip(days15, va_ens) if np.isfinite(v) and v < 0]
    neg_ext = [int(d) for d, v in zip(days15, va_ext[i15]) if np.isfinite(v) and v < 0]
    A(f"Mean value-add over days 1–15: ENS {va_ens_mean:+.3f} K, Ext {va_ext_mean_15:+.3f} K "
      f"(Ext block-CI excludes zero on {va_ext_sig} of 15 days). Over the full Ext range 1–46 the mean value-add "
      f"is {float(np.nanmean(va_ext)):+.3f} K.")
    A("")
    A(f"**Written answer (ensemble value-add):** the ensemble mean beats the control increasingly with lead time — "
      f"value-add grows to {va_ens[d15_k]:+.3f} K (ENS) / {va_ext[d15_k]:+.3f} K (Ext) at day 15 and "
      f"{float(np.nanmean(va_ext[40:])):+.3f} K averaged over days 41–46 for Ext. At the shortest leads the control "
      f"is marginally better or equal (negative value-add on days {neg_ens} for ENS, {neg_ext} for Ext) — the "
      f"expected behavior: at short leads the still-predictable detail is smeared by averaging, while at long "
      f"leads averaging removes the unpredictable component.")
    A("")
    A("## 6. Inhomogeneity check: Ext member count 51 vs 101")
    A("")
    A(f"The Ext ensemble mean is over 51 members for inits {era51_range} ({n_era51} inits) and 101 members for "
      f"inits {era101_range} ({n_era101} inits).")
    A("")
    A(f"**Confounding (explicit):** era and period are perfectly confounded in this holding — every 51-member init "
      f"predates every 101-member init — so the member-count effect CANNOT be isolated from period/climate "
      f"differences with this data. The stored era split shows no consistent 'more members → lower RMSE' pattern: "
      f"the 101-member era has lower RMSE on {n_era_lower} of {n_era_both} comparable lead days and higher on "
      f"{n_era_higher} (e.g. day 1: {e51[0]:.3f} vs {e101[0]:.3f} K; day 46: {e51[45]:.3f} vs {e101[45]:.3f} K). "
      f"The era split is therefore reported as a sensitivity, not as an isolated member-count effect. "
      f"Stored era-split curves:")
    A("")
    A("| lead day | RMSE Ext era-51 [K] (n) | RMSE Ext era-101 [K] (n) | Δ Ext−ENS era-51 [K] | Δ Ext−ENS era-101 [K] |")
    A("|---|---|---|---|---|")
    for d in (1, 3, 5, 7, 10, 15, 20, 30, 46):
        k = int(np.flatnonzero(ld == d)[0])
        k15 = int(np.flatnonzero(days15 == d)[0]) if d <= 15 else None
        A(f"| {d} | {_f(e51[k])} ({int(n51[k])}) | {_f(e101[k])} ({int(n101[k])}) | "
          f"{_f(d51[k15]) if k15 is not None else '—'} | {_f(d101[k15]) if k15 is not None else '—'} |")
    A("")
    A("## 7. Mon/Thu-only sensitivity (the ticket's literal sample definition)")
    A("")
    mt_mean = float(np.nanmean(mt_diff))
    mt_sig = int(np.flatnonzero((mt_lo > 0) | (mt_hi < 0)).size)
    same_conclusion = (mt_mean > 0) == (mean_diff > 0) and (mt_sig > 0) == (len(sig_days) > 0)
    A(f"Restricting the paired sample to Mon/Thu inits (n = {int(np.nanmax(n_mt))} per lead day): mean Δ = "
      f"{mt_mean:+.3f} K vs {mean_diff:+.3f} K on all common inits; block-CI excludes zero on {mt_sig} of 15 days "
      f"vs {len(sig_days)}. ")
    A("The conclusion is **unchanged** under the Mon/Thu restriction." if same_conclusion else
      "The conclusion **changes** under the Mon/Thu restriction — see the stored `diff_ext_minus_ens_mon_thu` curve.")
    A("")
    A("## 8. Limitations (explicit)")
    A("")
    A("- **No ensemble members locally** (control/mean/std only): this ticket compares ensemble-MEAN and control "
      "RMSE, not probabilistic scores; member-based scores are T-007.")
    A("- **Different grids** (35x37 vs 6x7): compared as Germany-mean series; the residual representativity is "
      "quantified in section 3, not eliminated — the headline Δ mixes model and grid-quantity differences, the "
      "same-grid Δ isolates the model difference.")
    A("- **Temporal sampling**: Ext t2m is the native S2S 24 h mean product (intra-day step composition not "
      "documented in the holding); ENS is aggregated from instantaneous values (3-hourly to 144 h, then 6-hourly) "
      "via the four synoptic steps (8-step sensitivity for days 1–6 stored, section 3).")
    A("- **Ext member-count inhomogeneity** (51 → 101 on 2023-06-28), perfectly confounded with period — "
      "section 6.")
    A("- **Serial correlation of inits**: consecutive inits share valid times; the iid bootstrap is optimistic at "
      "long leads — the calendar-month block CI is reported alongside.")
    A("- **Truth coverage**: ERA5 ends 2026-07-31; the latest inits lose their longest Ext leads (n per lead day "
      "stored). Days 1–15 are fully covered.")
    A("- **Ext file attr `box` inconsistency** (says lat 47.0-55.5, grid starts at 48.0 N) — documented in the "
      "grid checks; actual grid coordinates used.")
    A("- S2S licence: non-commercial (informational, from the file attrs).")
    A("")
    A("## 9. Artifacts")
    A("")
    A("| artifact | content |")
    A("|---|---|")
    A(f"| `{paths.t006_germany_mean_series_nc.name}` | per-init per-lead-day Germany-mean series (ENS fine/coarse mean+control, Ext mean+control, truth samples) + full ERA5 daily record on both grids |")
    A(f"| `{paths.t006_paired_rmse_nc.name}` | all RMSE curves, Δ with CIs, Ext-only 1–46, control-vs-mean, era split, Mon/Thu sensitivity, representativity scalars, per-init squared errors |")
    A("| `output/reports/t006_grid_checks.md` | grid/input checks written BEFORE any metric (incl. the empirical valid-time alignment check) |")
    A("| `output/images/02_t006_*.png` | figures (book notebook `02_t006_ens_vs_ext_rmse.ipynb`) |")
    A("| `wfe/forecast_eval.py` + `tests/test_forecast_eval.py` | lead-day/paired-RMSE helpers + tests |")
    A("| `data/catalog.yaml` | read-only catalog entries `external_ifs_ens_de`, `external_ifs_ext_de`, `external_era5_de_6h` with fingerprints |")
    A("")
    return "\n".join(L)


# --------------------------------------------------------------------------- #
# main                                                                          #
# --------------------------------------------------------------------------- #


def main() -> int:
    t_start = time.time()
    print("[catalog] registering the local read-only holdings (task 1) ...", flush=True)
    register_external_holdings()

    ens_files = sorted(paths.external_ifs_ens_de.glob("*.nc"))
    ext_files = sorted(paths.external_ifs_ext_de.glob("*.nc"))
    ens_dates = {f.stem for f in ens_files}
    common_dates = sorted(f.stem for f in ext_files if f.stem in ens_dates)
    print(f"[inventory] ENS {len(ens_files)} files, Ext {len(ext_files)} files, common inits {len(common_dates)}", flush=True)

    print("[grid-checks] BEFORE any metric (L-001 rule) ...", flush=True)
    report, ctx = run_grid_checks(ens_files, ext_files, common_dates)
    report.save(paths.t006_grid_report_md, paths.t006_grid_report_md.with_suffix(".json"))
    print(f"[grid-checks] {len(report.checks)} checks, {len(report.warned)} warnings (documented/handled), "
          f"{len(report.failed)} failed -> {paths.t006_grid_report_md}", flush=True)
    if not report.ok:
        raise GridMismatchError(report)

    print("[compute] Germany-mean daily series per init and lead day ...", flush=True)
    res = compute_series(common_dates, ctx)
    write_series_nc(res, common_dates)

    print("[metrics] computed FROM THE STORED series artifact (L-005 rule) ...", flush=True)
    m = compute_metrics_from_stored()
    write_metrics_nc(m)

    print("[report] generated from the STORED artifacts (L-005 rule) ...", flush=True)
    paths.t006_report_md.write_text(generate_report(), encoding="utf-8")
    print(f"[output] {paths.t006_report_md}", flush=True)
    print(f"[done] total {time.time() - t_start:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
