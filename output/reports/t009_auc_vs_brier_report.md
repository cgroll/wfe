# T-009: ROC-AUC vs Brier score — head-to-head on the T-007 example data

Generated 2026-12-24 09:32 UTC by `pipeline/01_t009_auc_vs_brier.py` from the RE-OPENED stored
artifacts (`data/processed/t009_auc_vs_brier.nc`, `data/processed/t007_*.nc`) — every
number below is computed from those files at generation time (L-005 rule).

Event: **Germany-mean daily T2M < p10** (T-005 climatology), forecast probability =
member fraction of the 50 members below the valid-day p10; IFS ENS days 1–15 vs IFS
Extended Range days 1–46, 22 common inits 2021-02-01..2021-04-15.

## 1. ROC-AUC pooled over init × lead-day pairs

| pool | n pairs | n events | AUC | 95% CI (week-block over inits) | 95% CI (iid over pairs) |
|---|---|---|---|---|---|
| ens:days 1-15 | 330 | 81 | 0.900 | [0.830, 0.960] | [0.866, 0.930] |
| ext:days 1-15 | 330 | 81 | 0.900 | [0.830, 0.960] | [0.866, 0.930] |
| ext:days 16-46 | 682 | 192 | 0.586 | [0.486, 0.680] | [0.536, 0.634] |
| ext:days 1-46 | 1012 | 273 | 0.716 | [0.658, 0.773] | [0.681, 0.750] |

**Sample-size problem (stated loudly):** the Germany-mean event gives ONE (p, o) pair
per init × lead day — **n = 22 pairs per lead day**, of which only 4–6 are events on the common days 1–15 (ENS and Ext have identical occurrences there) and 4–9 in the Ext-only tail 16–46.
The mean week-block 95% CI width per lead day is **0.28 (ENS)** / **0.28 (Ext, days 1–15)** — i.e. a per-lead-day AUC is barely
informative on its own. Pooling over lead days raises n but the pairs are serially
correlated (shared valid days), so the week-block-over-inits CI (not the iid one) is
the honest uncertainty.

**Zero-width CIs on perfectly separated days (measured):** on lead days [2, 3, 4] (ENS; Ext days 1–15: [2, 3, 4]) the forecasts separate events perfectly (AUC = 1.00) and the bootstrap CI is degenerate [1.00, 1.00] — **the bootstrap cannot express uncertainty under perfect separation**. The mean week-block CI width is therefore stated both ways: **0.28 including** those days and **0.35 excluding** them (ENS days 1–15; Ext days 1–15: 0.28 incl. / 0.35 excl.) — the headline noise figure is not optimistic.

## 2. Head-to-head per lead day: AUC vs BS vs BSS (common lead days 1–15)

| lead day | AUC ENS | AUC Ext | AUC CI (block) ENS | AUC CI (block) Ext | BS ENS | BS Ext | BSS ENS | BSS Ext | rank agree |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 0.990 | 0.990 | [0.96, 1.00] | [0.96, 1.00] | 0.0417 | 0.0575 | +0.817 | +0.748 | no (AUC tie, BSS ENS) |
| 2 | 1.000 | 1.000 | [1.00, 1.00] | [1.00, 1.00] | 0.0000 | 0.0000 | +1.000 | +1.000 | yes |
| 3 | 1.000 | 1.000 | [1.00, 1.00] | [1.00, 1.00] | 0.0008 | 0.0005 | +0.996 | +0.998 | no (AUC tie, BSS Ext) |
| 4 | 1.000 | 1.000 | [1.00, 1.00] | [1.00, 1.00] | 0.0377 | 0.0343 | +0.803 | +0.821 | no (AUC tie, BSS Ext) |
| 5 | 0.976 | 0.976 | [0.92, 1.00] | [0.92, 1.00] | 0.0617 | 0.0622 | +0.679 | +0.676 | no (AUC tie, BSS ENS) |
| 6 | 0.988 | 0.988 | [0.95, 1.00] | [0.95, 1.00] | 0.0501 | 0.0494 | +0.739 | +0.743 | no (AUC tie, BSS Ext) |
| 7 | 0.931 | 0.938 | [0.75, 1.00] | [0.75, 1.00] | 0.0895 | 0.0853 | +0.424 | +0.451 | yes |
| 8 | 0.896 | 0.891 | [0.74, 1.00] | [0.74, 1.00] | 0.1244 | 0.1262 | +0.455 | +0.447 | yes |
| 9 | 0.740 | 0.766 | [0.47, 0.95] | [0.49, 0.97] | 0.1833 | 0.1784 | +0.197 | +0.218 | yes |
| 10 | 0.792 | 0.792 | [0.53, 1.00] | [0.53, 1.00] | 0.1623 | 0.1639 | +0.289 | +0.282 | no (AUC tie, BSS ENS) |
| 11 | 0.776 | 0.781 | [0.51, 0.96] | [0.51, 0.96] | 0.1895 | 0.1929 | +0.170 | +0.155 | no (AUC Ext, BSS ENS) |
| 12 | 0.797 | 0.792 | [0.52, 0.97] | [0.51, 0.97] | 0.1769 | 0.1774 | +0.225 | +0.222 | yes |
| 13 | 0.665 | 0.676 | [0.40, 0.88] | [0.40, 0.89] | 0.1903 | 0.1905 | +0.008 | +0.007 | no (AUC Ext, BSS ENS) |
| 14 | 0.646 | 0.639 | [0.30, 0.95] | [0.30, 0.94] | 0.1495 | 0.1526 | +0.038 | +0.019 | yes |
| 15 | 0.635 | 0.630 | [0.41, 0.90] | [0.38, 0.90] | 0.2046 | 0.2046 | +0.103 | +0.103 | yes |

Ext-only tail days 16–46 (no ENS counterpart): AUC mean 0.587 (range 0.219..0.849), mean BSS +0.138.
On common days 1–15 the models are nearly indistinguishable by both metrics (mean BS 0.1108 ENS vs 0.1117 Ext; mean BSS +0.463 vs +0.459; pooled AUC 0.900 vs 0.900) — consistent with the T-007/L-008 result.
Across the 15 common lead days, AUC and BSS agree on the per-day model ranking in **7/15 days** (stored `rank_agree`/`rank_agree_count`; documented rule: sign(Ext−ENS) equal in both metrics, exact float ties count as ties — a tie in one metric and a strict preference in the other is a disagreement; 7 days have exact AUC ties: [1, 2, 3, 4, 5, 6, 10]). The per-day AUC–BSS correlation is r = 0.94 (ENS) / 0.94 (Ext).

## 3. Murphy decomposition of the Brier score (same pairs)

BS = REL − RES + UNC, exact decomposition over the distinct forecast values; the
identity residual is verified numerically on every call (column 8, always ~0).

| lead group | n | base rate | BS | REL | RES | UNC | BS−(REL−RES+UNC) |
|---|---|---|---|---|---|---|---|
| ens:days 1-5 | 110 | 0.245 | 0.0284 | 0.0284 | 0.1852 | 0.1852 | 1.4e-17 |
| ens:days 6-10 | 110 | 0.245 | 0.1219 | 0.0734 | 0.1367 | 0.1852 | 0.0e+00 |
| ens:days 11-15 | 110 | 0.245 | 0.1822 | 0.0859 | 0.0889 | 0.1852 | -5.6e-17 |
| ens:days 1-15 (all) | 330 | 0.245 | 0.1108 | 0.0375 | 0.1119 | 0.1852 | 0.0e+00 |
| ext:days 1-5 | 110 | 0.245 | 0.0309 | 0.0218 | 0.1761 | 0.1852 | -1.4e-17 |
| ext:days 6-10 | 110 | 0.245 | 0.1206 | 0.0643 | 0.1288 | 0.1852 | 4.2e-17 |
| ext:days 11-15 | 110 | 0.245 | 0.1836 | 0.0678 | 0.0694 | 0.1852 | -2.8e-17 |
| ext:days 16-30 | 330 | 0.264 | 0.1970 | 0.0299 | 0.0270 | 0.1941 | 5.6e-17 |
| ext:days 31-46 | 352 | 0.298 | 0.2057 | 0.0199 | 0.0235 | 0.2093 | 2.8e-17 |
| ext:days 1-46 (all) | 1012 | 0.270 | 0.1722 | 0.0148 | 0.0396 | 0.1970 | 5.6e-17 |

Reading (pooled groups): for ENS days 1–15, BS = 0.1108 = REL 0.0375 − RES 0.1119 + UNC 0.1852; for Ext days 1–46, BS = 0.1722 = REL 0.0148 − RES 0.0396 + UNC 0.1970. UNC is the base-rate term (the climatology-constant forecast score) — raw BS mostly
measures how frequent the event is (L-005); RES is the discrimination-like term AUC
relates to; REL is the calibration term AUC cannot see (next section).

## 4. Demonstrated divergence: same AUC, different BS (labeled synthetic)

Controlled transformations of the STORED probabilities (synthetic demonstration, not
new forecasts). `square` (p→p²), `shrink_to_half` (p→0.5+(p−0.5)/2) and `pow0.8_calibrating`
(p→p^0.8) are strictly monotone — the ranking is unchanged, so AUC, RES and UNC are exactly
invariant (verified loudly in the code); only REL moves, hence BS — in both directions:

| case | AUC | BS | REL | RES | UNC |
|---|---|---|---|---|---|
| ens_days_1_15:identity | 0.9003 | 0.1108 | 0.0375 | 0.1119 | 0.1852 |
| ens_days_1_15:square | 0.9003 | 0.1309 | 0.0576 | 0.1119 | 0.1852 |
| ens_days_1_15:shrink_to_half | 0.9003 | 0.1389 | 0.0656 | 0.1119 | 0.1852 |
| ens_days_1_15:pow0.8_calibrating | 0.9003 | 0.1096 | 0.0363 | 0.1119 | 0.1852 |
| ens_days_1_15:constant_base_rate | 0.5000 | 0.1852 | 0.0000 | 0.0000 | 0.1852 |
| ext_days_1_15:identity | 0.9001 | 0.1117 | 0.0308 | 0.1043 | 0.1852 |
| ext_days_1_15:square | 0.9001 | 0.1337 | 0.0528 | 0.1043 | 0.1852 |
| ext_days_1_15:shrink_to_half | 0.9001 | 0.1390 | 0.0581 | 0.1043 | 0.1852 |
| ext_days_1_15:pow0.8_calibrating | 0.9001 | 0.1096 | 0.0287 | 0.1043 | 0.1852 |
| ext_days_1_15:constant_base_rate | 0.5000 | 0.1852 | 0.0000 | 0.0000 | 0.1852 |

- ENS days 1–15 pooled: AUC 0.9003 → 0.9003 (identical to 1e-12) under `square`,
  but BS 0.1108 → 0.1309 (and 0.1389 under `shrink_to_half`).
- Ext days 1–15 pooled: AUC 0.9001 → 0.9001 (identical), BS 0.1117 → 0.1337.
- A constant forecast (p ≡ base rate) has AUC = 0.50 (no discrimination at all) but
  BS = 0.1852 = UNC = 0.1852 — exactly the climatology reference BSS measures against.
- **Symmetry:** the demo works in BOTH directions — `pow0.8_calibrating` (p→p^0.8, strictly
  monotone; the stored forecasts slightly UNDERforecast, mean p 0.226 < base rate 0.245)
  is a CALIBRATING transform: it LOWERS BS 0.1108 → 0.1096 (ENS; Ext 0.1117 → 0.1096)
  at identical AUC (0.9003 → 0.9003). AUC cannot distinguish better from
  worse calibration in either direction — only BS moves (via REL).

This is the concrete case where the two metrics tell different stories: **AUC is
calibration-blind** — it sees only the ranking (a RES-like quantity), while BS sees
REL − RES + UNC, i.e. calibration + discrimination + base rate.

## 5. Grid-point-wise variant (DIFFERENT event — clearly labeled)

GRID-POINT-WISE VARIANT — a DIFFERENT event, not the Germany-mean event: grid-point daily-mean T2M < the Germany-mean daily p10 threshold of the valid day (same threshold at all 54 grid points). n = 22 inits x 54 grid points = 1188 pairs per lead day, but the base rate now varies strongly by grid point, so pooled AUC mixes spatial climatological contrast into 'discrimination'. Labels gp_* in the stored artifact; never compare gp_* AUC values with the Germany-mean AUC values as if they measured the same thing.

Measured: pooled grid-point AUC 0.916 (ENS days 1–15) / 0.795 (Ext days 1–46); mean per-lead-day week-block CI width 0.14 (vs 0.28 for the Germany-mean event at n=22) — the larger sample tightens the CI, but the event is different: the per-grid-point base rate ranges 0.05..0.45 (map stored as gp_base_rate_map_*), so pooled grid-point AUC partly measures spatial climatological contrast, not forecast discrimination.

## 6. Written answer to the user hypothesis (verified against the stored numbers)

**Hypothesis (user, 2026-12-23):** "area under the curve (ROC-AUC) is a worse measure
than Brier score" for ensemble event forecasts (member fraction like 13/50).

**Answer: refined — confirmed for this use case, with one property in AUC's favor.**

### Where the stored numbers support "AUC is worse"

1. **AUC is calibration-blind (demonstrated, section 4):** strictly monotone
   recalibrations of the stored probabilities leave AUC exactly unchanged (0.9003 → 0.9003) while BS moves (0.1108 → 0.1309); only the
   Murphy REL term moves — in BOTH directions (worsening and calibrating transforms,
   section 4). A forecast can rank days perfectly and still be badly calibrated —
   AUC cannot see that, BS can.
2. **AUC is extremely noisy on the aggregated event (measured, section 1):** n = 22 pairs
   per lead day (4–6 events on the common days 1–15; 4–9 in the Ext tail), mean week-block CI width 0.28 on the
   [0, 1] scale (0.35 excluding the zero-width perfectly-separated days [2, 3, 4] — the bootstrap cannot express uncertainty under perfect separation).
   Per-lead-day AUC on a Germany-mean event is barely informative on its
   own; BS per lead day is a mean over the same 22 pairs and — unlike AUC — is defined
   even when a lead day has few or no events.

### What speaks for AUC

3. **Base-rate independence.** Raw BS is base-rate-dominated — MEASURED (section 3):
   UNC (base rate only) = 0.1852 exceeds the ENS pooled BS 0.1108 itself, so raw BS
   comparisons across events/leads with different base rates are meaningless (L-005);
   BSS vs the climatological reference is the fair BS-based ranking metric. AUC is
   base-rate-independent **by construction** — and this is also MEASURED with the
   labeled synthetic base-rate probe (stored `br_probe_*`: ALL non-events kept, events
   thinned to 100/50/25 %, 25 seeded replicates per level — not new forecasts):

| pool | events kept | base rate | AUC (mean±std) | BS (mean) | UNC (mean) |
|---|---|---|---|---|---|
| ens_days_1_15 | all (full sample) | 0.245 | 0.900±0.000 | 0.1108 | 0.1852 |
| ens_days_1_15 | half (thinned) | 0.138 | 0.906±0.012 | 0.0818 | 0.1193 |
| ens_days_1_15 | quarter (thinned) | 0.074 | 0.897±0.017 | 0.0687 | 0.0688 |
| ext_days_1_15 | all (full sample) | 0.245 | 0.900±0.000 | 0.1117 | 0.1852 |
| ext_days_1_15 | half (thinned) | 0.138 | 0.905±0.012 | 0.0808 | 0.1193 |
| ext_days_1_15 | quarter (thinned) | 0.074 | 0.898±0.017 | 0.0663 | 0.0688 |

   AUC stays ~stable (0.900 → 0.906 → 0.897, ENS days 1–15) while the base rate
   drops (0.245 → 0.138 → 0.074) and BS follows UNC
   (0.1108 → 0.0818 → 0.0687 vs UNC 0.1852 → 0.1193 → 0.0688). Raw BS moves with the base rate; AUC does not.

### Where AUC and Brier agree (verified)

- Both rank the two models as nearly indistinguishable on common days 1–15 (section 2),
  consistent with T-007/L-008; both see skill vs climatology (pooled AUC 0.900 >> 0.5,
  mean BSS +0.463 > 0), and both degrade into the Ext tail (pooled tail AUC 0.586).
- AUC relates to the Murphy RES term (discrimination-like); BS = REL − RES + UNC contains
  it — AUC is not "wrong", it is **incomplete**: it answers only "do event days get higher
  probabilities than non-event days?", not "how good are the probabilities?".

**Practical consequence for the user's question** ("do days with higher forecast fractions
actually see more exceedances?"): that is a discrimination question — AUC answers it, but
on a Germany-mean event only with large samples (pool lead days / grid points, with the
event-definition caveat of section 5). For judging the probabilities themselves, Brier
(with the Murphy decomposition and BSS vs a stated reference) is the more informative
measure — it sees calibration, which AUC provably cannot.

## Caveats

- Single example year (2021), event-season window (elevated base rate ~0.24–0.27 vs
  climatological ~0.10) — raw BS values across lead days are not comparable (L-005).
- 22 inits; serial correlation of inits (week-block CIs reported alongside iid).
- Bootstrap CIs discard single-class replicates (counted in the artifact); with only
  4–6 events per lead day on the common days 1–15 (4–9 in the Ext tail) the per-lead-day AUC distribution is discrete and coarse.
- Zero-width CIs on perfectly separated days [2, 3, 4] (ENS): the bootstrap cannot
  express uncertainty under perfect separation — mean CI width 0.28 incl. / 0.35 excl. those days.
- The base-rate probe (section 6) is a labeled synthetic subsampling of stored pairs,
  not new forecasts.
- The grid-point-wise variant is a DIFFERENT event (section 5) — never compare its AUC
  values with the Germany-mean AUC values.
- The divergence demo (section 4) is a labeled synthetic transformation of stored
  probabilities, not a new forecast.
