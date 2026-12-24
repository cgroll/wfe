"""Tests for the T-009 helpers: wfe/roc_auc.py (ROC-AUC, bootstrap CI, Murphy
decomposition, monotone-recalibration divergence demo).

Pins:
- ROC-AUC against HAND-COMPUTED tiny examples (perfect separation, reversal,
  constant/ties, mixed ties) — sklearn-free implementation checked on cases
  where the answer is known by hand;
- AUC against a brute-force pairwise double loop on random tie-heavy data
  (member-fraction-like probabilities k/50);
- ROC curve points against a hand-computed curve + trapezoid area == AUC;
- Murphy decomposition: identity BS == REL − RES + UNC on random data,
  hand-computed tiny example, perfect forecast, constant (climatology)
  forecast;
- the T-009 divergence property: strictly monotone recalibration leaves AUC,
  RES and UNC exactly invariant and moves only REL (hence BS); a constant
  forecast has AUC = 0.5 and BS = UNC; rank reversal gives AUC -> 1 − AUC;
- bootstrap CI: determinism, discarded single-class replicates counted,
  loud refusal when too few valid replicates, block variant, loud failures;
- numeric regression pin + invariants on the STORED T-009 results (skip when
  the artifacts are absent — run `make run` first).

Run: uv run pytest tests/test_t009_roc_auc.py -v
"""

from __future__ import annotations

import json

import numpy as np
import pytest
import xarray as xr

from wfe.paths import ProjPaths
from wfe.roc_auc import (
    auc_bootstrap_ci,
    base_rate_subsampling_probe,
    monotone_recalibration_comparison,
    murphy_decomposition,
    roc_auc_score,
    roc_curve,
)

paths = ProjPaths()


def _brute_force_auc(p: np.ndarray, o: np.ndarray) -> float:
    """Reference implementation: explicit event x non-event pair loop."""
    p = np.asarray(p, dtype="float64")
    o = np.asarray(o, dtype="float64")
    pos = p[o == 1.0]
    neg = p[o == 0.0]
    total = 0.0
    for a in pos:
        for b in neg:
            if a > b:
                total += 1.0
            elif a == b:
                total += 0.5
    return total / (pos.size * neg.size)


# --------------------------------------------------------------------------- #
# ROC-AUC on hand-computed tiny examples                                        #
# --------------------------------------------------------------------------- #


def test_auc_perfect_separation():
    p = np.array([0.1, 0.2, 0.8, 0.9])
    o = np.array([0.0, 0.0, 1.0, 1.0])
    assert roc_auc_score(p, o) == pytest.approx(1.0, abs=1e-15)


def test_auc_perfect_reversal():
    p = np.array([0.9, 0.8, 0.2, 0.1])
    o = np.array([0.0, 0.0, 1.0, 1.0])
    assert roc_auc_score(p, o) == pytest.approx(0.0, abs=1e-15)


def test_auc_constant_forecast_is_one_half():
    p = np.full(6, 0.3)
    o = np.array([0.0, 0.0, 0.0, 1.0, 1.0, 1.0])
    assert roc_auc_score(p, o) == pytest.approx(0.5, abs=1e-15)


def test_auc_hand_computed_with_ties():
    # positives {0.4, 0.9}, negatives {0.1, 0.4}:
    # 0.4>0.1 win, 0.4==0.4 tie, 0.9>0.1 win, 0.9>0.4 win -> (1+.5+1+1)/4
    p = np.array([0.1, 0.4, 0.4, 0.9])
    o = np.array([0.0, 0.0, 1.0, 1.0])
    assert roc_auc_score(p, o) == pytest.approx(0.875, abs=1e-15)


def test_auc_hand_computed_interleaved():
    # positives {0.4, 0.8}, negatives {0.2, 0.6}: win, loss, win, win -> 3/4
    p = np.array([0.2, 0.4, 0.6, 0.8])
    o = np.array([0.0, 1.0, 0.0, 1.0])
    assert roc_auc_score(p, o) == pytest.approx(0.75, abs=1e-15)


def test_auc_all_ties_across_classes():
    p = np.array([0.3, 0.3, 0.3])
    o = np.array([0.0, 1.0, 0.0])
    assert roc_auc_score(p, o) == pytest.approx(0.5, abs=1e-15)


def test_auc_matches_brute_force_on_random_tie_heavy_data():
    for seed in range(5):
        r = np.random.default_rng(seed)
        p = r.integers(0, 51, size=200) / 50.0  # member-fraction-like ties
        o = (r.random(200) < 0.3).astype("float64")
        if o.sum() == 0 or o.sum() == o.size:
            continue
        assert roc_auc_score(p, o) == pytest.approx(_brute_force_auc(p, o), abs=1e-12)


def test_auc_rank_reversal_complement():
    rng = np.random.default_rng(7)
    p = rng.random(100)
    o = (rng.random(100) < 0.4).astype("float64")
    assert roc_auc_score(1.0 - p, o) == pytest.approx(1.0 - roc_auc_score(p, o), abs=1e-12)


def test_auc_loud_failures():
    with pytest.raises(ValueError, match="single observed class"):
        roc_auc_score(np.array([0.1, 0.2]), np.array([0.0, 0.0]))
    with pytest.raises(ValueError, match="single observed class"):
        roc_auc_score(np.array([0.1, 0.2]), np.array([1.0, 1.0]))
    with pytest.raises(ValueError, match="non-finite"):
        roc_auc_score(np.array([0.1, np.nan]), np.array([0.0, 1.0]))
    with pytest.raises(ValueError, match="outside"):
        roc_auc_score(np.array([0.1, 1.5]), np.array([0.0, 1.0]))
    with pytest.raises(ValueError, match="!="):
        roc_auc_score(np.array([0.1, 0.2]), np.array([0.0, 1.0, 0.0]))
    with pytest.raises(ValueError, match="0/1"):
        roc_auc_score(np.array([0.1, 0.2]), np.array([0.0, 2.0]))


# --------------------------------------------------------------------------- #
# ROC curve                                                                     #
# --------------------------------------------------------------------------- #


def test_roc_curve_hand_computed():
    # thresholds desc 0.8, 0.4, 0.35, 0.1 on p=[0.1, 0.4, 0.35, 0.8], o=[0,0,1,1]:
    # (fpr, tpr) = (0,0) -> (0,.5) -> (.5,.5) -> (.5,1) -> (1,1)
    p = np.array([0.1, 0.4, 0.35, 0.8])
    o = np.array([0.0, 0.0, 1.0, 1.0])
    cur = roc_curve(p, o)
    assert np.allclose(cur["fpr"], [0.0, 0.0, 0.5, 0.5, 1.0], atol=1e-15)
    assert np.allclose(cur["tpr"], [0.0, 0.5, 0.5, 1.0, 1.0], atol=1e-15)
    # trapezoid area under the hand-computed curve == Mann-Whitney AUC == 0.75
    area = float(np.trapezoid(cur["tpr"], cur["fpr"]))
    assert area == pytest.approx(0.75, abs=1e-15)
    assert roc_auc_score(p, o) == pytest.approx(area, abs=1e-15)


def test_roc_curve_trapezoid_matches_auc_on_random_data():
    rng = np.random.default_rng(11)
    p = rng.random(300)
    o = (rng.random(300) < 0.25).astype("float64")
    cur = roc_curve(p, o)
    area = float(np.trapezoid(cur["tpr"], cur["fpr"]))
    assert area == pytest.approx(roc_auc_score(p, o), abs=1e-12)
    assert cur["fpr"][0] == 0.0 and cur["tpr"][0] == 0.0
    assert cur["fpr"][-1] == 1.0 and cur["tpr"][-1] == 1.0
    assert (np.diff(cur["fpr"]) >= 0).all() and (np.diff(cur["tpr"]) >= 0).all()


# --------------------------------------------------------------------------- #
# Murphy decomposition                                                          #
# --------------------------------------------------------------------------- #


def test_murphy_identity_on_random_data():
    for seed in range(5):
        rng = np.random.default_rng(seed)
        p = rng.integers(0, 51, size=500) / 50.0
        o = (rng.random(500) < 0.3).astype("float64")
        m = murphy_decomposition(p, o)
        assert m["bs"] == pytest.approx(m["rel"] - m["res"] + m["unc"], abs=1e-12)
        assert abs(m["identity_residual"]) <= 1e-12


def test_murphy_hand_computed_tiny_example():
    # p=[0, .5, 1], o=[0, 0, 1]: base rate 1/3
    # REL = (1/3)(.5-0)^2 = 1/12; RES = (1/3)(0-1/3)^2 + (1/3)(0-1/3)^2
    #       + (1/3)(1-1/3)^2 = 2/9; UNC = (1/3)(2/3) = 2/9; BS = (0+.25+0)/3 = 1/12
    m = murphy_decomposition(np.array([0.0, 0.5, 1.0]), np.array([0.0, 0.0, 1.0]))
    assert m["rel"] == pytest.approx(1.0 / 12.0, abs=1e-15)
    assert m["res"] == pytest.approx(2.0 / 9.0, abs=1e-15)
    assert m["unc"] == pytest.approx(2.0 / 9.0, abs=1e-15)
    assert m["bs"] == pytest.approx(1.0 / 12.0, abs=1e-15)
    assert m["base_rate"] == pytest.approx(1.0 / 3.0, abs=1e-15)
    assert m["n_groups"] == 3


def test_murphy_perfect_forecast():
    p = np.array([0.0, 0.0, 1.0, 1.0])
    o = np.array([0.0, 0.0, 1.0, 1.0])
    m = murphy_decomposition(p, o)
    assert m["bs"] == pytest.approx(0.0, abs=1e-15)
    assert m["rel"] == pytest.approx(0.0, abs=1e-15)
    assert m["res"] == pytest.approx(0.25, abs=1e-15)  # == UNC for a perfect forecast
    assert m["unc"] == pytest.approx(0.25, abs=1e-15)


def test_murphy_constant_climatology_forecast():
    # constant p = base rate: REL = 0, RES = 0, BS = UNC (the BSS reference)
    o = np.array([0.0, 0.0, 0.0, 1.0])
    p = np.full(4, 0.25)
    m = murphy_decomposition(p, o)
    assert m["rel"] == pytest.approx(0.0, abs=1e-15)
    assert m["res"] == pytest.approx(0.0, abs=1e-15)
    assert m["bs"] == pytest.approx(m["unc"], abs=1e-15)
    assert m["unc"] == pytest.approx(0.25 * 0.75, abs=1e-15)


def test_murphy_loud_on_invalid_input():
    with pytest.raises(ValueError, match="outside"):
        murphy_decomposition(np.array([0.1, 2.0]), np.array([0.0, 1.0]))


# --------------------------------------------------------------------------- #
# Divergence demonstration: monotone recalibration                              #
# --------------------------------------------------------------------------- #


def _demo_data(seed: int = 3) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    p = rng.integers(0, 51, size=400) / 50.0
    o = (rng.random(400) < 0.25).astype("float64")
    return p, o


def test_monotone_recalibration_leaves_auc_res_unc_invariant():
    p, o = _demo_data()
    out = monotone_recalibration_comparison(
        p,
        o,
        {
            "square": lambda x: x**2,
            "shrink_to_half": lambda x: 0.5 + (x - 0.5) * 0.5,
        },
    )
    base = out["identity"]
    for name in ("square", "shrink_to_half"):
        assert out[name]["auc"] == pytest.approx(base["auc"], abs=1e-12)
        assert out[name]["res"] == pytest.approx(base["res"], abs=1e-12)
        assert out[name]["unc"] == pytest.approx(base["unc"], abs=1e-12)
        # ... but REL (hence BS) moves: BS difference == REL difference exactly
        assert out[name]["rel"] != pytest.approx(base["rel"], abs=1e-9)
        d_bs = out[name]["bs"] - base["bs"]
        d_rel = out[name]["rel"] - base["rel"]
        assert d_bs == pytest.approx(d_rel, abs=1e-12)


def test_constant_forecast_auc_one_half_bs_unc():
    p, o = _demo_data()
    base_rate = float(o.mean())
    out = monotone_recalibration_comparison(p, o, {"constant": lambda x: np.full_like(x, base_rate)})
    const = out["constant"]
    assert const["auc"] == pytest.approx(0.5, abs=1e-15)
    assert const["rel"] == pytest.approx(0.0, abs=1e-15)
    assert const["res"] == pytest.approx(0.0, abs=1e-15)
    assert const["bs"] == pytest.approx(const["unc"], abs=1e-15)


def test_monotone_comparison_loud_failures():
    p, o = _demo_data()
    with pytest.raises(ValueError, match="reserved"):
        monotone_recalibration_comparison(p, o, {"identity": lambda x: x})
    with pytest.raises(ValueError, match="changed the shape"):
        monotone_recalibration_comparison(p, o, {"bad": lambda x: x[:-1]})


# --------------------------------------------------------------------------- #
# Base-rate probe (measured base-rate dependence of AUC vs BS)                  #
# --------------------------------------------------------------------------- #


def _probe_data(seed: int = 23) -> tuple[np.ndarray, np.ndarray]:
    """Skilled, roughly calibrated 3-group forecast (mimics real member
    fractions): AUC well below 1, base rate ~1/3."""
    rng = np.random.default_rng(seed)
    groups = [(0.1, 200, 0.05), (0.5, 100, 0.40), (0.9, 100, 0.85)]
    p = np.concatenate([np.full(n, pv) for pv, n, _ in groups])
    o = np.concatenate([(rng.random(n) < r).astype("float64") for pv, n, r in groups])
    perm = rng.permutation(p.size)
    return p[perm], o[perm]


def test_base_rate_probe_auc_stable_bs_follows_unc():
    p, o = _probe_data()
    probe = base_rate_subsampling_probe(p, o, event_fractions=(1.0, 0.5, 0.25), n_replicates=25, seed=5)
    full, half, quarter = probe[1.0], probe[0.5], probe[0.25]
    # AUC ~stable under event thinning (measured, not assumed)
    assert abs(half["auc_mean"] - full["auc_mean"]) < 0.05
    assert abs(quarter["auc_mean"] - full["auc_mean"]) < 0.05
    # base rate drops; UNC == base_rate*(1-base_rate) exactly (same k per replicate)
    assert quarter["base_rate"] < half["base_rate"] < full["base_rate"]
    for frac in (1.0, 0.5, 0.25):
        pr = probe[frac]
        assert pr["unc_mean"] == pytest.approx(pr["base_rate"] * (1.0 - pr["base_rate"]), abs=1e-9)
    # BS follows UNC down as the base rate drops (skilled forecast)
    assert quarter["bs_mean"] < half["bs_mean"] < full["bs_mean"]
    # subsampling mechanics: all non-events kept, events thinned to the fraction
    n_nonevents = int((o == 0.0).sum())
    assert full["n_events"] == int(o.sum()) and full["n_pairs"] == p.size
    assert half["n_events"] == max(2, round(full["n_events"] * 0.5))
    assert quarter["n_events"] == max(2, round(full["n_events"] * 0.25))
    assert half["n_pairs"] == n_nonevents + half["n_events"]
    assert quarter["n_pairs"] == n_nonevents + quarter["n_events"]


def test_base_rate_probe_deterministic_and_loud():
    p, o = _probe_data(seed=3)
    a = base_rate_subsampling_probe(p, o, n_replicates=10, seed=9)
    b = base_rate_subsampling_probe(p, o, n_replicates=10, seed=9)
    assert a == b  # same seed -> identical result
    with pytest.raises(ValueError, match="0, 1"):
        base_rate_subsampling_probe(p, o, event_fractions=(0.0,))
    with pytest.raises(ValueError, match="0, 1"):
        base_rate_subsampling_probe(p, o, event_fractions=(1.5,))
    with pytest.raises(ValueError, match="both observed classes"):
        base_rate_subsampling_probe(p, np.zeros(p.size))


# --------------------------------------------------------------------------- #
# Bootstrap CI                                                                  #
# --------------------------------------------------------------------------- #


def test_bootstrap_deterministic_and_sane():
    p, o = _demo_data()
    a = auc_bootstrap_ci(p, o, n_boot=1000, seed=123)
    b = auc_bootstrap_ci(p, o, n_boot=1000, seed=123)
    assert a == b  # same seed -> identical result
    assert 0.0 <= a["ci_low"] <= a["ci_high"] <= 1.0
    assert a["n"] == 400 and a["n_events"] == int(o.sum())
    assert a["n_boot_valid"] + a["n_boot_skipped"] == 1000


def test_bootstrap_discards_single_class_replicates():
    # rare event: many resamples contain no event -> discarded and counted
    rng = np.random.default_rng(5)
    p = rng.random(10)
    o = np.zeros(10)
    o[3] = 1.0
    res = auc_bootstrap_ci(p, o, n_boot=2000, seed=1, min_valid=100)
    assert res["n_boot_skipped"] > 0
    assert res["n_boot_valid"] == 2000 - res["n_boot_skipped"]


def test_bootstrap_loud_when_too_few_valid_replicates():
    p = np.array([0.1, 0.2, 0.3, 0.4])
    o = np.array([0.0, 0.0, 0.0, 1.0])
    with pytest.raises(ValueError, match="too small"):
        auc_bootstrap_ci(p, o, n_boot=100, seed=1, min_valid=100)


def test_bootstrap_group_and_block_variants():
    rng = np.random.default_rng(9)
    # 10 units (inits) x 5 pairs each, week-like blocks of 2 units
    group_ids = np.repeat(np.arange(10), 5)
    p = rng.random(50)
    o = (rng.random(50) < 0.4).astype("float64")
    block_ids = np.repeat(np.arange(5), 2)
    a = auc_bootstrap_ci(p, o, n_boot=500, seed=7, group_ids=group_ids)
    b = auc_bootstrap_ci(p, o, n_boot=500, seed=7, group_ids=group_ids, block_ids=block_ids)
    assert a["n_units"] == 10 and b["n_units"] == 10
    assert 0.0 <= b["ci_low"] <= b["ci_high"] <= 1.0
    # determinism of the block variant
    b2 = auc_bootstrap_ci(p, o, n_boot=500, seed=7, group_ids=group_ids, block_ids=block_ids)
    assert b == b2


def test_bootstrap_loud_failures():
    p, o = _demo_data()
    with pytest.raises(ValueError, match="require group_ids"):
        auc_bootstrap_ci(p, o, n_boot=200, block_ids=np.zeros(400))
    with pytest.raises(ValueError, match="group_ids length"):
        auc_bootstrap_ci(p, o, n_boot=200, group_ids=np.arange(10))
    with pytest.raises(ValueError, match="one entry per resampling unit"):
        auc_bootstrap_ci(p, o, n_boot=200, group_ids=np.arange(400), block_ids=np.zeros(3))
    with pytest.raises(ValueError, match="n_boot"):
        auc_bootstrap_ci(p, o, n_boot=50)


# --------------------------------------------------------------------------- #
# Numeric regression pin + invariants on the STORED T-009 results              #
# --------------------------------------------------------------------------- #

PINNED = json.loads((paths.reports_path / "t009_pinned_expected.json").read_text()) if (
    paths.reports_path / "t009_pinned_expected.json"
).exists() else None


@pytest.mark.skipif(PINNED is None, reason="T-009 pinned expectations not stored yet")
def test_pinned_stored_results_match_expected():
    ds = xr.open_dataset(paths.t009_auc_vs_brier_nc)
    for var, expected in PINNED.get("scalars", {}).items():
        assert var in ds.data_vars, f"{var} missing from the stored results"
        actual = float(ds[var].values)
        rel = abs(actual - expected) / max(abs(expected), 1e-15)
        assert rel <= 1e-12 or abs(actual - expected) <= 1e-15, (
            f"{var}: stored {actual!r} vs expected {expected!r} (rel {rel:.2e})"
        )
    for var, spec in PINNED["by_dim"].items():
        assert var in ds.data_vars, f"{var} missing from the stored results"
        # spec is either a plain {dim: {coord: expected}} map or
        # {"fixed": {dim: coord}, "dims": {dim: {coord: expected}}} for
        # multi-dim variables (fixed dims are selected first)
        fixed = spec.get("fixed", {}) if "dims" in spec else {}
        by_dim = spec["dims"] if "dims" in spec else spec
        da = ds[var].sel(fixed) if fixed else ds[var]
        for dim, by_coord in by_dim.items():
            assert dim in da.dims, f"{var} has no dim {dim}"
            dt = da[dim].dtype
            for coord, expected in by_coord.items():
                if np.issubdtype(dt, np.integer):
                    key = int(coord)
                elif np.issubdtype(dt, np.floating):
                    key = float(coord)
                else:
                    key = coord
                actual = float(da.sel({dim: key}).values)
                rel = abs(actual - expected) / max(abs(expected), 1e-15)
                assert rel <= 1e-12 or abs(actual - expected) <= 1e-15, (
                    f"{var} at {dim}={coord}: stored {actual!r} vs expected {expected!r} (rel {rel:.2e})"
                )


@pytest.mark.skipif(not paths.t009_auc_vs_brier_nc.exists(), reason="T-009 results not available (run the pipeline)")
def test_stored_results_invariants():
    """Invariants that must hold for ANY run (not pinned numbers)."""
    ds = xr.open_dataset(paths.t009_auc_vs_brier_nc)
    # AUC values and CIs in [0, 1], CIs ordered, per-lead-day n = 22 inits
    for var in ("auc_ens", "auc_ext"):
        assert var in ds.data_vars
        v = ds[var].values
        assert np.isfinite(v).all() and ((v >= 0.0) & (v <= 1.0)).all()
    for model, dim in (("ens", "lead_day_ens"), ("ext", "lead_day_ext")):
        lo_iid = ds[f"auc_{model}_ci_low_iid"].values
        hi_iid = ds[f"auc_{model}_ci_high_iid"].values
        lo_blk = ds[f"auc_{model}_ci_low_block"].values
        hi_blk = ds[f"auc_{model}_ci_high_block"].values
        auc = ds[f"auc_{model}"].values
        assert (lo_iid <= hi_iid).all() and (lo_blk <= hi_blk).all()
        assert (lo_iid >= 0.0).all() and (hi_iid <= 1.0).all()
        assert (lo_blk >= 0.0).all() and (hi_blk <= 1.0).all()
        assert ds[f"n_pairs_{model}"].values.tolist() == [22] * auc.size
    # Murphy identity residual stored ~0 for every lead group
    assert np.abs(ds.murphy_identity_residual.values).max() <= 1e-12
    # Murphy components consistent: BS == REL - RES + UNC per group
    lhs = ds.murphy_bs.values
    rhs = ds.murphy_rel.values - ds.murphy_res.values + ds.murphy_unc.values
    assert np.allclose(lhs, rhs, rtol=1e-12, atol=1e-15)
    # divergence demo: strictly monotone variants keep AUC exactly, move BS
    cases = [str(c) for c in ds.demo_case.values]
    for pool in ("ens_days_1_15", "ext_days_1_15"):
        base = cases.index(f"{pool}:identity")
        for variant in ("square", "shrink_to_half"):
            j = cases.index(f"{pool}:{variant}")
            assert abs(float(ds.demo_auc.values[j]) - float(ds.demo_auc.values[base])) <= 1e-12
            assert abs(float(ds.demo_res.values[j]) - float(ds.demo_res.values[base])) <= 1e-12
            assert abs(float(ds.demo_unc.values[j]) - float(ds.demo_unc.values[base])) <= 1e-12
        # symmetry: the CALIBRATING monotone variant lowers BS at identical AUC
        cal = cases.index(f"{pool}:pow0.8_calibrating")
        assert abs(float(ds.demo_auc.values[cal]) - float(ds.demo_auc.values[base])) <= 1e-12
        assert float(ds.demo_bs.values[cal]) < float(ds.demo_bs.values[base])
        assert float(ds.demo_rel.values[cal]) < float(ds.demo_rel.values[base])
    # ranking-agreement statistic (documented sign rule) internally consistent
    days_c = ds.lead_day_common.values.astype(int)
    sign_auc = ds.rank_sign_auc.values.astype(int)
    sign_bss = ds.rank_sign_bss.values.astype(int)
    agree = ds.rank_agree.values.astype(int)
    assert (agree == (sign_auc == sign_bss).astype(int)).all()
    assert int(ds.rank_agree_count.values) == int(agree.sum())
    assert (np.sign(ds.rank_delta_auc.values).astype(int) == sign_auc).all()
    assert (np.sign(ds.rank_delta_bss.values).astype(int) == sign_bss).all()
    assert np.allclose(
        ds.rank_delta_auc.values, ds.auc_ext.values[:15] - ds.auc_ens.values, rtol=1e-12, atol=1e-15
    )
    t007 = xr.open_dataset(paths.t007_brier_per_lead_day_nc)
    bss_ext_c = t007.bss_ext.sel(lead_day_ext=days_c).values
    assert np.allclose(
        ds.rank_delta_bss.values, bss_ext_c - t007.bss_ens.values, rtol=1e-12, atol=1e-15
    )
    # measured base-rate probe: AUC ~stable, BS follows UNC down
    br_pools = [str(p) for p in ds.br_pool.values]
    br_levels = [float(x) for x in ds.br_level.values]
    assert br_levels == sorted(br_levels, reverse=True)
    for i, pool in enumerate(br_pools):
        auc_means = ds.br_probe_auc_mean.values[i]
        bs_means = ds.br_probe_bs_mean.values[i]
        unc_means = ds.br_probe_unc_mean.values[i]
        base_rates = ds.br_probe_base_rate.values[i]
        assert np.allclose(unc_means, base_rates * (1.0 - base_rates), rtol=1e-9, atol=1e-12)
        assert (np.diff(base_rates) < 0).all()  # base rate drops across levels
        assert (np.diff(bs_means) < 0).all()  # BS follows UNC down
        assert np.abs(auc_means - auc_means[0]).max() < 0.05  # AUC ~stable
