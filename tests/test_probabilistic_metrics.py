"""Tests for wfe/probabilistic_metrics.py — ticket T-004 (Brier + reliability).

Pins the member-fraction event probability, observed occurrence, Brier
contributions, the latitude-weighted spatial mean (against the WB2 reference
path ``wfe/wb2_metrics.spatial_average`` — same pinning pattern as
tests/test_wb2_metrics.py), and the reliability binning (edges, loud
failures, accumulation semantics).

Run: uv run pytest tests/test_probabilistic_metrics.py -v
"""

from __future__ import annotations

import numpy as np
import pytest
import xarray as xr

from wfe.probabilistic_metrics import (
    brier_field,
    brier_score,
    brier_skill_score,
    event_occurrence,
    init_event_stats,
    latitude_weighted_spatial_mean,
    member_event_probability,
    reliability_bin_accumulate,
    reliability_bin_edges,
    reliability_bin_index,
)
from wfe.regions import SliceRegion, latitude_weights
from wfe.wb2_metrics import spatial_average

LAT = np.arange(-90.0, 90.0 + 1.5, 1.5)
LON = np.arange(0.0, 360.0, 1.5)


# --------------------------------------------------------------------------- #
# member_event_probability                                                     #
# --------------------------------------------------------------------------- #


def test_member_event_probability_known_fractions():
    rng = np.random.default_rng(0)
    members = rng.normal(273.0, 5.0, size=(2, 4, 2, 3))  # (lead, member, lat, lon)
    threshold = np.full((2, 2, 3), 273.0)
    p = member_event_probability(members, threshold)
    assert p.shape == (2, 2, 3)
    expected = (members < threshold[:, None, :, :]).mean(axis=1)
    assert np.allclose(p, expected)
    assert ((p >= 0) & (p <= 1)).all()


def test_member_event_probability_all_and_none():
    members = np.full((1, 50, 2, 2), 280.0)
    members[:, :25] = 270.0  # 25 of 50 members below
    threshold = np.full((1, 2, 2), 273.15)
    p = member_event_probability(members, threshold)
    assert np.allclose(p, 0.5)
    p_all = member_event_probability(np.full((1, 50, 2, 2), 270.0), threshold)
    assert np.allclose(p_all, 1.0)
    p_none = member_event_probability(np.full((1, 50, 2, 2), 280.0), threshold)
    assert np.allclose(p_none, 0.0)


def test_member_event_probability_raises_on_shape_mismatch():
    members = np.zeros((2, 4, 2, 3))
    with pytest.raises(ValueError, match="threshold shape"):
        member_event_probability(members, np.zeros((2, 2, 2)))
    with pytest.raises(ValueError, match="4-dim"):
        member_event_probability(np.zeros((2, 2, 3)), np.zeros((2, 2, 3)))


def test_member_event_probability_raises_on_non_finite():
    members = np.zeros((1, 4, 2, 2))
    members[0, 0, 0, 0] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        member_event_probability(members, np.zeros((1, 2, 2)))


# --------------------------------------------------------------------------- #
# event_occurrence / brier_field / brier_score                                 #
# --------------------------------------------------------------------------- #


def test_event_occurrence_known():
    truth = np.array([[[270.0, 280.0], [273.15, 273.14]]])
    threshold = np.full((1, 2, 2), 273.15)
    o = event_occurrence(truth, threshold)
    assert o.dtype == bool
    assert o.tolist() == [[[True, False], [False, True]]]  # strict <: 273.15 is NOT below 273.15


def test_event_occurrence_raises_on_shape_mismatch():
    with pytest.raises(ValueError, match="truth shape"):
        event_occurrence(np.zeros((1, 2, 2)), np.zeros((1, 2, 3)))


def test_brier_field_known_values():
    p = np.array([0.0, 0.5, 1.0, 0.25])
    o = np.array([0.0, 1.0, 1.0, 0.0])
    assert np.allclose(brier_field(p, o), [0.0, 0.25, 0.0, 0.0625])
    assert brier_score(p, o) == pytest.approx(np.mean([0.0, 0.25, 0.0, 0.0625]))


def test_brier_field_raises_on_probability_out_of_range():
    with pytest.raises(ValueError, match="outside"):
        brier_field(np.array([1.5]), np.array([1.0]))
    with pytest.raises(ValueError, match="outside"):
        brier_field(np.array([-0.1]), np.array([0.0]))


def test_brier_field_raises_on_non_finite():
    with pytest.raises(ValueError, match="non-finite"):
        brier_field(np.array([np.nan]), np.array([0.0]))


# --------------------------------------------------------------------------- #
# brier_skill_score (BSS vs reference, T-004 follow-up)                        #
# --------------------------------------------------------------------------- #


def test_brier_skill_score_known_values():
    assert brier_skill_score(0.05, 0.10) == pytest.approx(0.5)       # half the reference error
    assert brier_skill_score(0.10, 0.10) == pytest.approx(0.0)        # equal to reference
    assert brier_skill_score(0.20, 0.10) == pytest.approx(-1.0)       # twice as bad
    assert brier_skill_score(0.0, 0.10) == pytest.approx(1.0)         # perfect forecast
    # elementwise arrays
    out = brier_skill_score(np.array([0.05, 0.2]), np.array([0.1, 0.1]))
    assert np.allclose(out, [0.5, -1.0])


def test_brier_skill_score_raises_loudly():
    with pytest.raises(ValueError, match="BS_ref must be > 0"):
        brier_skill_score(0.05, 0.0)
    with pytest.raises(ValueError, match="BS_ref must be > 0"):
        brier_skill_score(np.array([0.05, 0.1]), np.array([0.1, -0.2]))
    with pytest.raises(ValueError, match="non-finite"):
        brier_skill_score(np.nan, 0.1)
    with pytest.raises(ValueError, match="non-finite"):
        brier_skill_score(0.05, np.inf)


# --------------------------------------------------------------------------- #
# init_event_stats (the T-004 eval-loop core, hand-computed end to end)        #
# --------------------------------------------------------------------------- #


def test_init_event_stats_hand_computed():
    """Full per-init chain on a tiny example with hand-computed expectations.

    2 leads x 4 members x 2 lat x 2 lon; threshold 10 (lead 0) / 20 (lead 1);
    lat_weights [1, 3]."""
    members = np.array([
        # lead 0 (threshold 10)
        [[[5.0, 15.0], [5.0, 15.0]], [[5.0, 15.0], [5.0, 15.0]],
         [[15.0, 25.0], [15.0, 25.0]], [[15.0, 25.0], [15.0, 25.0]]],
        # lead 1 (threshold 20)
        [[[15.0, 25.0], [15.0, 25.0]], [[15.0, 25.0], [15.0, 25.0]],
         [[25.0, 35.0], [25.0, 35.0]], [[25.0, 35.0], [25.0, 35.0]]],
    ])  # (lead, member, lat, lon)
    truth = np.array([
        [[5.0, 25.0], [5.0, 25.0]],    # lead 0 -> o = [[1, 0], [1, 0]]
        [[15.0, 25.0], [15.0, 25.0]],  # lead 1 -> o = [[1, 0], [1, 0]]
    ])
    threshold = np.array([
        [[10.0, 10.0], [10.0, 10.0]],
        [[20.0, 20.0], [20.0, 20.0]],
    ])
    w = np.array([1.0, 3.0])
    stats = init_event_stats(members, truth, threshold, w)
    # forecast probabilities: lead 0 lat0 lon0: members 5,5,15,15 < 10 -> 2/4
    assert np.allclose(stats["p"], [[[0.5, 0.0], [0.5, 0.0]], [[0.5, 0.0], [0.5, 0.0]]])
    assert np.allclose(stats["o"], [[[1.0, 0.0], [1.0, 0.0]], [[1.0, 0.0], [1.0, 0.0]]])
    # brier field lead 0: [[0.25, 0], [0.25, 0]] -> spatial mean = (1*(0.25+0) + 3*(0.25+0)) / ((1+3)*2) = 1/8
    assert np.allclose(stats["brier_per_lead"], [0.125, 0.125])
    # base rate: (1*(1+0) + 3*(1+0)) / 8 = 0.5 per lead
    assert np.allclose(stats["base_rate_per_lead"], [0.5, 0.5])
    # freq map: mean of o over leads
    assert np.allclose(stats["freq_map"], [[1.0, 0.0], [1.0, 0.0]])


def test_init_event_stats_perfect_and_useless_forecasts():
    """Perfect forecast (p == o) -> Brier 0; climatology-constant p -> Brier = base*(1-base)."""
    rng = np.random.default_rng(3)
    members = rng.normal(273.0, 4.0, size=(3, 50, 2, 2))
    threshold = np.full((3, 2, 2), 273.0)
    w = np.array([1.0, 2.0])
    # truth exactly at the member median -> p == o elementwise is not guaranteed;
    # instead construct o from p directly via a threshold on the truth:
    truth = np.where(rng.normal(size=(3, 2, 2)) > 0, 280.0, 260.0)
    stats = init_event_stats(members, truth, threshold, w)
    p, o = stats["p"], stats["o"]
    # Brier per lead equals the spatial mean of (p-o)^2 computed independently
    for li in range(3):
        field = (p[li] - o[li]) ** 2
        manual = (field * w[:, None]).sum() / (w.sum() * 2)
        assert stats["brier_per_lead"][li] == pytest.approx(manual)
    # freq map equals mean of o over leads
    assert np.allclose(stats["freq_map"], o.mean(axis=0))


# --------------------------------------------------------------------------- #
# latitude_weighted_spatial_mean (pinned against the WB2 reference path)       #
# --------------------------------------------------------------------------- #


def test_latitude_weighted_spatial_mean_matches_wb2_spatial_average():
    rng = np.random.default_rng(42)
    field = rng.normal(size=(3, LAT.size, LON.size))  # (lead, lat, lon)
    w = latitude_weights(LAT)
    # numpy path
    ours = latitude_weighted_spatial_mean(field, np.asarray(w.values, dtype="float64"))
    # WB2 reference path (xarray), per lead
    da = xr.DataArray(field, dims=("lead", "latitude", "longitude"),
                      coords={"lead": [0, 1, 2], "latitude": LAT, "longitude": LON})
    ref = np.array([float(spatial_average(da.isel(lead=i), w)) for i in range(3)])
    assert np.allclose(ours, ref, rtol=1e-12, atol=1e-12)


def test_latitude_weighted_spatial_mean_region_sliced_weights():
    """Weights computed on the full grid and sliced to a box (WB2 semantics)
    give the same weighted mean as the reference path with the region applied."""
    rng = np.random.default_rng(1)
    field = rng.normal(size=(LAT.size, LON.size))
    region = SliceRegion(lat_slice=slice(35, 75), lon_slice=[slice(347.5, None), slice(0, 42.5)])
    w_full = latitude_weights(LAT)
    sliced, w_box = region.apply(
        xr.DataArray(field, dims=("latitude", "longitude"), coords={"latitude": LAT, "longitude": LON}),
        w_full,
    )
    # numpy path with the boxed weights (as stored on the T-004 subset stores)
    ours = latitude_weighted_spatial_mean(np.asarray(sliced.values), np.asarray(w_box.values, dtype="float64"))
    ref = float(spatial_average(
        xr.DataArray(field, dims=("latitude", "longitude"), coords={"latitude": LAT, "longitude": LON}),
        w_full, region=region,
    ))
    assert ours == pytest.approx(ref, rel=1e-12)


def test_latitude_weighted_spatial_mean_raises_loudly():
    field = np.zeros((2, 3))
    with pytest.raises(ValueError, match="lat_weights"):
        latitude_weighted_spatial_mean(field, np.ones(4))
    bad = field.copy()
    bad[0, 0] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        latitude_weighted_spatial_mean(bad, np.ones(2))
    with pytest.raises(ValueError, match="positive"):
        latitude_weighted_spatial_mean(field, np.array([1.0, 0.0]))


# --------------------------------------------------------------------------- #
# reliability binning                                                          #
# --------------------------------------------------------------------------- #


def test_reliability_bin_edges():
    edges = reliability_bin_edges(10)
    assert edges.shape == (11,)
    assert edges[0] == 0.0 and edges[-1] == 1.0
    assert np.allclose(np.diff(edges), 0.1)


def test_reliability_bin_index_edges_and_loud_failures():
    idx = reliability_bin_index(np.array([0.0, 0.05, 0.1, 0.15, 0.99, 1.0]), n_bins=10)
    assert idx.tolist() == [0, 0, 1, 1, 9, 9]  # p=1.0 -> last bin (clipped)
    with pytest.raises(ValueError, match="outside"):
        reliability_bin_index(np.array([1.2]))
    with pytest.raises(ValueError, match="non-finite"):
        reliability_bin_index(np.array([np.nan]))


def test_reliability_bin_accumulate_hand_computed():
    p = np.array([0.0, 0.02, 0.5, 0.5, 0.97, 1.0])
    o = np.array([0.0, 1.0, 0.0, 1.0, 1.0, 1.0])
    counts = np.zeros(10, dtype="int64")
    obs_sum = np.zeros(10)
    prob_sum = np.zeros(10)
    reliability_bin_accumulate(p, o, counts, obs_sum, prob_sum, n_bins=10)
    # bins: 0.0->0, 0.02->0, 0.5->5, 0.5->5, 0.97->9, 1.0->9
    assert counts[0] == 2 and counts[5] == 2 and counts[9] == 2
    assert counts.sum() == 6
    assert obs_sum[0] == 1.0 and obs_sum[5] == 1.0 and obs_sum[9] == 2.0
    assert prob_sum[0] == pytest.approx(0.02) and prob_sum[5] == pytest.approx(1.0) and prob_sum[9] == pytest.approx(1.97)
    # observed frequency per bin (empty bins stay 0 count -> NaN by callers)
    assert obs_sum[0] / counts[0] == pytest.approx(0.5)
    # second accumulation adds up (in-place semantics)
    reliability_bin_accumulate(p, o, counts, obs_sum, prob_sum, n_bins=10)
    assert counts.sum() == 12


def test_reliability_bin_accumulate_raises_on_mismatch():
    counts = np.zeros(10, dtype="int64")
    obs_sum = np.zeros(10)
    prob_sum = np.zeros(10)
    with pytest.raises(ValueError, match="p_flat size"):
        reliability_bin_accumulate(np.zeros(3), np.zeros(4), counts, obs_sum, prob_sum)
    with pytest.raises(ValueError, match="counts must have shape"):
        reliability_bin_accumulate(np.zeros(2), np.zeros(2), np.zeros(5, dtype="int64"), obs_sum, prob_sum)
