# Milestones

| Id | Goal | Success criterion | State |
|---|---|---|---|
| M0 | Project instantiated from agentic-lab-template; onboarding recorded; book builds warning-free | `uv sync`, `make run`, `make book` all succeed; `project.yaml`, ADR-000/001, AGENTS.md adapted | done (2026-12-23) |
| M1 | Replicate existing WB2 metrics with own pipeline | (1) own DVC pipeline reproduces a WB2 reference curve (IFS ENS T2M 2022 vs `ens_mean_vs_era5_240x121_2022.nc`) with explained tolerances; (2) event-based use case runs (Brier score with defined event + reliability diagrams); grid safety proven via L-001 test cases; book explains each metric family incl. pros/cons and threshold choice | **done (2026-12-23)** — (1) T-003: max rel dev 1.645e-14, independently recomputed 1.663e-14; (2) T-004: Brier + reliability + BSS for p10-quantile and frost events, D-001; grid safety via T-001; book chapters updated |
| M2 | Define and evaluate own metric tailored to user needs | A self-designed metric (motivated by own use cases, e.g. downstream applications / extended-range) is specified, implemented, evaluated against existing metrics, and documented in the book with pros/cons | open |
