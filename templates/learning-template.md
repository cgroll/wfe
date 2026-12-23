---
id: L-XXX
date: YYYY-MM-DD
type: experiment          # experiment | main
status: hypothesis        # hypothesis | running | assessed | dead end | progress | integrated
workstream: EXP-XXX
tickets: []
tags: []
milestone: ""
# Added fields (proposal): they make a result transferable.
outcome: ""               # worked | failed | partly | inconclusive
context: ""               # conditions that held during the trial
why: ""                   # mechanism; say whether measured or presumed
revisit_if: ""            # which change would reopen the question
---

# L-XXX: <statement, not a topic>

> **Cockpit one-liner:** what do we know now, and what changes because of it?

## 1. Hypothesis
We believed … We wanted to test it because …

## 2. Experiment
Setup, data, metric, success criterion (written before), folder.

## 3. Result
Observations and numbers. State negative results explicitly.

## 4. Concept explanation (mandatory)
How the concept works, understandable without prior knowledge, with a diagram:

Charts from the experiment go in as `![caption](../output/images/name.png)`.

```mermaid
flowchart LR
    A[Step 1] --> B[Step 2]
```

Why it behaves this way in our case.

## 5. Assessment and consequence
Dead end or progress, and why. Decision records affected.
- [ ] Dead end: archived, learning kept
- [ ] Progress: promoted with tests and independent review
- [ ] Updated: `PROJECT.md` · decision record · `pm/transfer.md` · cockpit

## 6. Open questions
