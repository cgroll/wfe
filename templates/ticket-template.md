---
# Ticket frontmatter — machine-readable, filled by the Chief Architect / Planner.
id: T-XXX
title: "<short imperative title>"
state: proposed        # proposed | ready | in_progress | review | done | archived
milestone: M1
change: ""             # optional OpenSpec change ref, e.g. openspec/changes/add-x
learning: ""           # optional resulting learning id, e.g. L-007
stream: main           # main | experiment
---

# T-XXX: <title>

> **One-liner for the cockpit (L1):** what changes when this ticket is done?

## Context
Why this now. Links to relevant specs, ADRs, learnings, files.
A fresh-context implementer must understand the "why" from here alone.

## Task
Exactly one atomic thing. Imperative, unambiguous.

## Success criterion (proposal; experiments)
What result would count as helping the goal? Write it before building.

## Acceptance criteria
Checkable conditions. Tests where applicable.
- [ ] ...

## References
- Spec / ADR / learning: ...
- Files to touch: ...
- Shared code to reuse (pkg/): ...

## Constraints
Guardrails, resource limits, things not to touch.

## Out of scope
Explicitly what this ticket does NOT include.
