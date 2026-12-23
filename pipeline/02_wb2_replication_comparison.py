# ---
# jupytext:
#   text_representation:
#     format_name: percent
#   kernelspec:
#     display_name: Python 3
#     language: python
#     name: python3
# ---

# %% [markdown]
# # WB2 replication: IFS ENS T2M 2022 — our curve vs the published reference (T-003)
#
# This notebook compares **our own pipeline's** RMSE-vs-lead-time curve for
# IFS ENS ensemble-mean T2M 2022 against Google WeatherBench 2's published
# reference (`ens_mean_vs_era5_240x121_2022.nc`) — the first proof that the
# framework evaluates correctly.
#
# Everything shown here is produced by the DVC stages upstream of this
# notebook:
#
# - `download_wb2_subset` — partial Zarr reads from `gs://weatherbench2`
#   (IFS ENS **ensemble-mean** store, ERA5 truth + land-sea mask, reference
#   NetCDF), fingerprinted in `data/catalog.yaml` (ADR-002/003),
# - `evaluate_wb2_replication` — grid assertions **before** any metric
#   (L-001 rule), then RMSE per lead time with WB2 semantics: latitude
#   weights, WB2 regions, mean over init times, **sqrt after** time
#   averaging (verified: published `rmse.* == sqrt(mse.*)` exactly).
#
# Region definitions are the WB2 ones (`wfe/regions.py`): 12 boxes from
# public WB2 source + 5 boxes identified empirically against the reference
# curves (EXP-003), each with a `_land` variant (calibrated boolean land mask
# `lsm > 0`, see `wfe/regions.py`) — matching the reference file's 34 regions.

# %%
import json

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import xarray as xr

from wfe.paths import ProjPaths
from wfe.regions import region_source_summary

paths = ProjPaths()

results = xr.open_dataset(paths.wb2_replication_results_nc)
per_init = xr.open_dataset(paths.wb2_replication_per_init_mse_nc)

our = results["our_rmse"]          # (region, lead_time)
ref = results["reference_rmse"]
rel = results["rel_diff"]
leads = results["lead_time"].values
regions = [str(r) for r in results["region"].values]

print(f"regions compared: {len(regions)}; leads: {leads[0]}..{leads[-1]} h ({leads.size})")
print(f"init range: {results.attrs['init_time_range']} ({results.attrs['n_inits']} inits)")
print(f"grid checks: {results.attrs['grid_checks']}")

# %% [markdown]
# ## 1. RMSE curves: ours vs published reference
#
# Solid lines: our pipeline. Dashed lines: published WB2 reference. The
# curves should lie on top of each other; deviations are quantified in
# section 2 and explained in section 4.

# %%
KEY_REGIONS = ["global", "tropics", "northern-hemisphere", "europe"]
KEY_REGIONS_LAND = ["global_land", "tropics_land", "northern-hemisphere_land", "europe_land"]

fig, axes = plt.subplots(1, 2, figsize=(13, 4.5), sharey=True)
for ax, names, title in (
    (axes[0], KEY_REGIONS, "all grid points"),
    (axes[1], KEY_REGIONS_LAND, "land points only (_land)"),
):
    for name in names:
        if name not in regions:
            continue
        r = regions.index(name)
        ax.plot(leads / 24, our[r], "-", lw=1.8, label=f"{name} (ours)")
        ax.plot(leads / 24, ref[r], "--", lw=1.2, alpha=0.8, label=f"{name} (WB2 ref)")
    ax.set_xlabel("lead time [days]")
    ax.set_title(title)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, ncol=2)
axes[0].set_ylabel("RMSE T2M [K]")
fig.suptitle("IFS ENS ensemble-mean T2M 2022 vs ERA5 — our pipeline vs published WB2 reference")
fig.tight_layout()
fig.savefig(paths.images_path / "02_wb2_rmse_curve_comparison.png", dpi=150, bbox_inches="tight")
plt.show()

# %% [markdown]
# ```{figure} ../../output/images/02_wb2_rmse_curve_comparison.png
# :name: fig-02-wb2-rmse-curves
# Our RMSE curve (solid) vs the published WB2 reference (dashed) for IFS ENS
# ensemble-mean T2M 2022, WB2 regions, all grid points (left) and land points
# only (right). Grid assertions ran before any metric (L-001 rule).
# ```

# %% [markdown]
# ## 2. Numeric deviation per region and lead time
#
# Relative deviation `(ours - reference) / reference` per region and lead.
# Anything beyond float-level noise (~1e-7) must have a named cause
# (section 4) — it is not waved through.

# %%
fig, ax = plt.subplots(figsize=(12, 5))
rel_vals = np.abs(rel.values)  # (region, lead)
im = ax.imshow(
    np.log10(np.maximum(rel_vals, 1e-16)),
    aspect="auto",
    origin="lower",
    extent=[leads[0] / 24, leads[-1] / 24, -0.5, len(regions) - 0.5],
    cmap="viridis",
    vmin=-16,
    vmax=0,
)
ax.set_yticks(range(len(regions)))
ax.set_yticklabels(regions, fontsize=7)
ax.set_xlabel("lead time [days]")
ax.set_title("|relative deviation| ours vs reference (log10; -16 = float noise)")
fig.colorbar(im, ax=ax, label="log10 |rel diff|")
fig.tight_layout()
fig.savefig(paths.images_path / "02_wb2_rmse_deviation.png", dpi=150, bbox_inches="tight")
plt.show()

# %%
rows = []
for r in regions:
    ri = regions.index(r)
    rows.append({
        "region": r,
        "max |rel diff|": float(np.nanmax(np.abs(rel[ri]))),
        "mean |rel diff|": float(np.nanmean(np.abs(rel[ri]))),
        "max |abs diff| [K]": float(np.nanmax(np.abs(our[ri] - ref[ri]))),
    })
dev_table = pd.DataFrame(rows).sort_values("max |rel diff|", ascending=False)
pd.set_option("display.float_format", lambda v: f"{v:.3e}")
dev_table

# %% [markdown]
# ```{figure} ../../output/images/02_wb2_rmse_deviation.png
# :name: fig-02-wb2-rmse-deviation
# Relative deviation of our curve from the published reference per region
# (y) and lead time (x), log10 scale. Float-level noise is ~1e-7..1e-16;
# larger values have named causes (see the replication report).
# ```

# %% [markdown]
# ## 3. Sensitivity to the init-time range
#
# The published reference averages over a specific set of 2022 init times
# that is not documented in the public WB2 repo. An exhaustive scan over all
# contiguous init ranges (EXP-003 step 01) identifies
# **2022-01-01 00:00 .. 2022-12-15 12:00 (698 inits)** at max relative
# deviation **1.6e-14** (float noise) over all 61 leads × 14 fingerprint
# regions — the next-best range is ~2e-3, eleven orders of magnitude worse.
# The cutoff is not data-availability-driven (later inits still have ERA5
# truth for most leads); the published run apparently used
# `time_stop=2022-12-15` or a forecast store ending there. Here is what the
# choice does to the global curve — computed from the per-init MSE output:

# %%
scan_path = paths.exp003_calibration_output_path / "init_range_scan.json"
scan = json.loads(scan_path.read_text()) if scan_path.exists() else None

mse_pi = per_init["spatial_mse"]           # (init_time, lead_time, region)
avail = per_init["truth_available"]        # (init_time, lead_time)
init_times = per_init["init_time"].values
pi_regions = [str(r) for r in per_init["region"].values]
lead_hours_pi = per_init["lead_time"].values

def curve_for_range(start, end, region="global", lenient=False):
    sel = (init_times >= np.datetime64(start)) & (init_times <= np.datetime64(end))
    m = mse_pi.sel(region=region).values[sel]           # (n_inits, n_leads)
    a = avail.values[sel]
    if lenient:
        with np.errstate(invalid="ignore"):
            mean = np.nanmean(np.where(a, m, np.nan), axis=0)
    else:
        mean = m.mean(axis=0)
    return np.sqrt(mean)

r = pi_regions.index("global")
ref_global = ref[regions.index("global")].values

fig, ax = plt.subplots(figsize=(9, 4.5))
ax.axhline(0, color="k", ls="--", lw=1.2, label="WB2 reference (global)")
cal_start, cal_end = results.attrs["init_time_range"].split(" .. ")
for label, start, end, lenient, style in (
    (f"ours, calibrated range ({results.attrs['n_inits']} inits)", cal_start, cal_end, False, "-"),
    ("ours, first 720 inits (full availability)", str(init_times[0]), "2022-12-26T12:00", False, "-."),
    ("ours, all 730 inits (per-lead available)", str(init_times[0]), str(init_times[-1]), True, ":"),
):
    c = curve_for_range(start, end, lenient=lenient)
    ax.plot(leads / 24, 100 * (c - ref_global) / ref_global, style, lw=1.6, label=label)
ax.set_xlabel("lead time [days]")
ax.set_ylabel("relative deviation from reference [%]")
ax.set_title("Global T2M RMSE — sensitivity to the init-time range\n"
             "(calibrated range matches at ~1e-14; other ranges deviate ~1–3%)")
ax.grid(alpha=0.3)
ax.legend(fontsize=8)
fig.tight_layout()
fig.savefig(paths.images_path / "02_wb2_init_range_sensitivity.png", dpi=150, bbox_inches="tight")
plt.show()

if scan:
    print("best scanned ranges (max rel dev vs reference over fingerprint regions):")
    for f in scan["best_ranges"][:5]:
        print(f"  {f['init_start']} .. {f['init_end']}  n={f['n_inits']}  max rel dev={f['max_rel_dev_rmse']:.3e}")
    print("candidate scores:", json.dumps(scan["candidate_scores_max_rel_dev_rmse"], indent=2))

# %% [markdown]
# ```{figure} ../../output/images/02_wb2_init_range_sensitivity.png
# :name: fig-02-wb2-init-sensitivity
# Sensitivity of the global RMSE curve to the init-time range, as relative
# deviation from the published reference. The calibrated range (solid, 698
# inits through 2022-12-15 12:00) sits at ~1e-14 (invisible on this scale);
# including later December inits (dash-dot/dotted) deviates by ~1–3% —
# evidence for what the published reference averaged over.
# ```

# %% [markdown]
# ## 4. Causes of deviations (summary — full write-up in the report)
#
# 1. **Init-time set** — calibrated by exhaustive scan (EXP-003 step 01):
#    2022-01-01 00:00 .. 2022-12-15 12:00 (698 inits), match 1.6e-14;
#    next-best range ~2e-3.
# 2. **Region definitions** — 12 boxes from public WB2 source
#    (`scripts/evaluate.py`); the bounds of `northern-africa`,
#    `southern-africa`, `south-america`, `west-asia`, `south-east-asia` are
#    not public anywhere in the WB2 repo history and were identified
#    empirically by exhaustive box search against the published curves
#    (EXP-003 step 02); recorded in `wfe/regions.py` with match quality.
# 3. **Land-mask semantics** — the published `_land` curves match a boolean
#    mask `lsm > 0` at ~1e-15 (calibrated, EXP-003); the public script's
#    fractional-mask default deviates ~10–20% and was not used for the
#    published files. `wfe/regions.py` defaults to `land_threshold=0.0`.
# 4. **Ensemble mean** — taken from WB2's published `_mean.zarr` store
#    (verified bit-exact vs the 50-member mean); the same input the published
#    `ens_mean_vs_era5` reference was computed from. Computing the mean from
#    all 50 members ourselves would need ~258 GB transfer (ticket envelope:
#    1–10 GB).
# 5. **Remaining residuals** — float32 error fields, float64 accumulation,
#    summation order vs WB2's beam pipeline: expected at ~1e-7 relative or
#    below; anything larger must have a named cause above.
#
# Region definition sources in this run:

# %%
sources = region_source_summary()
src_df = pd.DataFrame(
    [{"region": k, "definition source": v} for k, v in sources.items()]
)
src_df.groupby("definition source")["region"].apply(list)

# %% [markdown]
# ## 5. Reproducibility
#
# - `make run` reproduces download → evaluation → this notebook end to end
#   (DVC; stages depend on `data/catalog.yaml`, ADR-003 change detection).
# - Grid assertions ran **before** any metric and are saved to
#   `output/reports/wb2_replication_grid_checks.md` (L-001 rule).
# - Full numeric deviation tables + explanations:
#   `output/reports/wb2_replication_report.md`.
# - All paths via `wfe/paths.py` + the data catalog; no hardcoded paths.
