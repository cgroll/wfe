# Weather Forecast Evaluation

A framework for evaluating weather forecasts ourselves, comparing the results
against Google WeatherBench 2, and documenting evaluation metrics
pedagogically. Onboarding is done — answers in `project.yaml`, current state
in `PROJECT.md`, decisions in `pm/decisions/`.

- Rules: `AGENTS.md`. Dashboard: `cockpit/index.html`.
- Sessions run with the Chief Architect role:
  `vibe --trust --agent chief-architect` (role profiles in `.vibe/agents/`).

## Setup

```bash
uv sync
make run        # DVC pipeline (example stages until T-001 lands)
make serve      # book preview on http://localhost:3000
```

| Command | Effect |
|---|---|
| `make dry-run` / `make run` | show / run out-of-date pipeline stages |
| `make book` | static book in `book/_build/html` (syncs `learnings/` first) |
| `make diagrams` | draw.io sources to SVG |
| `make experiment EXP=001` | run one experiment |

Publishing is **local only** (ADR-001) — no GitHub Pages for now.

## What is here

- `book/markdown/` — metric pedagogy chapters, data inventory, WB2 comparison notes (English)
- `learnings/` — learning records (L-001: the longitude/inner-join bug investigation)
- `pm/` — milestones, tickets, decision records (ADR-000 onboarding, ADR-001 publishing)
- `wfe/` — shared package; `wfe/paths.py` exposes local reference data (`external_*` properties)
- `pipeline/` — DVC stages (template examples until the first real ticket lands)

## Data

Local holdings and WB2 sources are documented in
[book/markdown/data-inventory.md](book/markdown/data-inventory.md) and
[book/markdown/data-requirements.md](book/markdown/data-requirements.md).
Guardrails for data access (read-only sibling data, anonymous GCS reads) are
in `project.yaml`.
