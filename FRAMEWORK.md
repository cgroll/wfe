# Agentic Learning Projects — Framework v0.1 (DRAFT)

> Status: discussion draft. To be trialed on one concrete project, then iterated.
> Companion artifacts: `template/` (project template + onboarding), `STRUCTURE.md`
> (repo topologies), `template/learning-template.md` (learning format).

A framework for running projects with AI agents where **two goals** are pursued at
once: the **project goal** (e.g. "a small robot drives autonomously through my
apartment") and the **learning goal** (understanding the concepts, the data
requirements, and what does *not* work).

---

## 1. Guiding principles (Leitmotive)

1. **The user's time is precious.** Questions are batched. Default to documented
   assumptions instead of asking. Only true blockers interrupt (see §6).
2. **No walls of text.** Agent messages to the user are short and structured,
   with links to visual artifacts. All detail lives in the layers (§4), not in chat.
3. **Two complementary public interfaces.** The user can address the **Chief
   Architect** for direction and the **Teacher** for understanding. Implementation
   and review happen below that layer (§3).
4. **The main stream stays clean.** Experiments may fail loudly and often; only
   reviewed, tested work enters the critical path (§5).
5. **Understanding outranks output.** A failed experiment with a good, explained
   learning is a success. Failure and learning are decoupled (§5).
6. **WAS/WARUM outranks WOMIT.** The technology-agnostic description of a project
   (architecture, rationale, replication guide) is never only stored inside a
   tool choice. Every tool choice is an ADR (§8).

## 2. Dual goal

Every project declares two goals up front (captured during onboarding):

- **Primary goal** — loosely defined is fine; it guides direction.
- **Learning goal** — which concepts should be understood, which data is needed,
  which failure modes matter.

Consequence: experiment value is assessed on *both* axes. An experiment that does
not advance the primary goal but produces a solid learning is still worth doing.

## 3. Interaction model & roles

```
USER ⇄ Chief Architect ── orchestrates ──▶ Planner / Implementer / Evaluator
USER ⇄ Teacher ─────────▶ explanations, slides, diagrams, learning feedback
         ↑──────────────── shared artifacts + explicit handoffs ────────────────↑
```

| Role | Job | Works on layer | Talks to user? |
|---|---|---|---|
| **Chief Architect** | Owns direction: current state, next steps, milestones, ticket breakdown, priorities, scope, and autonomous progress. | L0–L3 | **yes — direction** |
| **Teacher** | Owns understanding: concept explanations, learning design, slides, diagrams, and iterative pedagogical feedback. Reads shared sources directly. | L0–L2 | **yes — understanding** |
| **Planner** | Internal planning support: breaks goals into milestones, changes and tickets; maintains specs. | L1 ↔ L3 | no, unless invited |
| **Implementer** | Executes exactly one ticket with a fresh context window, from the ticket spec alone. | L3 | no, unless invited |
| **Evaluator** | Independent review: result correct? code clean? ready for main stream? Separation of implementing and judging is a best practice. | L3 → L1 | no, unless invited |
| **Learning Archivist** | Internal support to the Teacher: distills result + review into a learning for L2, classified as dead end or progress. | L3 → L2 | no, unless invited |

**Rule:** Either public agent may be addressed directly, but only one leads a
given topic at a time. The Chief Architect owns scope and priorities; the Teacher
owns explanation and draft iteration. Scope implications go back to the Chief.
Internal roles never address the user unless explicitly invited. Handoffs use
shared artifacts, not private summaries or claimed consultations.

## 4. Layers (L0–L3)

| Layer | Artifact | Audience |
|---|---|---|
| **L0 Management pitch** | One slide / short deck: status, next milestone, biggest risk | management, user in a hurry |
| **L1 Project cockpit** | Dashboard: milestones, progress per stream, open decisions, changes in flight | user (default interface) |
| **L2 Learning journal** | Rendered learnings with concept explanations and diagrams (MyST book) | user, pedagogically |
| **L3 Ground level** | AGENTS.md, tickets, ADRs, code, specs | agents (fresh context) |

Design rule: every learning must be explainable on L2; every ticket must be
self-contained on L3. A learning that exists only on L3 is worthless for the
learning goal.

## 5. Workstreams & the learning loop

- **Main stream** (`pipeline/`): the critical path. Reproducible, tested,
  reviewed. The only content of `dvc.yaml` / `Snakefile`.
- **Experiment streams** (`experiments/EXP-xxx/`): fast, disposable, allowed to
  fail. Own `output/`; read shared code (`pkg/`) and data (`data/`) read-only.
  Run outside the main pipeline (`make experiment EXP=001`).

**Learning loop** (applies at the end of every workstream):
`hypothesis → running → assessed → dead end (archived, learning kept)`
`or progress → integrated (tests + review) → main stream`.

**Definition of Done:**
- Experiment: result **and** learning documented — especially on failure.
- Main-stream ticket: tests green, evaluator review done, docs (L1/L2/L3) updated.

**Learning format:** YAML frontmatter (id, date, type, status, workstream,
tickets, tags, milestone) + six sections: 1 hypothesis, 2 experiment,
3 result (negatives explicit), 4 **concept explanation (mandatory, with
diagram)**, 5 assessment & consequence, 6 open questions. See
`template/learning-template.md`.

**Promotion:** script moves to `pipeline/`, gets a pipeline stage, tests and
evaluator review — only then does it enter the critical path. Prototypes are
removed from the experiment space after full promotion (scratch space, not an
archive).

## 6. User interaction: urgency classes

| Class | Example | Agent behavior |
|---|---|---|
| **BLOCKING** | License acceptance required for a model download | Stop and ask: short version (what is needed) + long version (why). Waits. |
| **DIRECTIONAL** | "Experiment A or B first?" | **Non-blocking.** Proceed on a documented assumption; record it as a decision to verify later. |
| **INFORMATIONAL** | Status update, new learning, milestone reached | Write to cockpit (L1) / learning journal (L2). User pulls when convenient. |

Principle: if the user has no time, the project must not stall — except for true
blockers (licenses, safety, cost).

## 7. Guardrails

Defaults, adjustable per project during onboarding:

- **Scope:** agents stay inside the project folder; outside access needs approval.
- **Network:** web search allowed by default; downloads (models, datasets) only
  with explicit approval (couples to BLOCKING).
- **Resources:** time/cost limits per experiment — an experiment must not sprawl.
- **Destructiveness:** no destructive operations outside a sandbox; the main
  stream is always in a clean, runnable state.

## 8. Specification & ticketing: OpenSpec vs. tickets

**Short answer: the implementing agent needs only a ticket — never OpenSpec.
OpenSpec lives one layer up, at the architect/planner level. Both can coexist
with clearly separated jobs.**

| | **OpenSpec change** | **Ticket** |
|---|---|---|
| Job | Durable *change/spec layer*: why + what, specs kept in sync, archived after completion | Atomic *execution unit* for one fresh-context implementer |
| Owner | Planner / Chief Architect | Chief Architect generates, Implementer executes |
| Lifetime | Long-lived, archived into main specs | Ephemeral; closed and summarized into learnings/status |
| Human reads it? | Optionally, via cockpit summary | Only when drilling down |

**When to use which:**
- Localized, well-understood work → **ticket only**. OpenSpec would be ceremony.
- Cross-cutting changes, architecture decisions, anything where "what was
  decided and why" must survive → **OpenSpec change**; its `tasks.md` can be
  broken down into tickets.
- Not every ticket needs an OpenSpec change; not every change maps 1:1 to tickets.

**Minimal ticket format** (self-contained for a fresh context window — see
`template/ticket-template.md`): frontmatter (id, state, milestone, optional
change/learning refs) + context, task, acceptance criteria, references,
constraints, out-of-scope.

**Ticket states:** `proposed → ready → in_progress → review → done / archived`.

**Human-facing progress surface:** the **L1 cockpit** — never raw OpenSpec files
or ticket folders. It aggregates: milestones with progress, changes in flight
(OpenSpec status), ticket counts by state, latest learnings. The user drills
down only if they want to.

## 9. Repository topologies

Two sanctioned topologies (details: `STRUCTURE.md`):

- **Monorepo** — one repo with `pm/`, `pkg/`, `pipeline/`, `experiments/`,
  `data/`, `learnings/`, `diagrams/`, `book/`, `cockpit/`, `output/`.
  Default for a single project.
- **Sibling repos** — umbrella folder with separate repos per concern
  (data hub / book / lab), connected via a root AGENTS.md and shared path
  conventions. Switch when multiple projects share the same data or when data
  and presentation must version/deploy independently.

## 10. Technology menu (onboarding choices)

Defaults reflect the de-facto stack; every choice is recorded as an ADR in
`pm/decisions/`. Full questionnaire: `template/ONBOARDING.md`.

| Choice | Options | Default |
|---|---|---|
| Language / env | Python + uv | Python + uv |
| Pipeline | DVC · Snakemake · none | **DVC** |
| Book / journal | MyST (mystmd) · none | **MyST** |
| Notebooks | jupytext (.py → executed .ipynb) | jupytext |
| Diagrams | draw.io + Mermaid · Mermaid only · none | **draw.io + Mermaid** |
| Diagram export | `make diagrams` (drawio CLI → SVG) | on |
| Ticketing | markdown tickets · OpenSpec + tickets | markdown tickets |
| Video briefings | image-video-creator integration · off | **off** (on-demand later) |
| Publishing | GitHub Pages · local only | GitHub Pages |
| Topology | monorepo · sibling repos | monorepo |

## 11. Presentation surfaces

- **L1 cockpit** — HTML dashboard (start: a single self-contained file, like the
  component map built during framework design).
- **L2 learning journal** — MyST book; learnings synced from `learnings/`.
- **L0 pitch** — one-pager/deck, reusing exported charts and diagrams.
- **Optional video briefing** — narrated explainer via an external
  image-video-creator tool, on demand (milestone briefings, concept deep dives),
  with a standardized deck template so the agent only authors `storyline.yaml`.

## 12. Onboarding flow

At project start the Chief Architect walks the user through
`template/ONBOARDING.md`: names, dual goals, technology menu (§10), guardrails
(§7), topology (§9), with the Teacher available for explanations. Answers land
in `project.yaml` and ADRs; the structure is generated from them. After
onboarding, the user can address either public interface directly: the Chief
Architect for direction and the Teacher for understanding.
