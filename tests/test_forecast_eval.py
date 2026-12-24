"""Tests for wfe/forecast_eval.py — ticket T-006 (paired ENS vs Ext RMSE).

Pins the lead-day convention (lead day L = UTC day init + L - 1 = the 24 h
window ending at init + 24L h; Ext native lead 24L), the daily-mean
aggregation of instantaneous series (four synoptic steps, loud on missing
leads), the native-daily selection, the per-lead RMSE and the paired
bootstrap difference with its uncertainty interval (iid + month blocks,
deterministic seed, sign convention diff = b - a).

Run: uv run pytest tests/test_forecast_eval.py -v
"""

from __future__ import annotations

import numpy as np
import pytest

from wfe.forecast_eval import (
    SYNOPTIC_STEPS_H,
    THREE_HOURLY_STEPS_H,
    lead_day_means_from_instantaneous,
    lead_day_values_from_daily,
    month_block_ids,
    paired_rmse_diff_with_ci,
    rmse_per_lead,
    step_lead_hours,
    valid_day_for_lead_day,
)


# --------------------------------------------------------------------------- #
# Lead-day convention                                                           #
# --------------------------------------------------------------------------- #


def test_valid_day_lead_day_1_is_init_day():
    """Lead day 1 = the first 24 h after a 00 UTC init = the init UTC day."""
    assert valid_day_for_lead_day("2022-03-07", 1) == np.datetime64("2022-03-07")
    assert valid_day_for_lead_day("2022-03-07", 2) == np.datetime64("2022-03-08")
    assert valid_day_for_lead_day("2022-03-07", 46) == np.datetime64("2022-04-21")


def test_valid_day_rejects_lead_day_below_1():
    with pytest.raises(ValueError):
        valid_day_for_lead_day("2022-03-07", 0)


def test_step_lead_hours_synoptic():
    """Lead day L needs leads 24*(L-1) + {0,6,12,18}; day 15 stays within 0..360 h."""
    assert step_lead_hours(1) == [0, 6, 12, 18]
    assert step_lead_hours(2) == [24, 30, 36, 42]
    assert step_lead_hours(15) == [336, 342, 348, 354]
    assert max(step_lead_hours(15)) <= 360
    # lead day 16 would need 366 h — beyond the ENS holding (why days 1-15 only)
    assert max(step_lead_hours(16)) > 360


def test_step_lead_hours_three_hourly_variant():
    assert step_lead_hours(1, THREE_HOURLY_STEPS_H) == list(range(0, 24, 3))
    assert step_lead_hours(15, THREE_HOURLY_STEPS_H)[-1] == 336 + 21


def test_month_block_ids_groups_calendar_months():
    ids = month_block_ids(["2022-03-07", "2022-03-10", "2022-04-04", "2022-03-31"])
    assert ids[0] == ids[1] == ids[3]
    assert ids[2] != ids[0]


# --------------------------------------------------------------------------- #
# Lead-day aggregation                                                          #
# --------------------------------------------------------------------------- #


def test_lead_day_means_from_instantaneous_hand_computed():
    """Mean of the four synoptic steps per lead day, hand-computed."""
    lead_hours = list(range(0, 48, 3))  # 0..45 h
    values = [float(h) for h in lead_hours]  # value == lead hour for easy checking
    out = lead_day_means_from_instantaneous(values, lead_hours, [1, 2])
    # day 1: leads 0,6,12,18 -> mean 9 ; day 2: leads 24,30,36,42 -> mean 33
    assert out == pytest.approx([9.0, 33.0])


def test_lead_day_means_three_hourly_steps():
    lead_hours = list(range(0, 48, 3))
    values = [1.0] * len(lead_hours)
    out = lead_day_means_from_instantaneous(values, lead_hours, [1], steps=THREE_HOURLY_STEPS_H)
    assert out == pytest.approx([1.0])


def test_lead_day_means_loud_on_missing_lead():
    lead_hours = [0, 3, 6, 9, 12, 15, 18, 21, 24]  # day 2 incomplete (needs 24,30,36,42)
    values = [0.0] * len(lead_hours)
    with pytest.raises(ValueError, match="missing"):
        lead_day_means_from_instantaneous(values, lead_hours, [2])


def test_lead_day_means_loud_on_non_finite():
    with pytest.raises(ValueError, match="NaN"):
        lead_day_means_from_instantaneous([1.0, np.nan], [0, 6], [1])


def test_lead_day_values_from_daily_selects_24L():
    lead_hours = [24, 48, 72, 96]
    values = [10.0, 20.0, 30.0, 40.0]
    out = lead_day_values_from_daily(values, lead_hours, [1, 3, 4])
    assert out == pytest.approx([10.0, 30.0, 40.0])


def test_lead_day_values_from_daily_loud_on_missing():
    with pytest.raises(ValueError, match="missing"):
        lead_day_values_from_daily([1.0], [24], [2])


# --------------------------------------------------------------------------- #
# RMSE per lead + paired difference with uncertainty                            #
# --------------------------------------------------------------------------- #


def test_rmse_per_lead_hand_computed():
    sq = np.array([[1.0, 4.0], [9.0, 16.0], [np.nan, 25.0]])
    rmse, n = rmse_per_lead(sq)
    assert rmse[0] == pytest.approx(np.sqrt((1.0 + 9.0) / 2.0))
    assert rmse[1] == pytest.approx(np.sqrt((4.0 + 16.0 + 25.0) / 3.0))
    assert n.tolist() == [2, 3]


def test_rmse_per_lead_all_nan_column():
    sq = np.array([[np.nan, 1.0], [np.nan, 2.0]])
    rmse, n = rmse_per_lead(sq)
    assert np.isnan(rmse[0]) and n[0] == 0
    assert rmse[1] == pytest.approx(np.sqrt(1.5))


def test_paired_diff_identical_inputs_zero_inside_ci():
    rng = np.random.default_rng(0)
    sq = rng.uniform(0.0, 4.0, size=(200, 3))
    res = paired_rmse_diff_with_ci(sq, sq.copy(), n_boot=500, seed=1)
    assert np.allclose(res["diff"], 0.0)
    assert (res["ci_low"] <= 0.0).all() and (res["ci_high"] >= 0.0).all()
    assert (res["n"] == 200).all()


def test_paired_diff_sign_convention_b_minus_a():
    """diff = RMSE_b - RMSE_a: larger errors on b -> positive diff, CI excludes 0."""
    rng = np.random.default_rng(0)
    sq_a = rng.uniform(0.0, 1.0, size=(300, 2))
    sq_b = sq_a + 4.0  # clearly larger squared errors on b
    res = paired_rmse_diff_with_ci(sq_a, sq_b, n_boot=500, seed=1)
    assert (res["diff"] > 0).all()
    assert (res["ci_low"] > 0).all()
    # hand-check lead 0: rmse_b^2 - rmse_a^2 = 4 exactly -> diff = sqrt(m+4)-sqrt(m)
    m = sq_a[:, 0].mean()
    assert res["rmse_a"][0] == pytest.approx(np.sqrt(m))
    assert res["rmse_b"][0] == pytest.approx(np.sqrt(m + 4.0))
    assert res["diff"][0] == pytest.approx(np.sqrt(m + 4.0) - np.sqrt(m))


def test_paired_diff_deterministic_seed():
    rng = np.random.default_rng(0)
    a = rng.uniform(0.0, 2.0, size=(100, 2))
    b = rng.uniform(0.0, 2.0, size=(100, 2))
    r1 = paired_rmse_diff_with_ci(a, b, n_boot=300, seed=42)
    r2 = paired_rmse_diff_with_ci(a, b, n_boot=300, seed=42)
    assert np.allclose(r1["ci_low"], r2["ci_low"]) and np.allclose(r1["ci_high"], r2["ci_high"])


def test_paired_diff_block_bootstrap_runs_and_brackets():
    rng = np.random.default_rng(0)
    a = rng.uniform(0.0, 2.0, size=(120, 2))
    b = a + 1.0
    blocks = month_block_ids([np.datetime64("2022-01-01") + np.timedelta64(i, "D") for i in range(120)])
    res = paired_rmse_diff_with_ci(a, b, n_boot=300, seed=7, block_ids=blocks)
    assert (res["diff"] > 0).all()
    assert (res["ci_low"] < res["diff"]).all() and (res["ci_high"] > res["diff"]).all()


def test_paired_diff_nan_column_returns_nan():
    a = np.full((10, 2), 1.0)
    b = np.full((10, 2), 2.0)
    a[:, 1] = np.nan
    res = paired_rmse_diff_with_ci(a, b, n_boot=200, seed=1)
    assert np.isnan(res["diff"][1]) and np.isnan(res["ci_low"][1])
    assert res["diff"][0] == pytest.approx(np.sqrt(2.0) - 1.0)


def test_paired_diff_shape_mismatch_raises():
    with pytest.raises(ValueError):
        paired_rmse_diff_with_ci(np.zeros((4, 2)), np.zeros((4, 3)), n_boot=200)
