"""Member-based Brier helpers for the Germany-mean event (ticket T-007).

T-007 evaluates the event "Germany-mean DAILY T2M < p10 (T-005 climatology)"
for IFS ENS and IFS Extended Range from WB2 remote **member-level** data.
Unlike T-004 (grid-point-wise event, spatial mean of the Brier field), the
event here lives on the spatially AGGREGATED 1D Germany-mean series, so the
pipeline is: per member -> area-weighted box mean -> daily mean -> member
fraction below the day-of-year p10 -> Brier/reliability/BSS on the resulting
(p, o) pairs per (init, lead day).

Conventions pinned here (and by ``tests/test_t007_member_brier.py``):

- **Area weights (L-006 rule, T-005 review F1):** :func:`full_grid_weights_sliced`
  computes the cell-area weights on the FULL source grid
  (:func:`wfe.germany_mean.regional_cell_area_weights`) and slices them to the
  box — "full-grid cos(lat) weights, then slice". For a regular grid this is
  mathematically identical to calling ``regional_cell_area_weights`` on the cut
  box latitudes; the function ASSERTS that equivalence loudly (a systematic
  weighting error must not pass silently — L-006: shared-helper self-checks are
  blind to systematic errors, so the two independent computation paths are
  cross-checked here).
- **Box mean:** :func:`box_area_mean` mirrors
  :func:`wfe.germany_mean.area_weighted_spatial_mean` (weights normalized over
  the selected points, WB2 semantics) but accepts arbitrary leading dims
  (e.g. ``(init, member, lead, lat, lon)``) — pinned against
  ``area_weighted_spatial_mean`` in the tests.
- **Member fraction:** :func:`member_event_fraction` — fraction of members
  below the event threshold (the forecast probability).
- **Paired comparison:** :func:`paired_mean_diff_with_ci` /
  :func:`paired_bss_diff_with_ci` — per-lead-day paired differences
  (Ext − ENS) on IDENTICAL (init, lead-day) samples with a bootstrap 95% CI
  over inits (iid, or whole blocks when ``block_ids`` are given — consecutive
  inits share valid days, so the iid variant is optimistic at long leads;
  T-006 practice). Deterministic for a fixed seed.
- **Protocol alignment decision:** :func:`pick_min_rmse_alignment` — the
  L-004 empirical protocol calibration: candidate valid-time alignments are
  compared by RMSE against truth and the minimum wins, loudly, with a
  required margin (an ambiguous result raises instead of guessing).

All functions are loud: non-finite values, shape mismatches or ambiguous
decisions raise instead of silently dropping data.
"""

from __future__ import annotations

from typing import Iterable, Mapping, Sequence

import numpy as np

from wfe.germany_mean import regional_cell_area_weights

DEFAULT_N_BOOT = 5000
DEFAULT_SEED = 20261224
_CI_PERCENTILES = (2.5, 97.5)


# --------------------------------------------------------------------------- #
# Area weights: full grid, then slice (L-006 rule)                             #
# --------------------------------------------------------------------------- #


def full_grid_weights_sliced(
    full_latitude: Iterable[float],
    box_latitude: Iterable[float],
    *,
    round_decimals: int = 9,
) -> np.ndarray:
    """Cell-area weights computed on the FULL grid, sliced to the box (L-006).

    The weights are :func:`wfe.germany_mean.regional_cell_area_weights` of the
    full (regular, strictly increasing) latitude grid, gathered at the box
    latitudes' positions. The result is cross-checked against calling
    ``regional_cell_area_weights`` directly on the box latitudes — for a
    regular grid both are the same numbers (midpoint bounds + half-step edge
    extension == full-grid midpoints), and any deviation raises loudly.

    Returns the UNnormalized weights (the caller normalizes over the selected
    points, WB2 semantics — see :func:`box_area_mean`).
    """
    full = np.round(np.asarray(list(full_latitude), dtype="float64"), round_decimals)
    box = np.round(np.asarray(list(box_latitude), dtype="float64"), round_decimals)
    if full.size < 2 or box.size < 2:
        raise ValueError("need at least 2 latitudes on both full grid and box")
    w_full = regional_cell_area_weights(full)  # raises loudly on irregular grids
    # exact positional gather (de-noised coordinates; loud on any miss)
    pos = np.searchsorted(full, box)
    pos = np.clip(pos, 0, full.size - 1)
    if not np.array_equal(full[pos], box):
        missing = box[full[pos] != box][:5]
        raise ValueError(f"box latitudes {missing} not exactly present in the full grid — refusing to slice weights (loud)")
    w_sliced = w_full[pos]
    w_direct = regional_cell_area_weights(box)
    if not np.allclose(w_sliced, w_direct, rtol=1e-12, atol=1e-15):
        raise ValueError(
            "full-grid-sliced weights differ from direct box weights beyond 1e-12 — "
            "the grid is not regular or the slice is wrong; refusing to continue (L-006 loud self-check)"
        )
    return w_sliced


# --------------------------------------------------------------------------- #
# Area-weighted box mean for arrays with arbitrary leading dims                #
# --------------------------------------------------------------------------- #


def box_area_mean(values: np.ndarray, lat_weights: np.ndarray) -> np.ndarray:
    """Area-weighted mean over the last two dims ``(latitude, longitude)``.

    Mirrors :func:`wfe.germany_mean.area_weighted_spatial_mean` (cell-area
    weights normalized over the selected points — WB2 semantics: the weighted
    mean renormalizes by the weight sum over the box) but accepts arbitrary
    leading dims, e.g. ``(init, member, lead, lat, lon)`` -> ``(init, member,
    lead)``. Pinned against ``area_weighted_spatial_mean`` for (time, lat,
    lon) input in ``tests/test_t007_member_brier.py``.

    Raises loudly on wrong shapes, non-finite values or non-positive weights.
    """
    v = np.asarray(values, dtype="float64")
    w = np.asarray(lat_weights, dtype="float64")
    if v.ndim < 2:
        raise ValueError(f"values must have at least (lat, lon) dims, got shape {v.shape}")
    if w.ndim != 1 or w.size != v.shape[-2]:
        raise ValueError(f"lat_weights shape {w.shape} does not match values latitude dim {v.shape[-2]}")
    if not np.isfinite(v).all():
        raise ValueError(f"values contain {int((~np.isfinite(v)).sum())} NaN/inf — refusing to aggregate (loud)")
    if not np.isfinite(w).all() or not (w > 0).all():
        raise ValueError("latitude weights must be finite and positive")
    w2d = np.repeat(w[:, None], v.shape[-1], axis=1)  # (n_lat, n_lon)
    w2d = w2d / w2d.sum()
    return np.einsum("...ij,ij->...", v, w2d)


# --------------------------------------------------------------------------- #
# Member event fraction (the forecast probability)                             #
# --------------------------------------------------------------------------- #


def member_event_fraction(member_values: np.ndarray, threshold: np.ndarray | float) -> np.ndarray:
    """Fraction of ensemble members strictly below ``threshold``.

    ``member_values``: ``(..., n_members)``; ``threshold``: scalar, or an
    array of shape ``(...)`` (e.g. per-init per-lead-day p10 thresholds) or
    of the full ``(..., n_members)`` shape. Returns float64 in [0, 1] with
    the member axis reduced. Raises loudly on non-finite inputs or
    non-broadcastable shapes.
    """
    m = np.asarray(member_values, dtype="float64")
    t = np.asarray(threshold, dtype="float64")
    if m.ndim < 1:
        raise ValueError(f"member_values must have a member axis, got shape {m.shape}")
    if not np.isfinite(m).all() or not np.isfinite(t).all():
        raise ValueError("non-finite values in members or threshold — refusing to compute fractions (loud)")
    if t.ndim == 0:
        below = m < t
    elif t.shape == m.shape[:-1]:
        below = m < t[..., None]
    elif t.shape == m.shape:
        below = m < t
    else:
        raise ValueError(f"threshold shape {t.shape} not broadcastable to members {m.shape} (loud)")
    return below.mean(axis=-1, dtype="float64")


# --------------------------------------------------------------------------- #
# Paired comparison with bootstrap uncertainty                                 #
# --------------------------------------------------------------------------- #


def week_block_ids(init_dates: Iterable) -> np.ndarray:
    """Calendar-week block id per init date (Monday-aligned 7-day blocks).

    Consecutive inits (Mon/Thu) share valid days, so inits are serially
    correlated; resampling whole weeks preserves that structure approximately
    (the block variant of the bootstrap — T-006 practice with calendar
    months; here the init window spans ~11 weeks, so weeks are the honest
    block size). Blocks are aligned to Mondays so a Mon/Thu init pair falls
    in the SAME block.
    """
    t = np.asarray(list(init_dates)).astype("datetime64[D]")
    d = (t - np.datetime64("1970-01-01")).astype(np.int64)
    wd_monday0 = (d + 3) % 7  # 1970-01-01 was a Thursday; Monday -> 0
    week_monday_daynum = d - wd_monday0  # day number of the week's Monday
    uniq, inverse = np.unique(week_monday_daynum, return_inverse=True)
    return inverse.astype(np.int64)


def _bootstrap_index_stream(
    n_rows: int,
    n_boot: int,
    rng: np.random.Generator,
    block_ids: np.ndarray | None,
    chunk: int = 500,
):
    """Yield bootstrap index chunks: ``("rows", picks)`` for the iid variant
    (picks shape ``(m, n_rows)``) or ``("blocks", (pick, n_blocks))`` for the
    block variant (pick shape ``(m, n_blocks)`` — whole blocks drawn with
    replacement; blocks may have unequal sizes)."""
    if block_ids is None:
        pos = 0
        while pos < n_boot:
            m = min(chunk, n_boot - pos)
            yield "rows", rng.integers(0, n_rows, size=(m, n_rows))
            pos += m
    else:
        blocks = np.asarray(block_ids)
        if blocks.shape[0] != n_rows:
            raise ValueError(f"block_ids must have one entry per row ({n_rows}), got {blocks.shape[0]}")
        n_blocks = int(np.unique(blocks).size)
        pos = 0
        while pos < n_boot:
            m = min(chunk, n_boot - pos)
            yield "blocks", (rng.integers(0, n_blocks, size=(m, n_blocks)), n_blocks)
            pos += m


def _block_sums(arr: np.ndarray, block_ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-block sums ``(n_blocks, n_cols)`` and counts ``(n_blocks,)`` of a
    ``(n_rows, n_cols)`` array — the block-bootstrap sufficient statistics
    (handles unequal block sizes; the replicate mean = sampled sums / sampled
    counts, exactly as resampling whole blocks and averaging their rows)."""
    blocks = np.asarray(block_ids)
    uniq, inverse = np.unique(blocks, return_inverse=True)
    sums = np.zeros((uniq.size, arr.shape[1]), dtype="float64")
    counts = np.zeros(uniq.size, dtype="float64")
    np.add.at(sums, inverse, arr)
    np.add.at(counts, inverse, 1.0)
    return sums, counts


def _replicate_means(
    arr: np.ndarray,
    stream_item: tuple,
    block_sums: tuple[np.ndarray, np.ndarray] | None,
) -> np.ndarray:
    """Bootstrap replicate means ``(m, n_cols)`` of ``arr``'s rows for one
    index-stream chunk (shared picks across arrays keep the comparison paired)."""
    kind, payload = stream_item
    if kind == "rows":
        return arr[payload].mean(axis=1)
    pick, _n_blocks = payload
    sums, counts = block_sums  # type: ignore[misc]
    return sums[pick].sum(axis=1) / counts[pick].sum(axis=1)[:, None]


def paired_mean_diff_with_ci(
    contrib_a: np.ndarray,
    contrib_b: np.ndarray,
    *,
    n_boot: int = DEFAULT_N_BOOT,
    seed: int = DEFAULT_SEED,
    block_ids: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """Paired per-column mean comparison: mean_a, mean_b, diff (b − a) + 95% CI.

    ``contrib_a``/``contrib_b``: ``(n_init, n_lead)`` per-init contributions
    (e.g. per-init Brier contributions ``(p - o)^2``) on IDENTICAL rows
    (same inits). Per column (lead day) the bootstrap resamples rows (inits)
    with replacement — iid, or whole ``block_ids`` blocks — and recomputes
    the mean difference; the interval is the percentile 95% CI. Deterministic
    for a fixed ``seed``. Columns with fewer than 2 finite paired rows return
    NaN. Raises loudly on shape mismatch or non-finite values.
    """
    a = np.asarray(contrib_a, dtype="float64")
    b = np.asarray(contrib_b, dtype="float64")
    if a.shape != b.shape or a.ndim != 2:
        raise ValueError(f"contrib_a/contrib_b must be equally shaped 2D matrices, got {a.shape} vs {b.shape}")
    if not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("non-finite contributions — refusing paired comparison (loud)")
    if n_boot < 100:
        raise ValueError(f"n_boot must be >= 100, got {n_boot}")
    n_rows, n_cols = a.shape
    mean_a = a.mean(axis=0)
    mean_b = b.mean(axis=0)
    diff = mean_b - mean_a
    rng = np.random.default_rng(seed)
    d = b - a  # paired per-row differences
    block_sums = _block_sums(d, block_ids) if block_ids is not None else None
    boots = np.empty((n_boot, n_cols), dtype="float64")
    pos = 0
    for item in _bootstrap_index_stream(n_rows, n_boot, rng, block_ids):
        rep = _replicate_means(d, item, block_sums)
        m = rep.shape[0]
        boots[pos : pos + m] = rep
        pos += m
    ci_lo, ci_hi = np.percentile(boots, _CI_PERCENTILES, axis=0)
    return {
        "mean_a": mean_a,
        "mean_b": mean_b,
        "diff": diff,
        "ci_low": ci_lo,
        "ci_high": ci_hi,
        "n": np.full(n_cols, n_rows, dtype=np.int64),
    }


def paired_bss_diff_with_ci(
    contrib_a: np.ndarray,
    cref_a: np.ndarray,
    contrib_b: np.ndarray,
    cref_b: np.ndarray,
    *,
    n_boot: int = DEFAULT_N_BOOT,
    seed: int = DEFAULT_SEED,
    block_ids: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """Paired per-column BSS comparison: BSS_a, BSS_b, diff (b − a) + 95% CI.

    BSS = 1 − BS/BS_ref per column, where BS is the column mean of
    ``contrib_*`` and BS_ref the column mean of ``cref_*`` (the reference
    contributions, e.g. ``(p_ref - o)^2``). The bootstrap resamples rows
    (inits) and recomputes ALL four means per replicate, so the CI propagates
    the reference uncertainty too. Deterministic for a fixed ``seed``. Raises
    loudly on shape mismatch, non-finite values or a non-positive BS_ref.
    """
    a = np.asarray(contrib_a, dtype="float64")
    ra = np.asarray(cref_a, dtype="float64")
    b = np.asarray(contrib_b, dtype="float64")
    rb = np.asarray(cref_b, dtype="float64")
    if not (a.shape == ra.shape == b.shape == rb.shape) or a.ndim != 2:
        raise ValueError(f"shape mismatch: {a.shape} {ra.shape} {b.shape} {rb.shape}")
    for arr, name in ((a, "contrib_a"), (ra, "cref_a"), (b, "contrib_b"), (rb, "cref_b")):
        if not np.isfinite(arr).all():
            raise ValueError(f"non-finite values in {name} — refusing paired BSS comparison (loud)")
    bs_a = a.mean(axis=0)
    bs_ra = ra.mean(axis=0)
    bs_b = b.mean(axis=0)
    bs_rb = rb.mean(axis=0)
    if (bs_ra <= 0).any() or (bs_rb <= 0).any():
        raise ValueError("BS_ref must be > 0 in every column — BSS undefined otherwise (loud)")
    bss_a = 1.0 - bs_a / bs_ra
    bss_b = 1.0 - bs_b / bs_rb
    diff = bss_b - bss_a
    n_rows, n_cols = a.shape
    rng = np.random.default_rng(seed)
    if block_ids is not None:
        sums_a, counts = _block_sums(a, block_ids)
        sums_ra, _ = _block_sums(ra, block_ids)
        sums_b, _ = _block_sums(b, block_ids)
        sums_rb, _ = _block_sums(rb, block_ids)
        block_sums = (sums_a, counts), (sums_ra, counts), (sums_b, counts), (sums_rb, counts)
    else:
        block_sums = None
    boots = np.empty((n_boot, n_cols), dtype="float64")
    pos = 0
    for item in _bootstrap_index_stream(n_rows, n_boot, rng, block_ids):
        if block_sums is None:
            rep_a = _replicate_means(a, item, None)
            rep_ra = _replicate_means(ra, item, None)
            rep_b = _replicate_means(b, item, None)
            rep_rb = _replicate_means(rb, item, None)
        else:
            rep_a = _replicate_means(a, item, block_sums[0])
            rep_ra = _replicate_means(ra, item, block_sums[1])
            rep_b = _replicate_means(b, item, block_sums[2])
            rep_rb = _replicate_means(rb, item, block_sums[3])
        with np.errstate(invalid="ignore", divide="ignore"):
            boots[pos : pos + rep_a.shape[0]] = (1.0 - rep_b / rep_rb) - (1.0 - rep_a / rep_ra)
        pos += rep_a.shape[0]
    ci_lo, ci_hi = np.percentile(boots, _CI_PERCENTILES, axis=0)
    return {
        "bss_a": bss_a,
        "bss_b": bss_b,
        "diff": diff,
        "ci_low": ci_lo,
        "ci_high": ci_hi,
        "n": np.full(n_cols, n_rows, dtype=np.int64),
    }


# --------------------------------------------------------------------------- #
# Protocol alignment decision (L-004 empirical calibration)                    #
# --------------------------------------------------------------------------- #


def pick_min_rmse_alignment(candidate_rmses: Mapping[str, float], *, margin: float = 1.05) -> str:
    """Decide between candidate valid-time alignments by RMSE against truth.

    L-004 practice: undocumented protocol choices (here: which UTC day a
    daily-mean forecast lead covers) are calibrated EMPIRICALLY against the
    truth — the alignment with the lowest RMSE wins. The decision is loud: the
    winner must beat every alternative by at least ``margin`` (ratio of RMSEs),
    otherwise :class:`ValueError` is raised (ambiguous protocol — stop and
    report instead of guessing).
    """
    if not candidate_rmses:
        raise ValueError("no candidate alignments given")
    for name, r in candidate_rmses.items():
        if not np.isfinite(r) or r < 0:
            raise ValueError(f"candidate {name!r} has invalid RMSE {r!r}")
    best = min(candidate_rmses, key=lambda k: candidate_rmses[k])
    worst_alt = min((r for k, r in candidate_rmses.items() if k != best), default=np.inf)
    if candidate_rmses[best] * margin > worst_alt:
        raise ValueError(
            f"ambiguous alignment decision: best {best!r} RMSE {candidate_rmses[best]:.4f} does not beat "
            f"the alternatives by the required margin {margin} (best alternative {worst_alt:.4f}) — "
            f"candidates {dict(candidate_rmses)}; STOP and report instead of guessing (L-004)"
        )
    return best
