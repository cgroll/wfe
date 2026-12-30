---
id: L-001
date: 2026-12-23
type: experiment
status: assessed
workstream: "n/a — investigation in the predecessor prototype (sibling-project-a)"
tickets: ["T-001"]
tags: [xarray, grid, weatherbench2, debugging, silent-data-loss]
milestone: "M1"
outcome: "failed"
context: "Offline ACC evaluation europe_2022_v1 in the predecessor prototype (sibling-project-a) (Pangu vs ERA5, 2022, Europe subset)"
why: "Measured: bitwise coordinate comparison of the zarr artifacts plus reproduction of the ACC subtraction; the join behaviour was verified against the installed weatherbench2 source."
revisit_if: "After the longitude fix in the predecessor prototype (sibling-project-a): re-run the Europe 2022 ACC and compare against the WB2 reference curve — the curves must then match on the full domain."
---

# L-001: xarray inner joins on float-exact coordinates silently drop grid points

> **Cockpit one-liner:** the ACC evaluation in the predecessor prototype
> (sibling-project-a) did not run
> on the configured Europe domain but on 19 of 37 longitudes — without any
> error. Grid assertions before every evaluation are now mandatory (T-001).

## 1. Hypothesis
We believed the evaluation results in the predecessor prototype
(sibling-project-a) were computed on the
configured region (Europe, lon −12.5..42.5 °E). We wanted to verify this
because the ACC values looked plausible but the climatology artifact had a
suspicious shape (29 instead of 37 longitudes).

## 2. Experiment
Setup: inspected the local zarr artifacts (observations, forecast,
climatology) and the evaluation outputs; read the installed `weatherbench2`
source (`metrics.py` ACC, `evaluation.py`); read the longitude coordinates of
all five WB2 GCS sources; reproduced the ACC subtraction
(`forecast - climatology`) on the real artifacts. Data: local artifacts of
the predecessor prototype (sibling-project-a) plus anonymous reads of
`gs://weatherbench2`.
Success criterion (written before): identify whether and where coordinates
mismatch, and whether the evaluation silently dropped grid points.

## 3. Result
- All five GCS sources use longitude 0..360° and are **bitwise identical**
  (including float noise like `7.499999999999999`).
- `01_extract_observations.py` / `03_extract_forecast.py` normalize longitude
  to −180..180 (producing clean floats); `02_extract_climatology.py` and
  `06_evaluate_online.py` do **not** → the climatology artifact covers only
  0..42 °E (29 points) with noisy floats.
- WB2 aligns only forecast↔obs (`_ensure_aligned_grid`), never the
  climatology. `ACC.compute_chunk` subtracts directly.
- xarray arithmetic joins **inner and exact**: the reproduction kept only
  **19 of 37 longitudes** (8 western ones missing + 10 lost to float
  mismatch). The offline ACC ran on that sparse subset; MSE ran on all 37.
- The online run (`06`) was internally consistent but on a truncated domain
  (0..42 °E) for both metrics. The Germany ensemble runs were unaffected
  (6–15 °E lies fully inside 0..360, coordinates bitwise identical).

## 4. Concept explanation (mandatory)
When xarray computes `a - b` on two datasets, it aligns them on shared
coordinates first. The default join is **inner**: only coordinate values that
match **exactly** (bitwise for floats) survive; everything else is dropped
without warning.

```mermaid
flowchart LR
    A[Forecast artifact<br/>lon: -12..42, clean floats] --> C{a - b<br/>inner join, exact match}
    B[Climatology artifact<br/>lon: 0..42, noisy floats] --> C
    C --> D[Result: 19 of 37 longitudes<br/>silent data loss]
```

Two independent causes compounded: (1) the missing 0..360 → −180..180
normalization in the climatology script truncated the domain; (2) the
normalization produces *clean* floats while the un-normalized store keeps
*noisy* floats, so even overlapping nominal longitudes failed the exact-match
join. WB2 protects forecast↔obs with `_ensure_aligned_grid` (allclose +
assign_coords) but applies no such check to the climatology.

## 5. Assessment and consequence
Dead end for the existing ACC numbers (they must be recomputed after the fix),
progress for the framework: grid assertions before every evaluation are now a
mandatory design element of this project.
- [x] Dead end: archived, learning kept
- [ ] Progress: promoted with tests and independent review → T-001 implements the checks
- [x] Updated: `PROJECT.md` · T-001 · cockpit · `book/markdown/data-requirements.md`

## 6. Open questions
- Fix in the predecessor prototype (sibling-project-a) itself (separate task
  outside this repo):
  add the normalization block to `02_extract_climatology.py` and
  `_select_region` in `06_evaluate_online.py`, plus a climatology grid
  assertion; then re-run and compare against the WB2 reference.
- Does the same float-exactness trap affect the ensemble scripts
  (`09`/`11`) when regions cross the 0° meridian? (Germany runs are safe;
  a Europe ensemble run would not be.)
