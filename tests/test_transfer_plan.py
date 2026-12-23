"""Tests for wfe/transfer_plan.py — ticket T-004 pre-flight budget guard.

Pins the exact transfer planning (chunk-key parsing, member-init planning,
ERA5 time-range planning incl. mid-chunk range edges) and the strict-rule
budget check (loud BudgetExceededError BEFORE any data transfer, with the
per-dataset numbers and the stop-and-report instruction in the message).

Run: uv run pytest tests/test_transfer_plan.py -v
"""

from __future__ import annotations

import pytest

from wfe.transfer_plan import (
    BudgetExceededError,
    RemoteLayoutError,
    assert_chunk_geometry,
    check_transfer_budget,
    member_chunk_key,
    n_chunk_blocks,
    parse_chunk_listing,
    plan_member_transfer_bytes,
    plan_timechunk_transfer_bytes,
)


def _listing(pairs: dict[str, int]) -> list[dict]:
    """Fake fs.ls(detail=True) items from {key: size}."""
    return [{"name": f"bucket/store/var/{k}", "size": v, "type": "file"} for k, v in pairs.items()]


# --------------------------------------------------------------------------- #
# parse_chunk_listing                                                          #
# --------------------------------------------------------------------------- #


def test_parse_chunk_listing_skips_metadata_and_keys_by_basename():
    items = _listing({"0.0.0.0.0": 100, "0.0.1.0.0": 200})
    items.append({"name": "bucket/store/var/.zarray", "size": 415, "type": "file"})
    items.append({"name": "bucket/store/var/.zattrs", "size": 257, "type": "file"})
    out = parse_chunk_listing(items)
    assert out == {"0.0.0.0.0": 100, "0.0.1.0.0": 200}


def test_parse_chunk_listing_raises_on_empty():
    with pytest.raises(ValueError, match="no chunk objects"):
        parse_chunk_listing([{"name": "bucket/store/var/.zarray", "size": 1, "type": "file"}])


# --------------------------------------------------------------------------- #
# member planning                                                              #
# --------------------------------------------------------------------------- #


def test_member_chunk_key_format():
    # ifs_ens member store dims (time, number, prediction_timedelta, longitude, latitude),
    # chunks [1, 50, 8, 240, 121] -> all members + global grid in one chunk per (init, lead-chunk)
    assert member_chunk_key(2922, 0) == "2922.0.0.0.0"
    assert member_chunk_key(2922, 7) == "2922.0.7.0.0"


def test_plan_member_transfer_bytes_sums_exact_keys():
    listing = parse_chunk_listing(_listing({
        "2922.0.0.0.0": 10, "2922.0.1.0.0": 20, "2922.0.2.0.0": 30,
        "2924.0.0.0.0": 40, "2924.0.1.0.0": 50, "2924.0.2.0.0": 60,
        "9999.0.0.0.0": 999,  # not selected
    }))
    total = plan_member_transfer_bytes(listing, [2922, 2924], n_lead_chunks=3)
    assert total == 10 + 20 + 30 + 40 + 50 + 60


def test_plan_member_transfer_bytes_raises_on_missing_key():
    listing = parse_chunk_listing(_listing({"2922.0.0.0.0": 10}))
    with pytest.raises(KeyError, match="missing"):
        plan_member_transfer_bytes(listing, [2922], n_lead_chunks=2)


# --------------------------------------------------------------------------- #
# ERA5 time-range planning                                                     #
# --------------------------------------------------------------------------- #


def test_plan_timechunk_transfer_bytes_mid_chunk_edges():
    """A range cutting chunks mid-way transfers every intersecting chunk whole."""
    # chunk_steps = 8; range steps 92044..92224 (measured T-004 truth range)
    # -> chunks 92044//8=11505 .. 92224//8=11528 inclusive = 24 chunks
    listing = parse_chunk_listing(_listing({f"{c}.0.0": 1000 for c in range(11500, 11535)}))
    total = plan_timechunk_transfer_bytes(listing, 92044, 92224, chunk_steps=8)
    assert total == 24 * 1000


def test_plan_timechunk_transfer_bytes_aligned_range():
    listing = parse_chunk_listing(_listing({f"{c}.0.0": 500 for c in range(0, 10)}))
    # steps 16..31 -> chunks 2..3 (aligned)
    assert plan_timechunk_transfer_bytes(listing, 16, 31, chunk_steps=8) == 2 * 500
    # steps 16..32 -> chunk 4 intersects (step 32 is its first element)
    assert plan_timechunk_transfer_bytes(listing, 16, 32, chunk_steps=8) == 3 * 500


def test_plan_timechunk_transfer_bytes_raises_on_missing_and_empty():
    listing = parse_chunk_listing(_listing({"0.0.0": 1}))
    with pytest.raises(KeyError, match="missing"):
        plan_timechunk_transfer_bytes(listing, 0, 100, chunk_steps=8)
    with pytest.raises(ValueError, match="empty time range"):
        plan_timechunk_transfer_bytes(listing, 10, 5, chunk_steps=8)


def test_n_chunk_blocks():
    assert n_chunk_blocks(61, 8) == 8  # 61 leads -> 8 lead-chunks (7 full + 1 partial)
    assert n_chunk_blocks(16, 8) == 2
    with pytest.raises(ValueError):
        n_chunk_blocks(10, 0)


# --------------------------------------------------------------------------- #
# budget guard (the mechanical strict rule)                                    #
# --------------------------------------------------------------------------- #


def test_check_transfer_budget_within_budget_returns_total():
    plans = {"a": 3_000_000_000, "b": 4_000_000_000}
    assert check_transfer_budget(plans, 10_000_000_000) == 7_000_000_000


def test_check_transfer_budget_raises_loudly_when_over():
    plans = {"member": 7_290_000_000, "clim": 3_360_000_000, "truth": 15_000_000}
    with pytest.raises(BudgetExceededError) as excinfo:
        check_transfer_budget(plans, 10_000_000_000)
    msg = str(excinfo.value)
    assert "10.665 GB" in msg  # 7.29 + 3.36 + 0.015 total in the message
    assert "member: 7.290 GB" in msg
    assert "clim: 3.360 GB" in msg
    assert "STOP" in msg and "report" in msg  # stop-and-report instruction
    assert "No data bytes were transferred" in msg


def test_check_transfer_budget_exactly_at_budget_passes():
    assert check_transfer_budget({"a": 10_000_000_000}, 10_000_000_000) == 10_000_000_000


# --------------------------------------------------------------------------- #
# assert_chunk_geometry (F4a guard hardening)                                  #
# --------------------------------------------------------------------------- #

MEMBER_DIMS = ("time", "number", "prediction_timedelta", "longitude", "latitude")
ERA5_DIMS = ("time", "longitude", "latitude")


def _zarray(shape, chunks):
    return {"shape": list(shape), "chunks": list(chunks), "dtype": "<f4"}


def _zattrs(dims):
    return {"_ARRAY_DIMENSIONS": list(dims)}


def test_assert_chunk_geometry_pass_member_store():
    assert_chunk_geometry(
        _zarray((3652, 50, 61, 240, 121), (1, 50, 8, 240, 121)),
        _zattrs(MEMBER_DIMS),
        expected_dims=MEMBER_DIMS,
        single_chunk_dims=("number", "longitude", "latitude"),
        unit_chunk_dims=("time",),
        label="ifs_ens member store",
    )


def test_assert_chunk_geometry_pass_era5_store():
    assert_chunk_geometry(
        _zarray((93544, 240, 121), (8, 240, 121)),
        _zattrs(ERA5_DIMS),
        expected_dims=ERA5_DIMS,
        single_chunk_dims=("longitude", "latitude"),
        label="ERA5 store",
    )


def test_assert_chunk_geometry_raises_on_dim_order_change():
    with pytest.raises(RemoteLayoutError, match="dimension order"):
        assert_chunk_geometry(
            _zarray((3652, 50, 61, 240, 121), (1, 50, 8, 240, 121)),
            _zattrs(("time", "prediction_timedelta", "number", "longitude", "latitude")),
            expected_dims=MEMBER_DIMS, label="member",
        )


def test_assert_chunk_geometry_raises_on_split_member_dim():
    """Members split into 2 chunks -> key index 0 assumption breaks -> loud stop."""
    with pytest.raises(RemoteLayoutError, match="not single-chunk"):
        assert_chunk_geometry(
            _zarray((3652, 50, 61, 240, 121), (1, 25, 8, 240, 121)),
            _zattrs(MEMBER_DIMS),
            expected_dims=MEMBER_DIMS,
            single_chunk_dims=("number", "longitude", "latitude"),
            unit_chunk_dims=("time",),
            label="member",
        )


def test_assert_chunk_geometry_raises_on_split_spatial_dim():
    with pytest.raises(RemoteLayoutError, match="not single-chunk"):
        assert_chunk_geometry(
            _zarray((93544, 240, 121), (8, 120, 121)),
            _zattrs(ERA5_DIMS),
            expected_dims=ERA5_DIMS,
            single_chunk_dims=("longitude", "latitude"),
            label="ERA5",
        )


def test_assert_chunk_geometry_raises_on_time_chunk_gt_one():
    """Time chunked > 1 -> one-init-per-chunk assumption breaks -> loud stop."""
    with pytest.raises(RemoteLayoutError, match="!= 1"):
        assert_chunk_geometry(
            _zarray((3652, 50, 61, 240, 121), (2, 50, 8, 240, 121)),
            _zattrs(MEMBER_DIMS),
            expected_dims=MEMBER_DIMS,
            single_chunk_dims=("number", "longitude", "latitude"),
            unit_chunk_dims=("time",),
            label="member",
        )


def test_assert_chunk_geometry_raises_on_missing_dims_metadata():
    with pytest.raises(RemoteLayoutError, match="dimension order"):
        assert_chunk_geometry(
            _zarray((3652, 50, 61, 240, 121), (1, 50, 8, 240, 121)),
            {},  # no _ARRAY_DIMENSIONS
            expected_dims=MEMBER_DIMS, label="member",
        )


def test_assert_chunk_geometry_raises_on_unknown_asserted_dim():
    with pytest.raises(RemoteLayoutError, match="not present"):
        assert_chunk_geometry(
            _zarray((93544, 240, 121), (8, 240, 121)),
            _zattrs(ERA5_DIMS),
            expected_dims=ERA5_DIMS,
            single_chunk_dims=("level",),  # not a dim of this store
            label="ERA5",
        )
