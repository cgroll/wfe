"""Tests for wfe/regions.py cut_box_subset + EUROPE_BOX_BOUNDS — ticket T-004.

Pins the regional subset cutting used by the T-004 download stage:
- EUROPE_BOX_BOUNDS consistency with the public WB2 europe box definition,
- WB2 SliceRegion semantics incl. boxes crossing the 0° meridian,
- L-001-safe coordinate handling (longitude wrap+sort+de-noise, latitude
  de-noise, latitude weights computed on the FULL grid and attached by
  position — never by coordinate alignment),
- the domain-truncation detector (check_grid region=EUROPE_BOX_BOUNDS) on
  cut stores: a truncated store (the L-001 failure mode) fails loudly,
- a local Zarr round-trip of the download write pattern (encoding, coords,
  attrs, weights survive).

Run: uv run pytest tests/test_regional_subset.py -v
"""

from __future__ import annotations

import numpy as np
import pytest
import xarray as xr

from wfe.data_access import check_grid, open_local
from wfe.regions import (
    EUROPE_BOX_BOUNDS,
    PUBLIC_BOX_SLICES,
    box_slices,
    cut_box_subset,
    latitude_weights,
)

LAT = np.arange(-90.0, 90.0 + 1.5, 1.5)   # 121
LON = np.arange(0.0, 360.0, 1.5)          # 240


def _noisy_grid_ds():
    """Synthetic WB2-like store: full 240x121 grid with float noise on the
    coordinates (like the real stores, e.g. 74.99999999999997 for 75.0),
    dims (time, number, prediction_timedelta, longitude, latitude)."""
    rng = np.random.default_rng(7)
    lat = LAT.copy()
    lat[110] = 74.99999999999997  # real-store noise on the 75.0 value (still inside slice(35, 75))
    lat[84] = 36.00000000000001   # noise on the 36.0 value (still inside the slice, order preserved)
    lon = LON.copy()
    lon[3] = 4.499999999999999     # real-store-style noise
    lon[232] = 348.00000000000006  # still inside slice(347.5, None)
    ds = xr.Dataset(
        {
            "2m_temperature": (
                ("time", "number", "prediction_timedelta", "longitude", "latitude"),
                rng.normal(273.0, 5.0, size=(2, 3, 4, LON.size, LAT.size)).astype("float32"),
            )
        },
        coords={
            "time": np.array(["2022-01-01T00:00", "2022-01-02T00:00"], dtype="datetime64[ns]"),
            "number": np.array([1, 2, 3], dtype="int64"),
            "prediction_timedelta": np.array([0, 6, 12, 18], dtype="int64"),
            "longitude": lon,
            "latitude": lat,
        },
    )
    ds["prediction_timedelta"].attrs["units"] = "hours"
    return ds


# --------------------------------------------------------------------------- #
# EUROPE_BOX_BOUNDS consistency                                                #
# --------------------------------------------------------------------------- #


def test_europe_box_bounds_match_public_definition():
    spec = PUBLIC_BOX_SLICES["europe"]
    lat_slice = spec["lat"]
    lon_slices = spec["lon"] if isinstance(spec["lon"], list) else [spec["lon"]]
    lons = []
    for s in lon_slices:
        start = 0.0 if s.start is None else float(s.start)
        stop = 360.0 if s.stop is None else float(s.stop)
        lons.extend([(start + 180.0) % 360.0 - 180.0, (stop + 180.0) % 360.0 - 180.0])
    lon_min, lon_max = min(lons), max(lons)
    lat_min = -90.0 if lat_slice.start is None else float(lat_slice.start)
    lat_max = 90.0 if lat_slice.stop is None else float(lat_slice.stop)
    assert EUROPE_BOX_BOUNDS == (lon_min, lon_max, lat_min, lat_max)
    assert EUROPE_BOX_BOUNDS == (-12.5, 42.5, 35.0, 75.0)


# --------------------------------------------------------------------------- #
# cut_box_subset                                                               #
# --------------------------------------------------------------------------- #


def test_cut_box_subset_selection_and_coordinate_hygiene():
    ds = _noisy_grid_ds()
    sub = cut_box_subset(ds, "europe", ["2m_temperature"])
    # WB2 europe box on the 1.5° grid: 27 latitudes (36..75), 37 longitudes
    # (348..358.5 + 0..42 -> wrapped -12..-1.5 + 0..42)
    assert sub.latitude.size == 27
    assert sub.longitude.size == 37
    # longitude: wrapped to -180..180, SORTED, de-noised (L-001)
    lon = sub.longitude.values
    assert lon.min() == pytest.approx(-12.0) and lon.max() == pytest.approx(42.0)
    assert (np.diff(lon) > 0).all()  # sorted
    assert np.allclose(lon, np.round(lon, 9))  # de-noised
    assert set(np.round(lon, 6).tolist()) == set(np.round(np.concatenate([
        np.arange(-12.0, 0.0, 1.5), np.arange(0.0, 42.0 + 1.5, 1.5)
    ]), 6).tolist())
    # latitude: de-noised (75.0 exactly, not 74.99999999999997)
    lat = sub.latitude.values
    assert lat.min() == pytest.approx(36.0) and lat.max() == 75.0
    assert np.allclose(lat, np.round(lat, 9))
    # data variable cut to the box, dim order preserved
    assert sub["2m_temperature"].dims == ("time", "number", "prediction_timedelta", "longitude", "latitude")
    assert sub["2m_temperature"].shape == (2, 3, 4, 37, 27)
    # coord attrs preserved
    assert sub["prediction_timedelta"].attrs.get("units") == "hours"


def test_cut_box_subset_attaches_full_grid_weights_by_position():
    ds = _noisy_grid_ds()
    sub = cut_box_subset(ds, "europe", ["2m_temperature"])
    assert "latitude_weights" in sub
    w = sub["latitude_weights"]
    assert w.dims == ("latitude",)
    assert w.size == 27
    assert (w.values > 0).all() and np.isfinite(w.values).all()
    # equal to the FULL-grid weights sliced to the box (WB2 semantics)
    w_full = latitude_weights(LAT)
    box_lats = np.round(np.arange(36.0, 75.0 + 1.5, 1.5), 9)
    expected = np.asarray(w_full.sel(latitude=box_lats).values, dtype="float64")
    assert np.allclose(w.values, expected, rtol=1e-12, atol=1e-12)
    # and NOT the weights computed on the already-cut grid (edge rows would
    # get polar-sized cell bounds — the reason weights are computed full-grid)
    w_cut = np.asarray(latitude_weights(sub.latitude.values).values)
    assert not np.allclose(w.values, w_cut)


def test_cut_box_subset_raises_loudly():
    ds = _noisy_grid_ds()
    with pytest.raises(KeyError, match="no box definition"):
        cut_box_subset(ds, "atlantis", ["2m_temperature"])
    with pytest.raises(KeyError, match="not present"):
        cut_box_subset(ds, "europe", ["nonexistent_var"])
    with pytest.raises(KeyError, match="coordinate"):
        cut_box_subset(ds.drop_vars("longitude"), "europe", ["2m_temperature"])


# --------------------------------------------------------------------------- #
# domain-truncation detector on cut stores (L-001)                             #
# --------------------------------------------------------------------------- #


def test_region_coverage_check_passes_on_full_cut_store():
    ds = _noisy_grid_ds()
    sub = cut_box_subset(ds, "europe", ["2m_temperature"])
    rep = check_grid("cut", sub, "cut", sub, expect="same", region=EUROPE_BOX_BOUNDS,
                     check_ensemble=False, check_lead_time=False)
    assert rep.ok, rep.to_markdown()


def test_region_coverage_check_fails_loudly_on_truncated_store():
    """The L-001 failure mode (europe cut to 0..42 E, western longitudes lost)
    must fail the coverage check loudly on our subset stores."""
    ds = _noisy_grid_ds()
    sub = cut_box_subset(ds, "europe", ["2m_temperature"])
    truncated = sub.sel(longitude=slice(0.0, None))  # drop the western longitudes
    rep = check_grid("truncated", truncated, "truncated", truncated, expect="same",
                     region=EUROPE_BOX_BOUNDS, check_ensemble=False, check_lead_time=False)
    assert not rep.ok
    failed = [c for c in rep.failed if c.name.startswith("region_coverage")]
    assert failed, rep.to_markdown()


# --------------------------------------------------------------------------- #
# local Zarr round-trip of the download write pattern                          #
# --------------------------------------------------------------------------- #


def test_local_store_roundtrip_preserves_grid_weights_and_attrs(tmp_path):
    ds = _noisy_grid_ds()
    sub = cut_box_subset(ds, "europe", ["2m_temperature"])
    # mimic pipeline/01_download_t004_subsets._write_box_store: local chunks =
    # remote chunks with spatial dims replaced by the box sizes
    remote_chunks = [1, 3, 2, 240, 121]
    var_dims = sub["2m_temperature"].dims
    local_chunks = tuple(
        sub.sizes[d] if d in ("longitude", "latitude") else c
        for d, c in zip(var_dims, remote_chunks)
    )
    store = tmp_path / "subset.zarr"
    sub.chunk(dict(zip(var_dims, local_chunks))).to_zarr(
        store, mode="w", consolidated=True,
        encoding={
            "2m_temperature": {"chunks": local_chunks},
            "latitude_weights": {"chunks": (sub.latitude.size,)},
        },
    )
    back = open_local(store)
    assert back["2m_temperature"].dims == var_dims
    assert back["2m_temperature"].shape == (2, 3, 4, 37, 27)
    # coordinates survive exactly (normalized + de-noised)
    assert np.array_equal(back.longitude.values, sub.longitude.values)
    assert np.array_equal(back.latitude.values, sub.latitude.values)
    assert np.array_equal(back.time.values, sub.time.values)
    assert np.array_equal(back.prediction_timedelta.values, sub.prediction_timedelta.values)
    assert back["prediction_timedelta"].attrs.get("units") == "hours"
    # weights survive
    assert "latitude_weights" in back
    assert np.allclose(back["latitude_weights"].values, sub["latitude_weights"].values)
    # data survives
    assert np.allclose(back["2m_temperature"].values, sub["2m_temperature"].values)
    # and the round-tripped store passes the grid coverage check
    rep = check_grid("back", back, "back", back, expect="same", region=EUROPE_BOX_BOUNDS,
                     check_ensemble=False, check_lead_time=False)
    assert rep.ok, rep.to_markdown()
