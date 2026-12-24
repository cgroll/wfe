---
id: T-008
title: "Remove hard network dependency from evaluation stages (offline reproduce)"
state: draft
milestone: M2
change: ""
learning: "L-008"
stream: main
---

# T-008: Remove hard network dependency from evaluation stages

> **One-liner for the cockpit (L1):** when this is done, `make run` reproduces
> all evaluation results fully offline once data is downloaded — no remote
> store is opened during metric computation.

## Context
Found in T-007 review (item 6, recorded as known limitation): the T-007
evaluate stage opens the **remote** WB2 store during evaluation — to fetch the
full-grid latitude coordinate for the weights triple-check
(`pipeline/01_t007_evaluate.py`, grid check 3). Metrics themselves run on
stored local data only, but the stage has a hard network dependency with no
offline fallback (the else-branch only covers non-`gs://` sources).

Why it matters: reproducibility offline (travel, GCS outage, cost control) and
the project principle that downloaded data + catalog + code suffice to
reproduce results (ADR-002/003). The full-grid latitude coordinate needed for
the weights check is static metadata — it can be captured once at download
time and stored locally.

## Task
1. At download time (T-007 download stage and analogous stages), persist the
   static remote metadata needed downstream (full-grid latitude/longitude
   coordinates, chunk geometry) as a small local sidecar artifact, catalog-
   registered or stored next to the dataset with its fingerprint.
2. Change evaluation stages to read that local sidecar instead of opening the
   remote store; fail loudly if the sidecar is missing (with a clear message
   pointing to the download stage).
3. Verify offline reproduction: with network disabled (or gs:// made
   unreachable in a test), `dvc repro` of the evaluation stages succeeds from
   local data alone. Add a test that simulates the offline condition.
4. Check the other evaluation stages (T-003/T-004/T-006) for the same pattern
   and fix where present; document any intentional remaining remote reads.

## Success criterion (proposal; written before building)
With the network unavailable, all evaluation stages re-run successfully from
local data + catalog alone; the weights/metadata triple-checks still run
against the persisted sidecar.

## Acceptance criteria
- [ ] Static remote metadata persisted locally at download time
- [ ] Evaluation stages read sidecar, no remote opens; loud failure if missing
- [ ] Offline reproduction demonstrated (test simulating unreachable gs://)
- [ ] Other stages audited; intentional remote reads documented
- [ ] Tests + short report note; paths via `wfe/paths.py`

## References
- T-007 review item 6; ADR-002/003; L-008
- Files: `pipeline/01_t007_evaluate.py`, `pipeline/01_t007_download.py`,
  `wfe/wb2_subset.py`, `wfe/transfer_plan.py`, possibly T-003/T-004 stages

## Constraints
Writes only in this repo; no new downloads needed (metadata only).

## Out of scope
- Changing metric implementations
- Re-downloading any bulk data
