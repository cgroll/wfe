# Onboarding — starting a new project

The **Chief Architect** runs this with the user, with the **Teacher** available
for explanations. Ask at most three questions at a time. Every question has a
default or may stay open; record an assumption and continue. Answers go to
`project.yaml`.

## Round 1: goals

1. **Names:** repository name (e.g. `robot-navigation`) and short package
   abbreviation (e.g. `rnav`).
2. **Primary goal:** one sentence; loosely defined is fine.
3. **Done when:** how will we see that the goal is reached?
4. **Learning goal:** what do you want to be able to decide yourself when the
   project ends, as if you led a similar one?
5. **Prior knowledge:** what do you already know well, and what is new?

## Round 2: starting point

6. **Open questions:** what is unknown? Which one could sink the project?
7. **Prior work:** learnings or a transfer page from a similar project? What
   differs this time?
8. **Constraints:** hardware, data, deadline, budget, anything that must be used
   or avoided.

## Round 3: autonomy

9. **How far without you:** time or cost limit per experiment, and after how
   many failed attempts should the agents ask? (suggestion: one work session; 3)
10. **Approvals:** web search allowed? Downloads only with approval? Anything
    outside the project folder?
11. **Updates:** how often will you look at the cockpit?
12. **Agent tool and models:** Claude Code, Vibe or other; which model for
    direction, which for implementation?

## Round 4: tools (defaults; each choice gets an ADR)

| Choice | Default | Alternatives |
|---|---|---|
| Pipeline | DVC | Snakemake, none |
| Learning journal | MyST | none |
| Notebooks | jupytext | none |
| Diagrams | draw.io + Mermaid | Mermaid only, none |
| Ticketing | Markdown files | OpenSpec + tickets (for cross-cutting changes) |
| Video briefings | off | on demand |
| Publishing | GitHub Pages | local only |
| Topology | monorepo | sibling repos (shared data or separate deployment) |

## Then the Chief Architect

1. fills `project.yaml` and writes `pm/decisions/ADR-000-onboarding.md`;
2. adapts `AGENTS.md` (role of this repo, tools actually chosen);
3. adapts the shipped tooling to the choices: `python3 tools/init_project.py
   <name> <abbreviation> [github-user]`,
   removes what was not chosen (with `publishing: local`, delete
   `.github/workflows/`; with video off, delete `video/`), then `uv sync`, `make run`, `make book`. Downloads and
   installs need approval;
4. writes milestone M1 with a success criterion, the first decision record and
   the first ticket;
5. updates `PROJECT.md` and `cockpit/index.html`, then shows the user a short
   summary with the assumptions made.
