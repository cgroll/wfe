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
# # T-006: IFS ENS vs IFS Extended Range — paired RMSE on Germany-mean daily T2M
#
# This notebook shows the results of the DVC stage `t006_ens_vs_ext_rmse`
# (`pipeline/01_t006_ens_vs_ext_rmse.py`), which answers the user question
# (2026-12-23): **does IFS Extended Range (Ext) deviate from IFS ENS?** — with
# PAIRED RMSE per lead day on identical init/valid-time samples, from the three
# **local, read-only** holdings (no downloads):
#
# - `ifs_ens_de/` — IFS ENS DE, 2081 daily inits 2020-10-15..2026-06-26,
#   instantaneous t2m (3-hourly to 144 h, then 6-hourly), 35x37 grid;
# - `ifs_ext_de/` — IFS Extended Range DE, 1232 inits 2022-03-07..2026-06-26,
#   native S2S 24 h mean t2m at leads 24..1104 h = lead days 1..46, 6x7 grid;
# - `era5_de_6h.nc` — ERA5 DE truth, 6-hourly 2018-10..2026-07, 35x37 grid.
#
# **Conventions** (pinned by `tests/test_forecast_eval.py` and verified in the
# grid checks BEFORE any metric, `output/reports/t006_grid_checks.md`):
#
# - **Lead day L** = the L-th 24 h period after a 00 UTC init = UTC day
#   `init + (L-1)`. Ext native lead `24*L` h is the 24 h mean ending at
#   `init + 24*L` h (verified empirically against ERA5: clear RMSE minimum at
#   this alignment vs the ±1 day alternatives). ENS lead day L = mean of the
#   four synoptic steps {00,06,12,18} UTC of that day; days 1..15 are fully
#   covered (day 16 would need lead 366 h, which does not exist).
# - **Germany mean**: area-weighted spatial mean with the T-005
#   **full-grid-equivalent cell-area weights** (L-006 rule) on each dataset's
#   own native grid; the different grids (35x37 vs 6x7) are compared as
#   Germany-mean SERIES, with the residual representativity quantified
#   explicitly (ERA5 on both grids + an identical-grid sensitivity where BOTH
#   models are aggregated on the same 6x7 Ext points).
# - **Paired comparison**: both models vs the same ERA5 truth on identical
#   (init, valid-day) samples; the Ext − ENS difference per lead day gets a
#   paired bootstrap 95% CI over inits (iid + calendar-month blocks).
#
# **L-005 rule:** every number in this notebook is generated at execution time
# from the STORED artifacts (`data/processed/t006_*.nc`, re-opened below) — no
# hardcoded numbers, so re-runs cannot go stale. The full written report with
# all tables is `output/reports/t006_ens_vs_ext_report.md`.

# %%
import json

import numpy as np
import xarray as xr
import matplotlib.pyplot as plt

from wfe.paths import ProjPaths

paths = ProjPaths()
m = xr.open_dataset(paths.t006_paired_rmse_nc)
s = xr.open_dataset(paths.t006_germany_mean_series_nc)
with open(paths.t006_grid_report_md.with_suffix(".json")) as f:
    grid_report = json.load(f)

ld = m["lead_day"].values
i15 = np.flatnonzero(ld <= 15)
days15 = ld[i15]


def curve(name):
    return m[name].values.astype("float64")


rmse_ens = curve("rmse_ens_mean")[i15]
rmse_ext = curve("rmse_ext_mean")[i15]
diff = curve("diff_ext_minus_ens")[i15]
lo_b = curve("diff_ci_low_block")[i15]
hi_b = curve("diff_ci_high_block")[i15]
lo_i = curve("diff_ci_low_iid")[i15]
hi_i = curve("diff_ci_high_iid")[i15]
n_paired = curve("n_paired")[i15]
sg_diff = curve("diff_samegrid")[i15]
sg_lo = curve("diff_samegrid_ci_low_block")[i15]
sg_hi = curve("diff_samegrid_ci_high_block")[i15]
sg_ens = curve("rmse_ens_mean_coarse")[i15]
sg_ext = curve("rmse_ext_mean_coarse")[i15]
ext146 = curve("rmse_ext_mean_1_46")
ext_c146 = curve("rmse_ext_mean_coarse_1_46")
n146 = curve("n_ext_1_46")
ens146 = curve("rmse_ens_mean_1_15")
va_ens = curve("valueadd_ens_ctrl_minus_mean")[i15]
va_ext = curve("valueadd_ext_ctrl_minus_mean")
va_ext_lo = curve("valueadd_ext_ci_low_block")
va_ext_hi = curve("valueadd_ext_ci_high_block")
rmse_ens_ctrl = curve("rmse_ens_ctrl")[i15]
rmse_ext_ctrl = curve("rmse_ext_ctrl")

n_inits = int(s.attrs["n_common_inits"])
init_range = str(s.attrs["common_init_range"])
rp_bias = float(m["repr_truth_coarse_minus_fine_bias"].values)
rp_rmse = float(m["repr_truth_coarse_minus_fine_rmse"].values)
rp_corr = float(m["repr_truth_coarse_minus_fine_corr"].values)

print(f"sample: {n_inits} common inits {init_range}; grid checks: "
      f"{sum(1 for c in grid_report['checks'] if c['status'] == 'pass')} pass, "
      f"{sum(1 for c in grid_report['checks'] if c['status'] == 'warn')} warn, "
      f"{sum(1 for c in grid_report['checks'] if c['status'] == 'fail')} fail")

# %% [markdown]
# ## 1. Paired RMSE curves, days 1–15 (both models vs the same truth)
#
# Solid lines: headline evaluation — each model's native Germany-mean series
# against the SAME fine-grid (35x37) ERA5 truth. Dashed lines: identical-grid
# sensitivity — BOTH models aggregated on the same 6x7 Ext points against the
# coarse-grid truth. This removes grid representativity; the remaining Δ is a
# model/product difference that still bundles temporal sampling, ensemble size
# and configuration (quantified in section 6 below — do not read it as pure
# model physics).

# %%
fig, ax = plt.subplots(figsize=(9, 5))
ax.plot(days15, rmse_ens, "o-", color="tab:blue", label=f"IFS ENS mean (35x37) vs fine truth")
ax.plot(days15, rmse_ext, "s-", color="tab:red", label=f"IFS Ext mean (6x7) vs fine truth")
ax.plot(days15, sg_ens, "o--", color="tab:blue", alpha=0.55, label="IFS ENS mean on 6x7 points vs coarse truth")
ax.plot(days15, sg_ext, "s--", color="tab:red", alpha=0.55, label="IFS Ext mean (6x7) vs coarse truth")
ax.set_xlabel("lead day (UTC day init + L − 1)")
ax.set_ylabel("RMSE of Germany-mean daily T2M [K]")
ax.set_title(f"Paired RMSE per lead day, days 1–15 — {n_inits} common inits {init_range}")
ax.legend(fontsize=8)
ax.grid(alpha=0.3)
fig.savefig(paths.images_path / "02_t006_rmse_curves_paired.png", dpi=150, bbox_inches="tight")
plt.show()

# ```{figure} ../../output/images/02_t006_rmse_curves_paired.png
# Paired RMSE per lead day (days 1–15). Solid: headline (native grids, same fine truth).
# Dashed: identical-grid sensitivity (both on the 6x7 Ext points vs coarse truth).
# ```

# %% [markdown]
# ## 2. The Ext − ENS difference with paired uncertainty
#
# Δ = RMSE(Ext) − RMSE(ENS) per lead day; positive = Ext worse. Bands: paired
# bootstrap 95% CI over inits — dark = calendar-month blocks (the honest
# variant at long leads, since consecutive inits share valid times), light =
# iid. Bottom panel: the identical-grid sensitivity Δ — grid representativity
# removed, but temporal sampling, ensemble size and configuration still
# bundled (a model/product difference, not pure model physics; see section 6).

# %%
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 7), sharex=True)
ax1.fill_between(days15, lo_i, hi_i, color="tab:gray", alpha=0.25, label="95% CI (iid bootstrap)")
ax1.fill_between(days15, lo_b, hi_b, color="tab:orange", alpha=0.45, label="95% CI (month-block bootstrap)")
ax1.plot(days15, diff, "o-", color="black", label="Δ Ext − ENS (headline)")
ax1.axhline(0, color="gray", lw=0.8)
ax1.set_ylabel("Δ RMSE [K]")
ax1.set_title("Ext − ENS RMSE difference per lead day (paired samples)")
ax1.legend(fontsize=8)
ax1.grid(alpha=0.3)

ax2.fill_between(days15, sg_lo, sg_hi, color="tab:orange", alpha=0.45, label="95% CI (month-block)")
ax2.plot(days15, sg_diff, "o-", color="black", label="Δ same-grid (both on 6x7 points vs coarse truth)")
ax2.axhline(0, color="gray", lw=0.8)
ax2.set_xlabel("lead day")
ax2.set_ylabel("Δ RMSE [K]")
ax2.set_title("Identical-grid sensitivity: model/product difference (grid representativity removed)")
ax2.legend(fontsize=8)
ax2.grid(alpha=0.3)
fig.savefig(paths.images_path / "02_t006_diff_ext_minus_ens.png", dpi=150, bbox_inches="tight")
plt.show()

# ```{figure} ../../output/images/02_t006_diff_ext_minus_ens.png
# Ext − ENS RMSE difference with paired bootstrap 95% CIs (top: headline;
# bottom: identical-grid sensitivity — model/product difference with grid
# representativity removed; temporal sampling, ensemble size and configuration
# still bundled).
# ```

# %% [markdown]
# ## 3. Days 16–46: Ext-only skill curve (NO ENS counterpart)
#
# Beyond day 15 the ENS holding does not run (leads end at 360 h) — there is
# **no ENS comparison** here. The shaded region marks the Ext-only range; the
# thin line shows the paired sample count n per lead day (it drops for the
# latest inits because the ERA5 record ends 2026-07-31).

# %%
fig, ax = plt.subplots(figsize=(9, 5))
ax.axvspan(15.5, 46.5, color="tab:gray", alpha=0.15)
ax.set_ylim(0, 3.45)
ax.text(31, 3.28, "days 16–46: Ext only — no ENS counterpart",
        ha="center", fontsize=9, color="dimgray")
ax.plot(ld, ext146, "s-", color="tab:red", ms=3, label="IFS Ext mean vs fine truth")
ax.plot(ld, ext_c146, "s--", color="tab:red", alpha=0.5, ms=3, label="IFS Ext mean vs coarse truth")
ax.plot(days15, ens146[i15], "o-", color="tab:blue", ms=3, label="IFS ENS mean vs fine truth (days 1–15)")
ax.set_xlabel("lead day")
ax.set_ylabel("RMSE of Germany-mean daily T2M [K]")
ax.set_title("Ext-only skill curve, lead days 1–46")
ax2 = ax.twinx()
ax2.plot(ld, n146, ":", color="dimgray", lw=1, label="n samples")
ax2.set_ylabel("paired samples n", color="dimgray")
ax2.tick_params(axis="y", colors="dimgray")
ax2.set_ylim(0, max(n146) * 1.15)
h1, l1 = ax.get_legend_handles_labels()
h2, l2 = ax2.get_legend_handles_labels()
ax.legend(h1 + h2, l1 + l2, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.10), ncol=2)
ax.grid(alpha=0.3)
fig.savefig(paths.images_path / "02_t006_ext_only_1_46.png", dpi=150, bbox_inches="tight")
plt.show()

# ```{figure} ../../output/images/02_t006_ext_only_1_46.png
# Ext-only RMSE curve days 1–46 (shaded: no ENS counterpart beyond day 15);
# thin dotted line: paired sample count n per lead day.
# ```

# %% [markdown]
# ## 4. Extra: control vs ensemble mean (what does the ensemble mean add?)
#
# Value-add = RMSE(control) − RMSE(mean); positive = the ensemble mean is
# better. Left: RMSE curves of mean vs control for both models. Right: the
# value-add per lead day (Ext with its month-block 95% CI).

# %%
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.5))
ax1.plot(days15, rmse_ens, "o-", color="tab:blue", label="ENS mean")
ax1.plot(days15, rmse_ens_ctrl, "o--", color="tab:blue", alpha=0.6, label="ENS control")
ax1.plot(days15, rmse_ext[i15], "s-", color="tab:red", label="Ext mean")
ax1.plot(days15, rmse_ext_ctrl[i15], "s--", color="tab:red", alpha=0.6, label="Ext control")
ax1.set_xlabel("lead day")
ax1.set_ylabel("RMSE [K]")
ax1.set_title("Mean vs control RMSE (days 1–15)")
ax1.legend(fontsize=8)
ax1.grid(alpha=0.3)

ax2.fill_between(ld, va_ext_lo, va_ext_hi, color="tab:red", alpha=0.25, label="Ext 95% CI (month-block)")
ax2.plot(days15, va_ens, "o-", color="tab:blue", label="ENS value-add (days 1–15)")
ax2.plot(ld, va_ext, "s-", color="tab:red", ms=3, label="Ext value-add (days 1–46)")
ax2.axhline(0, color="gray", lw=0.8)
ax2.set_xlabel("lead day")
ax2.set_ylabel("RMSE(control) − RMSE(mean) [K]")
ax2.set_title("Ensemble value-add per lead day")
ax2.legend(fontsize=8)
ax2.grid(alpha=0.3)
fig.savefig(paths.images_path / "02_t006_control_vs_mean.png", dpi=150, bbox_inches="tight")
plt.show()

# ```{figure} ../../output/images/02_t006_control_vs_mean.png
# Control vs ensemble mean: RMSE curves (left) and value-add per lead day
# (right; positive = the ensemble mean is better).
# ```

# %% [markdown]
# ## 5. Grid representativity: the two "Germany means" are not the same quantity
#
# The Ext grid (6x7, 1.5°) is an exact subset of the ENS/ERA5 grid (35x37,
# 0.25°), but the area-weighted Germany mean over the coarse points differs
# from the fine-grid mean. The plot shows the daily difference
# (ERA5 coarse − fine) over the valid days of the paired sample — this residual
# is what inflates the Ext-vs-fine-truth RMSE at short leads (section 2) and
# partly cancels the small same-grid model difference at days 2–15.

# %%
trend_fine = s["truth_fine_daily"]
trend_coarse = s["truth_coarse_daily"]
t = s["time"].values
# valid days of the paired days-1..15 sample
inits = s["init"].values
valid_days = np.unique(
    np.array([np.datetime64(str(init)[:10]) + np.timedelta64(L - 1, "D") for init in inits for L in range(1, 16)])
)
t_index = {str(d)[:10]: i for i, d in enumerate(t)}
sel = [t_index[str(d)[:10]] for d in valid_days if str(d)[:10] in t_index]
d_diff = trend_coarse.values[sel] - trend_fine.values[sel]
t_sel = t[sel]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4), gridspec_kw={"width_ratios": [2.2, 1]})
ax1.plot(t_sel, d_diff, ".", ms=2, color="tab:purple")
ax1.axhline(rp_bias, color="black", lw=1, ls="--", label=f"bias {rp_bias:+.3f} K")
ax1.set_ylabel("ERA5 coarse (6x7) − fine (35x37) Germany mean [K]")
ax1.set_title("Daily representativity residual over the paired valid days")
ax1.legend(fontsize=8)
ax1.grid(alpha=0.3)
ax2.hist(d_diff, bins=40, color="tab:purple", alpha=0.8)
ax2.axvline(rp_bias, color="black", lw=1, ls="--")
ax2.set_xlabel("coarse − fine [K]")
ax2.set_title(f"RMSE {rp_rmse:.3f} K, corr {rp_corr:.4f}")
ax2.grid(alpha=0.3)
fig.savefig(paths.images_path / "02_t006_representativity.png", dpi=150, bbox_inches="tight")
plt.show()

# ```{figure} ../../output/images/02_t006_representativity.png
# Grid representativity residual: ERA5 Germany mean on the coarse 6x7 Ext
# points minus the fine 35x37 grid, over the paired valid days.
# ```

# %% [markdown]
# ## 6. Key numbers (generated from the stored artifacts)

# %%
d1 = int(np.flatnonzero(days15 == 1)[0])
d15 = int(np.flatnonzero(days15 == 15)[0])
sig = [int(d) for d, l, h in zip(days15, lo_b, hi_b) if l > 0 or h < 0]
sg_sig = [int(d) for d, l, h in zip(days15, sg_lo, sg_hi) if l > 0 or h < 0]
print(f"Headline day 1:  RMSE ENS {rmse_ens[d1]:.3f} K vs Ext {rmse_ext[d1]:.3f} K "
      f"-> Δ {diff[d1]:+.3f} K, block CI [{lo_b[d1]:+.3f}, {hi_b[d1]:+.3f}]")
print(f"Headline day 15: RMSE ENS {rmse_ens[d15]:.3f} K vs Ext {rmse_ext[d15]:.3f} K "
      f"-> Δ {diff[d15]:+.3f} K, block CI [{lo_b[d15]:+.3f}, {hi_b[d15]:+.3f}]")
print(f"Headline block-CI excludes zero on days: {sig}")
print(f"Same-grid mean Δ {np.nanmean(sg_diff):+.3f} K, block-CI excludes zero on days: {sg_sig}")
print(f"Ext-only: day 16 {ext146[np.flatnonzero(ld == 16)[0]]:.3f} K, "
      f"day 30 {ext146[np.flatnonzero(ld == 30)[0]]:.3f} K, "
      f"day 46 {ext146[np.flatnonzero(ld == 46)[0]]:.3f} K (n={int(n146[np.flatnonzero(ld == 46)[0]])})")
print(f"Value-add at day 15: ENS {va_ens[d15]:+.3f} K, Ext {va_ext[d15]:+.3f} K")
print(f"Representativity (ERA5 coarse − fine): bias {rp_bias:+.3f} K, RMSE {rp_rmse:.3f} K, corr {rp_corr:.4f}")
rp8 = float(m["repr_8step_minus_4step_mean_abs"].values)
print(f"Same-grid residual bundles ( NOT pure model physics): temporal sampling — stored 8-step-vs-4-step ENS "
      f"sensitivity mean |Δ| {rp8:.3f} K (larger than the {np.nanmean(sg_diff):+.3f} K same-grid residual); "
      f"ensemble size 51 vs 101 members (confounded with period, report section 6); model configuration")

# %% [markdown]
# **Reading (verified against the stored numbers above):** at day 1 the Ext
# Germany-mean is significantly worse than the ENS mean in the headline
# evaluation, but most of that gap is grid representativity (the coarse 6x7
# mean vs the fine truth) — on identical grids the Ext mean is only slightly
# and consistently worse (≈ +0.04 K, significant on most days). That same-grid
# residual is a **model/product difference, not pure model physics**: temporal
# sampling (the stored 8-step-vs-4-step ENS sensitivity alone is LARGER than
# the same-grid residual — exact value in the key numbers above), ensemble size
# (51 vs 101 members, confounded with period) and configuration are still
# bundled — see the key numbers above and report section 6. Days 2–15 show no significant
# headline difference (day 15 is marginally significant, Ext better). Beyond
# day 15 there is no ENS counterpart; the Ext-only RMSE grows to ≈ 3 K and
# flattens from ~day 25 on. The ensemble mean beats the control increasingly
# with lead time (up to ≈ +1 K at day 15), while at the shortest leads the
# control is marginally better. Full tables and limitations:
# `output/reports/t006_ens_vs_ext_report.md`.
