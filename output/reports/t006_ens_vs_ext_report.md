# T-006 report — IFS ENS vs IFS Extended Range: paired RMSE on Germany-mean daily T2M

Generated: 2026-12-24 07:18 UTC by `pipeline/01_t006_ens_vs_ext_rmse.py` (DVC stage `t006_ens_vs_ext_rmse`). All numbers below are generated from the STORED artifacts (`data/processed/t006_germany_mean_series.nc`, `data/processed/t006_paired_rmse_per_lead_day.nc`, re-opened after writing) — L-005 rule. Grid/input checks ran BEFORE any metric (`output/reports/t006_grid_checks.md`).

**Bottom line (all numbers from the stored curves, details below):**

- **Days 1–15, headline** (both models vs the same fine-grid ERA5 truth, 1232 paired inits): Ext is significantly worse at **day 1** (Δ = +0.208 K, block 95% CI [+0.142, +0.269]); **day 15 is also significant** (Δ = -0.051 K, block CI [-0.103, -0.002] — Ext better there); on the remaining 13 days (days 2–14) the block-CI includes zero (Δ range -0.047..+0.030 K, mean -0.003 K).
- **Identical-grid sensitivity** (both models on the same 6x7 Ext points vs the coarse truth): Ext is consistently slightly worse — mean Δ = +0.042 K, block-CI excludes zero on 12 of 15 days. This is the model/product difference with grid representativity removed; it still bundles temporal sampling (the stored 8-step-vs-4-step ENS sensitivity alone is mean |Δ| 0.128 K, larger than the +0.042 K residual), ensemble size (51 vs 101 members) and model configuration.
- **Grid representativity** (why headline day 1 looks much worse than same-grid day 1: +0.208 vs +0.043 K): the 6x7 Germany mean differs from the 35x37 one by bias +0.282 K / RMSE 0.361 K (corr 0.9996) — this residual inflates the Ext-vs-fine-truth RMSE at short leads and partly cancels the small model/product difference at days 2–15 in the headline evaluation.
- **Days 16–46 (Ext only, no ENS counterpart):** RMSE grows from 2.769 K (day 16) to 3.013 K (day 46), flattening at ≈3.0 K (mean over days 26–46 = 3.001 K).
- **Control vs mean:** the ensemble mean beats the control increasingly with lead time (value-add up to +0.992 K ENS / +1.028 K Ext at day 15); at the shortest leads the control is marginally better or equal.

## 1. Setup and sample

| aspect | value |
|---|---|
| models | IFS ENS (15-day ensemble, instantaneous t2m — 3-hourly to 144 h, then 6-hourly, 35x37 grid) vs IFS Extended Range (46-day, native S2S 24 h mean t2m, 6x7 grid) — local read-only holdings, no downloads |
| truth | ERA5 DE 6-hourly, Germany-mean daily mean (T-005 `daily_means`, four synoptic steps), fine 35x37 grid (main) and coarse 6x7 Ext points (sensitivity) |
| aggregation | area-weighted spatial mean with the T-005 full-grid-equivalent cell-area weights (L-006 rule) on each dataset's own native grid; comparison on the resulting Germany-mean daily SERIES |
| lead day L | UTC day init+(L-1) = the L-th 24 h period after a 00 UTC init; Ext native lead 24L h (24 h mean ending at init+24L h); ENS mean of the four synoptic steps {00,06,12,18} UTC of that day |
| sample | 1232 common init days 2022-03-07..2026-06-26 (all Ext inits have an ENS counterpart); paired per (init, valid day) |
| Ext member count | 51 members for 137 inits (until 2023-06-26), 101 for 1095 inits (from 2023-06-28) — inhomogeneity, quantified in section 6 |
| uncertainty | paired bootstrap over inits, 5000 replicates, seed 20261224; 95% percentile CI, iid and calendar-month block variants |

**Schedule finding (verified against the holding, L-005):** the Ext inits are NOT Mon/Thu throughout — Mon/Thu-only until 2023-06, fully daily since 2023-07 (ECMWF moved the extended range to daily runs). The main sample therefore uses ALL common init days; a Mon/Thu-only sensitivity is stored (`diff_ext_minus_ens_mon_thu`) and reported in section 7.

## 2. Headline: paired RMSE per lead day, days 1–15 (both models vs the same truth)

Both models evaluated against the SAME ERA5 fine-grid Germany-mean daily truth on identical (init, valid-day) samples. Δ = RMSE(Ext) − RMSE(ENS); positive = Ext worse. CI = paired bootstrap 95% (block = calendar-month blocks, the honest variant at long leads).

| lead day | n | RMSE ENS [K] | RMSE Ext [K] | Δ Ext−ENS [K] | 95% CI (block) | 95% CI (iid) |
|---|---|---|---|---|---|---|
| 1 | 1232 | 0.344 | 0.553 | 0.208 | [0.142, 0.269] | [0.185, 0.230] |
| 2 | 1232 | 0.472 | 0.503 | 0.030 | [-0.013, 0.076] | [0.012, 0.048] |
| 3 | 1232 | 0.544 | 0.556 | 0.011 | [-0.026, 0.052] | [-0.007, 0.029] |
| 4 | 1232 | 0.647 | 0.642 | -0.005 | [-0.038, 0.026] | [-0.024, 0.013] |
| 5 | 1232 | 0.797 | 0.790 | -0.007 | [-0.033, 0.019] | [-0.029, 0.016] |
| 6 | 1232 | 1.052 | 1.055 | 0.003 | [-0.029, 0.035] | [-0.022, 0.028] |
| 7 | 1232 | 1.338 | 1.338 | -0.000 | [-0.043, 0.039] | [-0.031, 0.030] |
| 8 | 1232 | 1.639 | 1.635 | -0.004 | [-0.053, 0.041] | [-0.041, 0.029] |
| 9 | 1232 | 1.883 | 1.892 | 0.010 | [-0.033, 0.052] | [-0.023, 0.044] |
| 10 | 1232 | 2.145 | 2.158 | 0.012 | [-0.030, 0.059] | [-0.020, 0.044] |
| 11 | 1232 | 2.389 | 2.389 | -0.000 | [-0.047, 0.051] | [-0.034, 0.036] |
| 12 | 1232 | 2.553 | 2.532 | -0.020 | [-0.067, 0.027] | [-0.055, 0.015] |
| 13 | 1232 | 2.655 | 2.628 | -0.027 | [-0.077, 0.025] | [-0.060, 0.008] |
| 14 | 1232 | 2.753 | 2.706 | -0.047 | [-0.098, 0.005] | [-0.082, -0.012] |
| 15 | 1232 | 2.809 | 2.758 | -0.051 | [-0.103, -0.002] | [-0.085, -0.017] |

**Written answer (days 1–15, headline evaluation):** Ext deviates from ENS significantly at **day 1** (Δ = +0.208 K, block CI [+0.142, +0.269]) and marginally at day(s) 15 (Δ -0.051 K); on the remaining days (days 2–14) the block-CI includes zero (Δ range -0.047..+0.030 K, mean -0.003 K). Whether day 1 reflects model/product differences or grid representativity is answered in section 3.

## 3. Does the deviation survive on an IDENTICAL grid? (same-grid sensitivity)

The two models natively use different grids (35x37 vs 6x7). To separate a genuine model difference from grid representativity, both models were additionally aggregated on the SAME 6x7 Ext points (same weights, same coarse-grid truth, same samples):

| lead day | RMSE ENS (6x7) [K] | RMSE Ext (6x7) [K] | Δ same-grid [K] | 95% CI (block) |
|---|---|---|---|---|
| 1 | 0.311 | 0.354 | 0.043 | [0.007, 0.078] |
| 2 | 0.428 | 0.454 | 0.026 | [0.012, 0.039] |
| 3 | 0.501 | 0.537 | 0.036 | [0.018, 0.054] |
| 4 | 0.605 | 0.646 | 0.041 | [0.020, 0.061] |
| 5 | 0.763 | 0.807 | 0.044 | [0.020, 0.068] |
| 6 | 1.026 | 1.069 | 0.043 | [0.022, 0.064] |
| 7 | 1.313 | 1.348 | 0.034 | [0.005, 0.062] |
| 8 | 1.615 | 1.652 | 0.037 | [-0.001, 0.071] |
| 9 | 1.856 | 1.913 | 0.056 | [0.025, 0.086] |
| 10 | 2.116 | 2.178 | 0.062 | [0.029, 0.094] |
| 11 | 2.351 | 2.410 | 0.060 | [0.021, 0.096] |
| 12 | 2.512 | 2.560 | 0.048 | [0.010, 0.083] |
| 13 | 2.610 | 2.654 | 0.044 | [0.010, 0.080] |
| 14 | 2.699 | 2.726 | 0.027 | [-0.008, 0.062] |
| 15 | 2.755 | 2.782 | 0.028 | [-0.003, 0.059] |

Mean same-grid Δ = +0.042 K vs mean headline Δ = +0.008 K; the same-grid block-CI excludes zero on 12 of 15 days ([1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13]).

**Written answer (model difference, identical grids):** on the SAME grid, weights, truth and samples, the Ext ensemble mean is consistently slightly WORSE than the ENS mean (mean Δ = +0.042 K, significant on 12/15 days) — a genuine small model/product difference (the extended-range runs are a different IFS configuration than the 15-day ENS). 
The headline day-1 difference (+0.208 K) is therefore **mostly grid representativity, not model physics** (same-grid day 1: +0.043 K): the coarse 6x7 Germany mean differs from the fine 35x37 one by bias +0.282 K / RMSE 0.361 K, and this residual inflates the Ext-vs-fine-truth RMSE at short leads. At days 2–15 the headline Δ ≈ 0 while the same-grid Δ is positive — the representativity residual partly CANCELS the small model difference in the headline evaluation. Which evaluation is the relevant one depends on the application: a user of the Ext Germany-mean value against the actual (fine-scale) Germany mean sees the headline numbers; a model-physics comparison sees the same-grid numbers. 

**Representativity quantified** (stored scalars): the Germany-mean quantity itself differs between the two grids — ERA5 coarse (6x7) minus fine (35x37) over 1587 distinct valid days of the paired sample: bias +0.282 K, std 0.226 K, RMSE 0.361 K (min -0.41, max +1.13, corr 0.9996). The ENS mean on the two grids differs by bias +0.332 K / std 0.183 K over 18480 paired samples. Temporal sampling residual (ENS 8-step vs 4-step daily mean, lead days 1–6 where the holding is 3-hourly): mean |Δ| 0.128 K, max 0.608 K.

## 4. Days 16–46: Ext-only skill curve (NO ENS counterpart)

Beyond day 15 the ENS holding does not run (leads end at 360 h) — there is **no ENS comparison** here; this is the Ext-only RMSE curve against the same truth. n drops for the latest inits because the ERA5 record ends 2026-07-31.

| lead day | n | RMSE Ext (fine truth) [K] | RMSE Ext (coarse truth) [K] |
|---|---|---|---|
| 1 | 1232 | 0.553 | 0.354 |
| 2 | 1232 | 0.503 | 0.454 |
| 3 | 1232 | 0.556 | 0.537 |
| 5 | 1232 | 0.790 | 0.807 |
| 7 | 1232 | 1.338 | 1.348 |
| 10 | 1232 | 2.158 | 2.178 |
| 14 | 1232 | 2.706 | 2.726 |
| 15 | 1232 | 2.758 | 2.782 |
| 16 | 1232 | 2.769 | 2.797 |
| 20 | 1232 | 2.892 | 2.927 |
| 25 | 1232 | 3.017 | 3.053 |
| 30 | 1232 | 2.992 | 3.032 |
| 35 | 1232 | 3.027 | 3.064 |
| 40 | 1228 | 2.981 | 3.025 |
| 46 | 1222 | 3.013 | 3.055 |

Ext skill decays from 0.553 K at day 1 to 2.769 K at day 16 and 3.013 K at day 46 (factor 5.5x day 1; full curve + n per lead day stored in `rmse_ext_mean_1_46`/`n_ext_1_46`). Where the curve flattens towards the climatological-error level, the Ext product stops adding skill — read together with the spread (t2m_std; member-based scores are T-007).

## 5. Extra: control vs ensemble mean (what does the ensemble mean add?)

Value-add = RMSE(control) − RMSE(mean); positive = the ensemble mean is better. Paired bootstrap CI.

| lead day | RMSE ENS ctrl [K] | RMSE ENS mean [K] | value-add ENS [K] | RMSE Ext ctrl [K] | RMSE Ext mean [K] | value-add Ext [K] |
|---|---|---|---|---|---|---|
| 1 | 0.336 | 0.344 | -0.009 | 0.554 | 0.553 | 0.001 |
| 2 | 0.456 | 0.472 | -0.016 | 0.501 | 0.503 | -0.002 |
| 3 | 0.532 | 0.544 | -0.013 | 0.551 | 0.556 | -0.005 |
| 4 | 0.646 | 0.647 | -0.001 | 0.653 | 0.642 | 0.012 |
| 5 | 0.834 | 0.797 | 0.037 | 0.817 | 0.790 | 0.027 |
| 6 | 1.128 | 1.052 | 0.077 | 1.119 | 1.055 | 0.064 |
| 7 | 1.491 | 1.338 | 0.152 | 1.505 | 1.338 | 0.167 |
| 8 | 1.931 | 1.639 | 0.292 | 1.930 | 1.635 | 0.295 |
| 9 | 2.241 | 1.883 | 0.359 | 2.304 | 1.892 | 0.411 |
| 10 | 2.621 | 2.145 | 0.476 | 2.588 | 2.158 | 0.430 |
| 11 | 3.002 | 2.389 | 0.613 | 2.955 | 2.389 | 0.566 |
| 12 | 3.238 | 2.553 | 0.686 | 3.229 | 2.532 | 0.696 |
| 13 | 3.476 | 2.655 | 0.821 | 3.468 | 2.628 | 0.839 |
| 14 | 3.655 | 2.753 | 0.902 | 3.684 | 2.706 | 0.978 |
| 15 | 3.800 | 2.809 | 0.992 | 3.786 | 2.758 | 1.028 |

Mean value-add over days 1–15: ENS +0.358 K, Ext +0.367 K (Ext block-CI excludes zero on 11 of 15 days). Over the full Ext range 1–46 the mean value-add is +0.853 K.

**Written answer (ensemble value-add):** the ensemble mean beats the control increasingly with lead time — value-add grows to +0.992 K (ENS) / +1.028 K (Ext) at day 15 and +1.138 K averaged over days 41–46 for Ext. At the shortest leads the control is marginally better or equal (negative value-add on days [1, 2, 3, 4] for ENS, [2, 3] for Ext) — the expected behavior: at short leads the still-predictable detail is smeared by averaging, while at long leads averaging removes the unpredictable component.

## 6. Inhomogeneity check: Ext member count 51 vs 101

The Ext ensemble mean is over 51 members for inits 2022-03-07..2023-06-26 (137 inits) and 101 members for inits 2023-06-28..2026-06-26 (1095 inits).

**Confounding (explicit):** era and period are perfectly confounded in this holding — every 51-member init predates every 101-member init — so the member-count effect CANNOT be isolated from period/climate differences with this data. The stored era split shows no consistent 'more members → lower RMSE' pattern: the 101-member era has lower RMSE on 15 of 46 comparable lead days and higher on 31 (e.g. day 1: 0.513 vs 0.557 K; day 46: 3.149 vs 2.996 K). The era split is therefore reported as a sensitivity, not as an isolated member-count effect. Stored era-split curves:

| lead day | RMSE Ext era-51 [K] (n) | RMSE Ext era-101 [K] (n) | Δ Ext−ENS era-51 [K] | Δ Ext−ENS era-101 [K] |
|---|---|---|---|---|
| 1 | 0.513 (137) | 0.557 (1095) | 0.192 | 0.210 |
| 3 | 0.538 (137) | 0.558 (1095) | -0.038 | 0.017 |
| 5 | 0.787 (137) | 0.790 (1095) | -0.080 | 0.003 |
| 7 | 1.330 (137) | 1.339 (1095) | -0.020 | 0.003 |
| 10 | 2.110 (137) | 2.163 (1095) | -0.011 | 0.015 |
| 15 | 2.766 (137) | 2.757 (1095) | -0.084 | -0.047 |
| 20 | 2.788 (137) | 2.904 (1095) | — | — |
| 30 | 2.751 (137) | 3.020 (1095) | — | — |
| 46 | 3.149 (137) | 2.996 (1085) | — | — |

## 7. Mon/Thu-only sensitivity (the ticket's literal sample definition)

Restricting the paired sample to Mon/Thu inits (n = 450 per lead day): mean Δ = +0.000 K vs +0.008 K on all common inits; block-CI excludes zero on 2 of 15 days vs 2. 
The conclusion is **unchanged** under the Mon/Thu restriction.

## 8. Limitations (explicit)

- **No ensemble members locally** (control/mean/std only): this ticket compares ensemble-MEAN and control RMSE, not probabilistic scores; member-based scores are T-007.
- **Different grids** (35x37 vs 6x7): compared as Germany-mean series; the residual representativity is quantified in section 3, not eliminated — the headline Δ mixes model and grid-quantity differences, the same-grid Δ isolates the model difference.
- **Temporal sampling**: Ext t2m is the native S2S 24 h mean product (intra-day step composition not documented in the holding); ENS is aggregated from instantaneous values (3-hourly to 144 h, then 6-hourly) via the four synoptic steps (8-step sensitivity for days 1–6 stored, section 3).
- **Ext member-count inhomogeneity** (51 → 101 on 2023-06-28), perfectly confounded with period — section 6.
- **Serial correlation of inits**: consecutive inits share valid times; the iid bootstrap is optimistic at long leads — the calendar-month block CI is reported alongside.
- **Truth coverage**: ERA5 ends 2026-07-31; the latest inits lose their longest Ext leads (n per lead day stored). Days 1–15 are fully covered.
- **Ext file attr `box` inconsistency** (says lat 47.0-55.5, grid starts at 48.0 N) — documented in the grid checks; actual grid coordinates used.
- S2S licence: non-commercial (informational, from the file attrs).

## 9. Artifacts

| artifact | content |
|---|---|
| `t006_germany_mean_series.nc` | per-init per-lead-day Germany-mean series (ENS fine/coarse mean+control, Ext mean+control, truth samples) + full ERA5 daily record on both grids |
| `t006_paired_rmse_per_lead_day.nc` | all RMSE curves, Δ with CIs, Ext-only 1–46, control-vs-mean, era split, Mon/Thu sensitivity, representativity scalars, per-init squared errors |
| `output/reports/t006_grid_checks.md` | grid/input checks written BEFORE any metric (incl. the empirical valid-time alignment check) |
| `output/images/02_t006_*.png` | figures (book notebook `02_t006_ens_vs_ext_rmse.ipynb`) |
| `wfe/forecast_eval.py` + `tests/test_forecast_eval.py` | lead-day/paired-RMSE helpers + tests |
| `data/catalog.yaml` | read-only catalog entries `external_ifs_ens_de`, `external_ifs_ext_de`, `external_era5_de_6h` with fingerprints |
