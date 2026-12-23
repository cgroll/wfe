"""Numeric regression test pinning the central T-004 Brier/BSS numbers.

Pins a set of lead-time x event-variant values from our evaluation results
(``data/processed/t004_brier_per_lead.nc``) against the **expected values
stored on 2026-12-23** (implementer run, independently re-measured by the
reviewer) within **1e-12 relative / 1e-15 absolute** — modeled on
``tests/test_wb2_replication.py`` (T-003's 1e-12 RMSE pin).

Pinned quantities per lead time (0 h, 120 h, 360 h) for **both** event
variants (D-001: p10 quantile main event + absolute frost 273.15 K
sensitivity):

- ``brier_p10`` / ``brier_frost`` — the raw Brier scores,
- ``bs_ref_p10`` / ``bs_ref_frost`` — the climatological-reference Brier scores,
- ``bss_p10`` / ``bss_frost`` — Brier skill scores vs that reference,
- ``base_rate_p10`` / ``base_rate_frost`` — observed event base rates,

plus the mean-over-leads Brier scores and the ratio-of-means BSS stored as
dataset attrs (``bss_mean_over_leads_p10`` / ``..._frost``), which are the
numbers quoted in ``output/reports/t004_brier_report.md`` and the book
chapter ``book/markdown/event-based-metrics.md``.

Reads only (no writes outside pytest's basetemp); skips when the T-004
results are not present. Runs under
``uv run pytest tests/ --basetemp=.pytest-tmp``.
"""

from __future__ import annotations

import pytest
import xarray as xr

from wfe.paths import ProjPaths

paths = ProjPaths()

RESULTS_NC = paths.t004_brier_per_lead_nc

# lead times (hours) x variables pinning the T-004 claim; expected values are
# the float64 numbers stored in data/processed/t004_brier_per_lead.nc on
# 2026-12-23 (run of pipeline/01_evaluate_t004_brier.py, DVC stage
# 'evaluate_t004_brier').
PINNED_LEADS_H = [0, 120, 360]
EXPECTED = {
    "brier_p10": {
        0: 0.03604864447174429,
        120: 0.0532814352599212,
        360: 0.07488122199895568,
    },
    "brier_frost": {
        0: 0.03340937082124454,
        120: 0.05209796597867108,
        360: 0.10371022026574442,
    },
    "bs_ref_p10": {
        0: 0.07621454354611279,
        120: 0.08773714058701342,
        360: 0.06511674910823831,
    },
    "bs_ref_frost": {
        0: 0.11408214060312978,
        120: 0.11238022487599353,
        360: 0.10146600421767867,
    },
    "bss_p10": {
        0: 0.5270109510013211,
        120: 0.39271516140785023,
        360: -0.14995332267719141,
    },
    "bss_frost": {
        0: 0.7071463539812999,
        120: 0.5364134033709328,
        360: -0.02211791097293192,
    },
    "base_rate_p10": {
        0: 0.08276817943264096,
        120: 0.09717142573376679,
        360: 0.06889593638529787,
    },
    "base_rate_frost": {
        0: 0.3487837151542931,
        120: 0.38973065934418855,
        360: 0.4072385473839346,
    },
}

# mean over all 61 leads (plain mean of the per-lead values)
EXPECTED_MEAN_OVER_LEADS = {
    "brier_p10": 0.05961907235793012,
    "brier_frost": 0.06839858825608916,
    "bs_ref_p10": 0.07736830270115737,
    "bs_ref_frost": 0.10661724072878094,
    "base_rate_p10": 0.08421063393171,
    "base_rate_frost": 0.36258266452864446,
}

# ratio-of-means BSS stored as dataset attrs (the headline skill numbers)
EXPECTED_BSS_MEAN_ATTRS = {
    "bss_mean_over_leads_p10": 0.229412171697567,
    "bss_mean_over_leads_frost": 0.35846596865055425,
}

REL_TOL = 1e-12
ABS_TOL = 1e-15


def _load():
    if not RESULTS_NC.exists():
        pytest.skip(f"T-004 results not available: {RESULTS_NC} (run `make run`)")
    return xr.open_dataset(RESULTS_NC)


def _close(actual: float, expected: float, what: str) -> None:
    rel = abs(actual - expected) / max(abs(expected), ABS_TOL)
    assert rel <= REL_TOL or abs(actual - expected) <= ABS_TOL, (
        f"{what}: stored {actual!r} vs expected {expected!r} — "
        f"rel dev {rel:.2e} exceeds tolerance {REL_TOL:.0e}"
    )


def test_pinned_brier_bss_values_match_stored_expected_within_1e_12():
    ds = _load()
    leads = [int(l) for l in ds["lead_time"].values]
    checked = 0
    for var, by_lead in EXPECTED.items():
        assert var in ds.data_vars, f"{var!r} missing from {RESULTS_NC}"
        for lead, expected in by_lead.items():
            assert lead in leads, f"lead {lead} h missing from {RESULTS_NC}"
            actual = float(ds[var].sel(lead_time=lead).values)
            _close(actual, expected, f"{var} at lead {lead} h")
            checked += 1
    assert checked == len(EXPECTED) * len(PINNED_LEADS_H)


def test_mean_over_leads_and_bss_attrs_match_stored_expected():
    ds = _load()
    for var, expected in EXPECTED_MEAN_OVER_LEADS.items():
        actual = float(ds[var].mean().values)
        _close(actual, expected, f"mean over leads of {var}")
    for attr, expected in EXPECTED_BSS_MEAN_ATTRS.items():
        assert attr in ds.attrs, f"attr {attr!r} missing from {RESULTS_NC}"
        _close(float(ds.attrs[attr]), expected, f"dataset attr {attr}")
    # the attr must be consistent with the per-lead values it summarizes
    for variant in ("p10", "frost"):
        ratio = 1.0 - float(ds[f"brier_{variant}"].mean()) / float(ds[f"bs_ref_{variant}"].mean())
        _close(ratio, float(ds.attrs[f"bss_mean_over_leads_{variant}"]), f"ratio-of-means BSS {variant}")
