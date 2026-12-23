# EXP-003 step 02 — region box identification

Init range: 2022-01-01T00:00 .. 2022-12-15T12:00 (698 inits)

## Public box verification (validates map + weights + semantics + init range)

| region | max rel dev | mean rel dev |
|---|---|---|
| global | 1.645e-14 | 3.685e-16 |
| global_land | 1.764e-15 | 5.449e-16 |
| tropics | 4.756e-15 | 2.082e-16 |
| tropics_land | 7.973e-16 | 2.583e-16 |
| northern-hemisphere | 6.177e-15 | 2.319e-16 |
| northern-hemisphere_land | 4.432e-15 | 5.774e-16 |
| southern-hemisphere | 2.899e-15 | 1.760e-16 |
| southern-hemisphere_land | 8.420e-16 | 3.017e-16 |
| europe | 1.344e-15 | 1.152e-16 |
| europe_land | 8.187e-16 | 2.242e-16 |
| north-america | 3.916e-16 | 8.414e-17 |
| north-america_land | 9.269e-16 | 2.992e-16 |
| north-atlantic | 1.306e-15 | 1.412e-16 |
| north-atlantic_land | 4.001e-16 | 1.020e-16 |
| north-pacific | 6.598e-16 | 1.181e-16 |
| north-pacific_land | 4.387e-16 | 2.280e-16 |
| east-asia | 3.387e-16 | 8.459e-17 |
| east-asia_land | 7.837e-16 | 1.874e-16 |
| ausnz | 3.379e-16 | 8.052e-17 |
| ausnz_land | 3.871e-16 | 1.032e-16 |
| arctic | 2.169e-15 | 1.643e-16 |
| arctic_land | 1.606e-15 | 4.926e-16 |
| antarctic | 6.724e-16 | 3.453e-16 |
| antarctic_land | 3.579e-15 | 4.290e-16 |

## Identified boxes (exhaustive grid-index search, all 61 leads)

### northern-africa
- lat slice: [5.249999999999974, 32.250000000000014] (grid values [5.999999999999996, 31.499999999999993])
- lon slice: [[347.25, None], [None, 38.24999999999999]] (grid values [348.0, 358.5, 0.0, 37.49999999999999])
- max rel dev vs reference (all 61 leads): 5.651e-16
- _land cross-check (boolean mask lsm>0): max rel dev 5.433e-16
- filter-pass candidates: 1

### southern-africa
- lat slice: [-29.25000000000003, 5.250000000000021] (grid values [-28.500000000000007, 4.5])
- lon slice: [12.75, 38.24999999999999] (grid values [13.5, 37.49999999999999])
- max rel dev vs reference (all 61 leads): 3.799e-16
- _land cross-check (boolean mask lsm>0): max rel dev 3.751e-16
- filter-pass candidates: 1

### south-america
- lat slice: [-39.75000000000003, 5.250000000000021] (grid values [-39.00000000000001, 4.5])
- lon slice: [284.25, 315.75] (grid values [285.0, 315.0])
- max rel dev vs reference (all 61 leads): 8.002e-16
- _land cross-check (boolean mask lsm>0): max rel dev 6.231e-16
- filter-pass candidates: 1

### west-asia
- lat slice: [15.749999999999972, 60.75000000000001] (grid values [16.499999999999993, 59.999999999999986])
- lon slice: [42.75, 102.74999999999999] (grid values [43.5, 101.99999999999999])
- max rel dev vs reference (all 61 leads): 3.931e-16
- _land cross-check (boolean mask lsm>0): max rel dev 4.826e-16
- filter-pass candidates: 1

### south-east-asia
- lat slice: [-12.750000000000025, 24.75000000000002] (grid values [-12.000000000000004, 24.0])
- lon slice: [95.25, 125.24999999999999] (grid values [96.0, 124.49999999999999])
- max rel dev vs reference (all 61 leads): 5.763e-16
- _land cross-check (boolean mask lsm>0): max rel dev 3.904e-16
- filter-pass candidates: 1
