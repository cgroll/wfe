# Transfer page (proposal)

Read this first when starting a similar project. One row per approach decision.

| Choice | Outcome | Why, and limit | Depends on which condition | Re-test if | Records |
|---|---|---|---|---|---|
| Publishing local only | works; book builds locally (`make book`) | keeps everything private while iterating; limit: no public sharing | project stays local in `~/research` | a GitHub repo is created and the book should be published | ADR-001 |
| DVC over Snakemake for the pipeline | matches sibling projects (`weather-forecast`, `sibling-project-d`) | user requirement; stage pattern mirrored from `sibling-project-d` | — | a stage needs features DVC lacks | ADR-000, `dvc.yaml` |
| Grid assertions before every evaluation | mandatory design element (from L-001) | silent inner-join data loss is otherwise undetectable | any evaluation on WB2/local grid data | a new data source with different grid conventions appears | L-001, T-001 |
