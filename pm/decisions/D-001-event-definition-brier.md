# D-001: Event definition for Brier-style metrics

- **Date:** 2026-12-23
- **Decision:** Event = climatological **p10 quantile of T2M** (per grid point
  × day-of-year × hour), i.e. "locally unusually cold". Additionally, a
  **sensitivity run with an absolute threshold** is built into the first Brier
  use case (T-004) so the choice can be revisited on evidence, not abstraction.
- **Why:** comparable across space and season (an absolute threshold like 0°C
  means different things in the tropics vs. the arctic, summer vs. winter);
  matches prior work in sibling-project-d (percentile-based event
  definitions). User decision 2026-12-23 (chose "p10 + sensitivity" over
  pure-quantile, pure-absolute, or discuss-first).
- **Consequences:** T-004 must compute our own quantile climatology from ERA5
  (public WB climatology is means only — gap noted in data-inventory.md) and
  needs member-level IFS ENS data (not the ens-mean store used in T-003).
- **Revisit when:** the sensitivity run shows the absolute threshold is more
  appropriate for the target use cases (e.g. some downstream applications care about
  absolute frost, not local anomalies) — then record a new decision and
  update this one.
