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
# # T-005: p10 of the Germany-mean daily T2M — threshold, below-p10 analysis, example year
#
# This notebook shows the results of the DVC stage `t005_germany_mean_analysis`
# (`pipeline/01_t005_germany_mean_analysis.py`), which answers three questions
# from the two **local, read-only** holdings (no downloads):
#
# 1. **What is p10 of the Germany-mean daily T2M?** — the p10 climatology per
#    canonical day-of-year of the *spatially aggregated* Germany mean
#    (area-weighted spatial mean with **full-grid-equivalent cell-area
#    weights**, review F1 → daily means 00–24 UTC), reference window
#    **1991–2020** (WMO, same as T-004). A different quantity than T-004's
#    grid-point-wise p10.
# 2. **When does real data fall below it?** — below-p10 analysis 1979–2022
#    (WB2 record) and 2018–2026 (ERA5-DE, harmonized on the common domain):
#    seasonality (the "only in winter?" hypothesis tested explicitly),
#    per-year counts, longest spells.
# 3. **Which example year for the Brier use case T-007?** — evidence table
#    2018–2022 and the data-driven recommendation.
#
# Data: `wb2_t2m_de_6h.nc` (WB2 ERA5, 1979–2022, 6×9 grid, 3–15 E / 48–55.5 N,
# K) and `era5_de_6h.nc` (ERA5, 2018-10–2026-07, 35×37 grid, 6–15 E /
# 47–55.5 N, degC → K). Grid/input checks ran **before** any metric
# (`output/reports/t005_grid_checks.md`), including the L-001 float-noise
# finding on the WB2 coordinates and its explicit de-noising. The two
# holdings cover **different domains** — cross-source numbers are therefore
# only compared on the **common domain 6–15 E, 48–55.5 N** (section 4).
#
# **L-005 / review F3:** every number in this notebook is generated at
# execution time from the stored artifacts (`data/processed/t005_*.nc`,
# re-opened below) — no hardcoded numbers in the text, so re-runs cannot go
# stale. The written report with all numbers is
# `output/reports/t005_p10_germany_mean_report.md`.

# %%
import numpy as np
import xarray as xr
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

from wfe.paths import ProjPaths
from wfe.germany_mean import lookup_dayofyear_thresholds

paths = ProjPaths()
series = xr.open_dataset(paths.t005_germany_mean_daily_nc)
clim = xr.open_dataset(paths.t005_p10_climatology_nc)
ana = xr.open_dataset(paths.t005_below_p10_nc)

q = clim["p10_native_1991_2020"]          # headline p10, native domain, 1991-2020
q_common = clim["p10_common_1991_2020"]   # common-domain variant
mean_clim = clim["mean_native_1991_2020"]

wb2_daily = series["wb2_native_daily"]    # native-domain daily series (WB2 box)
t_wb2 = series["time_wb2"].values
wb2_common = series["wb2_common_daily"]
era_native = series["era5de_native_daily"]
era_common = series["era5de_common_daily"]
t_era = series["time_era5de"].values

k2c = lambda k: k - 273.15  # noqa: E731
c2k = lambda c: c + 273.15  # noqa: E731

# ---- key quantities, all derived from the stored artifacts ------------------
q_jan15 = float(q.sel(dayofyear=15).item())
q_jul15 = float(q.sel(dayofyear=196).item())
py = ana["below_per_year_native"]
years = ana["year_native"].values
counts = py.values
total_below = int(counts.sum())
total_days = int(ana["total_per_year_native"].sum())
n_below_in_win = int(ana.attrs["n_below_in_window_1991_2020"])
n_days_in_win = int(ana.attrs["n_days_in_window_1991_2020"])
season_names = str(ana.attrs["season_names"]).split(",")
ps_below = ana["below_per_season_native"].values
ps_total = ana["total_per_season_native"].values
sp_start = ana["spell_start_native"].values
sp_end = ana["spell_end_native"].values
sp_len = ana["spell_length_days_native"].values
n_spells_total = int(sp_len.size)

# below-p10 mask of the stored native series against the stored p10
thr_all = lookup_dayofyear_thresholds(q, t_wb2)
below_all = wb2_daily.values < thr_all
t_d = t_wb2.astype("datetime64[D]")
years_arr = t_d.astype("datetime64[Y]").astype(int) + 1970
months_arr = (t_d.astype("datetime64[M]").astype(int) % 12) + 1

# data-driven example-year selection (same criteria as the report):
# primary = most below-p10 days in 2018-2022; secondary = most among the rest
cand = {int(y): int(below_all[years_arr == y].sum()) for y in range(2018, 2023)}
primary_year = max(cand, key=cand.get)
secondary_year = max((y for y in cand if y != primary_year), key=cand.get)
sp_years = sp_start.astype("datetime64[Y]").astype(int) + 1970


def year_spell_stats(y):
    idx = np.flatnonzero(sp_years == y)
    if idx.size == 0:
        return 0, "—"
    best = idx[np.argmax(sp_len[idx])]
    return int(idx.size), f"{str(sp_start[best])[:10]}..{str(sp_end[best])[:10]} ({int(sp_len[best])} d)"


prim_n_spells, prim_longest = year_spell_stats(primary_year)
sec_n_spells, sec_longest = year_spell_stats(secondary_year)
mean_at_days = lookup_dayofyear_thresholds(mean_clim, t_wb2)
anom = wb2_daily.values - mean_at_days
prim_anom = float(anom[years_arr == primary_year].mean())
sec_anom = float(anom[years_arr == secondary_year].mean())
feb = (t_d >= np.datetime64(f"{primary_year}-02-01")) & (t_d <= np.datetime64(f"{primary_year}-02-28"))
feb_below = int(below_all[feb].sum())
i_feb_min = int(np.argmin(np.where(feb, wb2_daily.values, np.inf)))
feb_min = float(wb2_daily.values[i_feb_min])
feb_min_date = str(t_d[i_feb_min])[:10]

print(f"p10 (native domain, 1991-2020): Jan 15 = {q_jan15:.2f} K ({k2c(q_jan15):+.2f} degC), "
      f"Jul 15 = {q_jul15:.2f} K ({k2c(q_jul15):+.2f} degC)")
print(f"below-p10 days 1979-2022 (native): {total_below} of {total_days} days "
      f"= {100.0 * total_below / total_days:.1f}% "
      f"(in-window 1991-2020: {n_below_in_win}/{n_days_in_win} = {100.0 * n_below_in_win / n_days_in_win:.4f}%)")
print(f"example-year recommendation T-007 (data-driven): {primary_year} primary "
      f"({cand[primary_year]} below-p10 days), {secondary_year} contrast ({cand[secondary_year]})")

# %% [markdown]
# ## 1. The p10 threshold and its annual cycle
#
# Left: the p10 climatology per day-of-year (native domain, solid;
# common-domain variant, dashed) with the climatological mean (dotted) —
# right axis in °C. Right: the recommended example year (selected below from
# the stored numbers) — observed daily Germany-mean T2M against its
# day-of-year p10 threshold; red markers = below-p10 days.

# %%
fig, axes = plt.subplots(1, 2, figsize=(19, 4.8))

doy = clim["dayofyear"].values
ax = axes[0]
ax.plot(doy, q.values, "-", lw=1.8, color="tab:blue", label="p10 native domain (3–15 E, 48–55.5 N)")
ax.plot(doy, q_common.values, "--", lw=1.4, color="tab:cyan", label="p10 common domain (6–15 E, 48–55.5 N)")
ax.plot(doy, mean_clim.values, ":", lw=1.4, color="tab:gray", label="climatological mean (native)")
ax.set_xlabel("day of year (leap-aligned)")
ax.set_ylabel("T2M [K]")
ax.set_title("p10 climatology of the Germany-mean daily T2M (1991–2020)")
ax.grid(alpha=0.3)
ax.legend(fontsize=8, loc="lower right")
ax.secondary_yaxis("right", functions=(k2c, c2k)).set_ylabel("T2M [°C]")
month_starts = [1, 32, 61, 92, 122, 153, 183, 214, 245, 275, 306, 336]
ax.set_xticks(month_starts)
ax.set_xticklabels(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])

ax = axes[1]
sel = (t_wb2 >= np.datetime64(f"{primary_year}-01-01")) & (t_wb2 <= np.datetime64(f"{primary_year}-12-31"))
tY = t_wb2[sel]
vY = wb2_daily.values[sel]
thrY = lookup_dayofyear_thresholds(q, tY)
belowY = vY < thrY
ax.plot(tY, k2c(vY), "-", lw=1.2, color="tab:blue", label=f"observed daily mean {primary_year}")
ax.plot(tY, k2c(thrY), "-", lw=1.4, color="tab:red", label="p10 threshold (day-of-year)")
ax.plot(tY[belowY], k2c(vY[belowY]), "o", ms=4, color="tab:red", label=f"below p10 ({int(belowY.sum())} days)")
ax.set_ylabel("T2M [°C]")
ax.set_title(f"Example year {primary_year}: daily Germany-mean T2M vs p10 (native domain)")
ax.grid(alpha=0.3)
ax.legend(fontsize=8, loc="lower right")
ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
fig.tight_layout()
fig.savefig(paths.images_path / "02_t005_p10_annual_cycle.png", dpi=150, bbox_inches="tight")
plt.show()

# %% [markdown]
# ```{figure} ../../output/images/02_t005_p10_annual_cycle.png
# :name: fig-02-t005-p10-annual-cycle
# Left: p10 climatology of the Germany-mean daily T2M per day-of-year
# (1991–2020, native domain solid, common-domain variant dashed; right axis
# in °C). Right: the recommended T-007 example year — observed daily means
# against the day-of-year p10 threshold, below-p10 days marked red.
# ```

# %%
print(f"""
The p10 threshold follows the annual cycle: mid-winter values around
**{q_jan15:.1f} K ({k2c(q_jan15):+.1f} °C)** (mid-January), mid-summer around
**{q_jul15:.1f} K ({k2c(q_jul15):+.1f} °C)** (mid-July). 'Below p10' therefore
means different absolute temperatures in different seasons: a summer day below
its p10 can be far warmer than a winter day above its p10. The example year
**{primary_year}** (right panel) was selected from the stored numbers as the
2018–2022 year with the most below-p10 days ({cand[primary_year]}).
""")

# %% [markdown]
# ## 2. Below-p10 days per year and per month
#
# Left: per-year below-p10 day counts 1979–2022 (native domain) against the
# climatological expectation (10% ≈ 37 days/year). Right: month × year
# heatmap — below-p10 days occur in **every** month (the "only in winter?"
# hypothesis is rejected for occurrence); what is winter-concentrated is
# spell *persistence*.

# %%
fig, axes = plt.subplots(1, 2, figsize=(19, 4.8), gridspec_kw={"width_ratios": [1.2, 1]})

ax = axes[0]
ax.bar(years, counts, color="tab:blue", alpha=0.85)
ax.axhline(0.10 * 365.25, color="tab:red", ls="--", lw=1.4, label="climatological expectation (10% ≈ 37 d)")
ax.set_xlabel("year")
ax.set_ylabel("below-p10 days per year")
ax.set_title("Below-p10 days per year, 1979–2022 (native domain)")
ax.grid(alpha=0.3, axis="y")
ax.legend(fontsize=8)

ax = axes[1]
heat = np.zeros((12, years.size))
for i, y in enumerate(years):
    for m in range(1, 13):
        heat[m - 1, i] = int((below_all & (years_arr == y) & (months_arr == m)).sum())
im = ax.imshow(heat, aspect="auto", origin="lower", cmap="viridis",
               extent=[years[0] - 0.5, years[-1] + 0.5, 0.5, 12.5])
ax.set_yticks(np.arange(1, 13))
ax.set_yticklabels(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
ax.set_xlabel("year")
ax.set_title("Below-p10 days per month × year (native domain)")
fig.colorbar(im, ax=ax, label="below-p10 days")
fig.tight_layout()
fig.savefig(paths.images_path / "02_t005_below_p10_per_year.png", dpi=150, bbox_inches="tight")
plt.show()

# %% [markdown]
# ```{figure} ../../output/images/02_t005_below_p10_per_year.png
# :name: fig-02-t005-below-p10-per-year
# Left: below-p10 days per year 1979–2022 vs the climatological expectation.
# Right: month × year heatmap — exceedances occur year-round (hypothesis
# "only in winter" rejected for occurrence); long spells cluster in the cold
# season (report, section 4.3).
# ```

# %%
season_rows = " | ".join(
    f"{s} {100.0 * ps_below[i] / total_below:.1f}%" for i, s in enumerate(season_names)
)
pm_below = ana["below_per_month_native"].values
print(f"""
Total **{total_below} of {total_days} days ({100.0 * total_below / total_days:.1f}%)** fall below their
day-of-year p10; in-window 1991–2020 exactly **{n_below_in_win}/{n_days_in_win} =
{100.0 * n_below_in_win / n_days_in_win:.4f}%** (≈10% by construction). Season shares of all below-p10
days: {season_rows} — summer (JJA) holds the largest share, so the "only in winter?" hypothesis is
**rejected** for occurrence: every month contributes ({int(pm_below.min())}–{int(pm_below.max())}
below-p10 days per month over 44 years). The overall rate above 10% is a real climate signal (cold
early-record years vs the 1991–2020 window), not a defect. All {n_spells_total} below-p10 spells are
stored in `t005_below_p10_analysis.nc`; the longest are listed in the report (section 4.3).
""")

# %% [markdown]
# ## 3. Example cold spells in the recommended year
#
# Daily Germany-mean T2M January–June of the primary example year against
# the p10 threshold; red markers = below-p10 days, gray spans = the stored
# below-p10 spells of that year.

# %%
fig, ax = plt.subplots(figsize=(19, 4.8))
sel = (t_wb2 >= np.datetime64(f"{primary_year}-01-01")) & (t_wb2 <= np.datetime64(f"{primary_year}-06-30"))
tY = t_wb2[sel]
vY = wb2_daily.values[sel]
thrY = lookup_dayofyear_thresholds(q, tY)
belowY = vY < thrY
for i in np.flatnonzero(sp_years == primary_year):
    s, e = np.datetime64(str(sp_start[i])[:10]), np.datetime64(str(sp_end[i])[:10])
    if e < np.datetime64(f"{primary_year}-01-01") or s > np.datetime64(f"{primary_year}-06-30"):
        continue  # only spells inside the plotted Jan-Jun window
    ax.axvspan(s, e + np.timedelta64(1, "D"), color="tab:gray", alpha=0.25, lw=0)
ax.plot(tY, k2c(vY), "-", lw=1.3, color="tab:blue", label=f"observed daily mean {primary_year}")
ax.plot(tY, k2c(thrY), "-", lw=1.4, color="tab:red", label="p10 threshold (day-of-year)")
ax.plot(tY[belowY], k2c(vY[belowY]), "o", ms=5, color="tab:red", label=f"below p10 ({int(belowY.sum())} days Jan–Jun)")
febY = (tY >= np.datetime64(f"{primary_year}-02-01")) & (tY <= np.datetime64(f"{primary_year}-02-28"))
i_min = int(np.argmin(np.where(febY, vY, np.inf)))
ax.annotate(f"min {k2c(float(vY[i_min])):.2f} °C on {str(tY[i_min])[:10]}",
            xy=(tY[i_min], k2c(float(vY[i_min]))), xytext=(np.datetime64(f"{primary_year}-02-20"), -8.5),
            fontsize=9, ha="left", arrowprops=dict(arrowstyle="->", color="k", lw=0.8))
ax.set_xlim(np.datetime64(f"{primary_year}-01-01"), np.datetime64(f"{primary_year}-07-01"))
ax.set_ylim(-10, 24)
ax.set_ylabel("T2M [°C]")
ax.set_title(f"{primary_year} (recommended T-007 example year): cold spells Jan–Jun, native domain — gray spans = below-p10 spells")
ax.grid(alpha=0.3)
ax.legend(fontsize=8, loc="lower right")
ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
fig.tight_layout()
fig.savefig(paths.images_path / "02_t005_example_cold_spell.png", dpi=150, bbox_inches="tight")
plt.show()

# %% [markdown]
# ```{figure} ../../output/images/02_t005_example_cold_spell.png
# :name: fig-02-t005-example-cold-spell
# Example cold spells in the recommended primary year (January–June):
# observed daily Germany-mean T2M vs the day-of-year p10 threshold; gray
# spans are the stored below-p10 spells.
# ```

# %%
print(f"""
**{primary_year}** combines **{cand[primary_year]} below-p10 days** and **{prim_n_spells} distinct
spells** (longest {prim_longest}) with a near-normal annual mean ({prim_anom:+.2f} K anomaly) — cold
episodes inside a representative year, i.e. not 'only extremes'. February {primary_year} alone had
{feb_below} below-p10 days with a minimum daily Germany mean of {feb_min:.2f} K
({k2c(feb_min):+.2f} °C) on {feb_min_date}. The contrast candidate **{secondary_year}** is a warm year
({sec_anom:+.2f} K anomaly) with {cand[secondary_year]} below-p10 days and a pronounced spell
({sec_longest}) — the 'cold year vs representative year' trade-off is documented in the report
(section 6). If only one year can be afforded (transfer budget), take **{primary_year}**.
""")

# %% [markdown]
# ## 4. Grid representativity: why the two sources are compared on the common domain
#
# Left: daily Germany means over the overlap period — the ERA5-DE **native**
# series (full box) vs the WB2 native series and both **common-domain**
# series. Right: the daily differences with their means. Cross-source
# below-p10 numbers are only compared on the common domain (report,
# section 5).

# %%
fig, axes = plt.subplots(1, 2, figsize=(19, 4.8))
ov0, ov1 = np.datetime64("2018-10-01"), np.datetime64("2022-12-31")
sel_w = (t_wb2 >= ov0) & (t_wb2 <= ov1)
sel_e = (t_era >= ov0) & (t_era <= ov1)

ax = axes[0]
ax.plot(t_wb2[sel_w], k2c(wb2_daily.values[sel_w]), "-", lw=1.0, color="k", label="WB2 native (3–15 E, 48–55.5 N)")
ax.plot(t_era[sel_e], k2c(era_native.values[sel_e]), "-", lw=1.0, color="tab:red", alpha=0.8, label="ERA5-DE native (6–15 E, 47–55.5 N)")
ax.plot(t_era[sel_e], k2c(era_common.values[sel_e]), "--", lw=1.0, color="tab:blue", label="ERA5-DE common domain (6–15 E, 48–55.5 N)")
ax.plot(t_wb2[sel_w], k2c(wb2_common.values[sel_w]), ":", lw=1.2, color="tab:green", label="WB2 common domain")
ax.set_ylabel("T2M [°C]")
ax.set_title("Daily Germany means over the overlap 2018-10–2022-12")
ax.grid(alpha=0.3)
ax.legend(fontsize=8)
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))

ax = axes[1]
d_native = era_native.values[sel_e] - wb2_daily.values[sel_w]
d_common = era_common.values[sel_e] - wb2_common.values[sel_w]
ax.plot(t_era[sel_e], d_native, "-", lw=0.8, color="tab:red", alpha=0.8,
        label=f"ERA5-DE native − WB2 native (mean {d_native.mean():+.2f} K)")
ax.plot(t_era[sel_e], d_common, "-", lw=0.8, color="tab:blue",
        label=f"ERA5-DE common − WB2 common (mean {d_common.mean():+.2f} K)")
ax.axhline(d_native.mean(), color="tab:red", ls="--", lw=1.2)
ax.axhline(d_common.mean(), color="tab:blue", ls="--", lw=1.2)
ax.set_ylabel("difference [K]")
ax.set_title("Daily mean differences (ERA5-DE − WB2)")
ax.grid(alpha=0.3)
ax.legend(fontsize=8)
ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
fig.tight_layout()
fig.savefig(paths.images_path / "02_t005_source_comparison.png", dpi=150, bbox_inches="tight")
plt.show()

# %% [markdown]
# ```{figure} ../../output/images/02_t005_source_comparison.png
# :name: fig-02-t005-source-comparison
# Grid representativity over the overlap period: native-domain series of the
# two holdings vs their common-domain counterparts, and the daily mean
# differences with their means. Cross-source below-p10 numbers are computed
# on the common domain only.
# ```

# %%
def parse_cmp(key):
    return {p.split("=")[0]: float(p.split("=")[1]) for p in str(ana.attrs[key]).split("; ")}


cmp_total = parse_cmp("cmp_total_era5de_native_minus_wb2_native")
cmp_south = parse_cmp("cmp_era5de_native_minus_common_south_effect")
cmp_west = parse_cmp("cmp_wb2_common_minus_native_west_effect")
cmp_common = parse_cmp("cmp_common_domain_era5de_minus_wb2")
rate_wn = float(ana.attrs["overlap_rate_wb2_native"])
rate_en = float(ana.attrs["overlap_rate_era5de_native_vs_nativep10"])
rate_wc = float(ana.attrs["overlap_rate_wb2_common"])
rate_ec = float(ana.attrs["overlap_rate_era5de_common"])
print(f"""
Over the overlap period the native-domain series differ by **{cmp_total['bias_K']:+.2f} K** in the mean
(decomposition: southern strip {cmp_south['bias_K']:+.2f} K + western strip {cmp_west['bias_K']:+.2f} K +
same-domain resolution residual {cmp_common['bias_K']:+.2f} K; full-grid-equivalent weights, review F1),
while the common-domain series agree at **{cmp_common['bias_K']:+.2f} K** bias
(correlation {cmp_common['corr']:.4f}). The below-p10 rates show why this matters: over the same overlap
period, WB2 native against its own p10 gives **{100.0 * rate_wn:.2f}%**, the unharmonized ERA5-DE native
against the WB2-native p10 **{100.0 * rate_en:.2f}%** (a ~{rate_en / rate_wn:.1f}× distortion), while the
harmonized pair agrees (**{100.0 * rate_wc:.2f}%** vs **{100.0 * rate_ec:.2f}%**).
""")

# %% [markdown]
# ## 5. Key numbers (generated from the stored artifacts at execution time)

# %%
i_min = int(np.nanargmin(q.values))
i_max = int(np.nanargmax(q.values))
doy = clim["dayofyear"].values
key_table = f"""
| quantity | value |
|---|---|
| p10 Jan 15 (native, 1991–2020) | {q_jan15:.2f} K = {k2c(q_jan15):+.2f} °C |
| p10 Jul 15 (native, 1991–2020) | {q_jul15:.2f} K = {k2c(q_jul15):+.2f} °C |
| p10 annual min / max | {float(q.values[i_min]):.2f} K ({k2c(float(q.values[i_min])):+.2f} °C, doy {int(doy[i_min])}) / {float(q.values[i_max]):.2f} K ({k2c(float(q.values[i_max])):+.2f} °C, doy {int(doy[i_max])}) |
| below-p10 days 1979–2022 (native) | {total_below} / {total_days} = {100.0 * total_below / total_days:.1f}% (in-window 1991–2020: {n_below_in_win}/{n_days_in_win} = {100.0 * n_below_in_win / n_days_in_win:.4f}%) |
| season shares of below-p10 days | {season_rows} — "only in winter" rejected |
| longest spell | {int(sp_len[0])} days, {str(sp_start[0])[:10]}..{str(sp_end[0])[:10]} (of {n_spells_total} stored spells) |
| example year T-007 | **{primary_year}** ({cand[primary_year]} below-p10 days, {prim_n_spells} spells, {prim_anom:+.2f} K annual anomaly); contrast: {secondary_year} |
"""
print(key_table)
print("Full evidence, per-year tables, window sensitivity and the written recommendation:")
print("output/reports/t005_p10_germany_mean_report.md")
