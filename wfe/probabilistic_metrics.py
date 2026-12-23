"""Probabilistic / event-based metric utilities (ticket T-004, decision D-001).

Numeric core of the T-004 Brier use case:

- :func:`member_event_probability` — ensemble member event probability
  (fraction of the 50 IFS ENS members below the event threshold),
- :func:`event_occurrence` — observed event occurrence in the ERA5 truth,
- :func:`brier_field` / :func:`brier_score` — the Brier score contributions
  ``(p - o)^2``,
- :func:`latitude_weighted_spatial_mean` — WB2-style spatial averaging with
  latitude weights (pinned against ``wfe.wb2_metrics.spatial_average`` in
  ``tests/test_probabilistic_metrics.py``),
- :func:`reliability_bin_index` / :func:`reliability_bin_accumulate` —
  reliability-diagram binning (forecast probability bins vs observed
  frequency).

Aggregation semantics (T-004 evaluation stage, mirroring the T-003 WB2
pattern): per init time the spatial latitude-weighted mean of ``(p - o)^2``
over the region, then the mean over init times — i.e. the Brier score per
lead time is a mean of per-init spatial means, not a pooled mean over all
pairs.

Grid safety is NOT handled here: evaluation stages must run
``wfe.data_access.assert_grid`` BEFORE any metric (L-001 rule). All functions
fail loudly on shape mismatches, non-finite values or out-of-range
probabilities — never silently.
"""

from __future__ import annotations

import numpy as np


# --------------------------------------------------------------------------- #
# Event probability / occurrence                                                #
# --------------------------------------------------------------------------- #


def member_event_probability(
    members: np.ndarray, threshold: np.ndarray, *, member_axis: int = 1
) -> np.ndarray:
    """Fraction of ensemble members below ``threshold`` (the forecast probability).

    Parameters
    ----------
    members:
        ``(lead, member, latitude, longitude)`` array of member values.
    threshold:
        ``(lead, latitude, longitude)`` event threshold field (broadcast over
        the member axis).
    member_axis:
        Axis of ``members`` holding the ensemble members (default 1).

    Returns
    -------
    ``(lead, latitude, longitude)`` float64 in [0, 1].

    Raises loudly on wrong shapes or non-finite inputs.
    """
    members = np.asarray(members)
    threshold = np.asarray(threshold)
    if members.ndim != 4:
        raise ValueError(f"members must be 4-dim (lead, member, lat, lon), got shape {members.shape}")
    if not 0 <= member_axis < members.ndim:
        raise ValueError(f"member_axis {member_axis} out of range for {members.ndim} dims")
    expected = (members.shape[0], members.shape[2], members.shape[3])
    if threshold.shape != expected:
        raise ValueError(f"threshold shape {threshold.shape} != expected {expected} (lead, lat, lon)")
    if not np.isfinite(members).all() or not np.isfinite(threshold).all():
        raise ValueError("non-finite values in members or threshold — refusing to compute probabilities (loud)")
    below = members < np.expand_dims(threshold, axis=member_axis)
    return below.mean(axis=member_axis, dtype="float64")


def event_occurrence(truth: np.ndarray, threshold: np.ndarray) -> np.ndarray:
    """Observed event occurrence: ``truth < threshold`` (boolean).

    ``truth`` and ``threshold`` must have the same shape ``(lead, lat, lon)``.
    Raises loudly on shape mismatch or non-finite inputs.
    """
    truth = np.asarray(truth)
    threshold = np.asarray(threshold)
    if truth.shape != threshold.shape:
        raise ValueError(f"truth shape {truth.shape} != threshold shape {threshold.shape}")
    if not np.isfinite(truth).all() or not np.isfinite(threshold).all():
        raise ValueError("non-finite values in truth or threshold — refusing to compute occurrences (loud)")
    return truth < threshold


# --------------------------------------------------------------------------- #
# Brier score                                                                   #
# --------------------------------------------------------------------------- #


def brier_field(p: np.ndarray, o: np.ndarray) -> np.ndarray:
    """Elementwise Brier contributions ``(p - o)^2``.

    ``p`` must lie in [0, 1] (raised loudly otherwise); ``o`` is boolean or
    0/1. Returns float64.
    """
    p = np.asarray(p, dtype="float64")
    o = np.asarray(o, dtype="float64")
    if p.shape != o.shape:
        raise ValueError(f"p shape {p.shape} != o shape {o.shape}")
    if not np.isfinite(p).all() or not np.isfinite(o).all():
        raise ValueError("non-finite values in p or o — refusing to compute Brier contributions (loud)")
    if (p < 0).any() or (p > 1).any():
        raise ValueError("forecast probabilities outside [0, 1] — refusing to compute Brier contributions (loud)")
    return (p - o) ** 2


def brier_score(p: np.ndarray, o: np.ndarray) -> float:
    """Mean Brier score over flattened paired arrays (convenience wrapper)."""
    return float(np.mean(brier_field(np.asarray(p).ravel(), np.asarray(o).ravel())))


def brier_skill_score(bs, bs_ref):
    """Brier Skill Score against a reference forecast: **BSS = 1 − BS/BS_ref**
    (elementwise; scalars or broadcastable arrays).

    BSS > 0: better than the reference; BSS = 0: equal; BSS < 0: worse.
    The reference must be a proper probability forecast (e.g. the
    climatological event frequency — see ``wfe/climatology.compute_event_frequency``).

    Raises loudly on non-finite inputs or ``bs_ref <= 0`` (skill is undefined
    when the reference forecast is perfect, BS_ref = 0)."""
    bs = np.asarray(bs, dtype="float64")
    bs_ref = np.asarray(bs_ref, dtype="float64")
    if not np.isfinite(bs).all() or not np.isfinite(bs_ref).all():
        raise ValueError("non-finite BS or BS_ref — refusing to compute BSS (loud)")
    if (bs_ref <= 0).any():
        raise ValueError("BS_ref must be > 0 — BSS is undefined when the reference forecast is perfect (loud)")
    result = 1.0 - bs / bs_ref
    return float(result) if result.ndim == 0 else result


def init_event_stats(
    members: np.ndarray,
    truth: np.ndarray,
    threshold: np.ndarray,
    lat_weights: np.ndarray,
) -> dict[str, np.ndarray]:
    """Per-init statistics for ONE event variant (the T-004 eval-loop core).

    Parameters
    ----------
    members:
        ``(lead, member, latitude, longitude)`` member values of one init.
    truth:
        ``(lead, latitude, longitude)`` ERA5 truth at the valid times.
    threshold:
        ``(lead, latitude, longitude)`` event threshold field of this init.
    lat_weights:
        ``(latitude,)`` latitude weights (full-grid weights sliced to the box).

    Returns
    -------
    dict with
    - ``p``: ``(lead, lat, lon)`` forecast probabilities (member fractions),
    - ``o``: ``(lead, lat, lon)`` observed occurrences (float64 0/1),
    - ``brier_per_lead``: ``(lead,)`` spatial latitude-weighted mean of
      ``(p - o)^2`` (WB2 aggregation: spatial mean per init),
    - ``base_rate_per_lead``: ``(lead,)`` spatial mean of ``o``,
    - ``freq_map``: ``(lat, lon)`` observed event frequency per grid point
      (mean of ``o`` over leads).

    All shape/finiteness validation happens in the called functions (loud).
    """
    p = member_event_probability(members, threshold)
    o = event_occurrence(truth, threshold).astype("float64")
    return {
        "p": p,
        "o": o,
        "brier_per_lead": latitude_weighted_spatial_mean(brier_field(p, o), lat_weights),
        "base_rate_per_lead": latitude_weighted_spatial_mean(o, lat_weights),
        "freq_map": o.mean(axis=0),
    }


# --------------------------------------------------------------------------- #
# Spatial averaging (WB2 semantics)                                             #
# --------------------------------------------------------------------------- #


def latitude_weighted_spatial_mean(field: np.ndarray, lat_weights: np.ndarray) -> np.ndarray:
    """WB2-style spatial mean over (latitude, longitude) with latitude weights.

    ``field``: ``(..., latitude, longitude)``; ``lat_weights``: ``(latitude,)``
    — the weights computed on the FULL grid and sliced to the region (WB2
    semantics, see ``wfe.regions.cut_box_subset``; the weighted mean
    renormalizes by the weight sum over the selected points, so the full-grid
    normalization cancels).

    mean = sum_{lat,lon}(w_lat * field) / (sum(w_lat) * n_lon)

    Pinned against ``wfe.wb2_metrics.spatial_average`` in the tests. Raises
    loudly on non-finite field values, non-positive weight sums or shape
    mismatches.
    """
    field = np.asarray(field, dtype="float64")
    w = np.asarray(lat_weights, dtype="float64")
    if field.ndim < 2:
        raise ValueError(f"field must have at least (lat, lon) dims, got shape {field.shape}")
    if w.ndim != 1 or w.size != field.shape[-2]:
        raise ValueError(f"lat_weights shape {w.shape} does not match field latitude dim {field.shape[-2]}")
    if not np.isfinite(field).all():
        raise ValueError("non-finite values in field — refusing to average (loud)")
    if not np.isfinite(w).all() or not (w > 0).all():
        raise ValueError("latitude weights must be finite and positive")
    w2d = w[:, None]  # broadcast over longitude
    num = (field * w2d).sum(axis=(-2, -1))
    den = w.sum() * field.shape[-1]
    return num / den


# --------------------------------------------------------------------------- #
# Reliability diagram binning                                                   #
# --------------------------------------------------------------------------- #


def reliability_bin_edges(n_bins: int = 10) -> np.ndarray:
    """Equal-width bin edges over [0, 1] (``n_bins + 1`` values)."""
    if n_bins < 1:
        raise ValueError(f"n_bins must be >= 1, got {n_bins}")
    return np.linspace(0.0, 1.0, n_bins + 1)


def reliability_bin_index(p: np.ndarray, n_bins: int = 10) -> np.ndarray:
    """Bin index per forecast probability: ``min(floor(p * n_bins), n_bins - 1)``.

    p = 0 -> bin 0, p = 1 -> last bin. Raises loudly for p outside [0, 1] or
    non-finite values.
    """
    p = np.asarray(p, dtype="float64")
    if not np.isfinite(p).all():
        raise ValueError("non-finite probabilities — refusing to bin (loud)")
    if (p < 0).any() or (p > 1).any():
        raise ValueError("probabilities outside [0, 1] — refusing to bin (loud)")
    return np.minimum((p * n_bins).astype(np.int64), n_bins - 1)


def reliability_bin_accumulate(
    p_flat: np.ndarray,
    o_flat: np.ndarray,
    counts: np.ndarray,
    obs_sum: np.ndarray,
    prob_sum: np.ndarray,
    *,
    n_bins: int = 10,
) -> None:
    """Accumulate reliability-bin statistics **in place**.

    ``p_flat``/``o_flat``: flattened paired forecast probabilities and observed
    occurrences (same size). ``counts``/``obs_sum``/``prob_sum``: int/float
    arrays of length ``n_bins``, updated in place (counts += n per bin,
    obs_sum += sum of o, prob_sum += sum of p). Observed frequency per bin is
    ``obs_sum / counts`` (NaN for empty bins — reported loudly by callers,
    never silently dropped).
    """
    p_flat = np.asarray(p_flat, dtype="float64").ravel()
    o_flat = np.asarray(o_flat, dtype="float64").ravel()
    if p_flat.shape != o_flat.shape:
        raise ValueError(f"p_flat size {p_flat.size} != o_flat size {o_flat.size}")
    for arr, name in ((counts, "counts"), (obs_sum, "obs_sum"), (prob_sum, "prob_sum")):
        if arr.shape != (n_bins,):
            raise ValueError(f"{name} must have shape ({n_bins},), got {arr.shape}")
    idx = reliability_bin_index(p_flat, n_bins)
    np.add.at(counts, idx, 1)
    np.add.at(obs_sum, idx, o_flat)
    np.add.at(prob_sum, idx, p_flat)
