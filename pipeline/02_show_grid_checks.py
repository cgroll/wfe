# ---
# jupytext:
#   text_representation:
#     format_name: percent
#   kernelspec:
#     display_name: Python 3
#     language: python
#     name: python3
# ---

# %% [markdown]
# # Grid checks in action (T-001)
#
# Every evaluation dataset in this project passes through one checked access
# path (`wfe/data_access.py`) before any metric is computed. The reason is
# learning **L-001**: in the predecessor prototype (sibling-project-a), a missing
# longitude normalization (0–360 vs −180–180) plus float-exact inner joins left
# the ACC on **19 of 37 longitudes** — silently. xarray arithmetic aligns on
# shared coordinates with an *inner, float-exact* join; mismatched coordinates
# disappear without warning, and `allclose` alone does not protect against it.
#
# This notebook shows the checks running on real data:
#
# 1. the checked access path (WB2 GCS + local holdings),
# 2. a longitude convention mismatch failing loudly — and explicit
#    normalization fixing it,
# 3. the L-001 failure mode reproduced on the old climatology artifact,
# 4. the full stage report (`output/reports/grid_check_report.md`).
#
# DVC executes this notebook into `book/notebooks/02_grid_checks.ipynb`; the
# book build reads the pre-executed notebook.

# %%
import json

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from wfe.data_access import (
    check_grid,
    inner_join_survivors,
    normalize_longitude,
    open_local,
    open_wb2,
    summarize_dataset,
)
from wfe.paths import ProjPaths

paths = ProjPaths()
paths.ensure_directories()

EUROPE_REGION = (-12.5, 42.5, 35.0, 75.0)  # old europe_2022_v1.yaml region

# %% [markdown]
# ## 1. The checked access path
#
# One WB2 dataset (anonymous `gcsfs`) and one local holding (paths only via
# `wfe/paths.py`) — opened through `open_wb2()` / `open_local()`:

# %%
wb2 = open_wb2("era5_6h_240x121")
local_file = sorted(paths.external_era5_z500_6h.glob("*.zarr"))[-1]
local = open_local(local_file)

for s in (summarize_dataset("WB2 era5 6h 240x121", wb2),
          summarize_dataset(f"local ERA5 Z500 ({local_file.name})", local)):
    print(f"{s.name}: lon convention={s.longitude_convention}, "
          f"lon range={s.longitude_range}, lat range={s.latitude_range}, "
          f"sizes={s.sizes}")

# %% [markdown]
# ## 2. Convention mismatch fails loudly — normalization fixes it
#
# Raw, the WB2 store (0–360) and the local holding (−180–180) must **not** be
# combined: the check fails loudly. After explicit `normalize_longitude()` on
# both sides, the local grid is verified as a safe subset of the WB2 grid
# (allclose **and** the exact inner-join simulation):

# %%
raw = check_grid("wb2_era5", wb2, "local_z500", local, expect="subset")
print("RAW pair ok?", raw.ok)
for c in raw.failed:
    print(f"  FAIL {c.name}: {c.message[:120]}...")

# %%
fixed = check_grid(
    "wb2_era5_norm", normalize_longitude(wb2),
    "local_z500_norm", normalize_longitude(local),
    expect="subset",
)
print("After normalize_longitude on both sides, ok?", fixed.ok)
for c in fixed.checks:
    print(f"  {c.status.upper():4s} {c.name}")

# %% [markdown]
# ## 3. L-001 reproduced on the old climatology artifact
#
# The old predecessor-prototype (sibling-project-a) Europe artifacts: the forecast was
# normalized
# (−12..42, clean floats), the climatology was not (0..42, noisy floats like
# `7.499999999999999`). The check must fail loudly — and the exact-join
# simulation reproduces the ACC-on-19/37 failure mode:

# %%
old_forecast = open_local(paths.external_prototype_forecast_pangu_europe)
old_climatology = open_local(paths.external_prototype_climatology_europe)

l001 = check_grid(
    "old_forecast", old_forecast, "old_climatology", old_climatology,
    expect="same", region=EUROPE_REGION,
)
print("L-001 old pair ok?", l001.ok, "(must be False — fail loudly)")
for c in l001.failed:
    print(f"  FAIL {c.name}: {c.message[:130]}...")

fc_lon = old_forecast["longitude"].values
cl_lon = old_climatology["longitude"].values
survivors = inner_join_survivors(fc_lon, cl_lon)
print(f"\ninner+exact join survivors: {survivors} of {fc_lon.size} forecast longitudes")

# the real xarray subtraction (what ACC.compute_chunk does), one slice:
diff = (old_forecast["2m_temperature"].isel(time=0, prediction_timedelta=0)
        - old_climatology["2m_temperature"].isel(hour=0, dayofyear=0))
print(f"real xarray subtraction keeps {diff.sizes['longitude']} longitudes")

# %%
# Figure: which longitudes survive the join?
surviving = set(float(v) for v in diff["longitude"].values)
fig, ax = plt.subplots(figsize=(14, 3.2))
for y, lons, label in ((1, fc_lon, "forecast (normalized, 37)"),
                       (0, cl_lon, "climatology (not normalized, 29)")):
    colors = ["#2ca02c" if float(v) in surviving else "#d62728" for v in lons]
    ax.scatter(lons, [y] * len(lons), c=colors, s=60, zorder=3, label=label)
ax.set_yticks([0, 1])
ax.set_yticklabels(["climatology (29)", "forecast (37)"])
ax.set_xlabel("longitude [deg E]")
ax.set_title(
    f"L-001 failure mode: xarray inner+exact join keeps {survivors} of {fc_lon.size} "
    "longitudes\n(green = survives the join, red = silently dropped)"
)
ax.grid(axis="x", alpha=0.3)
fig.tight_layout()
fig.savefig(paths.images_path / "02_l001_longitude_join_loss.png", dpi=150, bbox_inches="tight")
plt.show()

# %% [markdown]
# ```{figure} ../../output/images/02_l001_longitude_join_loss.png
# :name: fig-02-l001-join-loss
# The L-001 failure mode reproduced on the old predecessor-prototype (sibling-project-a)
# artifacts:
# the float-exact inner join keeps only 19 of the 37 forecast longitudes
# (green). 8 western longitudes are missing from the climatology entirely
# (missing 0–360 → −180–180 normalization), 10 more are lost to float noise
# (`7.5` vs `7.499999999999999`). No error is raised — which is why the grid
# checks of `wfe/data_access.py` are mandatory before every evaluation.
# ```

# %% [markdown]
# After explicit `normalize_longitude()` the float noise is gone (29 survivors
# instead of 19) — but the domain truncation remains and still fails loudly
# (region coverage + coordinate lengths):

# %%
l001_norm = check_grid(
    "old_forecast_norm", normalize_longitude(old_forecast),
    "old_climatology_norm", normalize_longitude(old_climatology),
    expect="same", region=EUROPE_REGION,
)
print("normalized old pair ok?", l001_norm.ok, "(still False — truncation remains)")
print("survivors after normalization:",
      inner_join_survivors(normalize_longitude(old_forecast)["longitude"].values,
                           normalize_longitude(old_climatology)["longitude"].values))
for c in l001_norm.failed:
    print(f"  FAIL {c.name}")

# %% [markdown]
# ## 4. The full stage report
#
# DVC stage `check_data_access` (`pipeline/01_check_data_access.py`) writes the
# complete report to `output/reports/grid_check_report.md` (+ `.json`) and
# verifies on every run that must-pass checks pass and the L-001 must-fail
# checks fail loudly:

# %%
with open(paths.grid_check_report_json) as f:
    stage_report = json.load(f)

print("generated:", stage_report["generated"])
print("all verifications passed:", stage_report["all_verifications_passed"])
pd.DataFrame(stage_report["verifications"])

# %% [markdown]
# ## Using the checks in evaluation stages
#
# ```python
# from wfe.data_access import assert_grid, normalize_longitude, open_wb2, open_local
#
# forecast = normalize_longitude(open_wb2("ifs_ens_240x121"))
# truth = normalize_longitude(open_local(paths.some_holding))
# assert_grid("forecast", forecast, "truth", truth, expect="same",
#             region=(lon_min, lon_max, lat_min, lat_max))  # raises GridMismatchError
# ```
#
# `assert_grid` raises `GridMismatchError` on any failed check — a grid
# mismatch stops the pipeline loudly instead of corrupting metrics silently.
