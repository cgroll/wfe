"""Stage 01: data access layer + grid consistency checks (ticket T-001).

Opens one WB2 GCS dataset (anonymous gcsfs) and one local holding (via
wfe/paths.py external_*) through the single checked access path
(wfe/data_access.py), runs the grid/consistency checks, and writes a report
to output/reports/. The report reproduces the known predecessor-prototype
(sibling-project-a) failure mode (learning L-001: ACC on 19 of 37 longitudes)
on the old climatology artifact and flags it loudly instead of passing
silently.

The stage exits non-zero if any must-pass check fails or any must-fail
check (the L-001 reproduction) unexpectedly passes — the check itself is
verified on every run.

Run: uv run python pipeline/01_check_data_access.py   (or: make run / dvc repro)
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

from wfe.data_access import (
    GridReport,
    check_grid,
    convert_prediction_timedelta,
    inner_join_survivors,
    normalize_longitude,
    open_local,
    open_wb2,
    summarize_dataset,
)
from wfe.paths import ProjPaths

paths = ProjPaths()
paths.ensure_directories()

# Europe region of the old predecessor-prototype config europe_2022_v1.yaml
# (sibling-project-a; the evaluation that silently ran on 19/37 longitudes).
EUROPE_REGION = (-12.5, 42.5, 35.0, 75.0)  # lon_min, lon_max, lat_min, lat_max

sections: list[tuple[str, GridReport]] = []
verifications: list[tuple[str, bool]] = []


def record(title: str, report: GridReport) -> GridReport:
    sections.append((title, report))
    return report


def failed_names(report: GridReport) -> set[str]:
    return {c.name for c in report.failed}


# --------------------------------------------------------------------------- #
# A/B: one WB2 dataset + one local holding through the checked access path     #
# --------------------------------------------------------------------------- #

print("Opening WB2 dataset era5_6h_240x121 (anonymous gcsfs) ...")
wb2_era5 = open_wb2("era5_6h_240x121")

zarr_files = sorted(paths.external_era5_z500_6h.glob("*.zarr"))
if not zarr_files:
    sys.exit(f"local holding not found: {paths.external_era5_z500_6h}")
local_z500_path = zarr_files[-1]
print(f"Opening local holding {local_z500_path.name} (via wfe/paths.py) ...")
local_z500 = open_local(local_z500_path)

summary_wb2 = summarize_dataset("wb2_era5_6h_240x121", wb2_era5)
summary_local = summarize_dataset(f"local_era5_z500 ({local_z500_path.name})", local_z500)

report_ab = GridReport(title="A/B: dataset summaries via the checked access path")
report_ab.summaries = [summary_wb2, summary_local]
report_ab.add(
    "access_path", "pass",
    "WB2 dataset opened anonymously via open_wb2(); local holding opened via "
    "open_local() with paths from wfe/paths.py (no hardcoded absolute paths)",
)
report_ab.add(
    "wb2_longitude_convention", "pass",
    f"WB2 store uses longitude convention {summary_wb2.longitude_convention} "
    f"(range {summary_wb2.longitude_range}) — must be normalized before combining "
    "with -180..180 holdings",
)
report_ab.add(
    "local_longitude_convention", "pass",
    f"local holding uses longitude convention {summary_local.longitude_convention} "
    f"(range {summary_local.longitude_range})",
)
record("A/B: one WB2 dataset + one local holding", report_ab)

# --------------------------------------------------------------------------- #
# C: pairwise check WB2 vs local holding — raw must FAIL, normalized must PASS #
# --------------------------------------------------------------------------- #

print("Check C: WB2 era5 vs local Z500 — raw (expect convention failure) ...")
raw = record(
    "C1: WB2 era5 vs local Z500 — RAW (no normalization)",
    check_grid("wb2_era5", wb2_era5, "local_z500", local_z500, expect="subset"),
)
verifications.append((
    "C1 raw pair fails loudly on longitude convention",
    not raw.ok and "longitude_convention" in failed_names(raw),
))

print("Check C: WB2 era5 vs local Z500 — after explicit normalize_longitude ...")
wb2_era5_norm = normalize_longitude(wb2_era5, "-180..180")
local_z500_norm = normalize_longitude(local_z500, "-180..180")
norm = record(
    "C2: WB2 era5 vs local Z500 — after normalize_longitude (expect=subset)",
    check_grid(
        "wb2_era5_norm", wb2_era5_norm, "local_z500_norm", local_z500_norm,
        expect="subset",
    ),
)
verifications.append((
    "C2 normalized pair passes as safe subset",
    norm.ok,
))

# --------------------------------------------------------------------------- #
# D: ensemble dimension + prediction_timedelta conventions on real data        #
# --------------------------------------------------------------------------- #

print("Check D: WB2 ifs_ens vs local IFS ENS DE (ensemble/lead-time conventions) ...")
wb2_ifs = open_wb2("ifs_ens_240x121")
nc_files = sorted(paths.external_ifs_ens_de.glob("*.nc"))
if not nc_files:
    sys.exit(f"local holding not found: {paths.external_ifs_ens_de}")
local_ifs_path = nc_files[0]
local_ifs = open_local(local_ifs_path)

report_d = record(
    f"D: ensemble & lead-time conventions — WB2 ifs_ens vs local {local_ifs_path.name}",
    check_grid("wb2_ifs_ens", wb2_ifs, f"local_ifs_ens_de ({local_ifs_path.name})", local_ifs,
               expect="same"),
)
# the two holdings differ by design (global 1.5 deg / 50 members vs regional
# 0.25 deg / aggregated control+mean+std); the check must make that visible.
d_status = {c.name: c.status for c in report_d.checks}
verifications.append((
    "D1 grid differences between the two IFS ENS holdings are flagged",
    not report_d.ok,
))
verifications.append((
    "D2 ensemble dimension difference is flagged (WB2 'number' vs local aggregated)",
    d_status.get("ensemble_dimension") in ("warn", "fail"),
))
verifications.append((
    "D3 lead-time representation difference is flagged "
    "(WB2 prediction_timedelta int64 hours vs local lead_hours int32)",
    any(name.startswith("lead_time") and status in ("warn", "fail")
        for name, status in d_status.items()),
))

# demonstrate the prediction_timedelta conversion on the WB2 store
wb2_ifs_converted = convert_prediction_timedelta(wb2_ifs)
verifications.append((
    "D4 WB2 prediction_timedelta (int64, hours) converts to timedelta64",
    str(wb2_ifs_converted["prediction_timedelta"].dtype).startswith("timedelta64"),
))
report_d.notes.append(
    "WB2 ifs_ens: ensemble dim 'number' (n=50), prediction_timedelta int64 with "
    "units='hours' -> convert_prediction_timedelta() yields "
    f"{wb2_ifs_converted['prediction_timedelta'].dtype}. Local IFS ENS DE files "
    "store lead_hours (int32, no units attribute) and aggregated members "
    "(t2m_control/t2m_mean/t2m_std) — both representations must be harmonized "
    "explicitly before any combined evaluation."
)

# --------------------------------------------------------------------------- #
# E: L-001 failure mode reproduction on the old predecessor-prototype artifacts #
# --------------------------------------------------------------------------- #

print("Check E: L-001 reproduction on the old predecessor-prototype (sibling-project-a) artifacts ...")
old_forecast = open_local(paths.external_prototype_forecast_pangu_europe)
old_climatology = open_local(paths.external_prototype_climatology_europe)

l001 = record(
    "E1: L-001 reproduction — old forecast vs old climatology (MUST FAIL LOUDLY)",
    check_grid(
        "old_forecast", old_forecast, "old_climatology", old_climatology,
        expect="same", region=EUROPE_REGION,
    ),
)
survivors = inner_join_survivors(
    old_forecast["longitude"].values, old_climatology["longitude"].values
)
verifications.append((
    "E1 L-001 old pair fails loudly (not silently)",
    not l001.ok,
))
verifications.append((
    "E2 exact-join simulation reproduces 19 of 37 longitudes",
    survivors == 19 and old_forecast.sizes["longitude"] == 37,
))

# the real xarray subtraction (what ACC.compute_chunk does) on a small slice
a = old_forecast["2m_temperature"].isel(time=0, prediction_timedelta=0)
b = old_climatology["2m_temperature"].isel(hour=0, dayofyear=0)
diff = a - b
l001.notes.append(
    f"Real xarray subtraction forecast - climatology on one slice keeps "
    f"**{diff.sizes['longitude']} of {old_forecast.sizes['longitude']} longitudes** "
    f"(surviving: {sorted(float(v) for v in diff['longitude'].values)}) — this is the "
    "ACC-on-19/37 failure mode of learning L-001, reproduced on the old artifact."
)
verifications.append((
    "E3 real xarray subtraction keeps exactly 19 longitudes",
    diff.sizes["longitude"] == 19,
))

# after explicit normalization: float noise fixed, domain truncation remains
fc_norm = normalize_longitude(old_forecast, "-180..180")
cl_norm = normalize_longitude(old_climatology, "-180..180")
survivors_norm = inner_join_survivors(fc_norm["longitude"].values, cl_norm["longitude"].values)
l001_norm = record(
    "E4: same pair after normalize_longitude (noise fixed, truncation remains)",
    check_grid(
        "old_forecast_norm", fc_norm, "old_climatology_norm", cl_norm,
        expect="same", region=EUROPE_REGION,
    ),
)
verifications.append((
    "E4a normalization fixes the float-noise join loss (19 -> 29 survivors)",
    survivors_norm == 29,
))
verifications.append((
    "E4b domain truncation still fails loudly after normalization",
    not l001_norm.ok and "region_coverage[old_climatology_norm]" in failed_names(l001_norm),
))

# --------------------------------------------------------------------------- #
# F: positive controls (the check must not cry wolf)                           #
# --------------------------------------------------------------------------- #

print("Check F: positive controls ...")
old_observations = open_local(paths.external_prototype_observations_europe)
pos1 = record(
    "F1: positive control — old forecast vs old observations (both normalized)",
    check_grid(
        "old_forecast", old_forecast, "old_observations", old_observations,
        expect="same", region=EUROPE_REGION,
    ),
)
verifications.append(("F1 old forecast vs observations passes", pos1.ok))

wb2_clim = open_wb2("era5_hourly_climatology_240x121")
pos2 = record(
    "F2: positive control — WB2 era5 vs WB2 hourly climatology (same 240x121 grid)",
    check_grid("wb2_era5", wb2_era5, "wb2_climatology", wb2_clim, expect="same"),
)
verifications.append(("F2 WB2 era5 vs WB2 climatology passes", pos2.ok))

# --------------------------------------------------------------------------- #
# write report + self-verification                                             #
# --------------------------------------------------------------------------- #

now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
lines = [
    "# Grid consistency check report",
    "",
    f"Generated: {now} by `pipeline/01_check_data_access.py` (DVC stage `check_data_access`, ticket T-001).",
    "",
    "Every evaluation dataset must pass through this checked access path "
    "(`wfe/data_access.py`) before any metric is computed — learning L-001 "
    "(xarray inner+exact joins drop mismatched coordinates silently) makes "
    "grid assertions mandatory.",
    "",
    "## Verification summary",
    "",
    "| # | verification | result |",
    "|---|---|---|",
]
all_ok = True
for i, (description, ok) in enumerate(verifications, start=1):
    lines.append(f"| {i} | {description} | {'PASS' if ok else '**FAIL**'} |")
    all_ok = all_ok and ok
lines.append("")
lines.append(
    f"**Overall: {'ALL VERIFICATIONS PASSED' if all_ok else 'VERIFICATION FAILURES — see below'}**"
    " (must-pass checks must pass; the L-001 must-fail checks must fail loudly)."
)
lines.append("")
for title, report in sections:
    lines.append(f"## {title}")
    lines.append("")
    lines.append(report.to_markdown())

report_md = "\n".join(lines)
paths.grid_check_report_md.write_text(report_md, encoding="utf-8")

paths.grid_check_report_json.write_text(
    json.dumps(
        {
            "generated": now,
            "all_verifications_passed": all_ok,
            "verifications": [
                {"description": d, "passed": bool(ok)} for d, ok in verifications
            ],
            "sections": [
                {"title": t, **r.to_dict()} for t, r in sections
            ],
        },
        indent=2,
        default=str,
    ),
    encoding="utf-8",
)

print(f"\nReport written to {paths.grid_check_report_md}")
print(f"         and {paths.grid_check_report_json}")
print("\nVerification summary:")
for description, ok in verifications:
    print(f"  [{'PASS' if ok else 'FAIL'}] {description}")

if not all_ok:
    print("\nERROR: grid check self-verification failed — the check did not "
          "behave as required (must-pass passed / must-fail failed loudly).",
          file=sys.stderr)
    sys.exit(1)

print("\nAll verifications passed — the L-001 failure mode is flagged loudly, "
      "not silently.")
