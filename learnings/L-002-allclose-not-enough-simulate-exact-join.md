---
id: L-002
date: 2026-12-23
type: main
status: assessed
workstream: "main — T-001 data access layer (DVC stage check_data_access)"
tickets: ["T-001"]
tags: [xarray, grid, allclose, exact-join, dvc, silent-data-loss, check-design]
milestone: "M1"
outcome: "worked"
context: "T-001 checked access path (wfe/data_access.py) on real WB2 GCS stores, local sibling holdings and the old predecessor-prototype (sibling-project-a) L-001 artifacts; 24 tests + 13 in-stage verifications; independent review 2026-12-23 (all 6 ACs verified, 19/37 reproduced)."
why: "Measured (output/reports/grid_check_report.md, tests/test_data_access.py, independent review 2026-12-23, plus re-measurement for this learning): allclose passes where the float-exact inner join drops points — synthetic 7.5 vs 7.499999999999999, real WB2/local pair 28/81 survivors, L-001 artifact 19/37 with overlap noise <= 7.1e-15; de-noising raises survivors 19 -> 29 while 8 western longitudes stay missing. Presumed (review findings without dedicated reproduction cases): duplicate-coordinate crash bypassing GridReport, sub-step region-coverage leniency, ambiguous-vs-mixed compatibility; stale-report consequence of code-only DVC deps (deps verified by inspecting dvc.yaml, no stale re-run demonstrated)."
revisit_if: "After the predecessor-prototype (sibling-project-a) longitude fix and after T-002: re-run the check stage on the fixed artifacts — the E1/E4 must-fail checks must then pass (37/37 survivors) — and confirm that data changes trigger re-runs via catalog checksums instead of leaving reports stale."
---

# L-002: allclose is not enough — grid checks must simulate the exact inner join

> **Cockpit one-liner:** a tolerance comparison (allclose) certifies grid pairs as
> "equal" where xarray's float-exact inner join silently drops points — measured on
> real data (28/81 and 19/37 survivors). Grid checks must simulate the join itself;
> de-noising and domain-truncation checks are independent and both mandatory. Until
> T-002 tracks data inputs, check reports can go stale silently (DVC deps are
> code-only).

## 1. Hypothesis
We believed that a tolerance-based grid comparison (`numpy.allclose`, atol=1e-6) is
sufficient to guarantee that two datasets combine without silent data loss, and that
the L-001 failure had a single cause that longitude normalization alone would fix.
T-001 forced both beliefs into the open: the success criterion (written before
building) demanded a check report that flags the known predecessor-prototype
(sibling-project-a) failure
mode on the old artifacts instead of passing silently.

## 2. Experiment
Setup: implemented `wfe/data_access.py` — openers (`open_wb2`, `open_local`),
`normalize_longitude` (convention wrap + explicit de-noising, round 9), and
`check_grid`/`assert_grid` with individual checks for coordinate presence,
longitude convention, coordinate lengths, allclose, **exact inner-join simulation**
(`xr.align(join="inner")` on the raw values), ensemble dimension, lead-time unit and
region coverage. Wired as DVC stage `check_data_access`
(`pipeline/01_check_data_access.py`), report to `output/reports/`.
Data: real WB2 GCS stores (anonymous), local sibling holdings
(sibling-project-c, sibling-project-b) and the old
predecessor-prototype (sibling-project-a) L-001 artifacts (all read-only).
Metric: exact-join survivor counts and per-check statuses on real artifact pairs;
24 tests (`tests/test_data_access.py`) + 13 in-stage verifications.
Success criterion (written before, T-001): a stage run produces a check report for
one WB2 dataset and one local holding that flags the reproduced L-001 failure mode
loudly. Folder: `wfe/`, `pipeline/`, `tests/`, `output/reports/`.

## 3. Result
Success criterion **met** (measured): the stage report verdict on the old pair is
FAILED (loud); 13/13 stage verifications and 24/24 tests pass; the independent
review (2026-12-23) reproduced the 19/37 exact-join survivors and the real xarray
subtraction on the old artifacts and verified all 6 acceptance criteria.

**Negative result 1 — allclose is NOT sufficient for grid safety (measured).**
Three measured instances where a tolerance comparison passes while the exact join
drops points:
- Synthetic, pinned by `test_float_noise_passes_allclose_but_fails_exact_join`:
  `7.5` vs `7.499999999999999` — `np.allclose` passes (atol=1e-6), the join drops
  the noisy point; `check_grid` reports `allclose[longitude]` PASS and
  `exact_join[longitude]` FAIL in the same report.
- Real data, raw WB2 era5 vs local Z500 (report section C1): `allclose[longitude]`
  PASS (values contained within atol=1e-6 after wrapping both sides to a common
  convention) while the exact join on the raw values keeps only **28 of 81**
  longitudes.
- Real L-001 artifact, re-measured for this learning on 2026-12-23: all 29
  climatology longitudes have a nominal partner in the forecast grid, max deviation
  on the overlap **7.1e-15** (e.g. `42.0` vs `41.99999999999999`) — far below
  atol=1e-6, so a tolerance comparison of the overlap passes — while the exact
  inner join keeps only **19 of 37** longitudes (10 of the 29 overlap points
  dropped to float noise). Note: the report's `allclose[longitude]` line for this
  pair FAILs because it compares the full arrays in same-mode with unequal lengths
  (37 vs 29); the overlap statement above concerns the shared nominal longitudes.

Detection therefore requires **simulating the exact join** (`xr.align(join="inner")`
or bitwise set intersection), not a tolerance comparison.

**Negative result 2 — normalization alone does not fix L-001; the two causes are
independent (measured).** On the real artifact pair:
- Float noise: de-noising (round to 9 decimals) raises exact-join survivors
  **19 → 29** (stage verification E4a).
- Domain truncation: the **8 western longitudes (−12.0 … −1.5 °E) remain missing**
  after normalization; caught by `coordinate_lengths` (37 vs 29) and
  `region_coverage[old_climatology]` FAIL (E4b). Normalization must therefore be
  paired with length/coverage checks.

**What did not catch the broken pair alone (measured):** the `longitude_convention`
check PASSes on the old pair ("−180..180" vs "ambiguous" — a 0..42 °E slice is
numerically compatible with both conventions). The failure is caught only by the
combination of lengths + exact join + region coverage (defense in depth works as
designed).

**Positive controls — no false positives (measured):** F1 old forecast vs
observations PASS (37/37), F2 WB2 era5 vs WB2 climatology PASS (240/240), C2
normalized WB2/local pair PASS (81/81).

**Minor findings from the independent review (presumed — recorded in the review,
no dedicated reproduction cases measured yet):**
- Duplicate coordinate values crash `check_grid` with a raw `ValueError` (from
  xarray alignment/reindexing) that **bypasses `GridReport`** — no structured
  fail-loud report is produced.
- The region-coverage heuristic (one-step extrapolation with the median grid step)
  is **lenient at sub-step edges**: region bounds falling between grid points are
  tolerated by design, and edge gaps smaller than one step can pass.
- `longitude_convention` "ambiguous" is treated as compatible with everything via
  `"ambiguous" in (conv_ref, conv_oth)` — including with **"mixed"**, a broken
  coordinate containing both negative and >180 values.

**Structural finding:** `dvc.yaml` stage deps track **code only**
(`pipeline/01_check_data_access.py`, `wfe/data_access.py`, `wfe/paths.py`), not the
data inputs (WB2 GCS stores, sibling zarr artifacts) — *measured by inspecting
`dvc.yaml` on 2026-12-23*. Consequence *presumed* (no stale re-run demonstrated):
when an input artifact changes (e.g. the predecessor-prototype climatology is fixed),
`dvc repro` does not re-run the stage and `output/reports/grid_check_report.*`
goes stale silently, still showing the old verdict. Fix expected from T-002
(`catalog.yaml` with SHA256 entries tracked by DVC, ADR-002/ADR-003).

## 4. Concept explanation (mandatory)
Two different notions of equality are involved, and they answer different questions:

- **Tolerance equality** (`allclose`): |a − b| ≤ atol. It answers "are these
  *nominally* the same grid?" Float noise (~1e-14) is far below any sensible
  tolerance, so noisy and clean coordinates compare equal.
- **Bitwise equality** (xarray inner join): arithmetic like `a - b` first aligns
  the operands on shared coordinates; the default join is **inner** and matches
  coordinate labels **exactly** — for floats, bitwise. `7.5` and
  `7.499999999999999` are different labels, so the point is not in the intersection
  and disappears from the result **without any warning**.

```mermaid
flowchart TB
    A[Same nominal longitude<br/>clean 7.5 vs noisy 7.499999999999999<br/>diff ~1e-14] --> B{which comparison?}
    B -->|allclose, atol=1e-6<br/>diff below atol| C[PASS — grids are equal]
    B -->|xarray inner join<br/>bitwise-exact labels| D[point not in intersection<br/>dropped silently]
    C --> E[tolerance check alone<br/>certifies an unsafe pair]
    D --> F[result computed on 19 of 37<br/>longitudes]
    F --> G[only simulating the join<br/>detects the loss]
```

![L-001 failure mode on the real artifacts: the exact inner join keeps 19 of 37 longitudes (green); red = silently dropped — 8 western longitudes absent from the climatology (domain truncation) plus 10 overlap points lost to float noise.](../output/images/02_l001_longitude_join_loss.png)

Why it behaves this way in our case: the WB2 GCS stores carry coordinates with
floating-point noise, while normalization arithmetic (`(v+180) % 360 − 180`)
produces different, often clean floats — two pipelines on the *same nominal grid*
end up with bitwise-different labels (L-001). WB2 itself protects forecast↔obs with
`_ensure_aligned_grid` (allclose + `assign_coords`) but applies no such protection
to the climatology. Because `allclose` and the join ask different questions, the
only reliable detector is to perform the operation the evaluation will perform:
simulate the join on the raw values. That is why `check_grid` runs the exact-join
simulation independently of the allclose tolerance, and why convention, lengths,
allclose, exact join and region coverage are reported as separate checks — each
catches a different cause (measured: the convention check alone passes the broken
L-001 pair).

## 5. Assessment and consequence
Progress: the checked access path works — it flags the L-001 failure mode loudly on
the real artifacts and passes all positive controls; promoted with 24 tests and
independent review (2026-12-23); wired as the first real DVC stage and shown in book
notebook `02_grid_checks`.
Dead end (sub-hypotheses, negative results kept in section 3): tolerance-only grid
checking (allclose alone cannot detect the L-001 failure mode) and
normalization-only fixing (de-noising and domain truncation are independent causes).
Consequences:
1. Every evaluation stage must route through `check_grid`/`assert_grid`; the
   exact-join simulation is mandatory, allclose remains only a nominal-grid
   indicator.
2. `normalize_longitude` must keep the explicit de-noising (round 9) — wrapping
   alone removes some noise only by luck (observed on the WB2 1.5° grid, not a
   guarantee).
3. Length/region-coverage checks remain necessary after normalization.
4. The three minor review findings need reproduction cases and fixes (duplicate
   coordinates should yield a failed `GridReport` check, not a raw crash) —
   candidate for a small follow-up ticket.
5. Until T-002 lands, check reports can go stale silently (code-only DVC deps):
   re-run the stage manually after any data change.
Decision records affected: ADR-002/ADR-003 (T-002 must make data inputs tracked
dependencies); the check design itself implements the L-001 consequence, no new ADR.
- [ ] Dead end: archived, learning kept
- [x] Progress: promoted with tests and independent review
- [ ] Updated: `PROJECT.md` · decision record · `pm/transfer.md` · cockpit

## 6. Open questions
- When will the three minor review findings be fixed (duplicate-coordinate crash
  bypassing `GridReport`; sub-step leniency of region coverage; ambiguous-vs-mixed
  compatibility)? Follow-up ticket or fold into T-002/T-003? They remain presumed
  until reproduced with dedicated test cases.
- Until T-002 lands: what discipline prevents stale check reports (manual
  `dvc repro` after data changes; note in the cockpit)?
- After the predecessor-prototype (sibling-project-a) longitude fix (separate task outside this repo):
  re-run the E1/E4 pair — the must-fail checks must then pass (37/37 survivors);
  see `revisit_if`.
- `check_grid` simulates the exact join only for longitude/latitude: do time/level
  coordinates need the same treatment in the first replication use case? (not
  measured here)
