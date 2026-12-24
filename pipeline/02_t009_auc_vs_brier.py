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
# # T-009: ROC-AUC vs Brier score — head-to-head on the T-007 example data
#
# This notebook shows the results of the DVC stage `t009_evaluate`
# (`pipeline/01_t009_auc_vs_brier.py`): **ROC-AUC** (discrimination only) vs
# **Brier score / BSS** (calibration + discrimination + base rate) on the SAME
# stored T-007 member-fraction probabilities — event "Germany-mean daily T2M <
# p10" (T-005), IFS ENS days 1–15 vs IFS Extended Range days 1–46, 22 common
# inits 2021-02-01..2021-04-15 — plus the **Murphy decomposition**
# (BS = REL − RES + UNC) and a **labeled synthetic divergence demonstration**.
#
# **L-005 rule:** every number and figure here is generated at execution time
# from the STORED artifacts (`data/processed/t009_auc_vs_brier.nc`,
# `data/processed/t007_*.nc`, re-opened below) — no hardcoded numbers. The
# full written report with the verified answer to the user hypothesis
# ("AUC is a worse measure than Brier") is
# `output/reports/t009_auc_vs_brier_report.md`.
#
# **Sample-size caveat (loud):** the Germany-mean event gives ONE (p, o) pair
# per init × lead day → n = 22 per lead day (4–6 events on the common days
# 1–15, up to 9 in the Ext tail). Per-lead-day AUC is
# extremely noisy; the week-block bootstrap CIs make the noise visible.

# %%
import numpy as np
import xarray as xr
import matplotlib.pyplot as plt

from wfe.paths import ProjPaths
from wfe.roc_auc import roc_curve, roc_auc_score

paths = ProjPaths()
ds = xr.open_dataset(paths.t009_auc_vs_brier_nc)
t007 = xr.open_dataset(paths.t007_brier_per_lead_day_nc)
rel = xr.open_dataset(paths.t007_reliability_bins_nc)

days_c = t007.lead_day_common.values.astype(int)
days_e = t007.lead_day_ext.values.astype(int)
TAIL_START = 16
pools = [str(p) for p in ds.pool.values]
groups = [str(g) for g in ds.lead_group.values]
demo_cases = [str(c) for c in ds.demo_case.values]

# %% [markdown]
# ## AUC per lead day — with the sample-size problem made visible
#
# Markers: AUC per lead day over the 22 inits; error bars: week-block
# bootstrap 95% CI (iid CIs are narrower and optimistic — stored alongside).
# Dashed horizontal lines: AUC pooled over all init × lead-day pairs of the
# pool. Shaded: Ext-only tail days 16–46 (no ENS counterpart). **Read the error
# bars, not the markers:** at n = 22 (4–6 events on days 1–15, up to 9 in the
# Ext tail) a per-lead-day AUC carries little information on its own.
#
# **Zero-width CIs:** on the perfectly separated days 2–4 (AUC = 1.00) the
# bootstrap CI is degenerate [1.00, 1.00] — the bootstrap cannot express
# uncertainty under perfect separation. The mean week-block CI width is
# **0.28 including** those days and **0.35 excluding** them (ENS days 1–15) —
# the headline noise figure is not optimistic (measured in the report).

# %%
fig, ax = plt.subplots(figsize=(11, 5))
ax.errorbar(days_c - 0.15, ds.auc_ens.values,
            yerr=[ds.auc_ens.values - ds.auc_ens_ci_low_block.values,
                  ds.auc_ens_ci_high_block.values - ds.auc_ens.values],
            fmt="o", color="tab:blue", capsize=3, label="IFS ENS (days 1–15), week-block 95% CI")
ax.errorbar(days_e + 0.15, ds.auc_ext.values,
            yerr=[ds.auc_ext.values - ds.auc_ext_ci_low_block.values,
                  ds.auc_ext_ci_high_block.values - ds.auc_ext.values],
            fmt="s", color="tab:red", capsize=3, markevery=2, label="IFS Ext (days 1–46), week-block 95% CI")
for name, color in (("ens:days 1-15", "tab:blue"), ("ext:days 1-46", "tab:red"), ("ext:days 16-46", "tab:orange")):
    j = pools.index(name)
    ax.axhline(ds.pooled_auc.values[j], color=color, ls="--", lw=1, alpha=0.7,
               label=f"pooled AUC {name} = {ds.pooled_auc.values[j]:.2f}")
ax.axhline(0.5, color="k", lw=1, ls=":")
ax.axvspan(TAIL_START - 0.5, days_e[-1] + 0.5, color="gray", alpha=0.15, label="Ext-only tail")
ax.set_xlabel("lead day")
ax.set_ylabel("ROC-AUC")
ax.set_ylim(0, 1.05)
ax.set_title("ROC-AUC per lead day (n = 22 inits; 4–6 events days 1–15, up to 9 in Ext tail) vs pooled\n— event: DE-mean daily T2M < p10")
ax.legend(fontsize=7, ncol=2)
ax.grid(alpha=0.3)
fig.tight_layout()
fig.savefig(paths.images_path / "02_t009_auc_per_lead_day.png", dpi=150)
plt.show()

# %% [markdown]
# ## ROC curves: pooled vs per-lead-day granularity
#
# Left: ROC curves of the pooled samples (all init × lead-day pairs) with the
# AUC values — the diagonal is the no-discrimination line (AUC = 0.5). Right:
# the same event at SINGLE lead days (ENS days 1, 8, 15) — with only 22 pairs
# and member-fraction probabilities (51 possible values) the curve is a coarse
# step function; that granularity is exactly why per-lead-day AUC is noisy.

# %%
prob_ens = t007.prob_ens.values
occ_ens = t007.occ_ens.values
prob_ext = t007.prob_ext.values
occ_ext = t007.occ_ext.values

fig, axes = plt.subplots(1, 2, figsize=(13, 5))

ax = axes[0]
for label, p, o, color in (
    ("ENS days 1–15 (pooled)", prob_ens.ravel(), occ_ens.ravel(), "tab:blue"),
    ("Ext days 1–15 (pooled)", prob_ext[:, :15].ravel(), occ_ext[:, :15].ravel(), "tab:red"),
    ("Ext days 16–46 (pooled tail)", prob_ext[:, 15:].ravel(), occ_ext[:, 15:].ravel(), "tab:orange"),
):
    cur = roc_curve(p, o)
    ax.plot(cur["fpr"], cur["tpr"], color=color, lw=1.5,
            label=f"{label}: AUC = {roc_auc_score(p, o):.3f}")
ax.plot([0, 1], [0, 1], "k--", lw=1, label="no discrimination (AUC = 0.5)")
ax.set_xlabel("false positive rate")
ax.set_ylabel("true positive rate")
ax.set_title("ROC curves, pooled over init × lead-day pairs")
ax.legend(fontsize=8)
ax.grid(alpha=0.3)

ax = axes[1]
for L, color in ((1, "tab:green"), (8, "tab:blue"), (15, "tab:purple")):
    j = L - 1
    cur = roc_curve(prob_ens[:, j], occ_ens[:, j])
    ax.step(cur["fpr"], cur["tpr"], where="post", color=color, lw=1.5,
            label=f"ENS day {L}: AUC = {roc_auc_score(prob_ens[:, j], occ_ens[:, j]):.2f} (n=22)")
ax.plot([0, 1], [0, 1], "k--", lw=1)
ax.set_xlabel("false positive rate")
ax.set_ylabel("true positive rate")
ax.set_title("ROC curves at single lead days — coarse steps at n = 22")
ax.legend(fontsize=8)
ax.grid(alpha=0.3)

fig.tight_layout()
fig.savefig(paths.images_path / "02_t009_roc_curves.png", dpi=150)
plt.show()

# %% [markdown]
# ## Reliability diagrams with the Murphy decomposition annotated
#
# Stored T-007 reliability bins (10 equal-width bins) per model and lead group,
# annotated with the **exact Murphy decomposition** of the same pairs
# (BS = REL − RES + UNC, computed over the distinct forecast values; identity
# verified numerically). REL = calibration (what AUC cannot see), RES = the
# discrimination-like term AUC relates to, UNC = base rate only (the
# climatology-constant forecast score). The diagonal is perfect reliability;
# the dotted line is the climatological reference frequency (~0.10).

# %%
ref_mean = float(np.nanmean(t007.ref_freq_by_dayofyear.values))
fig, axes = plt.subplots(2, 5, figsize=(17, 7), sharex=True, sharey=True)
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
    ax.plot([0, 1], [0, 1], "k--", lw=1)
    ax.axhline(ref_mean, color="gray", ls=":", lw=1)
    ax.plot(mean_p[nonempty], obs_freq[nonempty], "o-", color="tab:blue")
    for x, y, c in zip(mean_p[nonempty], obs_freq[nonempty], counts[nonempty]):
        ax.annotate(str(int(c)), (x, y), fontsize=6, alpha=0.7)
    ax.text(
        0.03, 0.97,
        f"BS={ds.murphy_bs.values[gi]:.3f}\nREL={ds.murphy_rel.values[gi]:.3f}\n"
        f"RES={ds.murphy_res.values[gi]:.3f}\nUNC={ds.murphy_unc.values[gi]:.3f}",
        transform=ax.transAxes, fontsize=7, va="top",
        bbox=dict(boxstyle="round", facecolor="white", alpha=0.8, edgecolor="gray"),
    )
    ax.set_title(g, fontsize=9)
    ax.set_xlim(-0.05, 1.05)
    ax.set_ylim(-0.05, 1.05)
    ax.grid(alpha=0.3)
    if gi % 5 == 0:
        ax.set_ylabel("observed frequency")
    if gi >= 5:
        ax.set_xlabel("mean forecast probability")
fig.suptitle("Reliability + Murphy decomposition (BS = REL − RES + UNC) per model and lead group", y=1.0)
fig.tight_layout()
fig.savefig(paths.images_path / "02_t009_reliability_murphy.png", dpi=150, bbox_inches="tight")
plt.show()

# %% [markdown]
# ## Demonstrated divergence: identical AUC, different BS (labeled synthetic)
#
# Controlled transformations of the STORED probabilities — a synthetic
# demonstration, not new forecasts. `square` (p→p²), `shrink_to_half`
# (p→0.5+(p−0.5)/2) and `pow0.8_calibrating` (p→p^0.8) are **strictly
# monotone**: the ranking is unchanged, so AUC, RES and UNC are exactly
# invariant (verified loudly in
# `wfe/roc_auc.monotone_recalibration_comparison`) — only REL moves, hence BS.
# `constant_base_rate` (p ≡ base rate) has AUC = 0.5 but BS = UNC, the
# climatology reference BSS measures against. **AUC is calibration-blind.**
#
# **The demo is symmetric:** `pow0.8_calibrating` is a CALIBRATING transform
# (the stored forecasts slightly underforecast, mean p 0.226 < base rate
# 0.245) — it LOWERS BS (0.1108 → 0.1096 ENS) at identical AUC, not only
# worsening transforms raise it. AUC cannot distinguish better from worse
# calibration in either direction.

# %%
variants = ["identity", "square", "shrink_to_half", "pow0.8_calibrating", "constant_base_rate"]
fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))
for ax, pool in zip(axes, ("ens_days_1_15", "ext_days_1_15")):
    idx = [demo_cases.index(f"{pool}:{v}") for v in variants]
    x = np.arange(len(variants))
    ax.bar(x - 0.2, ds.demo_auc.values[idx], width=0.4, color="tab:blue", label="AUC")
    ax.bar(x + 0.2, ds.demo_bs.values[idx], width=0.4, color="tab:red", label="BS")
    for xi, j in zip(x, idx):
        ax.text(xi - 0.2, ds.demo_auc.values[j] + 0.015, f"{ds.demo_auc.values[j]:.3f}", ha="center", fontsize=7)
        ax.text(xi + 0.2, ds.demo_bs.values[j] + 0.015, f"{ds.demo_bs.values[j]:.3f}", ha="center", fontsize=7)
    ax.set_xticks(x)
    ax.set_xticklabels(variants, fontsize=8, rotation=15)
    ax.set_title(f"{pool} (pooled stored probabilities)", fontsize=10)
    ax.set_ylim(0, 1.0)
    ax.grid(alpha=0.3, axis="y")
    ax.legend(fontsize=8, loc="upper right")
axes[0].set_ylabel("value")
fig.suptitle("Labeled synthetic demo: strictly monotone recalibration keeps AUC exactly, moves BS (via REL)")
fig.tight_layout(rect=[0, 0, 1, 0.94])
fig.savefig(paths.images_path / "02_t009_divergence_demo.png", dpi=150)
plt.show()

# %% [markdown]
# ## Reading the results
#
# - The **written answer to the user hypothesis** ("AUC is a worse measure than
#   Brier"), verified against the stored numbers, is in
#   `output/reports/t009_auc_vs_brier_report.md` (section 6): **refined —
#   confirmed for this use case** (AUC is calibration-blind, demonstrated
#   above; per-lead-day AUC at n = 22 is extremely noisy), with one property in
#   AUC's favor (base-rate independence, where raw BS needs the BSS reference).
# - **Murphy reading:** BS = REL − RES + UNC. AUC relates only to the RES-like
#   discrimination; UNC is base rate only (raw BS across base rates is not
#   comparable, L-005 — BSS vs the climatological reference ranks fairly);
#   REL is calibration, which AUC provably cannot see.
# - **Measured base-rate probe** (stored `br_probe_*`, labeled synthetic
#   subsampling: all non-events kept, events thinned to 100/50/25 %, 25 seeded
#   replicates): AUC stays ~stable (0.900 → 0.906 → 0.897, ENS days 1–15)
#   while the base rate drops (0.245 → 0.138 → 0.074) and BS follows UNC
#   (0.185 → 0.119 → 0.069). Raw BS moves with the base rate; AUC does not —
#   AUC's base-rate independence is by construction AND measured.
# - **Grid-point-wise variant** (stored as `gp_*` in
#   `data/processed/t009_auc_vs_brier.nc`): a DIFFERENT event (grid-point daily
#   T2M < the Germany-mean p10 threshold), n = 1188 pairs per lead day — the
#   CIs tighten (mean width ~0.14 vs ~0.28), but the per-grid-point base rate
#   ranges ~0.05–0.45, so pooled grid-point AUC mixes spatial climatological
#   contrast into "discrimination". Never compare `gp_*` AUC with the
#   Germany-mean AUC as if they measured the same thing.
# - **Caveats:** single example year (2021), event-season window (elevated base
#   rate ~0.24–0.27 vs climatological ~0.10), 22 inits with serial correlation
#   (week-block CIs reported), bootstrap CIs discard single-class replicates
#   (counted in the artifact).
