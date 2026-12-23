# EXP-003 — WB2 reference protocol calibration (supports T-003)

Experiments write only to this folder; they read `wfe/` and `data/` (catalog
datasets). Findings are promoted into the main stream (constants in
`pipeline/01_evaluate_wb2_replication.py`, bounds in `wfe/regions.py`) with
tests; this folder keeps the evidence.

## Question

The published WB2 reference file `ens_mean_vs_era5_240x121_2022.nc` was
computed with a specific evaluation protocol that is **not fully documented
in the public repo**:

1. **Which init times** of 2022 were averaged? (The ERA5 store ends
   2023-01-10 18:00, so the last 10 inits of 2022 have no truth at the
   longest leads — they cannot have been part of the computation with this
   store. But was the range exactly the 720 fully-available inits, or
   something else?)
2. **What are the bounding boxes** of the 5 reference regions whose
   definitions are not public anywhere in the WB2 repo history
   (`northern-africa`, `southern-africa`, `south-america`, `west-asia`,
   `south-east-asia`)?

## Method

- `01_scan_init_times.py`: computes the per-init-time spatial MSE (WB2
  latitude weights) for fingerprint regions with publicly documented boxes
  (global, tropics, hemispheres, europe, north-america, arctic + `_land`
  variants) over all 730 inits of 2022, then scans candidate contiguous init
  ranges and scores each against the published reference curve
  (max relative deviation over all leads x fingerprint regions). Grid
  assertions run before any metric (L-001 rule).
- `02_identify_regions.py`: with the init range fixed by 01, computes the
  per-gridpoint MSE map (mean over inits of (forecast - truth)^2 per lead and
  grid point) and (a) verifies the public boxes against the reference,
  (b) exhaustively searches lat/lon index ranges (prefix-sum box queries,
  all 61 leads at once) for the 5 unknown boxes, cross-checking each found
  box against its `_land` reference curve.

## Outputs (this folder only)

- `output/per_init_mse_fingerprint.nc` — per-init spatial MSE (fingerprint regions)
- `output/init_range_scan.json` / `.md` — scan evidence
- `output/gridpoint_mse_map.nc` — per-lead per-gridpoint MSE map
- `output/region_identification.json` / `.md` — identified boxes + match quality

## Promotion

- init range -> `INIT_TIME_RANGE` in `pipeline/01_evaluate_wb2_replication.py`
- boxes -> `EMPIRICAL_BOX_SLICES` in `wfe/regions.py` (+ tests)
