# ---
# jupytext:
#   text_representation:
#     format_name: percent
#     kernelspec:
#       display_name: Python 3
#       language: python
#       name: python3
# ---

# %% [markdown]
# # T-007: member-based Brier for Germany-mean daily T2M < p10 — IFS ENS vs IFS Extended Range
#
# This notebook shows the results of the DVC stage `t007_evaluate`
# (`pipeline/01_t007_evaluate.py`): **member-fraction Brier scores, reliability
# diagrams and Brier skill scores** for the event "Germany-mean daily T2M below
# its p10 climatology" (T-005) for **both** IFS ENS (lead days 1–15) and IFS
# Extended Range (lead days 1–46), from WB2 remote **member-level** data
# (downloads pre-flight planned and budget-guarded, `01_t007_download.py`;
# Ext valid-time convention calibrated empirically, `01_t007_protocol_probe.py`).
#
# **Conventions** (grid-checked BEFORE any metric, `output/reports/t007_grid_checks.md`):
#
# - **Event**: Germany-mean DAILY T2M < p10 of the valid day's canonical
#   day-of-year (T-005 `p10_native_1991_2020`, 1991–2020 window) — the SAME
#   domain (WB2 box 48–55.5 N / 3–15 E, 6×9) AND weighting (full-grid cell-area
#   weights sliced to the box, L-006) as the T-005 climatology (hard requirement).
# - **Probability**: fraction of the 50 members below the valid-day p10.
# - **Lead day L** = UTC day `init + (L-1)` for both models (ENS: mean of the
#   four synoptic steps {00,06,12,18} UTC; Ext: native 24 h mean product,
#   convention decided empirically vs ERA5 — L-004).
# - **BSS** = 1 − BS/BS_ref vs the climatological reference (per-day-of-year
#   event frequency of the T-005 1991–2020 window series) — raw BS alone must
#   not rank models (L-005); the sample base rate is elevated (event-season
#   window), see the report.
#
# **L-005 rule:** every number and figure here is generated at execution time
# from the STORED artifacts (`data/processed/t007_*.nc`, re-opened below) — no
# hardcoded numbers. The full written report is
# `output/reports/t007_brier_ens_vs_ext_report.md`.

# %%
import json

import numpy as np
import xarray as xr
import matplotlib.pyplot as plt

from wfe.paths import ProjPaths

paths = ProjPaths()
res = xr.open_dataset(paths.t007_brier_per_lead_day_nc)
rel = xr.open_dataset(paths.t007_reliability_bins_nc)
decision = json.loads(paths.t007_protocol_checks_json.read_text())
plan = json.loads(paths.t007_preflight_plan_json.read_text())

days_c = res.lead_day_common.values.astype(int)
days_e = res.lead_day_ext.values.astype(int)
TAIL_START = 16  # first Ext-only lead day (ENS ends at day 15)

# %% [markdown]
# ## Brier score and base rate per lead day
#
# Solid lines/markers: common lead days 1–15 (paired comparison). Dashed:
# Ext-only tail days 16–46 (shaded — no ENS counterpart). Right panel: observed
# event base rate per lead day vs the climatological reference (~0.10) — the
# base rate is elevated because the init window covers the example year's
# event season (Feb–May 2021), so raw BS values across lead days are not
# comparable; BSS (next figure) is the ranking metric.

# %%
fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))

ax = axes[0]
ax.plot(days_c, res.brier_ens.values, "o-", label="IFS ENS (days 1–15)", color="tab:blue")
ax.plot(days_e, res.brier_ext.values, "s--", label="IFS Ext (days 1–46)", color="tab:red", markevery=2)
ax.axvspan(TAIL_START - 0.5, days_e[-1] + 0.5, color="gray", alpha=0.15, label="Ext-only tail")
ax.set_xlabel("lead day")
ax.set_ylabel("Brier score")
ax.set_title("Member-fraction Brier score per lead day\n(event: DE-mean daily T2M < p10, example year 2021)")
ax.legend(fontsize=8)
ax.grid(alpha=0.3)

ax = axes[1]
ax.plot(days_c, res.base_rate_ens.values, "o-", label="base rate ENS days", color="tab:blue")
ax.plot(days_e, res.base_rate_ext.values, "s--", label="base rate Ext days", color="tab:red", markevery=2)
ax.axhline(float(np.nanmean(res.ref_freq_by_dayofyear.values)), color="k", ls=":", label="climatological reference (mean)")
ax.axvspan(TAIL_START - 0.5, days_e[-1] + 0.5, color="gray", alpha=0.15)
ax.set_xlabel("lead day")
ax.set_ylabel("observed event base rate")
ax.set_title("Observed base rate per lead day vs climatology")
ax.legend(fontsize=8)
ax.grid(alpha=0.3)

fig.tight_layout()
fig.savefig(paths.images_path / "02_t007_brier_per_lead_day.png", dpi=150)
plt.show()

# %% [markdown]
# ## Brier skill score vs the climatological reference
#
# BSS = 1 − BS/BS_ref per lead day; the reference probability is the
# per-day-of-year climatological event frequency of the T-005 1991–2020 window
# series (stored `ref_freq_by_dayofyear`). Positive = better than climatology.
# This is the metric that ranks the models (L-005) — not the raw BS.

# %%
fig, ax = plt.subplots(figsize=(9, 4.5))
ax.plot(days_c, res.bss_ens.values, "o-", label="IFS ENS (days 1–15)", color="tab:blue")
ax.plot(days_e, res.bss_ext.values, "s--", label="IFS Ext (days 1–46)", color="tab:red", markevery=2)
ax.axhline(0.0, color="k", lw=1)
ax.axvspan(TAIL_START - 0.5, days_e[-1] + 0.5, color="gray", alpha=0.15, label="Ext-only tail")
ax.set_xlabel("lead day")
ax.set_ylabel("BSS vs climatological reference")
ax.set_title("Brier skill score per lead day (reference: per-doy climatological event frequency)")
ax.legend(fontsize=8)
ax.grid(alpha=0.3)
fig.tight_layout()
fig.savefig(paths.images_path / "02_t007_bss_per_lead_day.png", dpi=150)
plt.show()

# %% [markdown]
# ## Reliability diagrams per lead group
#
# Forecast probability bins (10 equal-width bins) vs observed frequency, per
# model and lead group (stored bin statistics). The diagonal is perfect
# reliability; the dotted horizontal line is the climatological reference
# frequency. Empty bins are absent (counts = 0 in the stored artifact).
# Note the small samples per group (22 inits × days per group) — bin
# frequencies are noisy; the written report states the caveats.

# %%
groups = [str(g) for g in rel.lead_group.values]
fig, axes = plt.subplots(2, 5, figsize=(16, 6.5), sharex=True, sharey=True)
ref_mean = float(np.nanmean(res.ref_freq_by_dayofyear.values))
for gi, g in enumerate(groups):
    ax = axes.flat[gi]
    counts = rel.counts.values[gi]
    obs_sum = rel.obs_sum.values[gi]
    prob_sum = rel.prob_sum.values[gi]
    edges = rel.bin_edges.values
    centers = 0.5 * (edges[:-1] + edges[1:])
    nonempty = counts > 0
    obs_freq = np.full_like(centers, np.nan, dtype=float)
    mean_p = np.full_like(centers, np.nan, dtype=float)
    obs_freq[nonempty] = obs_sum[nonempty] / counts[nonempty]
    mean_p[nonempty] = prob_sum[nonempty] / counts[nonempty]
    ax.plot([0, 1], [0, 1], "k--", lw=1, label="perfect reliability")
    ax.axhline(ref_mean, color="gray", ls=":", lw=1, label="climatological ref")
    ax.plot(mean_p[nonempty], obs_freq[nonempty], "o-", color="tab:blue")
    for x, y, c in zip(mean_p[nonempty], obs_freq[nonempty], counts[nonempty]):
        ax.annotate(str(int(c)), (x, y), fontsize=6, alpha=0.7)
    ax.set_title(g, fontsize=9)
    ax.set_xlim(-0.05, 1.05)
    ax.set_ylim(-0.05, 1.05)
    ax.grid(alpha=0.3)
    if gi % 5 == 0:
        ax.set_ylabel("observed frequency")
    if gi >= 5:
        ax.set_xlabel("mean forecast probability")
axes.flat[0].legend(fontsize=7, loc="upper left")
fig.suptitle("Reliability diagrams per model and lead group (numbers = bin counts)", y=1.0)
fig.tight_layout()
fig.savefig(paths.images_path / "02_t007_reliability.png", dpi=150, bbox_inches="tight")
plt.show()

# %% [markdown]
# ## Paired comparison on common lead days 1–15
#
# Δ = Ext − ENS per lead day (positive = Ext worse), paired over the same
# inits, with bootstrap 95% CIs over inits (iid and Monday-aligned week
# blocks — consecutive inits share valid days, so the iid variant is
# optimistic). Bottom panel: the same for BSS.

# %%
fig, axes = plt.subplots(2, 1, figsize=(9, 7), sharex=True)

ax = axes[0]
ax.errorbar(days_c, res.diff_brier_ext_minus_ens.values,
            yerr=[res.diff_brier_ext_minus_ens.values - res.diff_brier_ci_low_iid.values,
                  res.diff_brier_ci_high_iid.values - res.diff_brier_ext_minus_ens.values],
            fmt="o", color="tab:blue", label="Δ BS (Ext−ENS), 95% CI iid", capsize=3)
ax.errorbar(days_c + 0.15, res.diff_brier_ext_minus_ens.values,
            yerr=[res.diff_brier_ext_minus_ens.values - res.diff_brier_ci_low_block.values,
                  res.diff_brier_ci_high_block.values - res.diff_brier_ext_minus_ens.values],
            fmt="s", color="tab:red", label="95% CI week-block", capsize=3, alpha=0.7)
ax.axhline(0.0, color="k", lw=1)
ax.set_ylabel("Δ Brier score (Ext − ENS)")
ax.set_title("Paired model comparison, common lead days 1–15 (positive = Ext worse)")
ax.legend(fontsize=8)
ax.grid(alpha=0.3)

ax = axes[1]
ax.errorbar(days_c, res.diff_bss_ext_minus_ens.values,
            yerr=[res.diff_bss_ext_minus_ens.values - res.diff_bss_ci_low_iid.values,
                  res.diff_bss_ci_high_iid.values - res.diff_bss_ext_minus_ens.values],
            fmt="o", color="tab:blue", label="Δ BSS, 95% CI iid", capsize=3)
ax.errorbar(days_c + 0.15, res.diff_bss_ext_minus_ens.values,
            yerr=[res.diff_bss_ext_minus_ens.values - res.diff_bss_ci_low_block.values,
                  res.diff_bss_ci_high_block.values - res.diff_bss_ext_minus_ens.values],
            fmt="s", color="tab:red", label="95% CI week-block", capsize=3, alpha=0.7)
ax.axhline(0.0, color="k", lw=1)
ax.set_xlabel("lead day")
ax.set_ylabel("Δ BSS (Ext − ENS)")
ax.legend(fontsize=8)
ax.grid(alpha=0.3)

fig.tight_layout()
fig.savefig(paths.images_path / "02_t007_paired_diff.png", dpi=150)
plt.show()

# %% [markdown]
# ## Reading the results
#
# - The **written comparison** (which model is better calibrated for German
#   cold-spell probabilities, per lead day, with the base-rate caveats) is in
#   `output/reports/t007_brier_ens_vs_ext_report.md` — generated from these
#   same stored artifacts.
# - **Caveats**: single example year (2021), event-season window (Feb–May
#   valid days), 22 inits, 50 members per model (no control member in the WB2
#   stores), elevated sample base rate (BSS vs the climatological reference is
#   the ranking metric, L-005), serial correlation of inits (week-block CIs
#   reported alongside iid), and the Ext native 24 h mean vs ENS 4-step
#   instantaneous product difference.
# - **Protocol findings** (L-004): the Ext store has swapped spatial dim
#   order, leads in days, and a valid-time convention that was calibrated
#   empirically against ERA5 (`output/reports/t007_protocol_checks.md`);
#   the raw and daily Ext stores are bit-identical with a shifted lead label.
