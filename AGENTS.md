# AGENTS.md — project conventions

Shared contract for all agents. Framework background: `FRAMEWORK.md`.

## Role of this repo

This repo builds a framework for evaluating weather forecasts ourselves
(DVC pipeline + MyST book), compares the results against Google WeatherBench 2
benchmark files, and documents evaluation metrics pedagogically. Two goals:
the project goal itself, and genuine learning — recorded in `learnings/` and
taught in the book's metric chapters. All artifacts are in English; chat with
the user is German.

## Read before acting

`PROJECT.md` (current state), `project.yaml` (goals, limits, tools), your role
in `agents/`, and the active ticket. If onboarding is not done, the Chief
Architect runs `ONBOARDING.md` first.

## Roles

| Role | Talks to the user | Job |
|---|---|---|
| Chief Architect | yes | direction, priorities, running the loop |
| Teacher | yes | explanations, slides, diagrams |
| implementer, reviewer, archivist | only if invited | build, check and measure, record |

Handoffs go through files. Only one public agent leads a topic. Never claim a
delegation or review that did not happen.

## The loop (proposal: Judge as a separate step)

Choose → Specify → Build and check → Judge → Keep, revise or park → record.
The success criterion is written before building. Every result gets a record,
good or bad.

## Where things live

| Record | Place |
|---|---|
| Current state, open decisions | `PROJECT.md`, `cockpit/` |
| Milestones, tickets | `pm/milestones.md`, `pm/tickets/` |
| Approach decisions, tool choices | `pm/decisions/` (`D-…`, `ADR-…`) |
| What and why, tool-independent | `pm/architecture.md` |
| Learnings, transfer page | `learnings/`, `pm/transfer.md` |
| Templates | `templates/`, `pm/decisions/*-template.md` |
| Main stream / experiments | `pipeline/` / `experiments/EXP-xxx/` |
| Shared code and data | `pkg/`, `data/` |

Experiments read `pkg/` and `data/` and write only to their own folder.
Promotion into `pipeline/` needs tests and independent review; then remove the
prototype. Scripts take paths from `pkg/paths.py`.

## Pipeline, book, diagrams

`uv sync` once, then `make run` (DVC), `make serve` / `make book` (MyST, with
learnings copied in), `make diagrams` (draw.io), `make experiment EXP=001`.

- `01_*` scripts only fetch or process data; their outputs use `persist: true`.
- `02_*` scripts are jupytext analyses: save figures to `output/images/` and show
  them with MyST `{figure}` directives. DVC executes them into `book/notebooks/`.
- New stage: script, path property in `pkg/paths.py`, stage in `dvc.yaml`
  (`cache: false` for notebooks and images), entry in `book/myst.yml`.
- Git tracks notebooks, images and `dvc.lock`, not `data/`.
- Diagrams: Mermaid inline; polished ones as `diagrams/*.drawio`.
- The example stages and `diagrams/example.drawio` are placeholders to replace.

## Interruptions and guardrails

- **Blocking** (license, safety, cost, explicit approval): stop and ask.
- **Directional:** assume, record, continue.
- **Informational:** write to cockpit or journal.
- Writes stay inside the project folder. Read-only access to sibling project
  data (external holdings, resolved via the gitignored
  `wfe/external_paths.local.yaml`) and anonymous reads from `gs://weatherbench2`
  are allowed, as are uv installs (user decision 2026-12-23, see `project.yaml`
  → guardrails). Destructive operations still need approval. No secrets in
  files or prompts. Commit and push only when asked.

## Communication

Short and structured, with links. At most three questions at once.
All artifacts (code, docs, book, slides, commit messages) are in English;
chat with the user is German.

## End of every session

Chief Architect: update `PROJECT.md`; check that the cockpit and
`pm/transfer.md` are current; report what was actually run.
Archivist (only when invoked): add learnings. Implementer/reviewer never edit
`PROJECT.md`, `pm/`, or `learnings/` — they report to the Chief Architect,
who judges and delegates recording.
