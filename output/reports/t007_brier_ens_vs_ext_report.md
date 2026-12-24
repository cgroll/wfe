# T-007 report — member-based Brier for Germany-mean daily T2M < p10: IFS ENS vs IFS Extended Range

Generated: 2026-12-24 09:16 UTC by `pipeline/01_t007_evaluate.py`. All numbers below are computed from the STORED
artifacts (re-opened after writing: `data/processed/t007_*.nc`, `output/reports/t007_*.json`) — L-005 rule.
Grid/input checks ran BEFORE any metric (`output/reports/t007_grid_checks.md`): 25 checks, ALL PASS.

**Bottom line (written comparison, every number verified against the stored artifacts):**

- On the common lead days 1–15 (paired, 22 common inits), the mean Brier score is **0.1108 (ENS)** vs **0.1117 (Ext)**; the mean BSS vs the climatological reference is **+0.463 (ENS)** vs **+0.459 (Ext)** (ratio-of-means BSS: +0.463 vs +0.459).
- Per lead day, no paired Ext−ENS Brier difference is significant at the week-block 95% level.
- Ext-only tail (days 16–46, no ENS counterpart): mean BSS **+0.138** over the 31 tail days (min -0.150 at day 30, max +0.327 at day 39; 2/31 days negative) — skill vs climatology persists but is much weaker than on days 1–15. The tail curve is NOT monotonic; with 22 inits per lead day this is consistent with small-sample noise. Measured coupling to the per-lead-day base rate: raw BS r = 0.83, BS_ref r = 1.00 (by construction), but the BSS ratio largely cancels it (corr(tail BSS, base rate) = 0.27) — use the tail MEAN and do not over-read single days (L-005).
- Small-sample note: BS is exactly 0 on lead day(s) [2] in this sample (all 22 inits correctly extreme, p ∈ {0,1} matching o) — a 22-init artifact, not a claim of perfect forecasts.
- Base-rate caveat: the sample base rate is 0.245 (ENS days 1–15) / 0.270 (Ext days 1–46) vs the climatological reference 0.100 — the init window was chosen to cover the example year's event season, so raw BS values are not comparable across lead days; only BSS vs the climatological reference ranks the models (L-005).

## 1. Setup and scope

| aspect | value |
|---|---|
| models | IFS ENS (50 members, 6-hourly instantaneous t2m) vs IFS Extended Range (50 members, native 24 h mean t2m), both WB2 remote member stores |
| inits | 22 common inits (Ext-native Mon/Thu 00 UTC) 2021-02-01 .. 2021-04-15; ENS matched to the same days |
| leads | ENS lead days 1–15 (mean of the 4 synoptic steps {00,06,12,18} UTC of the valid day); Ext lead days 1–46 (native daily product) |
| domain | T-005 native Germany box 48–55.5 N / 3–15 E (6 lat x 9 lon, WB2 1.5° grid) — identical for both models and the truth |
| weights | full-grid cell-area weights sliced to the box (L-006 rule; stored == full-grid-sliced == direct box weights, grid-checked) |
| event | Germany-mean DAILY T2M < p10 of the valid day's canonical day-of-year (T-005 `p10_native_1991_2020`, 1991–2020 window) — same domain AND weighting as T-005 (hard requirement) |
| probability | member fraction: # members below the valid-day p10 / 50 |
| truth | ERA5 (WB2 store) Germany-mean daily T2M, same box/weights/daily definition; consistency vs the local T-005 series grid-checked (max |diff| ≤ 0.01 K) |
| BSS reference | per-day-of-year climatological event frequency of the T-005 1991–2020 window series (stored `ref_freq_by_dayofyear`, mean 0.1001) — T-004 practice |
| Ext valid-day convention | lead L (days) covers the UTC calendar day init + (L-1) — the native 24 h mean ENDS at the store valid_time label init + L days (candidate 'ending', decided by RMSE vs ERA5 truth) (protocol probe, L-004; re-verified on the main data in the grid checks) |
| transfer | pre-flight planned **8.300 GB** (exact from chunk listings) within the 10.0 GB envelope; transferred = planned by chunk-exact construction (L-005), NOT separately measured — the plan JSON `post_download_record` block records local store sizes + wall-clock timings only |
| download wall-clock times | wb2_ifs_ens_t2m_members_de_2021feb_apr: 560.7s, wb2_ifs_ext_t2m_members_de_2021feb_apr: 349.6s, wb2_era5_t2m_de_2021feb_may_truth: 5.9s (local store sizes in the same block — not measured transferred bytes) |
| day-1 like-for-like | ENS lead day 1 includes lead hour 0 (the analysis at init time) per the inherited step convention (lead day L = mean of lead hours 24(L−1)+{00,06,12,18}); Ext day 1 is a genuine 24 h mean — day-1 scores are therefore NOT perfectly like-for-like |

Scope rationale (recorded pre-flight, `output/reports/t007_preflight_plan.json`): the init window covers the example year 2021's below-p10 event season — 31 of the year's 37 below-p10 days fall in Feb–May 2021 (T-005 stored data); the valid window Feb 1 – May 30 covers all of them. The remaining 6 event days (August 2021) are outside any affordable init window (recorded limitation). ENS lead subsetting cannot reduce transfer (8-lead chunks; day 15 touches the last chunk), so full inits are transferred (L-005).

## 2. Protocol findings (L-004, from the stored protocol decision)

- Ext store dim order `(time, number, prediction_timedelta, latitude, longitude)` — latitude BEFORE longitude (ifs_ens: swapped); canonicalized at download.
- Ext leads in **days** (ifs_ens: hours); raw store leads 1..46, daily store 0..45.
- raw vs daily store element-wise on the box: max |diff| 0.0e+00 K → bit-identical data, daily lead label = raw lead label − 1.
- valid-time convention decided empirically vs ERA5 truth (RMSE days 1–10): {'ending': 1.1878362880777495, 'starting': 1.7069597860725292} → **lead L (days) covers the UTC calendar day init + (L-1) — the native 24 h mean ENDS at the store valid_time label init + L days (candidate 'ending', decided by RMSE vs ERA5 truth)** (margin 1.05).
- ENS/ERA5 remote coordinates carry ~1e-14 float noise (L-001): box slicing is positional on de-noised coordinates (`wfe/wb2_subset.py`); a label slice would silently drop edge rows.

## 3. Brier score per lead day (member-fraction probabilities)

| lead day | BS ENS | BS Ext | base rate ENS | base rate Ext | ref base rate |
|---|---|---|---|---|---|
| 1 | 0.0417 | 0.0575 | 0.273 | 0.273 | 0.100 |
| 2 | 0.0000 | 0.0000 | 0.273 | 0.273 | 0.100 |
| 3 | 0.0008 | 0.0005 | 0.227 | 0.227 | 0.100 |
| 4 | 0.0377 | 0.0343 | 0.227 | 0.227 | 0.100 |
| 5 | 0.0617 | 0.0622 | 0.227 | 0.227 | 0.100 |
| 6 | 0.0501 | 0.0494 | 0.227 | 0.227 | 0.100 |
| 7 | 0.0895 | 0.0853 | 0.182 | 0.182 | 0.100 |
| 8 | 0.1244 | 0.1262 | 0.273 | 0.273 | 0.100 |
| 9 | 0.1833 | 0.1784 | 0.273 | 0.273 | 0.100 |
| 10 | 0.1623 | 0.1639 | 0.273 | 0.273 | 0.100 |
| 11 | 0.1895 | 0.1929 | 0.273 | 0.273 | 0.100 |
| 12 | 0.1769 | 0.1774 | 0.273 | 0.273 | 0.100 |
| 13 | 0.1903 | 0.1905 | 0.227 | 0.227 | 0.100 |
| 14 | 0.1495 | 0.1526 | 0.182 | 0.182 | 0.100 |
| 15 | 0.2046 | 0.2046 | 0.273 | 0.273 | 0.100 |

Ext-only tail (no ENS counterpart — labeled):

| lead day | BS Ext | BSS Ext | base rate Ext |
|---|---|---|---|
| 16 | 0.1896 | +0.011 | 0.227 |
| 20 | 0.1849 | +0.036 | 0.227 |
| 26 | 0.2440 | +0.189 | 0.364 |
| 30 | 0.2624 | -0.150 | 0.273 |
| 36 | 0.2223 | +0.261 | 0.364 |
| 41 | 0.1812 | +0.206 | 0.273 |
| 46 | 0.2034 | +0.231 | 0.318 |

## 4. BSS vs the climatological reference (the ranking metric, L-005)

| lead day | BSS ENS | BSS Ext | Δ BSS (Ext−ENS) | 95% CI block |
|---|---|---|---|---|
| 1 | +0.817 | +0.748 | -0.069 | [-0.203, +0.035] |
| 2 | +1.000 | +1.000 | +0.000 | [+0.000, +0.000] |
| 3 | +0.996 | +0.998 | +0.002 | [+0.000, +0.007] |
| 4 | +0.803 | +0.821 | +0.018 | [-0.023, +0.188] |
| 5 | +0.679 | +0.676 | -0.003 | [-0.021, +0.012] |
| 6 | +0.739 | +0.743 | +0.004 | [-0.010, +0.044] |
| 7 | +0.424 | +0.451 | +0.027 | [-0.004, +0.176] |
| 8 | +0.455 | +0.447 | -0.008 | [-0.034, +0.041] |
| 9 | +0.197 | +0.218 | +0.021 | [-0.000, +0.098] |
| 10 | +0.289 | +0.282 | -0.007 | [-0.040, +0.019] |
| 11 | +0.170 | +0.155 | -0.015 | [-0.053, +0.040] |
| 12 | +0.225 | +0.222 | -0.002 | [-0.011, +0.004] |
| 13 | +0.008 | +0.007 | -0.001 | [-0.030, +0.056] |
| 14 | +0.038 | +0.019 | -0.020 | [-0.036, +0.022] |
| 15 | +0.103 | +0.103 | -0.000 | [-0.013, +0.046] |

Mean over common days 1–15: BSS ENS +0.463, BSS Ext +0.459 (ratio-of-means: +0.463 vs +0.459). Sample base rates: ENS 0.182–0.273 (mean 0.245), Ext 0.182–0.409 (mean 0.270), vs climatological reference 0.100 — elevated because the window covers the event season; raw BS across lead days is not comparable, BSS vs the reference is (L-005).

## 5. Reliability (stored bin statistics, 10 bins)

| group | n | mean forecast p | observed freq | calibration-in-the-large (p − o) |
|---|---|---|---|---|
| ens:days 1-5 | 110 | 0.248 | 0.245 | +0.003 |
| ens:days 6-10 | 110 | 0.220 | 0.245 | -0.025 |
| ens:days 11-15 | 110 | 0.211 | 0.245 | -0.035 |
| ens:days 1-15 (all) | 330 | 0.226 | 0.245 | -0.019 |
| ext:days 1-5 | 110 | 0.240 | 0.245 | -0.005 |
| ext:days 6-10 | 110 | 0.213 | 0.245 | -0.033 |
| ext:days 11-15 | 110 | 0.202 | 0.245 | -0.044 |
| ext:days 16-30 | 330 | 0.221 | 0.264 | -0.043 |
| ext:days 31-46 | 352 | 0.213 | 0.298 | -0.085 |
| ext:days 1-46 (all) | 1012 | 0.217 | 0.270 | -0.053 |

Empty bins have counts = 0 in the stored artifact and are excluded from the summaries above (reported, never silently dropped). Full bin statistics: `data/processed/t007_reliability_bins.nc`.

## 6. Paired comparison on common lead days 1–15

| lead day | BS ENS | BS Ext | Δ BS (Ext−ENS) | 95% CI iid | 95% CI week-block |
|---|---|---|---|---|---|
| 1 | 0.0417 | 0.0575 | +0.0158 | [-0.0036, +0.0433] | [-0.0054, +0.0527] |
| 2 | 0.0000 | 0.0000 | +0.0000 | [+0.0000, +0.0000] | [+0.0000, +0.0000] |
| 3 | 0.0008 | 0.0005 | -0.0003 | [-0.0007, +0.0000] | [-0.0007, +0.0000] |
| 4 | 0.0377 | 0.0343 | -0.0034 | [-0.0157, +0.0052] | [-0.0157, +0.0052] |
| 5 | 0.0617 | 0.0622 | +0.0006 | [-0.0021, +0.0039] | [-0.0021, +0.0039] |
| 6 | 0.0501 | 0.0494 | -0.0007 | [-0.0048, +0.0025] | [-0.0048, +0.0025] |
| 7 | 0.0895 | 0.0853 | -0.0042 | [-0.0127, +0.0020] | [-0.0125, +0.0007] |
| 8 | 0.1244 | 0.1262 | +0.0018 | [-0.0038, +0.0087] | [-0.0042, +0.0103] |
| 9 | 0.1833 | 0.1784 | -0.0048 | [-0.0155, +0.0025] | [-0.0111, +0.0000] |
| 10 | 0.1623 | 0.1639 | +0.0016 | [-0.0047, +0.0093] | [-0.0034, +0.0083] |
| 11 | 0.1895 | 0.1929 | +0.0034 | [-0.0054, +0.0135] | [-0.0055, +0.0130] |
| 12 | 0.1769 | 0.1774 | +0.0005 | [-0.0044, +0.0057] | [-0.0009, +0.0022] |
| 13 | 0.1903 | 0.1905 | +0.0001 | [-0.0077, +0.0081] | [-0.0056, +0.0069] |
| 14 | 0.1495 | 0.1526 | +0.0031 | [-0.0022, +0.0093] | [-0.0014, +0.0081] |
| 15 | 0.2046 | 0.2046 | +0.0000 | [-0.0043, +0.0048] | [-0.0036, +0.0041] |

Significant (week-block CI excludes zero): Ext worse on days [], Ext better on days [] (BSS: worse [], better []). Positive Δ = Ext worse. Bootstrap: paired over inits, n_boot=5000, seed=20261224; iid and Monday-aligned week-block variants.
Knife-edge note: week-block CI endpoints sit exactly at zero on days [2, 3] (day 2 is degenerate [0, 0]) and within 1e-4 of zero on days [9] (e.g. day 9 upper endpoint +3.6e-05, which rounds to 0.0000 at 4 decimals) — discrete atoms from the 11 week-blocks × 2 inits bootstrap — so 'no significant day' is correct but knife-edge on days [2, 3, 9].

## 7. Written model comparison (the answer, verified against stored numbers)

1. **Overall (days 1–15, paired):** the two models are statistically INDISTINGUISHABLE in this sample — no lead day shows a significant paired difference (week-block 95% CI always includes zero); mean BSS +0.463 (ENS) vs +0.459 (Ext), mean BS 0.1108 vs 0.1117 (nominal edge to ENS, within noise).
2. **Short range:** at day 1 the stored curves give BS ENS 0.0417 / BSS +0.817 vs BS Ext 0.0575 / BSS +0.748 (Δ BS +0.0158, block CI [-0.0054, +0.0527]).
3. **Ext-only tail (days 16–46, labeled, no ENS counterpart):** mean BSS +0.138 over the 31 tail days (min -0.150 at day 30, max +0.327 at day 39; 2/31 days negative). The non-monotonic single-day values are consistent with small-sample noise (22 inits per lead day): raw BS couples strongly to the per-lead-day base rate (r = 0.83) and BS_ref perfectly (r = 1.00, by construction), but the BSS ratio largely cancels that coupling (corr(tail BSS, base rate) = 0.27). The honest tail statement is the MEAN (+0.138), far below the days 1–15 mean (+0.459) — do not over-read single days. Mean tail base rate 0.282.
4. **Caveats:** single example year (2021), single event season window (Feb–May valid days), 22 inits, 50 members per model (WB2 stores number 1..50; the control member is not in the stores — the local T-006 Ext holding had 51 incl. control), sample base rate elevated vs climatology (section 4), serial correlation of inits (week-block CI reported alongside iid), and a product difference: Ext t2m is the native 24 h mean while ENS daily means are built from 4 instantaneous synoptic steps (T-006 quantified the related temporal-sampling residual at mean |Δ| 0.128 K on local holdings).

## 8. Limitations (explicit)

- One year, one season window, 22 inits: reliability bins are sparsely populated (n per group in section 5); the August 2021 event days are not covered.
- Member fraction over 50 stored members (no control member in either WB2 store).
- Base-rate elevation (section 4): BSS vs the climatological reference is the ranking metric; raw BS values must not be compared across lead days with different valid-day mixes (L-005).
- Ext product = native 24 h mean; ENS = 4-step instantaneous mean — a temporal-sampling product difference between the models, not eliminated here.
- Both models and the truth share the same WB2 1.5° grid and box — no grid-representativity difference between models (unlike the T-006 local holdings); the Germany mean itself is the T-005 native quantity.
- Known limitation (recorded; structural fix = separate follow-up): the evaluation stage opens the remote WB2 store to read the full-grid latitude coordinate for the weights triple-check (grid check 3) — a hard network dependency with no offline fallback; all metrics themselves run on stored local data only.
- Day-1 like-for-like caveat (explicit): ENS lead day 1 includes lead hour 0 (the analysis at init time) per the inherited step convention, while Ext day 1 is a genuine 24 h mean — day-1 scores are not perfectly like-for-like (see the setup table).

## 9. Artifacts

| artifact | content |
|---|---|
| `data/raw/wb2_ifs_ens_t2m_members_de_2021feb_apr.zarr` | ENS member subset (catalog `wb2_ifs_ens_t2m_members_de_2021feb_apr`) |
| `data/raw/wb2_ifs_ext_t2m_members_de_2021feb_apr.zarr` | Ext member subset (catalog `wb2_ifs_ext_t2m_members_de_2021feb_apr`) |
| `data/raw/wb2_era5_t2m_de_2021feb_may_truth.zarr` | ERA5 truth subset (catalog `wb2_era5_t2m_de_2021feb_may_truth`) |
| `data/raw/wb2_t007_protocol_probe/` | protocol probe stores (catalog `wb2_t007_protocol_probe`) |
| `data/processed/t007_germany_mean_member_series.nc` | per-init per-lead-day per-member Germany-mean series, valid days, p10 thresholds, occurrences, truth daily series |
| `data/processed/t007_brier_per_lead_day.nc` | BS/BSS/base rates per lead day both models, paired diffs + CIs, per-init probabilities/occurrences, reference frequency curve |
| `data/processed/t007_reliability_bins.nc` | reliability bin statistics per model and lead group |
| `output/reports/t007_protocol_checks.md/.json` | L-004 protocol calibration evidence + decision |
| `output/reports/t007_preflight_plan.json` | pre-flight transfer plan (exact planned bytes + scope rationale; `post_download_record` = local store sizes + wall-clock timings, NOT measured transferred bytes) |
| `output/reports/t007_grid_checks.md/.json` | grid/input checks written BEFORE any metric |
| `output/images/02_t007_*.png` | figures (book notebook `02_t007_brier_ens_vs_ext.ipynb`) |
