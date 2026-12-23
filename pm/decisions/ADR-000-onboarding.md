# ADR-000: Onboarding decisions

- **Date:** 2026-12-23
- **Need (tool-independent):** instantiate the agentic-lab template for a weather-forecast evaluation project; record goals, success criteria, guardrails and tool choices so any agent can continue from files alone.
- **Options:** the questionnaire in `ONBOARDING.md` (rounds 1–4); every question had a default or could stay open.
- **Choice:** all answers recorded in `project.yaml`. Summary:
  - **Names:** `weather-forecast-evaluation`, package `wfe`.
  - **Primary goal:** own forecast-evaluation framework + comparison against Google WeatherBench 2 + pedagogical metric documentation.
  - **Done when:** multiple use cases end to end — (1) WB2 reference-curve replication with explained tolerances, (2) event-based use case (Brier + reliability diagrams); book explains each metric family incl. pros/cons and threshold choice.
  - **Learning goal:** independently choose/design/critique evaluation metrics (thresholds, calibration vs. discrimination, data requirements).
  - **Guardrails (user decision):** writes only inside the project folder; read-only sibling-project data and anonymous `gs://weatherbench2` reads plus uv installs allowed without per-action approval; destructive ops need approval.
  - **Learnings:** actively maintained (`learnings/L-*.md`, synced into the book via `make book-sync`).
  - **Agents:** Vibe, session-default models.
- **Tool choices (round 4):**

| Choice | Default | Chosen | ADR if non-default |
|---|---|---|---|
| Pipeline | DVC | DVC (user explicitly required DVC over Snakemake) | — (default) |
| Learning journal | MyST | MyST | — |
| Notebooks | jupytext | jupytext | — |
| Diagrams | draw.io + Mermaid | draw.io + Mermaid | — |
| Ticketing | Markdown files | Markdown files | — |
| Video briefings | off | off (`video/` removed) | — |
| Publishing | GitHub Pages | **local** | ADR-001 |
| Topology | monorepo | monorepo | — |

- **Why:** the choices match the existing research-project ecosystem (DVC pipelines in `weather-forecast`, `sibling-project-d`, `climate-data`; MyST books) and the user's explicit instructions.
- **What would make us switch:** publishing need (→ ADR-001 revisit), a cross-cutting change requiring OpenSpec (→ ticketing ADR), or video briefings on demand.
