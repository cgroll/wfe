---
id: L-007
date: 2026-12-24
type: main
status: assessed
workstream: "main — T-006 IFS ENS vs IFS Extended Range: paired RMSE on Germany-mean daily T2M (local read-only holdings; 1232 paired inits 2022-03-07..2026-06-26; ERA5 DE truth on the 35x37 fine and 6x7 coarse grids)"
tickets: ["T-006"]
tags: [grid-representativity, model-comparison, identical-grid, regional-mean, germany-mean, rmse, paired-bootstrap, mse-decomposition, cross-term, sign-flip, ensemble-mean, value-add, control-vs-mean, product-era, confounding, member-count, era-split, sensitivity, ext-only, negative-result, guardrail, outside-root-guard, path-resolution, external-datasets, catalog, review-follow-up, independent-verification]
milestone: "M2"
outcome: "partly"
context: "T-006 compared IFS ENS (35x37 grid, lead days 1-15, instantaneous t2m 3-hourly to 144 h then 6-hourly) against IFS Extended Range (6x7 grid, lead days 1-46, native S2S 24 h mean t2m) as Germany-mean daily T2M series against ERA5 DE truth, on 1232 paired common init days 2022-03-07..2026-06-26 (all Ext inits have an ENS counterpart). Two evaluations were stored: headline (each model on its native grid vs the fine 35x37 truth) and an identical-grid sensitivity (both models aggregated on the same 6x7 Ext points vs the coarse truth — well-defined because the Ext grid is an exact subset of the ENS/ERA5 grid points). Uncertainty: paired bootstrap over inits, 5000 replicates, seed 20261224, iid and calendar-month block CIs. Extras: control-vs-mean value-add, Ext era split (51 vs 101 members), Mon/Thu-only sensitivity, Ext-only days 16-46. Independent review (review_t006_scratch/independent_check.py) recomputed everything from scratch — own sin-bound cell weights, own bootstrap (seed 999, 2000 reps), own valid-time/schedule/member scans — reproducing all stored series to ~1e-13 K, all curves to ~1e-15, and all 51 report-fidelity checks with 0 mismatches; the L-006 helper-independence rule was applied. Review follow-up (guardrail-relevant): the catalog outside-root guard was hardened (resolve before check, tests pinned) and the read-only external holdings moved to a sanctioned external_datasets catalog section that no sync/pull operation can write through."
why: "Measured (stored artifacts, reviewer-reproduced): the day-1 headline Ext-ENS RMSE gap of +0.208 K shrinks to +0.043 K on identical grids (~79% of it is grid representativity, not model difference); the coarse-minus-fine Germany-mean residual has bias +0.282 K / RMSE 0.361 K (corr 0.9996); day 15 has OPPOSITE signs — headline Delta = -0.051 K (Ext better) vs same-grid +0.028 K (Ext worse). Mechanism measured exactly on the stored per-init series (decomposition identity holds to ~1e-16): headline error = same-grid error e_s + representativity residual r, so the headline MSE difference = same-grid difference + MSE(r) + 2*mean(e_s*r) + the ENS grid-switch term; the cross term 2*mean(e_s*r) is negative on days 2-15 (day 15: -0.269 K^2, dominated by the bias product 2*mean(e_s)*mean(r) = -0.435 K^2 — Ext's growing cold bias x the coarse grid's warm representativity bias — partly offset by 2*cov(e_s,r) = +0.166 K^2). Measured: ensemble-mean value-add ~0/negative at day 1, +0.992 K (ENS) / +1.028 K (Ext) at day 15, Ext +0.853 K averaged over days 1-46. Measured: product-era discontinuities in the local holdings (Ext member count 51->101 on 2023-06-28; Ext init schedule Mon/Thu->daily on 2023-07; ENS lead resolution 3h->6h after 144 h) with era and period perfectly confounded, so the member-count effect is not identifiable from these holdings. Presumed: that the same-grid residual (mean +0.042 K) is a genuine model-physics difference — it still bundles temporal sampling (stored 8-step-vs-4-step ENS sensitivity mean |Delta| 0.128 K, larger than +0.042 K), ensemble size and model configuration; and any deeper attribution of why the Ext cold bias grows with lead time."
revisit_if: "Whenever two models or products on different grids are compared (always identical-grid or an explicit representativity decomposition — never headline-only); when new holdings are catalog-registered (scan for product-era discontinuities: member counts, init schedules, lead resolution — carry them as sensitivities, not effects); when T-007 runs member-based scores on these holdings; if the resolve-before-check guard in wfe/catalog.py or the external_datasets section is refactored; before trusting any single-curve model comparison."
---

# L-007: A regional mean on different grids is not the same quantity — grid representativity dominates cross-grid model comparisons, and headline vs same-grid verdicts can have opposite signs

> **Cockpit one-liner:** comparing IFS ENS (35x37) vs IFS Extended Range (6x7)
> as native-grid Germany means, the day-1 RMSE gap of +0.208 K is ~79% grid
> representativity (same-grid: +0.043 K), and at day 15 the headline says Ext
> better (-0.051 K) while the identical-grid comparison says Ext worse
> (+0.028 K) — opposite signs, via the cross term between model error and the
> representativity residual (measured decomposition, identity exact to 1e-16).
> Rule, extending L-006 from weights to the compared quantity itself: a
> regional mean on different grids is NOT the same quantity — compare models
> on identical grids OR show the decomposition, never headline curves alone.
> Also measured: ensemble-mean value-add grows from ~0 (day 1) to ~+1.0 K
> (day 15); local holdings carry product-era discontinuities (Ext members
> 51->101 on 2023-06-28, schedule Mon/Thu->daily 2023-07, ENS leads 3h->6h
> after 144 h) that are perfectly confounded with period — report era splits
> as sensitivities, not member-count effects. Process (guardrail-relevant):
> the catalog outside-root guard was bypassable via relative ../ paths — fixed
> by resolving before checking, tests pinned; external holdings now live in a
> sanctioned external_datasets section no sync/pull can write through.

## 1. Hypothesis
We believed (T-006 setup, building on L-001/L-005 grid-check discipline and
the L-006 weighting rule): aggregating each model on its own native grid with
full-grid-equivalent cell-area weights and comparing the resulting
Germany-mean daily T2M **series** makes the two models comparable, so the
paired RMSE difference Ext − ENS per lead day measures the model/product
difference. We wanted to test this because the user asked whether and where
IFS Extended Range deviates from IFS ENS — Ext is the product of interest for
weeks 3–6. Success criterion (written before building,
T-006): paired RMSE-per-lead-day curves on identical (init, valid-day)
samples with an uncertainty-backed statement of where Ext deviates from ENS
(days 1–15) and an Ext-only skill curve for days 16–46; all grid-checked, all
written claims verified against stored outputs.

## 2. Experiment
Setup (DVC stage `t006_ens_vs_ext_rmse`, `pipeline/01_t006_ens_vs_ext_rmse.py`;
helpers `wfe/forecast_eval.py` for lead-day conventions and the paired
bootstrap, `wfe/germany_mean.py` weights per the L-006 rule): local read-only
holdings, catalog-registered as `external_datasets` entries with fingerprints
(`external_ifs_ens_de`: 2081 inits 2020-10-15..2026-06-26, 35x37, leads 0–360 h;
`external_ifs_ext_de`: 1233 files 2022-03-07..2026-06-26, 6x7, t2m leads
24–1104 h daily = lead days 1–46 as native S2S 24 h means; `external_era5_de_6h`
truth 2018-10..2026-07). Sample: **1232 common init days
2022-03-07..2026-06-26**, paired per (init, valid day). Lead day L = UTC day
init+(L-1); valid-time alignment verified empirically BEFORE any metric
(offset-0 RMSE minimum vs ±1 day; `output/reports/t006_grid_checks.md`).
**Two evaluations stored:** (a) *headline* — each model on its native grid vs
the same fine 35x37 truth; (b) *identical-grid sensitivity* — both models
aggregated on the same 6x7 Ext points (same weights, same coarse truth, same
samples). Uncertainty: paired bootstrap over inits, 5000 replicates, seed
20261224, iid and calendar-month block CIs (consecutive inits share valid
times, so the block variant is the honest one at long leads). Extras:
control-vs-mean value-add, Ext era split (51 vs 101 members), Mon/Thu-only
sensitivity, Ext-only days 16–46. Independent review
(`review_t006_scratch/independent_check.py`): from-scratch recomputation with
**own** sin-bound weights and **own** bootstrap (seed 999, 2000 reps) — per
the L-006 rule that independence must extend to helpers; all stored series
reproduced to ~1e-13 K, all stored curves to ~1e-15, 51 report-fidelity
checks with **0 mismatches**, fingerprints hash-matched for all three
holdings.

## 3. Result
**Result 1 — grid representativity dominates the short-lead headline
(MEASURED).** Day 1: headline Δ = **+0.208 K** (block 95% CI [+0.142, +0.269])
vs identical-grid Δ = **+0.043 K** ([+0.007, +0.078]) — **~79% of the headline
gap vanishes on identical grids** ((0.208−0.043)/0.208 = 0.793). Cause,
measured: the 6x7 Germany mean differs from the 35x37 one by bias **+0.282 K**,
RMSE **0.361 K** over 1587 paired valid days (corr 0.9996) — the residual
inflates the Ext-vs-fine-truth RMSE at short leads. Rule: compare models on
identical grids OR show the representativity term explicitly; a Germany mean
on different grids is not the same quantity (extends L-006 from the weights to
the compared quantity itself).

**Result 2 — headline and same-grid verdicts can have OPPOSITE signs
(MEASURED).** Day 15: headline Δ = **−0.051 K** (Ext *better*; block CI
[−0.103, −0.002]) while same-grid Δ = **+0.028 K** (Ext *worse*; block CI
[−0.003, +0.059]). Negative result, explicit: on days 2–14 the headline
block-CI includes zero (no significant headline difference), while the
same-grid Δ is positive on all 15 days (mean **+0.042 K**, block-CI excludes
zero on 12 of 15) — the representativity residual partly **cancels** the small
model difference in the headline evaluation. Mechanism, measured exactly on
the stored per-init series (decomposition identity verified to ~1e-16; MSE
space, K²):

| term | day 1 | day 15 |
|---|---|---|
| same-grid ΔMSE (Ext−ENS, both on 6x7) | +0.029 | +0.153 |
| + cross term 2·mean(e_s·r) | +0.046 | **−0.269** |
| + representativity variance MSE(r) | +0.134 | +0.133 |
| + ENS grid-switch term MSE(e_ENS,coarse)−MSE(e_ENS,fine) | −0.022 | −0.300 |
| = headline ΔMSE | +0.187 | **−0.283** |

At day 15 the cross term splits into bias product 2·mean(e_s)·mean(r) =
**−0.435** (Ext same-grid cold bias mean(e_s) = −0.760 K × coarse-minus-fine
warm bias mean(r) = +0.286 K) and 2·cov(e_s,r) = +0.166 — the two biases
partially cancel in the headline evaluation, flipping the sign. Consequence:
model comparisons must show the decomposition, not just headline curves.
![RMSE curves](../output/images/02_t006_rmse_curves_paired.png)
![Difference curve](../output/images/02_t006_diff_ext_minus_ens.png)
![Representativity](../output/images/02_t006_representativity.png)

**Result 3 — ensemble-mean value-add grows with lead time (MEASURED).**
Value-add = RMSE(control) − RMSE(mean): day 1 ≈ 0/negative (ENS **−0.009 K**,
Ext +0.001 K; explicit negative result — the control is marginally *better* on
days [1,2,3,4] for ENS and [2,3] for Ext), growing to **+0.992 K (ENS) /
+1.028 K (Ext)** at day 15; Ext mean value-add **+0.853 K** averaged over days
1–46 (+1.138 K over days 41–46). Mean over days 1–15: ENS +0.358 K, Ext
+0.367 K (Ext block-CI excludes zero on 11 of 15 days).
![Control vs mean](../output/images/02_t006_control_vs_mean.png)

**Result 4 — product-era discontinuities must be carried as sensitivities
(MEASURED).** The local holdings contain: Ext member count **51 → 101 on
2023-06-28** (137 vs 1095 inits); Ext init schedule **Mon/Thu → daily on
2023-07** (the ticket's Mon/Thu assumption was wrong — verified against the
holding; main sample uses all common inits, Mon/Thu-only sensitivity stored:
conclusion unchanged, mean Δ +0.000 vs +0.008 K); ENS lead resolution **3 h →
6 h after 144 h** (ticket said 3 h throughout — wrong; the 4-synoptic-step
convention is unaffected, the 8-step sensitivity exists only for days 1–6).
**Era and period are perfectly confounded** — every 51-member init predates
every 101-member init — so the member-count effect **cannot be isolated**
from these holdings. Explicit negative result: the era split shows no
consistent "more members → lower RMSE" pattern (101-member era lower on 15 of
46 comparable lead days, higher on 31; e.g. day 1: 0.513 vs 0.557 K; day 46:
3.149 vs 2.996 K). Era splits are reported as **sensitivity, not as
member-count effects**.

**Result 5 — Ext-only leads days 16–46 (MEASURED; explicit negative result:
no ENS counterpart exists there, no comparison is possible).** RMSE rises from
**2.769 K (day 16)** to **3.013 K (day 46)**, flattening at ≈ **3.0 K** from
~day 25 (mean over days 26–46 = 3.001 K); n drops to 1222 at day 46 (ERA5
record ends 2026-07-31). Factor 5.5× the day-1 RMSE (0.553 K).
![Ext-only tail](../output/images/02_t006_ext_only_1_46.png)

**Result 6 — process, guardrail-relevant (MEASURED).** The catalog
outside-root guard was **bypassable via relative `../` paths** (a relative
escape was not caught by the inside-root check). Fixed by **resolving the
candidate path before the check** (`wfe/catalog.py::_stored_local_path`:
absolute paths, relative `..` escapes and symlink escapes all raise now),
pinned by tests (`test_register_rejects_relative_parent_escape`,
`_nested_relative_escape`, `_symlink_escape`). The read-only external holdings
were moved to a sanctioned **`external_datasets`** catalog section
(deliberately no `local_path`/`cloud_path`, so **no sync/pull/resolve
operation can write through**; registered via `register_external_dataset()`,
verified via `verify_external_checksum()` — reviewer: hash_match=True for all
three).

## 4. Concept explanation (mandatory)
**Concept A — why a regional mean on different grids is not the same quantity,
and how the sign flips.** Let T_f be the fine-grid truth and T_c = T_f + r the
coarse-grid truth of the *same* region, where r is the representativity
residual (measured here: bias +0.282 K, RMSE 0.361 K — the coarse 6x7 mean is
systematically warmer and smoother than the fine 35x37 mean). The Ext model
lives on the coarse grid, so its headline error against the fine truth is
exactly **e_h = Ext_c − T_f = (Ext_c − T_c) + r = e_s + r**: the same-grid
error *plus* the grid-quantity residual. Squaring and averaging gives the
exact decomposition

MSE(e_h) = MSE(e_s) + **MSE(r)** + **2·mean(e_s·r)**,

and the headline model difference additionally contains the ENS grid-switch
term (ENS is evaluated on the fine grid in the headline, on the coarse grid in
the same-grid evaluation). Two consequences, both measured above: (i) MSE(r)
is always positive and at short leads dwarfs the model difference — day 1:
+0.134 K² of representativity variance vs +0.029 K² same-grid difference;
(ii) the cross term 2·mean(e_s·r) = 2·mean(e_s)·mean(r) + 2·cov(e_s,r) can be
**negative** — when the model's bias and the grid residual's bias have
opposite signs they partially cancel (day 15: Ext cold bias −0.760 K × coarse
warm bias +0.286 K → bias product −0.435 K²), and the headline verdict can
flip sign relative to the same-grid verdict. The cross term is negative on
days 2–15 here (−0.087 K² at day 2 growing to −0.269 K² at day 15). Which
evaluation is *relevant* depends on the application: a user of the Ext
Germany-mean value against the actual fine-scale Germany mean sees the
headline numbers; a model-physics comparison needs the same-grid numbers — but
neither may be reported without the other and the decomposition.

```mermaid
flowchart TB
    A[Two models on different native grids<br/>ENS 35x37 vs Ext 6x7] --> B{How to compare?}
    B -->|headline: each vs fine truth| C["Headline error = same-grid error e_s + residual r<br/>MSE picks up MSE(r) + 2*mean(e_s*r)<br/>= model difference MIXED with grid-quantity difference"]
    B -->|identical grid: both on 6x7 points| D[Same-grid error e_s only<br/>model/product difference isolated]
    C --> E["Day 1: +0.208 K headline vs +0.043 K same-grid<br/>~79% representativity (MSE(r) dominates)"]
    C --> F["Day 15: -0.051 K headline vs +0.028 K same-grid<br/>OPPOSITE SIGN via negative cross term<br/>(cold model bias x warm grid residual)"]
    D --> G[Rule: identical grids OR show the decomposition<br/>a regional mean on different grids is NOT the same quantity]
```

**Concept B — why era and period confounding makes the member-count effect
unidentifiable.** The holding changed its Ext ensemble size exactly once, on a
single date (51 → 101 members on 2023-06-28). Every 51-member init therefore
predates every 101-member init: the two eras differ not only in member count
but also in *which years, seasons and weather regimes* they contain, and in
truth coverage. With one discontinuity and no overlap, no contrast inside the
holding separates "more members" from "different period" — the effect is not
identifiable, only the era *split* is computable. The correct use of an era
split is a **sensitivity** ("does the conclusion change across eras?" —
measured: no consistent pattern, 15 of 46 days lower, 31 higher), never an
**effect estimate** ("how much do 50 more members help?"). The same scan
applies to every holding at registration: member counts, init schedules, lead
resolution are product-era properties, and the catalog fingerprint captures
bytes, not semantics — the grid checks caught all three discontinuities as
WARN/NOTE items *before* any metric.

```mermaid
flowchart TB
    A[Product-era discontinuities found in the holdings<br/>Ext members 51->101 on 2023-06-28 · Ext schedule Mon/Thu->daily 2023-07 · ENS leads 3h->6h after 144 h] --> B{Can the member-count effect be isolated?}
    B -->|every 51-member init predates every 101-member init| C[No: era and period perfectly confounded<br/>climate/period differences inseparable from member count]
    C --> D[Correct: era split as SENSITIVITY<br/>measured: no consistent more-members-lower-RMSE pattern<br/>101-era lower on 15 of 46 days, higher on 31]
    C --> E[Wrong: era split read as member-count EFFECT<br/>not identifiable from this holding]
```

**Concept C — why the ensemble-mean value-add grows with lead time.** At short
leads all members are still close to the truth and to each other; averaging
them smooths exactly the small-scale detail that is still predictable, so the
control run can be marginally better (measured: value-add −0.009 K ENS at day
1, negative on days 1–4). At long leads the members diverge chaotically; the
control is one arbitrary realization with a large error, while the mean
averages out the unpredictable component and keeps the predictable signal
(measured: +0.992 K ENS / +1.028 K Ext at day 15, +1.138 K Ext averaged over
days 41–46). The value-add therefore grows with lead time and saturates where
predictability is exhausted — read together with the spread (t2m_std;
member-based scores are T-007).

```mermaid
flowchart LR
    A[Short leads: members close to truth and each other<br/>averaging smears still-predictable detail] --> B[Control marginally better or equal<br/>measured: -0.009 K ENS / +0.001 K Ext at day 1]
    C[Long leads: members diverge chaotically<br/>averaging removes the unpredictable component] --> D[Mean clearly better<br/>measured: +0.992 K ENS / +1.028 K Ext at day 15]
```

Why it behaved this way in our case: the two holdings come from different
product lines (15-day ENS vs 46-day extended range) on different grids and with
different native time sampling (instantaneous 3/6-hourly vs S2S 24 h means) —
every one of those differences enters a naive headline comparison as if it
were model physics. Only the identical-grid sensitivity (possible because the
Ext grid is an exact subset of the ENS/ERA5 grid) and the exact decomposition
separate them.

## 5. Assessment and consequence
Progress: T-006 works end to end — paired curves with block-bootstrap
uncertainty, identical-grid sensitivity, exact measured decomposition,
Ext-only tail, control-vs-mean, era and Mon/Thu sensitivities — independently
reviewed from scratch (helpers included, per L-006) with all claims verified
against stored artifacts; the guardrail follow-up is fixed and test-pinned.
Dead ends (kept in section 3): the headline native-grid comparison read as a
model difference (plausible-looking, mostly representativity at day 1, wrong
sign at day 15); era splits read as member-count effects (not identifiable);
the pre-fix outside-root guard (bypassable via relative `../`). Consequences:
1. **Comparison rule (extends L-006):** models on different grids are compared
   on identical grids OR with the representativity decomposition shown
   explicitly — never headline curves alone; a regional mean on different
   grids is not the same quantity.
2. **Model comparisons show both evaluations plus the decomposition**; sign
   flips between headline and same-grid verdicts are possible (measured at day
   15) and must be expected, not treated as anomalies.
3. **Holdings scanning at registration:** member counts, init schedules, lead
   resolution are checked for discontinuities before any metric; era/period
   confounding means era splits are sensitivities, never effect claims.
4. **Guardrail:** catalog paths are resolved before the inside-root check
   (absolute, `..` and symlink escapes all raise; tests pinned); read-only
   outside-root holdings live only in `external_datasets`, which no
   sync/pull/resolve operation can write through.
5. **T-007 inheritance:** member-based scores on these holdings must use the
   same identical-grid-or-decompose discipline and era-aware sampling.
Decision records affected: none changed (the guard fix enforces the existing
project.yaml rule "writes stay inside the project folder"; no guardrail was
relaxed — the external_datasets section formalizes the already-allowed
read-only sibling access).
- [x] Dead end: archived, learning kept
- [x] Progress: promoted with tests and independent review
- [ ] Updated: `PROJECT.md` · decision record · `pm/transfer.md` · cockpit

## 6. Open questions
- Mechanism attribution of the growing Ext same-grid cold bias (mean(e_s)
  −0.76 K by day 15 vs the coarse truth): model configuration, drift, or a
  property of the coarse-grid truth itself? Presumed, not isolated.
- Can the same-grid residual (mean +0.042 K) be decomposed further into
  temporal sampling vs ensemble size vs configuration? The stored 8-step-vs-
  4-step sensitivity (mean |Δ| 0.128 K) is larger than the residual itself —
  likely not isolable without members (T-007/WB2).
- Is the ≈3.0 K flattening of the Ext-only curve the climatological-error
  level for this sample (i.e., where Ext stops adding skill)? A
  climatology-reference RMSE curve was not computed in T-006.
- Day-15 headline significance is marginal (block CI [−0.103, −0.002]; the
  reviewer's own bootstrap block CI [−0.1006, −0.0000] touches zero) — treat
  as suggestive, not established.
- Should "identical-grid or decomposition" become a standing item on the
  review checklist (the way the L-006 helper-independence item was proposed)?
- Does the negative cross term / sign-flip behavior also appear for other
  variables (ws10) or regions, or is it specific to T2M over Germany?
- Ext file attr `box` inconsistency (says lat 47.0–55.5, grid starts at
  48.0 N) is documented — do any downstream consumers read the attr instead of
  the actual coordinates?
