"""Tests for the T-007 helpers: wfe/member_brier.py + wfe/wb2_subset.py +
the T-007 evaluation conventions (lead days, valid days, reference frequency).

Pins:
- full-grid-sliced weights == direct box weights (L-006 rule) and loud failure
  on non-membership;
- box_area_mean == germany_mean.area_weighted_spatial_mean on (time, lat, lon)
  input, and correct behavior on member arrays with extra leading dims;
- member_event_fraction broadcast variants + loud failures;
- week_block_ids Monday alignment (a Mon/Thu pair shares a block);
- paired bootstrap determinism + CI sanity + loud failures;
- pick_min_rmse_alignment decision + loud ambiguity;
- box_positions L-001 noise handling (noisy 47.99999999999999 must be found;
  a raw label slice would drop it);
- canonical subset builders on synthetic stores (dim order, weights, box
  asserts);
- T-007 lead-day/valid-day conventions (ENS 4-step mean, Ext offset mapping);
- the climatological reference frequency curve on a synthetic series;
- a numeric regression pin on the STORED T-007 results (skips when the
  artifacts are absent — run `make run` first).

Run: uv run pytest tests/test_t007_member_brier.py -v
"""

from __future__ import annotations

import json

import numpy as np
import pytest
import xarray as xr

from wfe.forecast_eval import step_lead_hours
from wfe.germany_mean import area_weighted_spatial_mean, regional_cell_area_weights
from wfe.member_brier import (
    box_area_mean,
    full_grid_weights_sliced,
    member_event_fraction,
    paired_bss_diff_with_ci,
    paired_mean_diff_with_ci,
    pick_min_rmse_alignment,
    week_block_ids,
)
from wfe.paths import ProjPaths
from wfe.wb2_subset import (
    EXPECTED_BOX_LATS,
    EXPECTED_BOX_LONS,
    box_positions,
    canonical_era5_subset,
    canonical_member_subset,
)

paths = ProjPaths()

# WB2 1.5 deg full grid (121 latitudes, -90..90) and the T-005 native box.
FULL_LAT = np.round(np.arange(-90.0, 90.0 + 1.5, 1.5), 9)
BOX_LAT = EXPECTED_BOX_LATS
BOX_LON = EXPECTED_BOX_LONS


# --------------------------------------------------------------------------- #
# full_grid_weights_sliced (L-006 rule)                                        #
# --------------------------------------------------------------------------- #


def test_full_grid_weights_sliced_matches_direct_box_weights():
    w_sliced = full_grid_weights_sliced(FULL_LAT, BOX_LAT)
    w_direct = regional_cell_area_weights(BOX_LAT)
    assert np.allclose(w_sliced, w_direct, rtol=1e-12, atol=1e-15)
    # and it is NOT the pole-extended latitude_weights of a cut grid (F1 bug):
    # the southernmost box row must not carry ~87% of the weight
    assert w_sliced[0] / w_sliced.sum() < 0.25


def test_full_grid_weights_sliced_loud_on_missing_box_value():
    with pytest.raises(ValueError, match="not exactly present"):
        full_grid_weights_sliced(FULL_LAT, np.array([48.0, 49.5, 51.0, 52.5, 54.0, 55.6]))


def test_full_grid_weights_sliced_loud_on_irregular_full_grid():
    bad = FULL_LAT.copy()
    bad[50] += 0.3
    with pytest.raises(ValueError):
        full_grid_weights_sliced(bad, BOX_LAT)


# --------------------------------------------------------------------------- #
# box_area_mean                                                                #
# --------------------------------------------------------------------------- #


def _synthetic_box_field(n_time: int = 5) -> xr.DataArray:
    rng = np.random.default_rng(42)
    data = rng.normal(280.0, 5.0, size=(n_time, BOX_LAT.size, BOX_LON.size))
    return xr.DataArray(
        data,
        dims=("time", "latitude", "longitude"),
        coords={"time": np.arange(n_time), "latitude": BOX_LAT, "longitude": BOX_LON},
        name="t2m",
        attrs={"units": "K"},
    )


def test_box_area_mean_matches_area_weighted_spatial_mean():
    da = _synthetic_box_field()
    w = regional_cell_area_weights(BOX_LAT)
    expected = area_weighted_spatial_mean(da).values
    got = box_area_mean(np.asarray(da.transpose("time", "latitude", "longitude").values), w)
    assert np.allclose(got, expected, rtol=1e-12, atol=1e-12)


def test_box_area_mean_member_arrays_extra_leading_dims():
    rng = np.random.default_rng(7)
    vals = rng.normal(275.0, 3.0, size=(2, 3, 4, BOX_LAT.size, BOX_LON.size))  # (init, member, lead, lat, lon)
    w = regional_cell_area_weights(BOX_LAT)
    got = box_area_mean(vals, w)
    assert got.shape == (2, 3, 4)
    # hand check one slice: normalized weights over the box
    w2d = np.repeat(w[:, None], BOX_LON.size, axis=1)
    w2d = w2d / w2d.sum()
    hand = float(np.einsum("ij,ij->", vals[0, 0, 0], w2d))
    assert abs(got[0, 0, 0] - hand) < 1e-12


def test_box_area_mean_loud_on_nan_and_shape():
    w = regional_cell_area_weights(BOX_LAT)
    vals = np.zeros((2, BOX_LAT.size, BOX_LON.size))
    vals[0, 0, 0] = np.nan
    with pytest.raises(ValueError, match="NaN/inf"):
        box_area_mean(vals, w)
    with pytest.raises(ValueError, match="latitude dim"):
        box_area_mean(np.zeros((2, 5, BOX_LON.size)), w)


# --------------------------------------------------------------------------- #
# member_event_fraction                                                        #
# --------------------------------------------------------------------------- #


def test_member_event_fraction_scalar_and_array_thresholds():
    members = np.array([[270.0, 272.0, 274.0, 276.0], [268.0, 271.0, 273.0, 275.0]])  # (2, 4)
    # scalar threshold (strictly below: 273 is NOT below 273)
    got = member_event_fraction(members, 273.0)
    assert np.allclose(got, [0.5, 0.5])
    # per-row threshold (shape (2,) == members.shape[:-1])
    got2 = member_event_fraction(members, np.array([273.0, 272.0]))
    assert np.allclose(got2, [0.5, 0.5])
    # full-shape threshold
    got3 = member_event_fraction(members, np.full((2, 4), 273.0))
    assert np.allclose(got3, [0.5, 0.5])
    # a threshold that separates the rows differently
    got4 = member_event_fraction(members, np.array([271.0, 274.0]))
    assert np.allclose(got4, [0.25, 0.75])


def test_member_event_fraction_3d_members():
    rng = np.random.default_rng(3)
    members = rng.normal(272.0, 2.0, size=(5, 7, 50))  # (init, lead, member)
    thr = np.full((5, 7), 272.0)
    got = member_event_fraction(members, thr)
    assert got.shape == (5, 7)
    assert ((got >= 0) & (got <= 1)).all()
    # hand check
    assert abs(got[0, 0] - float((members[0, 0] < 272.0).mean())) < 1e-15


def test_member_event_fraction_loud():
    with pytest.raises(ValueError, match="non-finite"):
        member_event_fraction(np.array([[np.nan, 1.0]]), 0.5)
    with pytest.raises(ValueError, match="not broadcastable"):
        member_event_fraction(np.zeros((2, 3, 4)), np.zeros((5,)))


# --------------------------------------------------------------------------- #
# week_block_ids                                                               #
# --------------------------------------------------------------------------- #


def test_week_block_ids_monday_aligned_mon_thu_share_block():
    dates = np.array(
        ["2021-02-01", "2021-02-04", "2021-02-08", "2021-02-11", "2021-03-01"], dtype="datetime64[D]"
    )
    ids = week_block_ids(dates)
    # Feb 1 (Mon) + Feb 4 (Thu) same week -> same block; Feb 8 (Mon) next block
    assert ids[0] == ids[1]
    assert ids[2] == ids[3]
    assert ids[0] != ids[2]
    assert ids[4] != ids[0]
    # 2021-02-01 is a Monday: block boundary must fall between Feb 4 and Feb 8
    assert len(np.unique(ids)) == 3


# --------------------------------------------------------------------------- #
# paired bootstrap                                                             #
# --------------------------------------------------------------------------- #


def test_paired_mean_diff_with_ci_deterministic_and_sane():
    rng = np.random.default_rng(11)
    a = rng.normal(0.05, 0.01, size=(22, 15))
    b = a + 0.01  # constant positive difference
    r1 = paired_mean_diff_with_ci(a, b, n_boot=500, seed=123)
    r2 = paired_mean_diff_with_ci(a, b, n_boot=500, seed=123)
    for k in ("mean_a", "mean_b", "diff", "ci_low", "ci_high"):
        assert np.array_equal(r1[k], r2[k]), f"not deterministic for {k}"
    assert np.allclose(r1["diff"], 0.01)
    # CI of a constant difference collapses onto the constant
    assert np.allclose(r1["ci_low"], 0.01) and np.allclose(r1["ci_high"], 0.01)


def test_paired_mean_diff_with_ci_block_variant_and_loud():
    rng = np.random.default_rng(5)
    a = rng.normal(0.0, 1.0, size=(22, 3))
    b = rng.normal(0.0, 1.0, size=(22, 3))
    blocks = week_block_ids(
        np.arange(np.datetime64("2021-02-01"), np.datetime64("2021-02-01") + np.timedelta64(22, "D")).astype("datetime64[D]")
    )
    r = paired_mean_diff_with_ci(a, b, n_boot=300, seed=7, block_ids=blocks)
    assert r["ci_low"].shape == (3,)
    assert (r["ci_low"] <= r["diff"]).all() and (r["diff"] <= r["ci_high"]).all()
    with pytest.raises(ValueError, match="equally shaped"):
        paired_mean_diff_with_ci(a, b[:, :2], n_boot=300, seed=7)
    with pytest.raises(ValueError, match="non-finite"):
        paired_mean_diff_with_ci(a, np.full_like(b, np.nan), n_boot=300, seed=7)
    with pytest.raises(ValueError, match="n_boot"):
        paired_mean_diff_with_ci(a, b, n_boot=10, seed=7)


def test_paired_bss_diff_with_ci_deterministic_and_loud():
    rng = np.random.default_rng(13)
    c_a = rng.uniform(0.0, 0.2, size=(22, 4))
    c_b = rng.uniform(0.0, 0.2, size=(22, 4))
    cref = rng.uniform(0.05, 0.15, size=(22, 4))
    r1 = paired_bss_diff_with_ci(c_a, cref, c_b, cref, n_boot=400, seed=99)
    r2 = paired_bss_diff_with_ci(c_a, cref, c_b, cref, n_boot=400, seed=99)
    assert np.array_equal(r1["diff"], r2["diff"])
    # BSS values consistent with the definition
    bss_a = 1.0 - c_a.mean(axis=0) / cref.mean(axis=0)
    assert np.allclose(r1["bss_a"], bss_a)
    with pytest.raises(ValueError, match="BS_ref must be > 0"):
        paired_bss_diff_with_ci(c_a, np.zeros_like(cref), c_b, cref, n_boot=400, seed=99)


# --------------------------------------------------------------------------- #
# pick_min_rmse_alignment (L-004 decision)                                     #
# --------------------------------------------------------------------------- #


def test_pick_min_rmse_alignment_picks_clear_minimum():
    assert pick_min_rmse_alignment({"ending": 1.0, "starting": 2.0}, margin=1.05) == "ending"
    assert pick_min_rmse_alignment({"a": 3.0, "b": 1.0, "c": 2.0}, margin=1.05) == "b"


def test_pick_min_rmse_alignment_loud_on_ambiguity():
    with pytest.raises(ValueError, match="ambiguous"):
        pick_min_rmse_alignment({"ending": 1.0, "starting": 1.02}, margin=1.05)
    with pytest.raises(ValueError, match="no candidate"):
        pick_min_rmse_alignment({})
    with pytest.raises(ValueError, match="invalid RMSE"):
        pick_min_rmse_alignment({"a": float("nan"), "b": 1.0})


# --------------------------------------------------------------------------- #
# box_positions (L-001 noise handling)                                         #
# --------------------------------------------------------------------------- #


def test_box_positions_finds_noisy_coordinates():
    # the measured WB2 ENS/ERA5 noise: 47.99999999999999 instead of 48.0 etc.
    noisy_lat = FULL_LAT.copy()
    noisy_lat[92] = 47.99999999999999  # the 48.0 row
    noisy_lat[97] = 55.499999999999986  # the 55.5 row
    pos = box_positions(noisy_lat, BOX_LAT, label="t", coord_name="latitude")
    assert np.array_equal(pos, np.arange(92, 98))
    noisy_lon = np.round(np.arange(0.0, 360.0, 1.5), 9)
    noisy_lon[10] = 14.999999999999998  # the 15.0 column
    pos_lon = box_positions(noisy_lon, BOX_LON, label="t", coord_name="longitude")
    assert np.array_equal(pos_lon, np.arange(2, 11))


def test_box_positions_loud_on_missing():
    with pytest.raises(ValueError, match="not exactly present"):
        box_positions(FULL_LAT, np.array([48.0, 49.5, 51.0, 52.5, 54.0, 55.6]), label="t", coord_name="latitude")


# --------------------------------------------------------------------------- #
# canonical subset builders (synthetic local stores)                           #
# --------------------------------------------------------------------------- #


def _synthetic_remote_member_store(swapped: bool) -> xr.Dataset:
    """A tiny fake 'remote' member store on the full WB2 grid (metadata only)."""
    rng = np.random.default_rng(21)
    n_time, n_number, n_lead = 3, 50, 46
    lat = FULL_LAT
    lon = np.round(np.arange(0.0, 360.0, 1.5), 9)
    shape = (n_time, n_number, n_lead, lat.size, lon.size)
    data = rng.normal(280.0, 5.0, size=shape).astype("float32")
    if swapped:
        dims = ("time", "number", "prediction_timedelta", "latitude", "longitude")
    else:
        dims = ("time", "number", "prediction_timedelta", "longitude", "latitude")
        data = np.transpose(data, (0, 1, 2, 4, 3))
    ds = xr.Dataset(
        {"2m_temperature": (dims, data)},
        coords={
            "time": np.datetime64("2021-02-01") + np.arange(n_time).astype("timedelta64[D]"),
            "number": np.arange(1, n_number + 1),
            "prediction_timedelta": np.arange(1, n_lead + 1),
            "latitude": lat,
            "longitude": lon,
        },
    )
    ds["2m_temperature"].attrs["units"] = "K"
    ds.attrs["wfe_source"] = "synthetic://test"
    return ds


def test_canonical_member_subset_swapped_and_normal_dim_order():
    for swapped in (True, False):
        ds = _synthetic_remote_member_store(swapped)
        sub = canonical_member_subset(ds, np.array([0, 2]), "2m_temperature", label="t")
        assert sub["2m_temperature"].dims == ("time", "number", "prediction_timedelta", "latitude", "longitude")
        assert sub.sizes["latitude"] == 6 and sub.sizes["longitude"] == 9
        assert np.array_equal(sub.latitude.values, BOX_LAT)
        assert np.array_equal(sub.longitude.values, BOX_LON)
        assert "latitude_weights" in sub
        w = np.asarray(sub["latitude_weights"].values)
        assert np.allclose(w, regional_cell_area_weights(BOX_LAT), rtol=1e-12, atol=1e-15)
        # data correctness: the box slice must equal the direct positional slice
        lat_pos = np.arange(92, 98)
        lon_pos = np.arange(2, 11)
        direct = ds["2m_temperature"].isel(time=[0, 2]).isel(latitude=lat_pos, longitude=lon_pos)
        direct = direct.transpose("time", "number", "prediction_timedelta", "latitude", "longitude")
        assert np.allclose(sub["2m_temperature"].values, direct.values, rtol=0, atol=0)


def test_canonical_member_subset_loud_on_bad_box():
    ds = _synthetic_remote_member_store(swapped=True)
    # shrink the latitude grid so the box (48..55.5 N) is NOT contained
    ds = ds.isel(latitude=slice(0, 80))  # keeps -90..29.5 N only
    with pytest.raises(ValueError):
        canonical_member_subset(ds, np.array([0]), "2m_temperature", label="t")


def test_canonical_era5_subset():
    rng = np.random.default_rng(33)
    lat = FULL_LAT
    lon = np.round(np.arange(0.0, 360.0, 1.5), 9)
    data = rng.normal(280.0, 5.0, size=(10, lon.size, lat.size)).astype("float32")  # (time, lon, lat)
    ds = xr.Dataset(
        {"2m_temperature": (("time", "longitude", "latitude"), data)},
        coords={
            "time": np.datetime64("2021-02-01T00:00") + np.arange(10).astype("timedelta64[h]"),
            "latitude": lat,
            "longitude": lon,
        },
    )
    ds["2m_temperature"].attrs["units"] = "K"
    ds.attrs["wfe_source"] = "synthetic://test"
    sub = canonical_era5_subset(ds, 0, 9, "2m_temperature", label="t")
    assert sub["2m_temperature"].dims == ("time", "latitude", "longitude")
    assert np.array_equal(sub.latitude.values, BOX_LAT)
    assert np.array_equal(sub.longitude.values, BOX_LON)
    assert "latitude_weights" in sub


# --------------------------------------------------------------------------- #
# T-007 lead-day / valid-day conventions                                       #
# --------------------------------------------------------------------------- #


def test_ens_lead_day_step_hours_cover_days_1_15():
    # lead day L needs lead hours 24*(L-1)+{0,6,12,18}; day 15 -> 336..354 h
    for L in range(1, 16):
        hours = step_lead_hours(L)
        assert hours == [24 * (L - 1) + s for s in (0, 6, 12, 18)]
    assert max(step_lead_hours(15)) == 354
    # all needed lead hours exist on the 6-hourly 0..360 h axis
    lead_hours = np.arange(0, 361, 6)
    for L in range(1, 16):
        for h in step_lead_hours(L):
            assert h in set(lead_hours.tolist())


def test_ext_valid_day_offset_mapping():
    # decision offset -1: lead L covers UTC day init + (L-1) — same valid day as
    # the ENS lead-day convention on common lead days
    init = np.datetime64("2021-02-01")
    offset = -1
    for L in (1, 15, 46):
        ext_valid = init + np.timedelta64(L + offset, "D")
        ens_valid = init + np.timedelta64(L - 1, "D")
        assert ext_valid == ens_valid


# --------------------------------------------------------------------------- #
# reference frequency curve (synthetic)                                        #
# --------------------------------------------------------------------------- #


def test_reference_frequency_curve_construction():
    # synthetic daily series: 30 years, value = 280 - doy/10 (deterministic),
    # p10 per doy = the 10% quantile of that doy's 30 samples -> the fraction
    # below must be ~0.10 by construction
    from wfe.climatology import N_DAYOFYEAR, canonical_dayofyear
    from wfe.germany_mean import lookup_dayofyear_thresholds

    dates = np.arange(np.datetime64("1991-01-01"), np.datetime64("2021-01-01")).astype("datetime64[D]")
    doy = canonical_dayofyear(dates.astype("datetime64[ns]"))
    # continuous within-group variation (a fixed-seed random anomaly per day)
    rng = np.random.default_rng(2024)
    vals = 280.0 - doy / 10.0 + rng.normal(0.0, 2.0, size=dates.size)
    series = xr.DataArray(vals, dims=("time",), coords={"time": dates.astype("datetime64[ns]")})
    # p10 per doy from the same window (numpy linear interpolation)
    p10 = np.full(N_DAYOFYEAR, np.nan)
    for d in np.unique(doy):
        p10[d - 1] = np.quantile(vals[doy == d], 0.10)
    p10_da = xr.DataArray(p10, dims=("dayofyear",), coords={"dayofyear": np.arange(1, N_DAYOFYEAR + 1)})
    thr = lookup_dayofyear_thresholds(p10_da, dates.astype("datetime64[ns]"))
    below = vals < thr
    freq = np.array([below[doy == d].mean() for d in range(1, N_DAYOFYEAR + 1)])
    # by construction of a per-doy 10% quantile over 30 samples, the fraction
    # below is 2/30, 3/30 or 4/30 depending on interpolation — near 0.10
    assert np.all((freq >= 2 / 30 - 1e-12) & (freq <= 4 / 30 + 1e-12))
    assert abs(freq.mean() - 0.10) < 0.02


# --------------------------------------------------------------------------- #
# numeric regression pin on the STORED T-007 results (skips when absent)       #
# --------------------------------------------------------------------------- #

# Filled after the implementer run of pipeline/01_t007_evaluate.py; pins the
# headline stored numbers against silent changes (T-003/T-004 pattern).
PINNED = json.loads((paths.reports_path / "t007_pinned_expected.json").read_text()) if (
    paths.reports_path / "t007_pinned_expected.json"
).exists() else None


@pytest.mark.skipif(PINNED is None, reason="T-007 pinned expectations not stored yet")
def test_pinned_stored_results_match_expected():
    ds = xr.open_dataset(paths.t007_brier_per_lead_day_nc)
    for var, by_lead in PINNED["per_lead"].items():
        assert var in ds.data_vars, f"{var} missing from the stored results"
        da = ds[var]
        dim = next(d for d in ("lead_day_ens", "lead_day_ext", "lead_day_common") if d in da.dims)
        for lead, expected in by_lead.items():
            actual = float(da.sel({dim: int(lead)}).values)
            rel = abs(actual - expected) / max(abs(expected), 1e-15)
            assert rel <= 1e-12 or abs(actual - expected) <= 1e-15, (
                f"{var} at lead day {lead}: stored {actual!r} vs expected {expected!r} (rel {rel:.2e})"
            )
    for attr, expected in PINNED.get("attrs", {}).items():
        assert attr in ds.attrs
        actual = float(ds.attrs[attr])
        rel = abs(actual - expected) / max(abs(expected), 1e-15)
        assert rel <= 1e-12 or abs(actual - expected) <= 1e-15, f"attr {attr}: {actual!r} vs {expected!r}"


@pytest.mark.skipif(not paths.t007_brier_per_lead_day_nc.exists(), reason="T-007 results not available (run the pipeline)")
def test_stored_results_invariants():
    """Invariants that must hold for ANY run (not pinned numbers)."""
    ds = xr.open_dataset(paths.t007_brier_per_lead_day_nc)
    # probabilities in [0,1], occurrences 0/1, contributions = (p-o)^2
    for model, dim in (("ens", "lead_day_ens"), ("ext", "lead_day_ext")):
        p = ds[f"prob_{model}"].values
        o = ds[f"occ_{model}"].values
        c = ds[f"contrib_{model}"].values
        assert ((p >= 0) & (p <= 1)).all()
        assert set(np.unique(o).tolist()) <= {0.0, 1.0}
        assert np.allclose(c, (p - o) ** 2, rtol=1e-12, atol=1e-15)
        # stored per-lead-day BS == mean of the stored per-init contributions
        bs = ds[f"brier_{model}"].values
        assert np.allclose(bs, c.mean(axis=0), rtol=1e-12, atol=1e-15)
        # BSS == 1 - BS/BS_ref
        assert np.allclose(ds[f"bss_{model}"].values, 1.0 - bs / ds[f"bs_ref_{model}"].values, rtol=1e-12, atol=1e-15)
    # paired diff == ext - ens on common days
    days_c = ds.lead_day_common.values.astype(int)
    diff = ds.diff_brier_ext_minus_ens.values
    assert np.allclose(diff, ds.brier_ext.sel(lead_day_ext=days_c).values - ds.brier_ens.values, rtol=1e-12, atol=1e-15)
    # member series artifact: occurrences consistent with member series + thresholds
    ds1 = xr.open_dataset(paths.t007_germany_mean_member_series_nc)
    ens_members = ds1.ens_member_daily.values  # (init, lead_day, member)
    thr = ds1.p10_threshold_ens.values
    frac = (ens_members < thr[:, :, None]).mean(axis=-1)
    assert np.allclose(frac, ds.prob_ens.values, rtol=1e-12, atol=1e-15)
