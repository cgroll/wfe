# Project state

Read this first. The Chief Architect updates it at the end of every session.

## Goals
See `project.yaml` (filled at onboarding, 2026-12-23).

## Now
Onboarding done (2026-12-23). Project instantiated from `agentic-lab-template`
(DVC + MyST + jupytext, publishing local per ADR-001). Book chapters drafted
in English (metric pedagogy, data requirements, data inventory, WB2
comparison). Template example DVC stages in place until T-001 lands.
Learning L-001 recorded (longitude/inner-join bug investigation).

## Next
1. T-001: data access layer (WB2 GCS + local holdings) with grid/consistency
   checks — replaces the example stages.
2. First WB2 replication use case (IFS ENS T2M 2022 vs
   `ens_mean_vs_era5_240x121_2022.nc`), region definitions aligned.
3. Event-definition decision (absolute vs. climatological quantile) → first
   Brier use case with reliability diagrams.

## Open decisions
| Question | Working assumption | Verify by |
|---|---|---|
| Event definition for Brier metrics: absolute threshold vs. climatological quantile | climatological p10 quantile of T2M (comparable across space/season) | first Brier use case; sensitivity run with absolute threshold |
| Region definitions: own bounding boxes vs. WB2 regions | adopt WB2 regions (`weatherbench2.regions`) for comparability | first replication use case |
| Longitude bug in `sibling-project-a` (ACC on 19/37 longitudes) | separate fix task outside this repo | re-run Pangu-2022 comparison after fix |

## Waiting on the user
- None blocking. Cockpit review rhythm assumed "end of each session"
  (not explicitly decided).

## Lessons Learned (dated, append only)
- **2026-12-23 — L-001:** xarray arithmetic joins inner and float-exact;
  mismatched grid coordinates disappear silently. In `sibling-project-a` the
  ACC ran on 19/37 longitudes (missing normalization + float noise).
  Consequence: grid assertions before every evaluation (T-001).
