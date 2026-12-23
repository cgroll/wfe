"""Numeric regression test for the central T-003 replication claim.

Pins a set of region x lead-time RMSE values from our evaluation results
(``data/processed/wb2_ifs_ens_t2m_2022_rmse_vs_reference.nc``) against the
published reference NetCDF
(``data/raw/wb2_ref_ens_mean_vs_era5_240x121_2022.nc``, fingerprinted in
``data/catalog.yaml``) within **1e-12 relative**. Measured max rel dev over
all 34 regions x 61 leads was 1.645e-14 on 2026-12-23 (implementer) and
1.663e-14 (independent reviewer re-measurement), so 1e-12 pins the claim with
~60x margin while still catching any real regression.

The pinned pairs deliberately mix public boxes, ``_land`` variants and the
empirically calibrated boxes (``wfe/regions.py`` ``EMPIRICAL_BOX_SLICES``), so
a regression in any calibrated constant shows up here.

Reads only (no writes outside pytest's basetemp); skips when the T-003
datasets/results are not present. Runs under
``uv run pytest tests/ --basetemp=.pytest-tmp``.
"""

from __future__ import annotations

import pytest
import xarray as xr

from wfe.data_access import open_local
from wfe.paths import ProjPaths

paths = ProjPaths()

RESULTS_NC = paths.wb2_replication_results_nc
REFERENCE_NC = paths.wb2_reference_nc

# region x lead-time pairs pinning the claim: public boxes, land variants and
# empirically calibrated boxes (wfe/regions.py EMPIRICAL_BOX_SLICES)
PINNED_REGIONS = [
    "global",
    "tropics",
    "europe",
    "global_land",
    "europe_land",
    "northern-africa",        # empirically calibrated box
    "south-east-asia_land",   # empirically calibrated box + land variant
]
PINNED_LEADS_H = [0, 120, 360]
REL_TOL = 1e-12


def _load():
    if not RESULTS_NC.exists():
        pytest.skip(f"T-003 results not available: {RESULTS_NC} (run `make run`)")
    if not REFERENCE_NC.exists():
        pytest.skip(f"T-003 reference not downloaded: {REFERENCE_NC}")
    results = xr.open_dataset(RESULTS_NC)
    # checked access path — also exercises the NetCDF-3 engine dispatch
    reference = open_local(REFERENCE_NC)
    return results, reference


def test_pinned_rmse_values_match_published_reference_within_1e_12():
    results, reference = _load()
    our = results["our_rmse"]                       # (region, lead_time)
    ref = reference["rmse.2m_temperature"]          # (region, lead_time)

    our_regions = [str(r) for r in our["region"].values]
    our_leads = [int(l) for l in our["lead_time"].values]
    ref_regions = [str(r) for r in ref["region"].values]
    ref_leads = [int(l) for l in ref["lead_time"].values]

    checked = 0
    for region in PINNED_REGIONS:
        assert region in our_regions, f"{region!r} missing from our results"
        assert region in ref_regions, f"{region!r} missing from the published reference"
        for lead in PINNED_LEADS_H:
            assert lead in our_leads, f"lead {lead} h missing from our results"
            assert lead in ref_leads, f"lead {lead} h missing from the reference"
            ours = float(our.sel(region=region, lead_time=lead).values)
            theirs = float(ref.sel(region=region, lead_time=lead).values)
            rel = abs(ours - theirs) / abs(theirs)
            assert rel <= REL_TOL, (
                f"{region} lead {lead} h: ours {ours:.6f} K vs published reference "
                f"{theirs:.6f} K — rel dev {rel:.2e} exceeds tolerance {REL_TOL:.0e}"
            )
            checked += 1
    assert checked == len(PINNED_REGIONS) * len(PINNED_LEADS_H)
