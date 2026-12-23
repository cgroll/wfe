# T-004 Brier report — p10-quantile vs absolute-frost event (IFS ENS members vs ERA5, WB2 europe box)

Generated: 2026-12-23 17:43 UTC by `pipeline/01_evaluate_t004_brier.py` (DVC stage `evaluate_t004_brier`).

## 1. Setup

| aspect | value |
|---|---|
| forecast | `wb2_ifs_ens_t2m_members_europe_2022m01` — IFS ENS **member-level** T2M (sha 2435eef38dc85426…), 20 daily 00 UTC inits 2022-01-01T00:00:00.000000000 .. 2022-01-20T00:00:00.000000000, 61 leads (0..360 h), 50 members, WB2 europe box (27x37 = 999 points) |
| truth | `wb2_era5_t2m_europe_2022m01_truth` — ERA5 6-hourly T2M at all valid times (sha ba3d65881ef9e0c6…) |
| climatology | `era5_t2m_p10_climatology_europe_1991_2020` — own p10 quantile climatology of T2M, ERA5 1991–2020, per grid point x canonical day-of-year x synoptic hour (sha 9111b88d73cb2299…); reference frequencies from `wb2_era5_t2m_europe_clim_1991_2020` (sha 72988242c0ee6449…) |
| event p10 (D-001 main) | T2M < climatological p10 quantile, looked up per valid time (init + lead) — 'locally unusually cold' |
| event frost (D-001 sensitivity) | T2M < 273.15 K absolute |
| forecast probability | fraction of the 50 members below the threshold |
| aggregation | per init: spatial latitude-weighted mean of (p - o)^2 over the europe box (WB2 semantics); then mean over init times → Brier score per lead time |
| BSS reference | climatological event frequency per grid point x canonical day-of-year x synoptic hour (ERA5 1991–2020 subset), gathered at valid times; BSS = 1 − BS/BS_ref per lead, mean-over-leads BSS = ratio of lead-means |
| grid assertions | **PASSED** (26 checks, 2 expected warnings) BEFORE any metric — `output/reports/t004_grid_checks.md` (L-001 rule) |

## 2. Brier score, Brier Skill Score and base rates per lead time

| lead [h] | 0 | 6 | 24 | 72 | 120 | 240 | 360 | mean over leads |
|---|---|---|---|---|---|---|---|---|
| Brier p10 | 0.0360 | 0.0248 | 0.0314 | 0.0449 | 0.0533 | 0.0763 | 0.0749 | 0.0596 |
| Brier frost | 0.0334 | 0.0217 | 0.0292 | 0.0390 | 0.0521 | 0.0938 | 0.1037 | 0.0684 |
| BS_ref p10 (climatology) | 0.0762 | 0.0805 | 0.0787 | 0.0821 | 0.0877 | 0.0839 | 0.0651 | 0.0774 |
| BS_ref frost (climatology) | 0.1141 | 0.1168 | 0.1122 | 0.1105 | 0.1124 | 0.1107 | 0.1015 | 0.1066 |
| BSS p10 | +0.527 | +0.692 | +0.601 | +0.453 | +0.393 | +0.091 | -0.150 | +0.229 |
| BSS frost | +0.707 | +0.814 | +0.740 | +0.647 | +0.536 | +0.153 | -0.022 | +0.358 |
| base rate p10 | 0.0828 | 0.0882 | 0.0858 | 0.0901 | 0.0972 | 0.0924 | 0.0689 | 0.0842 |
| base rate frost | 0.3488 | 0.3666 | 0.3581 | 0.3733 | 0.3897 | 0.4054 | 0.4072 | 0.3626 |
| ref base rate p10 | 0.1000 | 0.1000 | 0.1000 | 0.1000 | 0.1000 | 0.1000 | 0.1000 | 0.1000 |
| ref base rate frost | 0.3644 | 0.3759 | 0.3653 | 0.3675 | 0.3716 | 0.3848 | 0.3960 | 0.3574 |

BSS = 1 − BS/BS_ref per lead; the mean-over-leads column for BSS rows is the ratio of lead-means (1 − mean(BS)/mean(BS_ref)). Full curves (all leads) plus per-grid-point event frequency maps: `data/processed/t004_brier_per_lead.nc`.

## 3. Reliability summary per lead-time group

Count-weighted mean |mean forecast probability − observed frequency| over non-empty bins (0 = perfectly calibrated); pooled over inits and grid points within the group. **Caveat (reviewer follow-up F3):** this count-weighted gap is NOT base-rate-normalized — it mechanically favors events whose probability mass sits in the extreme bins 0/9, where p ≈ o ≈ 0 or p ≈ o ≈ 1 score ~0 trivially. Read it together with the bin-mass table below and the BSS (which normalizes by the reference) before comparing variants.

| lead group | variant | non-empty bins | mean calibration gap | max gap | bin0 share | bin9 share | mid-bin share |
|---|---|---|---|---|---|---|---|
| 0-72h | p10 | 10/10 | 0.0271 | 0.2277 | 84% | 6% | 10% |
| 0-72h | frost | 10/10 | 0.0209 | 0.1525 | 54% | 37% | 8% |
| 78-144h | p10 | 10/10 | 0.0363 | 0.2081 | 75% | 4% | 22% |
| 78-144h | frost | 10/10 | 0.0238 | 0.0983 | 47% | 33% | 20% |
| 150-240h | p10 | 10/10 | 0.0442 | 0.1861 | 63% | 1% | 36% |
| 150-240h | frost | 10/10 | 0.0238 | 0.0684 | 38% | 26% | 36% |
| 246-360h | p10 | 10/10 | 0.0819 | 0.4128 | 43% | 0% | 57% |
| 246-360h | frost | 10/10 | 0.0356 | 0.0742 | 32% | 21% | 47% |

Full bin statistics (counts, observed frequencies, mean forecast probabilities per bin): `data/processed/t004_reliability_bins.nc`; diagrams in the book notebook `book/notebooks/02_brier_event_definition.ipynb`.

## 4. What the event definition changes (written comparison, task 5)

**Base rates and spatial structure (computed from the stored frequency maps).** The p10 event fires with mean observed frequency **0.084** over leads; per grid point the frequency ranges **0.00–0.47** with median **0.06** — 12% of grid points never fire and 82% exceed 1%, so the p10 event is **not** spatially uniform. The frost event fires with mean frequency **0.363** and is **bimodal**: median grid-point frequency **0.42**, 27% of grid points never fire and 14% fire in ≥90% of all init×lead pairs. This heterogeneity is real meteorology, not an artifact: January 2022 was **+0.57 K warmer** than the 1991–2020 January climatology over the box (box means 275.83 K vs 275.26 K, latitude-weighted, computed from the stored truth and climatology subset), which depresses both event frequencies below their climatological references (mean reference probability at the valid times: p10 0.100, frost 0.357).

**Where the probability mass sits (computed from the stored bin counts).** In the 0–72 h group the p10 mass is **more concentrated in the lowest bin** (84% in bin 0, 6% in bin 9, 10% in mid bins), while the frost mass is **bimodal across the extreme bins** (54% in bin 0 **and** 37% in bin 9, 8% mid) — matching the bimodal frequency map. With lead time the p10 mass spreads into mid bins (57% mid in 246-360h) while frost keeps 53% in the extreme bins. (An earlier draft of this report claimed the opposite — frost 'rare at most grid points' with p10 'spreading mass across more bins'; the stored bins show the reverse, reviewer follow-up F2.)

**Brier level and skill — raw BS with its caveat, then BSS.** Mean over leads: raw BS p10 **0.0596** vs frost **0.0684** (raw ranking favors p10), but raw BS across different base rates is not comparable — the uncertainty term base_rate·(1−base_rate) alone is 0.0771 (p10) vs 0.2311 (frost). The **Brier Skill Score vs the climatological reference** (reference probability = climatological event frequency per grid point x canonical day-of-year x synoptic hour, gathered at valid times; BSS = 1 − BS/BS_ref, mean over leads as ratio of lead-means) gives **p10 +0.23 vs frost +0.36** — this **reverses the raw-BS ranking**: frost is more skillful than climatology despite the higher raw BS. Per lead, frost has higher skill at short leads (0 h: +0.71 vs +0.53) and **both variants drop below climatology at 360 h** (p10 -0.15, frost -0.02); negative-skill leads: p10 16/61, frost 3/61. Mean BS_ref: p10 0.0774, frost 0.1066.

**Reliability — with the base-rate caveat (reviewer follow-up F3).** The count-weighted calibration gap averages **0.0474 (p10) vs 0.0260 (frost)** over lead groups, but this gap is **not base-rate-normalized**: it mechanically favors events whose mass sits in the extreme bins 0/9, where p ≈ o ≈ 0 or p ≈ o ≈ 1 score ~0 trivially. Both variants are extreme-bin dominated (0–72 h: p10 90% in bins 0+9, frost 92%), so the gap mostly reflects mid-bin behavior and the raw gap comparison alone cannot rank calibration across events. The BSS above — which normalizes by the climatological reference — is the fairer cross-event comparison; per-group gaps and bin masses are in section 3.

**Consequence for D-001.** The sensitivity run quantifies how strongly scores, skill and reliability depend on the event definition: the quantile event is comparable across space and season by construction (reference frequency ≈ 0.10 everywhere), while the absolute threshold is application-near (frost) but degenerate where it never fires (27% of grid points here). On raw BS the p10 event looks better; on BSS vs climatology the frost event is more skillful (especially at short leads) — the ranking depends on the reference, which is exactly the evidence base D-001's revisit clause asks for (e.g. application use cases that care about absolute frost).

## 5. Caveats (loud, not silent)

- **Sampling:** 20 daily inits of one winter month — reliability bins pool inits × grid points, but grid points are spatially correlated, so effective sample sizes are smaller than the bin counts suggest.
- **p10 sampling noise:** each (day-of-year, hour) climatology group has n=30 yearly samples (Feb 29: n=8); no window smoothing is applied (ticket scope) — a smoothed quantile climatology is a named follow-up. The reference frequencies inherit the same sampling noise (p10 reference ranges 0.067–0.125 around 0.10).
- **Region:** the full WB2 europe box (land + sea points); a `_land` variant is a possible follow-up.
- **Base-rate dependence:** raw BS and the count-weighted calibration gap are both base-rate-dependent (sections 3–4); BSS vs the climatological reference is the comparable quantity across variants.
- **Reference definition:** BSS uses the per-grid-point x day-of-year x hour climatological frequency; a coarser reference (e.g. pooled over hours) would give different numbers — the definition is stated in the output attrs.

## 6. Reproducibility

- `make run` (DVC) reproduces download → p10 climatology → event definition → evaluation → notebook end to end; stages depend on `data/catalog.yaml` (ADR-003).
- All paths via `wfe/paths.py` + the catalog; grid assertions run before any metric and are saved to `output/reports/t004_grid_checks.md`.
- Total stage runtime: 4.0s.
