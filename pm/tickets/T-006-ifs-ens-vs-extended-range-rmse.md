---
id: T-006
title: "IFS ENS vs IFS Extended Range: RMSE comparison on Germany-mean daily T2M"
state: done
milestone: M2
change: ""
learning: "L-001, L-003, L-007"
stream: main
---

# T-006: IFS ENS vs IFS Extended Range — RMSE comparison (Germany-mean daily T2M)

> **One-liner for the cockpit (L1):** when this is done, we know whether and
> where IFS Extended Range deviates from IFS ENS on Germany-mean daily
> temperature (RMSE per lead day), over their common lead range (days 1–15)
> and what Ext adds on days 16–46 where ENS does not run.

## Context
User question (2026-12-23): evaluate IFS Extended Range against IFS ENS with
an existing metric and check whether Ext deviates from ENS. Extended Range
(weeks 3–6) is the product of interest for longer lead times.

**Local data (read-only, no downloads — primary basis):**
- IFS ENS DE: `external://ifs_ens_de` (sibling-project-b),
  2081 init files **2020-10-15 – 2026-06-26** (daily), leads 0–360 h (0–15 d)
  in 3 h steps, 35×37 grid, variables `t2m_control`/`t2m_mean`/`t2m_std`.
- IFS Ext DE: `external://ifs_ext_de` (sibling-project-b), 1233 init files **2022-03-07 – ~2026-06**
  (Mon/Thu), leads 24–1104 h (**1–46 d**, daily), 6×7 grid, same variables.
- ERA5 DE truth: `external://era5_de_6h` (sibling-project-b), 2018-10 – 2026-07, 6-hourly, 35×37 grid.
- **Overlap ENS∩Ext: 2022-03 – 2026-06, common init days = Mon/Thu.**

**Known limitations to handle explicitly:**
- Local files have **no ensemble members** (control/mean/std only) → this
  ticket compares **ensemble-mean (and control) RMSE**, not probabilistic
  scores. Member-based comparison is T-007.
- Different grids (35×37 vs 6×7): comparing **Germany-mean** series makes
  them comparable; residual representativity differences must be documented
  (L-001/L-005 discipline). Grid checks before any metric.

## Task
1. Catalog-register the local holdings used (read-only entries in
   `data/catalog.yaml` with source paths + fingerprints where feasible).
2. Build **Germany-mean daily T2M** series for: ENS mean, ENS control,
   Ext mean, Ext control, ERA5 truth — per init and lead day, on common
   init days (Mon/Thu) in the overlap period. Grid assertions first
   (`wfe/data_access.py`), valid_time = init + lead alignment checked.
3. Compute **RMSE per lead day** (1–15 d) for ENS-mean vs truth and
   Ext-mean vs truth on identical init/valid-time samples; quantify the
   **difference** (Ext − ENS) with uncertainty (e.g. bootstrap over inits
   or per-init paired differences — paired because same valid times).
4. Days **16–46**: Ext-only RMSE curve (no ENS counterpart) — show where
   Ext skill decays; state explicitly that no ENS comparison exists there.
5. Small extra (cheap, informative): control vs mean RMSE for both models —
   what does the ensemble mean add over the deterministic control?
6. Book: notebook + figures (RMSE curves both models, difference curve,
   Ext-only tail) + short chapter section.

## Success criterion (proposal; written before building)
Paired RMSE-per-lead-day curves for ENS vs Ext on identical samples over the
overlap period, with a quantified, uncertainty-backed statement of where Ext
deviates from ENS (days 1–15) and an Ext-only skill curve for days 16–46;
all grid-checked, all written claims verified against stored outputs.

## Acceptance criteria
- [ ] Local holdings catalog-registered; paths via `wfe/paths.py`
- [ ] Germany-mean daily series for both models + truth, grid-checked, valid-time aligned
- [ ] Paired RMSE per lead day (1–15 d) + Ext−ENS difference with uncertainty
- [ ] Ext-only RMSE for days 16–46, labeled as no-ENS-counterpart
- [ ] Control-vs-mean extra
- [ ] Book notebook + figures + chapter section; tests for helpers
- [x] Written answer to "does Ext deviate from ENS?" verified against stored numbers

## Review result (2026-12-23, reviewer agent, independent recomputation)
No major findings. All core numbers independently reproduced from raw local
holdings at float-noise level (series ≤2.3e-13 K, curves to 4 decimals,
fingerprints match). Day-1 gap +0.208 K confirmed, ~79% grid representativity
(identical grids +0.043 K); valid-time alignment independently confirmed.
Follow-ups fixed and re-verified: I-1 'pure model difference' overclaim
reworded to model/product difference with 0.128 K temporal-sampling
sensitivity cited; I-2 day-15 headline significance stated; I-3 era/period
confound explicit; I-4 wording nits corrected; catalog outside-root guard
hardened against ../ and symlink escapes, read-only holdings moved to
sanctioned external_datasets section (no write-through). 227/227 tests green.
Key results: days 2-15 no significant headline difference (day 15 marginally
significant, Ext better); same-grid Ext consistently slightly worse (+0.042 K
mean, model/product difference); Ext-only days 16-46 flatten at ≈3.0 K;
ensemble-mean value-add ≈+1.0 K at day 15. Learnings L-007.

## References
- User request 2026-12-23; T-003 (`wfe/wb2_metrics.py` RMSE practice),
  T-005 (Germany-mean series helpers can be shared)
- Learnings L-001, L-003, L-005

## Constraints
Read-only sibling data; writes only in this repo; no downloads expected
(WB2-based cross-check only if local evidence is insufficient — then stop
and report first, per transfer-budget discipline L-005).

## Out of scope
- Member-based/probabilistic scores (T-007)
- Grid-point-wise maps (Germany mean only)
- Wind (ws10) — possible follow-up ticket
