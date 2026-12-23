---
id: T-001
title: "Build data access layer with grid consistency checks"
state: ready
milestone: M1
change: ""
learning: "L-001"
stream: main
---

# T-001: Build data access layer with grid consistency checks

> **One-liner for the cockpit (L1):** when this is done, every evaluation stage
> reads WB2/local data through one checked access path — silent grid mismatches
> (learning L-001) become impossible.

## Context
The `sibling-project-a` prototype lost data silently: missing longitude
normalization plus float-exact inner joins left the ACC on 19/37 longitudes
(learning L-001). This project's first real stage must therefore provide one
checked data access path before any metric is computed. Book chapters
`data-requirements.md` and `data-inventory.md` describe sources and pitfalls.

## Task
Implement the data access layer: openers for WB2 GCS datasets (anonymous
`gcsfs`) and the local reference holdings (`wfe/paths.py` → `external_*`),
plus a grid/consistency check function (coordinate lengths, `allclose` with
tolerance, longitude convention unification, ensemble dimension name,
`prediction_timedelta` unit). Wire it as the first real DVC stage and remove
the template example stages.

## Success criterion (proposal; written before building)
A stage run produces a check report for one WB2 dataset and one local holding;
the report flags the known `sibling-project-a` failure mode (reproduced on the
old climatology artifact) instead of passing silently.

## Acceptance criteria
- [ ] `wfe` module with dataset openers + `check_grid()` (or similar) with tests
- [ ] DVC stage in `dvc.yaml`; `make run` executes it; example stages removed
- [ ] Check report written to `output/reports/` and reproduced failure mode demonstrated
- [ ] Paths only via `wfe/paths.py`; no hardcoded absolute paths
- [ ] Book: short notebook or chapter update showing the check in action

## References
- Spec / ADR / learning: ADR-000, L-001, `book/markdown/data-requirements.md`
- Files to touch: `wfe/paths.py`, new `wfe/data_access.py` (name TBD), `pipeline/01_*.py`, `dvc.yaml`
- Shared code to reuse: download scripts in `../sibling-project-b/reference/synthetic-weather-trading/pipeline/`

## Constraints
Guardrails per `project.yaml`: writes only in this repo; sibling data and
gs://weatherbench2 read-only/anonymous; destructive ops need approval.
uv installs allowed.

## Out of scope
- Computing any evaluation metric (that is the next ticket)
- Fixing the longitude bug inside `sibling-project-a` (separate task)
- Quantile climatology computation (later ticket, needed for event metrics)
