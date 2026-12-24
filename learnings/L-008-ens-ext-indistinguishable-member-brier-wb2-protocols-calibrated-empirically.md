---
id: L-008
date: 2026-12-24
type: main
status: assessed
workstream: "main — T-007 member-based Brier for Germany-mean daily T2M < p10: IFS ENS vs IFS Extended Range (WB2 remote member stores; 22 common inits 2021-02-01..2021-04-15; ENS lead days 1-15, Ext lead days 1-46; T-005 native 6x9 box; ERA5 truth; independent review reproduced all stored numbers to 0.0 diff, own bootstrap and t-test)"
tickets: ["T-007"]
tags: [wb2, protocol-calibration, valid-time-convention, lead-units, dim-order, raw-vs-daily-store, float-noise, positional-slicing, denoised-coordinates, member-brier, brier, bss, reliability, climatological-reference, model-comparison, paired-bootstrap, week-block, statistical-indistinguishability, negative-result, base-rate, event-season-window, small-sample, ext-only-tail, transfer-planning, chunk-exact, planned-equals-actual, review-follow-up, relabeling, independent-verification, like-for-like, product-difference, temporal-sampling, lead-hour-zero, germany-mean, p10, l-001, l-004, l-005, l-006]
milestone: "M2"
outcome: "worked"
context: "T-007 computed member-based Brier/reliability/BSS for the event 'Germany-mean daily T2M < p10' (T-005 day-of-year climatology, 1991-2020) from WB2 remote member stores: IFS ENS (50 members, number 1..50, 6-hourly instantaneous t2m, lead days 1-15 built from 4 synoptic steps) vs IFS Extended Range (50 members, native 24 h mean t2m, lead days 1-46), on 22 common inits (Ext-native Mon/Thu 00 UTC) 2021-02-01..2021-04-15, T-005 native box 48-55.5 N / 3-15 E (6 lat x 9 lon, WB2 1.5 deg grid, identical for both models and truth — no grid-representativity difference unlike T-006), full-grid cell-area weights sliced to the box (L-006 rule, triple-checked), ERA5 WB2 truth (consistency vs the local T-005 series max |diff| 1.1e-13 K), forecast probability = member fraction below the valid-day p10, BSS reference = per-day-of-year climatological event frequency (stored ref_freq_by_dayofyear, mean 0.1001). Pre-flight transfer plan 8.300 GB exact from chunk listings within the 10.0 GB envelope; 25 grid/input checks ALL PASS before any metric; bootstrap paired over inits, n_boot=5000, seed 20261224, iid and Monday-aligned week-block variants. Independent review: all stored numbers reproduced from scratch to 0.0 diff; the reviewer's own bootstrap and t-test agree with the stored paired week-block CIs; review item 2 relabeled the pre-flight plan's 'actual' block to 'post_download_record' (transfer = planned exactly by chunk-exact construction, NOT separately measured)."
why: "Measured (stored artifacts, reviewer-reproduced to 0.0 diff): the Ext store dim order (time,number,lead,lat,lon) is SWAPPED vs ENS (time,number,lead,lon,lat); Ext leads are in DAYS vs ENS hours; raw vs daily Ext stores are bit-identical (max |diff| 0.0 K over 46 lead slots) with the daily lead label = raw label - 1; the valid-time convention 'lead L covers UTC day init+(L-1)' (the native 24 h mean ENDS at the valid_time label) was decided by an RMSE margin vs ERA5 truth (1.1878 K vs 1.7070 K pooled over lead days 1-10, required margin 1.05), not from documentation, and re-verified on the main data (Ext 1.1486 vs 1.4836 K; ENS 1.1691 vs 1.4900 K); ENS/ERA5 remote coordinates carry ~1e-14 float noise (the Ext float32 store is clean), so box slicing must be positional on de-noised coordinates — a label slice would silently drop edge rows; on common lead days 1-15 the two models are STATISTICALLY INDISTINGUISHABLE (mean BS 0.1108 ENS vs 0.1117 Ext; mean BSS +0.463 vs +0.459; no per-day paired week-block 95% CI excludes zero; headline mean-difference CI includes zero; reviewer bootstrap and t-test agree), while both beat climatology clearly; Ext-only tail days 16-46: mean BSS +0.138, non-monotonic (min -0.150 at day 30, max +0.327 at day 39, 2/31 days negative), raw BS couples to the per-lead-day base rate (r=0.83, BS_ref r=1.00 by construction) but the BSS ratio largely cancels it (r=0.27); the event-season window elevates the sample base rate to 0.245 (ENS days 1-15) / 0.270 (Ext days 1-46) vs the climatological 0.100; ENS lead day 1 includes lead hour 0 (the analysis) while Ext day 1 is a genuine 24 h mean. Presumed: that the tail non-monotonicity is small-sample noise (consistent with 22 inits per lead day, not proven); that the models are truly equivalent (indistinguishability at n=22 is absence of evidence, not evidence of absence — power not quantified); that the calibrated 'ending' convention generalizes to other Ext variables/stores; that the day-1 BS gap (+0.0158 nominally favoring ENS) is mostly the lead-hour-0/product difference rather than model physics."
revisit_if: "Whenever another WB2 store, variable or product line is used (re-run the protocol probe — conventions do not carry over by assumption); when more init years or seasons are added to the ENS-vs-Ext comparison (the n=22 power limit changes); before any cross-product day-1 or short-lead comparison (lead-hour-0 inclusion and 24 h-mean vs 4-step-instantaneous differences); if WB2 republishes store layouts or coordinates; when the offline-evaluation follow-up (T-008) removes the evaluation stage's hard network dependency; before teaching the model comparison in the book."
---

# L-008: WB2 store protocols are undocumented and must be calibrated empirically before any metric — on the calibrated common footing, IFS ENS and IFS Extended Range are statistically indistinguishable for Germany-mean cold-event probabilities (member-based Brier, common lead days 1–15)

> **Cockpit one-liner:** the WB2 Ext/ENS member stores differ in dimension
> order, lead units and valid-time convention — none documented, all decided
> empirically by RMSE margins against truth (1.19 K vs 1.71 K) and recorded,
> never assumed (L-004 confirmed again). On that calibrated, identical-footing
> data, member-based Brier/BSS show IFS ENS and IFS Extended Range
> **statistically indistinguishable** for Germany-mean T2M < p10 on common lead
> days 1–15 (mean BSS +0.463 vs +0.459, no significant day, reviewer bootstrap
> and t-test agree) — both clearly beat climatology; the Ext-only tail
> (days 16–46) keeps mean BSS +0.138, non-monotonic = small-sample noise, not
> base-rate-driven for BSS (r = 0.27 vs raw BS r = 0.83). Event-season windows
> elevate the base rate (0.245 vs climatological 0.10), so only BSS ranks
> models. Process: transfer planning is exact by chunk-exact construction, not
> a measured transfer (relabeled per review); day-1 scores are not perfectly
> like-for-like (ENS day 1 includes lead hour 0).

## 1. Hypothesis
We believed (T-007 setup, building on L-004 protocol-calibration caution, the
L-005 base-rate rule and the L-006 weighting rule): member-based Brier scores
with reliability diagrams and BSS vs a climatological reference, computed for
BOTH IFS ENS and IFS Extended Range on identical (init, lead-day) samples over
the T-005 example year, would show **which model is better calibrated for
German cold spells, per lead day** — the user's question. We expected a
detectable difference somewhere (e.g. ENS better at short leads, Ext decaying
at long leads). Success criterion (written before building, T-007):
member-based Brier + reliability + BSS for DE-mean T2M < p10 for both models
over the example year, downloaded within the pre-flight-planned transfer
budget, with a verified written statement of model differences per lead day.
Implicit in the setup was an assumption worth testing: that the WB2 stores'
protocols (dimension order, lead units, valid-time convention) could be taken
from their naming and metadata.

## 2. Experiment
Setup (DVC stages `pipeline/01_t007_protocol_probe.py`,
`pipeline/01_t007_download.py`, `pipeline/01_t007_evaluate.py`; helpers
`wfe/member_brier.py` for weights/member-fraction/paired-bootstrap/alignment
decisions and `wfe/wb2_subset.py` for L-001-safe positional subsetting; tests
`tests/test_t007_member_brier.py`; book notebook `02_t007_brier_ens_vs_ext`):

1. **Protocol probe first (L-004 practice):** tiny box subsets of the Ext raw
   store, the Ext daily store and ERA5 truth (0.441 GB planned, 1.0 MB local)
   to measure dim order, lead units/labels and the valid-time convention
   BEFORE any metric (`output/reports/t007_protocol_checks.md/.json`).
2. **Pre-flight transfer planning (mandatory):** chunk-exact plan from remote
   `.zarray` listings incl. chunk-geometry assert — 8.300 GB planned
   (ENS 5.184 GB, Ext 3.079 GB, ERA5 0.037 GB) within the 10.0 GB envelope;
   scope via init count × lead selection × members (a Germany subset does not
   reduce transfer, L-005: global chunks; ENS lead subsetting cannot reduce
   transfer either — 8-lead chunks, day 15 touches the last chunk).
3. **Download + catalog registration** with fingerprints (ADR-003 pattern);
   canonical local layout `(time, number, prediction_timedelta, latitude,
   longitude)`, de-noised coordinates, exact T-005 box asserted loudly,
   full-grid-sliced latitude weights attached.
4. **Grid/input checks BEFORE any metric** (`output/reports/t007_grid_checks.md`:
   25 checks, ALL PASS) — including empirical re-verification of BOTH models'
   lead-day alignment on the main data and truth consistency vs the T-005
   series (max |diff| 1.1e-13 K).
5. **Metrics:** per member → area-weighted box mean → daily mean → member
   fraction below the valid-day p10 → Brier/reliability/BSS per (init, lead
   day); paired Ext−ENS differences on IDENTICAL samples with bootstrap 95%
   CIs (iid + Monday-aligned week-block, 5000 replicates, seed 20261224);
   BSS vs the per-day-of-year climatological reference frequency (T-004
   practice). Init window chosen from STORED T-005 event data: 31 of 2021's 37
   below-p10 days fall in Feb–May (the remaining 6, in August, are outside any
   affordable init window — recorded limitation).
6. **Independent review:** from-scratch recomputation of all stored numbers
   (**0.0 diff**), with the reviewer's **own bootstrap and own t-test**
   agreeing with the stored paired week-block CIs; review item 2 relabeled the
   pre-flight plan's transfer block (see Result 6).

## 3. Result
**Result 1 — WB2 store protocols must be calibrated empirically, never assumed
(MEASURED; L-004 confirmed again).** Every protocol property of the Ext store
that the ticket had to rely on was undocumented and non-obvious, and each was
decided from data with a loud margin, then recorded
(`output/reports/t007_protocol_checks.json`):

| protocol property | ENS store | Ext store | how decided |
|---|---|---|---|
| dim order | (time, number, lead, **lon, lat**) | (time, number, lead, **lat, lon**) — SWAPPED | metadata read, canonicalized at download |
| lead units | hours (0..360, 6-hourly) | **days** (raw 1..46; daily 0..45) | metadata read |
| raw vs daily store | — | bit-identical data (max \|diff\| 0.0 K over 46 lead slots), daily lead label = raw − 1 | element-wise comparison on the box |
| valid-time convention | valid = init + lead (re-verified) | lead L covers UTC day init+(L−1); the 24 h mean ENDS at the valid_time label | **RMSE vs ERA5 truth: 1.1878 K ('ending') vs 1.7070 K ('starting')**, days 1–10 pooled, required margin 1.05 — decided by margin, not documentation |

The decision is enforced loud in code (`pick_min_rmse_alignment`: an ambiguous
result raises instead of guessing) and was **re-verified on the main data**
inside the grid checks (Ext: 1.1486 vs 1.4836 K; ENS: 1.1691 vs 1.4900 K; a
daily-store cross-check agreed: 1.0193 vs 1.5724 K). Rule: decide conventions
from data with loud margins and record them — a silent off-by-one in the
valid-time convention would have corrupted every downstream metric.

**Result 2 — remote coordinates carry ~1e-14 float noise; positional slicing
on de-noised coordinates is required (MEASURED; L-001 confirmed a third
time).** The ENS/ERA5 stores carry latitude/longitude noise (e.g.
`47.99999999999999` instead of `48.0`; the Ext float32 store is clean). The
T-005 native box bounds are exact grid points, so a label-based
`sel(latitude=slice(48.0, 55.5))` would **silently drop the edge rows** — no
error, no warning. All box slicing is therefore positional on coordinates
de-noised to 9 decimals (`wfe/wb2_subset.py::box_positions`), with the exact
6 lat × 9 lon box asserted loudly; the grid checks confirmed the de-noised
exact join keeps 6/6 lat, 9/9 lon where the raw noisy coordinates keep only
1/6 lat, 6/9 lon.

**Result 3 — member-based model comparison: STATISTICALLY INDISTINGUISHABLE on
common lead days 1–15 (MEASURED; explicit negative result; independently
reproduced to 0.0 diff).** On the 22 paired common inits: mean Brier
**0.1108 (ENS) vs 0.1117 (Ext)**, mean BSS vs the climatological reference
**+0.463 vs +0.459** — a nominal edge to ENS, within noise. **No lead day
shows a significant paired Ext−ENS difference** (week-block 95% CI includes
zero on all 15 days, for BS and BSS; the headline mean-difference CI includes
zero; the reviewer's own bootstrap and t-test agree). Knife-edge reported:
week-block CI endpoints sit exactly at zero on days [2, 3] (day 2 degenerate
[0, 0]) and within 1e-4 of zero on day [9] — discrete atoms from the 11
week-blocks × 2 inits bootstrap. **Both models beat climatology clearly**
(BSS positive on all common days; e.g. day 1: +0.817 ENS / +0.748 Ext).
Explicit small-sample artifact: BS is exactly 0 on lead day 2 for both models
(all 22 inits correctly extreme) — a 22-init artifact, not a claim of perfect
forecasts. Reliability: both models are slightly underconfident at long leads
(calibration-in-the-large p−o: ENS days 1–15 −0.019; Ext days 31–46 −0.085;
sparse bins, n per group in the report).
![Brier per lead day](../output/images/02_t007_brier_per_lead_day.png)
![BSS per lead day](../output/images/02_t007_bss_per_lead_day.png)
![Paired difference](../output/images/02_t007_paired_diff.png)

**Result 4 — Ext-only tail days 16–46: skill persists but is much weaker;
single days are noise (MEASURED; explicit negative result: no ENS counterpart
exists there, no comparison possible).** Mean BSS **+0.138** over the 31 tail
days (min −0.150 at day 30, max +0.327 at day 39; 2/31 days negative) — far
below the days 1–15 mean (+0.459). The tail curve is **NOT monotonic**; with
22 inits per lead day this is consistent with small-sample noise. Measured
coupling to the per-lead-day base rate: raw BS r = 0.83, BS_ref r = 1.00 (by
construction), but the **BSS ratio largely cancels it** (corr(tail BSS, base
rate) = 0.27) — the tail non-monotonicity is NOT base-rate-driven for BSS.
The honest tail statement is the MEAN (+0.138); single days must not be
over-read (L-005). Mean tail base rate 0.282.

**Result 5 — the event-season window elevates the sample base rate; only BSS
ranks models across such windows (MEASURED; L-005 confirmed).** Sample base
rate **0.245** (ENS days 1–15) / **0.270** (Ext days 1–46) vs the
climatological reference **0.100** — because the init window was deliberately
chosen to cover the event season (31 of 2021's 37 below-p10 days fall in
Feb–May). Consequence: raw BS values are **not comparable across lead days**
with different valid-day mixes; only BSS vs the climatological reference ranks
the models. Window choice must cover the event days, or the evaluation
measures the wrong season.

**Result 6 — pre-flight transfer planning is exact by chunk-exact construction,
not a separately measured transfer (process; relabeled after review).** The
planned 8.300 GB equals the actual transfer **by construction** (partial Zarr
reads of exactly the listed chunks, L-005) — there is no independently
measured "actual bytes" number. The plan JSON originally called its
post-download block "actual"; **review item 2 relabeled it to
`post_download_record`** (local store sizes + wall-clock timings only:
560.7 s ENS, 349.6 s Ext, 5.9 s ERA5), with the note "NOT measured transferred
bytes". Communicate transfer planning as exact-by-construction, never as a
measurement.

**Result 7 — product differences limit like-for-like comparison (MEASURED).**
ENS lead day 1 includes **lead hour 0 (the analysis at init time)** per the
inherited step convention (lead day L = mean of lead hours 24(L−1)+{00,06,12,
18}), while Ext day 1 is a **genuine native 24 h mean** — day-1 scores are
therefore **not perfectly like-for-like** (day-1 Δ BS +0.0158 nominally
favoring ENS, block CI [−0.0054, +0.0527]). More generally, Ext t2m is the
native 24 h mean while ENS daily means are built from 4 instantaneous synoptic
steps — a temporal-sampling product difference between the models (T-006
quantified the related residual at mean |Δ| 0.128 K on local holdings), not
eliminated here.
![Reliability](../output/images/02_t007_reliability.png)

## 4. Concept explanation (mandatory)
**Concept A — why undocumented store protocols must be calibrated empirically,
with loud margins.** A Zarr store's metadata describes *what* the coordinates
are labeled, not *what the labels mean*. The Ext store's `valid_time` label
says "init + lead", but whether the native 24 h mean *ends* at that label or
*starts* there is a convention the metadata does not state — and the two
candidate conventions differ by a full day of valid time. The only instrument
that can decide between them is the truth: align the forecast series both ways
against ERA5 and compare RMSE. The decision must be **loud**: the winner has
to beat every alternative by a required margin (here 1.05×; measured 1.188 vs
1.707 K on days 1–10), otherwise the code raises and the work stops — an
ambiguous protocol is reported, never guessed. And the decision is a *stored
artifact* (`t007_protocol_checks.json`), re-verified on the main data before
any metric, so every downstream number inherits a checked convention instead
of an assumed one. The same discipline caught the dim-order swap and the
days-vs-hours lead units, both of which would have silently misaligned or
mis-shaped the data.

```mermaid
flowchart TB
    A[WB2 Ext store: undocumented protocols<br/>dim order? lead units? valid-time convention?] --> B[Probe: tiny box subsets<br/>0.441 GB planned, 1.0 MB local]
    B --> C[Candidate conventions enumerated<br/>ending vs starting valid-day alignment]
    C --> D[RMSE vs ERA5 truth per candidate<br/>days 1-10: ending 1.188 K vs starting 1.707 K]
    D --> E{Margin check: winner must beat<br/>alternatives by >= 1.05x, else RAISE}
    E -->|pass| F[Decision recorded in protocol_checks.json<br/>lead L covers UTC day init+(L-1)<br/>re-verified on main data in grid checks]
    E -->|fail| G[STOP and report - never guess<br/>an ambiguous protocol corrupts every metric]
```

**Concept B — why label-based box slicing silently drops edge rows, and
positional slicing on de-noised coordinates cannot.** Remote float64
coordinates carry ~1e-14 representation noise: the grid point labeled "48.0"
is stored as `47.99999999999999`. A label slice `sel(lat=slice(48.0, 55.5))`
compares labels with float semantics, so the lower edge row fails the `>= 48.0`
test and is dropped **without any error** — the classic L-001 silent data
loss, here measured a third time on the WB2 ENS/ERA5 stores. The fix is to
remove the noise first (round to 9 decimals) and then select **by position**
(`isel` at the matched indices), asserting the exact expected box values
loudly: any miss or duplicate raises. Selection by position after de-noising
is exact; selection by label on raw floats is silently lossy.

```mermaid
flowchart LR
    A[Remote coordinate stored as 47.99999999999999<br/>~1e-14 float noise on ENS/ERA5 stores] --> B{Label slice sel(lat=slice(48.0, 55.5))}
    B -->|47.99999999999999 < 48.0| C[Edge row SILENTLY dropped<br/>no error, no warning - L-001]
    A --> D[De-noise: round to 9 decimals<br/>then positional isel at matched indices]
    D --> E[Exact box 6 lat x 9 lon asserted loudly<br/>any miss or duplicate raises]
```

**Concept C — why the BSS ratio cancels base-rate coupling while raw BS does
not.** The Brier score of a probabilistic forecast scales with how often the
event occurs: in an event-season window the sample base rate is elevated
(measured 0.245 vs the climatological 0.100), and raw BS values across lead
days with different valid-day mixes are not comparable (measured tail
correlation of raw BS with the per-lead-day base rate: r = 0.83). The
climatological reference BS_ref scales with the same base rate (r = 1.00 by
construction — the reference frequency *is* the climatological base rate). BSS
= 1 − BS/BS_ref divides one base-rate-coupled quantity by another, so the
shared factor cancels to first order: measured corr(tail BSS, base rate) =
0.27, vs 0.83 for raw BS. That is why BSS — and only BSS — can rank models
across lead days and across event-season windows, and why the Ext tail's
non-monotonic single days are small-sample noise rather than a base-rate
artifact.

```mermaid
flowchart TB
    A[Event-season window: sample base rate 0.245<br/>vs climatological 0.100] --> B[Raw BS couples to base rate<br/>measured tail corr r = 0.83]
    A --> C[BS_ref scales with the same base rate<br/>r = 1.00 by construction]
    B --> D[BSS = 1 - BS/BS_ref<br/>the ratio cancels the shared base-rate factor]
    C --> D
    D --> E[measured corr(tail BSS, base rate) = 0.27<br/>only BSS ranks models across windows and lead days]
```

**Concept D — why "statistically indistinguishable" is not "equal".** The
comparison is **paired**: both models are scored on identical (init, lead-day)
samples, so init-to-init weather variability cancels out of the difference and
the CI describes only the model difference. But the sample is 22 inits from
one season, and consecutive inits share valid days, so the honest uncertainty
is the **week-block** bootstrap (whole Monday-aligned weeks resampled), not
the optimistic iid variant. With n = 22 the CIs are wide: all 15 include zero,
some only knife-edge (endpoints at zero on days 2, 3; within 1e-4 on day 9).
The correct reading is **absence of evidence, not evidence of absence**: the
sample cannot exclude small but real differences (the day-1 Δ BS +0.0158
nominally favors ENS), and the power to detect them was not quantified. The
reviewer's independent bootstrap and t-test agreeing with the stored CIs
strengthens the *mechanical* correctness of the statement, not its power.

```mermaid
flowchart LR
    A[22 paired inits, one season<br/>identical init/lead-day samples] --> B[Per-day paired difference Ext - ENS<br/>weather variability cancels]
    B --> C[Week-block bootstrap 95% CI<br/>5000 replicates, seed 20261224<br/>iid variant reported alongside as optimistic]
    C --> D{All 15 CIs include zero?<br/>knife-edge days 2, 3, 9 reported}
    D -->|yes| E[Statistically indistinguishable IN THIS SAMPLE<br/>absence of evidence != evidence of absence<br/>power at n=22 not quantified]
```

Why it behaved this way in our case: the two WB2 member stores come from
different product lines (15-day ENS vs 46-day extended range) with different
native time sampling (6-hourly instantaneous vs S2S 24 h means), different
lead units and a different dim order — every one of those differences enters a
naive comparison as if it were model physics, exactly as grid representativity
did in T-006 (L-007). Only the empirical protocol calibration (Result 1), the
identical box/weights/truth footing (no grid-representativity difference here,
unlike T-006) and the paired design separate product differences from model
differences — and what remains, on common lead days 1–15, is statistically
indistinguishable at n = 22.

## 5. Assessment and consequence
Progress: T-007 works end to end — protocol probe with margin-enforced
decisions, exact pre-flight transfer plan (8.300 GB ≤ 10 GB), catalog-
registered downloads, 25 grid checks before metrics, member-fraction Brier +
reliability + BSS for both models, paired week-block uncertainty, Ext-only
tail labeled — independently reviewed with all stored numbers reproduced to
0.0 diff (own bootstrap and t-test) and the review relabeling applied. The
scientific answer to the user's question is a **negative result, explicit**:
on common lead days 1–15 no calibrated-probability difference between IFS ENS
and IFS Extended Range is detectable in this sample; both clearly beat
climatology; the Ext-only tail keeps positive mean skill (+0.138) that decays
and flattens into noise. Dead ends (kept in section 3): assuming store
protocols from naming/metadata (all three assumptions — dim order, lead units,
valid-time convention — would have been wrong or unverifiable); label-based
box slicing (silently drops edge rows); recording "actual transferred bytes"
(there is no separately measured transfer — planned = actual by construction;
relabeled per review item 2); reading day-1 scores as perfectly like-for-like
(ENS includes lead hour 0); reading single tail days as skill signals.
Consequences:
1. **Protocol calibration rule (extends L-004 from published curves to store
   protocols):** every WB2 store's dim order, lead units, lead labels and
   valid-time convention are calibrated empirically against truth BEFORE any
   metric, decided loudly with a required margin (ambiguous → raise, never
   guess), recorded in a protocol-checks artifact, and re-verified on the main
   data in the grid checks. Conventions never carry over by assumption.
2. **Positional box slicing on de-noised coordinates everywhere** (L-001
   third measured confirmation): label slices are banned for boxes whose
   bounds are exact grid points on noisy remote coordinates.
3. **Model ranking only via BSS vs the climatological reference**; on
   event-season windows raw BS is not comparable across lead days (measured
   base-rate elevation 0.245 vs 0.100; L-005 confirmed); window choice must
   cover the event days.
4. **Model-comparison verdicts carry their uncertainty:** at n = 22 the honest
   statement is "statistically indistinguishable in this sample" (absence of
   evidence ≠ evidence of absence); tail statements are means over days, never
   single days; knife-edge CI endpoints are reported, not rounded away.
5. **Transfer planning is communicated as exact by chunk-exact construction
   (planned = actual), not as a measured transfer** (review item 2 relabeling:
   `actual` → `post_download_record`).
6. **Cross-product comparisons state their like-for-like caveats** (ENS day 1
   includes lead hour 0; Ext native 24 h mean vs ENS 4-step instantaneous
   mean) — product differences are not model differences.
Decision records affected: none changed.
- [x] Dead end: archived, learning kept
- [x] Progress: promoted with tests and independent review
- [ ] Updated: `PROJECT.md` · decision record · `pm/transfer.md` · cockpit

## 6. Open questions
- **Power:** would more inits/seasons separate the two models? The n = 22
  single-season sample cannot exclude small real differences (day-1 Δ BS
  +0.0158 nominally favors ENS; not significant). A multi-year extension is
  the natural follow-up.
- **Day-1 attribution:** how much of the day-1 gap is the lead-hour-0
  inclusion / 24 h-mean-vs-4-step product difference vs genuine model
  difference? Not isolated here (an ENS day-1-excluding-hour-0 sensitivity
  would answer it).
- **Tail stability:** is the Ext-only mean BSS +0.138 over days 16–46 stable
  across years? Single season; the 6 August 2021 event days are not covered by
  any affordable init window.
- **Reliability:** is the slight long-lead underconfidence (Ext days 31–46
  calibration-in-the-large −0.085) real or small-sample? Bins are sparsely
  populated (n per group in the report).
- **Convention generality:** does the calibrated 'ending' valid-time
  convention hold for other Ext variables (e.g. ws10) and stores? Calibrated
  for t2m on the raw store only — re-probe per store (revisit_if).
- **Control member:** both WB2 stores carry number 1..50 (no control member;
  the local T-006 Ext holding had 51 incl. control) — member-fraction
  probabilities exclude the control; the effect is unquantified.
- **Network dependency:** the evaluation stage still opens the remote WB2
  store to read the full-grid latitude coordinate for the weights triple-check
  (grid check 3) — a hard network dependency with no offline fallback
  (follow-up ticket T-008, offline evaluation stages).
- **Standing stage:** should the protocol probe become a mandatory pre-download
  stage for every new WB2 store, the way grid checks are mandatory pre-metric?
