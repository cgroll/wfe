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
# # T-004: Brier score + reliability diagrams — p10-quantile event vs absolute frost (IFS ENS members vs ERA5, europe box)
#
# This notebook shows the first **event-based / probabilistic** evaluation of
# the framework (decision D-001): the Brier score per lead time and reliability
# diagrams for two event definitions of "cold":
#
# - **p10 (main event):** T2M below the **climatological p10 quantile** — per
#   grid point × canonical day-of-year × synoptic hour, computed from our own
#   ERA5 1991–2020 climatology (the public WB2 climatology is means only) —
#   "locally unusually cold",
# - **frost (sensitivity run):** T2M below **273.15 K** absolute.
#
# Everything shown is produced by the DVC stages upstream of this notebook:
#
# - `download_t004_subsets` — partial Zarr reads from `gs://weatherbench2`
#   (IFS ENS **member-level** store, 50 members; ERA5 truth; ERA5 climatology
#   subset 1991–2020), WB2 europe box, fingerprinted in `data/catalog.yaml`,
# - `compute_p10_climatology` — our own p10 quantile climatology, registered
#   as the catalog artifact `era5_t2m_p10_climatology_europe_1991_2020`,
# - `define_t004_events` — threshold fields per init × lead × grid point for
#   both variants (grid assertions first, L-001 rule),
# - `evaluate_t004_brier` — grid assertions **before** any metric, then the
#   Brier score per lead time (member fraction vs ERA5 occurrence, spatial
#   latitude-weighted mean per init, mean over inits) and reliability bins per
#   lead-time group, for both variants.
#
# The written comparison of what the event definition changes is in
# `output/reports/t004_brier_report.md` (section 4); key numbers are printed
# below.

# %%
import numpy as np
import xarray as xr
import matplotlib.pyplot as plt

from wfe.paths import ProjPaths

paths = ProjPaths()

brier_ds = xr.open_dataset(paths.t004_brier_per_lead_nc)
rel_ds = xr.open_dataset(paths.t004_reliability_bins_nc)
thr_ds = xr.open_dataset(paths.t004_event_thresholds_nc)

leads = brier_ds["lead_time"].values
variants = ("p10", "frost")
labels = {"p10": "p10 quantile (D-001 main)", "frost": "frost 273.15 K (sensitivity)"}
colors = {"p10": "tab:blue", "frost": "tab:red"}

print(f"inits: {brier_ds.attrs['n_inits']}, leads: {leads[0]}..{leads[-1]} h ({leads.size}), "
      f"members: {brier_ds.attrs['n_members']}")
print(f"grid checks: {brier_ds.attrs['grid_checks']}")
print(f"mean Brier over leads: " + ", ".join(
    f"{v}={float(brier_ds[f'brier_{v}'].mean()):.4f}" for v in variants))
print(f"mean base rate over leads: " + ", ".join(
    f"{v}={float(brier_ds[f'base_rate_{v}'].mean()):.4f}" for v in variants))
print(f"BSS vs climatological reference (ratio of lead-means): " + ", ".join(
    f"{v}={float(brier_ds.attrs[f'bss_mean_over_leads_{v}']):+.3f}" for v in variants))

# %% [markdown]
# ## 1. Brier score, Brier skill score and event base rate per lead time
#
# Left: Brier score per lead time for both event variants (lower is better).
# Middle: Brier skill score vs the climatological reference frequency
# (BSS = 1 − BS/BS_ref per lead; > 0 = better than climatology). Right:
# observed event base rate per lead time. Note the base-rate caveat: raw
# Brier scores of events with different base rates are not directly
# comparable (the uncertainty term base_rate·(1−base_rate) differs) — the BSS
# normalizes by the reference and is the comparable quantity across variants
# (report, section 4).

# %%
fig, axes = plt.subplots(1, 3, figsize=(19, 4.5))
for v in variants:
    axes[0].plot(leads / 24, brier_ds[f"brier_{v}"], "-", lw=1.8, color=colors[v], label=labels[v])
    axes[1].plot(leads / 24, brier_ds[f"bss_{v}"], "-", lw=1.8, color=colors[v], label=labels[v])
    axes[2].plot(leads / 24, brier_ds[f"base_rate_{v}"], "-", lw=1.8, color=colors[v], label=labels[v])
axes[0].set_xlabel("lead time [days]")
axes[0].set_ylabel("Brier score")
axes[0].set_title("Brier score per lead time")
axes[1].axhline(0.0, color="k", lw=1, ls="--", alpha=0.6)
axes[1].set_xlabel("lead time [days]")
axes[1].set_ylabel("BSS = 1 − BS/BS_ref")
axes[1].set_title("Skill vs climatological reference")
axes[2].set_xlabel("lead time [days]")
axes[2].set_ylabel("observed event frequency")
axes[2].set_title("Event base rate per lead time")
for ax in axes:
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
fig.suptitle("IFS ENS members (50) vs ERA5 — WB2 europe box, both event variants (T-004)")
fig.tight_layout()
fig.savefig(paths.images_path / "02_t004_brier_per_lead.png", dpi=150, bbox_inches="tight")
plt.show()

# %% [markdown]
# ```{figure} ../../output/images/02_t004_brier_per_lead.png
# :name: fig-02-t004-brier-per-lead
# Brier score (left), Brier skill score vs the climatological reference
# frequency (middle, dashed line = climatology) and observed event base rate
# (right) per lead time for the p10-quantile event (blue) and the
# absolute-frost event (red), IFS ENS 50 members vs ERA5, WB2 europe box.
# Grid assertions ran before any metric (L-001 rule).
# ```

# %% [markdown]
# ## 2. Reliability diagrams per lead-time group
#
# Forecast probability bins (member fractions, 10 equal-width bins over
# [0,1]) vs observed event frequency, pooled over inits and grid points within
# each lead-time group. Ideal calibration is the diagonal; point size scales
# with the bin count. Empty bins are not drawn (reported as NaN in the data).
# Caveats: grid points are spatially correlated, so effective sample sizes are
# smaller than the bin counts; and the count-weighted calibration gap is NOT
# base-rate-normalized — it mechanically favors the more degenerate event
# (bins 0/9 score ~0 trivially), so compare variants via the BSS (section 1)
# rather than the raw gap.

# %%
groups = [str(g) for g in rel_ds["lead_group"].values]
fig, axes = plt.subplots(2, len(groups), figsize=(4 * len(groups), 8), sharex=True, sharey=True)
for row, v in enumerate(variants):
    for col, g in enumerate(groups):
        ax = axes[row, col]
        counts = rel_ds[f"count_{v}"].sel(lead_group=g).values
        obs = rel_ds[f"obs_freq_{v}"].sel(lead_group=g).values
        prob = rel_ds[f"mean_prob_{v}"].sel(lead_group=g).values
        ax.plot([0, 1], [0, 1], "k--", lw=1, alpha=0.6, label="perfect calibration")
        nonempty = counts > 0
        ax.scatter(prob[nonempty], obs[nonempty], s=20 + 200 * counts[nonempty] / max(counts.max(), 1),
                   color=colors[v], alpha=0.8, zorder=3)
        for b in np.flatnonzero(nonempty):
            ax.annotate(f"n={counts[b]}", (prob[b], obs[b]), fontsize=6, alpha=0.7,
                        textcoords="offset points", xytext=(4, 4))
        ax.set_xlim(-0.02, 1.02)
        ax.set_ylim(-0.02, 1.02)
        ax.grid(alpha=0.3)
        if row == 0:
            ax.set_title(f"lead {g}")
        if col == 0:
            ax.set_ylabel(f"{v}\nobserved frequency")
        if row == 1:
            ax.set_xlabel("forecast probability")
fig.suptitle("Reliability diagrams per lead-time group — both event variants (T-004)")
fig.tight_layout()
fig.savefig(paths.images_path / "02_t004_reliability_diagrams.png", dpi=150, bbox_inches="tight")
plt.show()

# %% [markdown]
# ```{figure} ../../output/images/02_t004_reliability_diagrams.png
# :name: fig-02-t004-reliability
# Reliability diagrams per lead-time group (columns) for the p10-quantile
# event (top row) and the absolute-frost event (bottom row). Diagonal =
# perfect calibration; point size scales with bin count. Pooled over inits
# and grid points (spatially correlated — effective n smaller than counts).
# ```

# %% [markdown]
# ## 3. What the event definition changes — threshold and frequency maps
#
# Top left: the p10 threshold field at one sample valid time (init + lead) —
# it follows the local climatology (low in the north/east/high terrain, high
# in mild maritime air). Top right: p10 threshold minus the frost threshold —
# positive where the p10 event is *warmer* than 0 °C (frost harder to reach
# than the local decile), negative where it is colder. Bottom row: observed
# event frequency per grid point over all init × lead pairs — the p10 event
# is heterogeneous (per-grid-point frequency 0.00–0.47, median 0.06; 12 % of
# grid points never fire) and the frost event is strongly bimodal (median
# 0.42; 27 % never fire, 13.5 % fire in ≥90 % of pairs) — January 2022 was
# +0.57 K warmer than the 1991–2020 January climatology over the box, which
# depresses both frequencies below their climatological references.

# %%
sample_init = 0
sample_lead_idx = int(np.flatnonzero(thr_ds["lead_time"].values == 120)[0])  # 120 h lead
lat = thr_ds["latitude"].values
lon = thr_ds["longitude"].values
thr_p10 = thr_ds["threshold_p10"].isel(init_time=sample_init, lead_time=sample_lead_idx).values
thr_frost = thr_ds["threshold_frost"].isel(init_time=sample_init, lead_time=sample_lead_idx).values
valid_time = thr_ds["init_time"].values[sample_init] + np.timedelta64(120, "h")

fig, axes = plt.subplots(2, 2, figsize=(13, 8))
panels = [
    (thr_p10, f"p10 threshold [K] at valid time {valid_time}", "viridis", None),
    (thr_p10 - thr_frost, "p10 threshold − frost threshold [K]", "RdBu_r", 0.0),
    (brier_ds["event_freq_p10"].values, "observed event frequency: p10", "viridis", None),
    (brier_ds["event_freq_frost"].values, "observed event frequency: frost", "viridis", None),
]
for ax, (field, title, cmap, center) in zip(axes.ravel(), panels):
    if center is not None:
        vmax = np.nanmax(np.abs(field))
        im = ax.pcolormesh(lon, lat, field, cmap=cmap, vmin=-vmax, vmax=vmax, shading="auto")
    else:
        im = ax.pcolormesh(lon, lat, field, cmap=cmap, shading="auto")
    ax.set_title(title, fontsize=10)
    ax.set_xlabel("longitude [deg]")
    ax.set_ylabel("latitude [deg]")
    fig.colorbar(im, ax=ax, shrink=0.8)
fig.suptitle("Event definition maps — WB2 europe box (T-004)")
fig.tight_layout()
fig.savefig(paths.images_path / "02_t004_threshold_maps.png", dpi=150, bbox_inches="tight")
plt.show()

# %% [markdown]
# ```{figure} ../../output/images/02_t004_threshold_maps.png
# :name: fig-02-t004-threshold-maps
# What the event definition changes, spatially: p10 threshold field at a
# sample valid time (top left), p10 minus frost threshold (top right), and
# observed event frequency per grid point for both variants (bottom row).
# The p10 event is relative to the local climatology but **not** spatially
# uniform in this sample (frequency 0.00–0.47, median 0.06); the frost event
# is absolute and bimodal (27 % of grid points never fire, 13.5 % fire in
# ≥90 % of init×lead pairs) — real January 2022 meteorology (+0.57 K vs the
# 1991–2020 January climatology), not an artifact.
# ```

# %% [markdown]
# ## 4. Key numbers and the written comparison
#
# The full written comparison (base rates, Brier levels with the base-rate
# caveat, reliability gaps per lead group, consequence for decision D-001) is
# generated by the evaluation stage in `output/reports/t004_brier_report.md`,
# section 4. Key numbers:

# %%
for v in variants:
    print(f"{labels[v]}:")
    print(f"  mean Brier over leads : {float(brier_ds[f'brier_{v}'].mean()):.4f}")
    print(f"  mean base rate         : {float(brier_ds[f'base_rate_{v}'].mean()):.4f}")
    freq = brier_ds[f"event_freq_{v}"].values
    print(f"  grid points with event frequency > 1%: {100 * float((freq > 0.01).mean()):.0f}%")
    gaps = []
    for g in groups:
        counts = rel_ds[f"count_{v}"].sel(lead_group=g).values
        obs = rel_ds[f"obs_freq_{v}"].sel(lead_group=g).values
        prob = rel_ds[f"mean_prob_{v}"].sel(lead_group=g).values
        m = counts > 0
        if m.any():
            gaps.append(float((np.abs(prob[m] - obs[m]) * counts[m]).sum() / counts[m].sum()))
    print(f"  mean calibration gap over lead groups: {np.mean(gaps):.4f}")
    print(f"  BSS vs climatological reference (ratio of lead-means): "
          f"{float(brier_ds.attrs[f'bss_mean_over_leads_{v}']):+.3f}")

# %% [markdown]
# **Caveats (loud, not silent):** one winter month of daily inits (sampling
# noise; spatially correlated grid points in the pooled reliability bins);
# p10 climatology groups have n=30 yearly samples (Feb 29: n=8) without window
# smoothing (the reference frequencies inherit the same noise); raw Brier
# scores **and** the count-weighted calibration gap above are base-rate
# dependent across variants — the gap mechanically favors the more degenerate
# event (bins 0/9 score ~0 trivially), so the BSS vs the climatological
# reference frequency (computed here, see section 1) is the comparable
# quantity; the full europe box includes sea points (a `_land` variant is a
# possible follow-up).
