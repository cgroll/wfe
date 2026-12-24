"""ROC-AUC and Murphy decomposition helpers (ticket T-009).

T-009 compares **ROC-AUC** (discrimination only) against the **Brier score**
(calibration + discrimination + base rate) on the SAME stored T-007
member-fraction probabilities and occurrences (event: Germany-mean daily T2M <
p10). This module provides the sklearn-free numeric core:

- :func:`roc_auc_score` — ROC-AUC via the Mann-Whitney U statistic with
  average-rank tie handling: AUC = P(p_event > p_nonevent) + ½·P(tie).
  AUC is invariant under any strictly monotone transformation of the
  probabilities — it is blind to calibration by construction.
- :func:`roc_curve` — (FPR, TPR) points at the distinct forecast values, for
  ROC-curve figures.
- :func:`auc_bootstrap_ci` — percentile bootstrap 95% CI for AUC. Resampling
  units are individual pairs (iid) or whole groups of pairs
  (``group_ids``, e.g. all lead days of one init — required when pooled
  init × lead-day pairs share valid days), optionally in blocks
  (``block_ids``, e.g. calendar weeks — T-006/T-007 practice). Replicates
  with only one observed class have no defined AUC and are DISCARDED and
  counted (never silently averaged); too few valid replicates raise loudly.
- :func:`murphy_decomposition` — the exact Murphy decomposition of the Brier
  score over the distinct forecast values:
  ``BS = Reliability − Resolution + Uncertainty`` with
  ``UNC = ō·(1−ō)`` (base rate only),
  ``REL = Σ_k (n_k/N)·(p_k − ō_k)²`` (calibration),
  ``RES = Σ_k (n_k/N)·(ō_k − ō)²`` (discrimination-like resolution).
  The identity is VERIFIED numerically on every call and raises loudly on
  violation (L-006 rule: self-checks must fail loudly).

What each metric can see (the T-009 teaching point, pinned by tests):

- AUC sees ONLY the ranking of the probabilities (a resolution-like
  quantity). A strictly monotone recalibration leaves AUC, RES and UNC
  unchanged and moves only REL — hence BS. AUC cannot see miscalibration.
- BS sees everything but couples to the base rate through UNC (L-005: raw BS
  must not rank across events/base rates — use BSS vs a stated reference).
- On spatially aggregated events (Germany-mean: ONE pair per init × lead
  day) AUC per lead day rests on ~22 pairs — extremely noisy; the bootstrap
  CI makes the noise visible instead of hiding it (L-008 small-sample
  caveats).

All functions are loud: non-finite values, shape mismatches, out-of-range
probabilities, single-class samples or a violated Murphy identity raise
instead of silently returning a number.
"""

from __future__ import annotations

from typing import Callable

import numpy as np

DEFAULT_N_BOOT = 5000
DEFAULT_SEED = 20261224
_CI_PERCENTILES = (2.5, 97.5)


# --------------------------------------------------------------------------- #
# Input validation                                                              #
# --------------------------------------------------------------------------- #


def _validate_paired(p: np.ndarray, o: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Flatten + validate paired probabilities/occurrences (loud)."""
    p = np.asarray(p, dtype="float64").ravel()
    o = np.asarray(o, dtype="float64").ravel()
    if p.shape != o.shape:
        raise ValueError(f"p size {p.size} != o size {o.size}")
    if p.size == 0:
        raise ValueError("empty p/o — refusing to compute (loud)")
    if not np.isfinite(p).all() or not np.isfinite(o).all():
        raise ValueError("non-finite values in p or o — refusing to compute (loud)")
    if (p < 0).any() or (p > 1).any():
        raise ValueError("probabilities outside [0, 1] — refusing to compute (loud)")
    if not set(np.unique(o).tolist()) <= {0.0, 1.0}:
        raise ValueError(f"occurrences must be 0/1, got {np.unique(o).tolist()} (loud)")
    return p, o


def _class_counts(o: np.ndarray) -> tuple[int, int]:
    n1 = int((o == 1.0).sum())
    n0 = int(o.size - n1)
    return n1, n0


# --------------------------------------------------------------------------- #
# ROC-AUC (Mann-Whitney U, average-rank ties)                                   #
# --------------------------------------------------------------------------- #


def _average_ranks(x: np.ndarray) -> np.ndarray:
    """Average (mid-)ranks of ``x``, 1-based; tied values share their mean rank."""
    x = np.asarray(x, dtype="float64")
    n = x.size
    order = np.argsort(x, kind="mergesort")
    sorted_x = x[order]
    ranks = np.empty(n, dtype="float64")
    # tie groups: runs of equal values in the sorted array
    group_start = np.flatnonzero(np.r_[True, sorted_x[1:] != sorted_x[:-1]])
    group_end = np.r_[group_start[1:], n]  # exclusive
    for s, e in zip(group_start, group_end):
        ranks[order[s:e]] = 0.5 * (s + 1 + e)  # mean of 1-based ranks s+1..e
    return ranks


def roc_auc_score(p: np.ndarray, o: np.ndarray) -> float:
    """ROC-AUC of paired probabilities ``p`` and binary occurrences ``o``.

    Mann-Whitney U with average-rank tie handling:
    ``AUC = (R_pos − n1·(n1+1)/2) / (n1·n0)`` where ``R_pos`` is the sum of
    the average ranks of the event pairs. Equals
    ``P(p_event > p_nonevent) + ½·P(p_event == p_nonevent)`` over all
    event×non-event pairs — 1.0 for perfect separation, 0.5 for a constant
    (tie-only) forecast, 0.0 for perfect reversal.

    Raises loudly on invalid input or when only one class is present (AUC is
    undefined then — never silently return 0.5).
    """
    p, o = _validate_paired(p, o)
    n1, n0 = _class_counts(o)
    if n1 == 0 or n0 == 0:
        raise ValueError(
            f"AUC undefined with a single observed class (n_events={n1}, n_nonevents={n0}) — loud stop"
        )
    ranks = _average_ranks(p)
    r_pos = float(ranks[o == 1.0].sum())
    return (r_pos - n1 * (n1 + 1) / 2.0) / (n1 * n0)


def roc_curve(p: np.ndarray, o: np.ndarray) -> dict[str, np.ndarray]:
    """ROC curve points (FPR, TPR) at the distinct forecast values.

    Thresholds are the sorted unique probabilities (descending); a pair is
    classified "event" when ``p >= threshold``. The curve starts at
    (0, 0) (threshold above all forecasts) and ends at (1, 1) (threshold at
    the lowest forecast). Tied forecasts share one threshold — the curve is
    the tie-aware step function whose trapezoidal area equals
    :func:`roc_auc_score`.
    """
    p, o = _validate_paired(p, o)
    n1, n0 = _class_counts(o)
    if n1 == 0 or n0 == 0:
        raise ValueError("ROC curve undefined with a single observed class (loud)")
    thr = np.unique(p)[::-1]  # descending distinct forecast values
    tpr = np.array([float((o[p >= t] == 1.0).sum()) / n1 for t in thr])
    fpr = np.array([float((o[p >= t] == 0.0).sum()) / n0 for t in thr])
    return {
        "fpr": np.r_[0.0, fpr],
        "tpr": np.r_[0.0, tpr],
        "thresholds": np.r_[np.inf, thr],
    }


# --------------------------------------------------------------------------- #
# Bootstrap uncertainty for AUC                                                 #
# --------------------------------------------------------------------------- #


def auc_bootstrap_ci(
    p: np.ndarray,
    o: np.ndarray,
    *,
    n_boot: int = DEFAULT_N_BOOT,
    seed: int = DEFAULT_SEED,
    group_ids: np.ndarray | None = None,
    block_ids: np.ndarray | None = None,
    min_valid: int = 100,
) -> dict[str, np.ndarray | float | int]:
    """Percentile bootstrap 95% CI for :func:`roc_auc_score`.

    Parameters
    ----------
    p, o:
        Paired 1D arrays (one entry per forecast–observation pair).
    group_ids:
        Optional resampling-unit id per pair (same length as ``p``). When
        given, the bootstrap resamples UNITS with replacement and keeps all
        pairs of a drawn unit together — required when pairs within a unit
        are correlated (e.g. pooled init × lead-day pairs: all lead days of
        one init share valid days). Default: every pair is its own unit
        (iid over pairs).
    block_ids:
        Optional block id per UNIT (length = number of distinct units, in
        sorted-unit order; requires ``group_ids``) — whole blocks of units
        are drawn with replacement (e.g. Monday-aligned calendar weeks of
        inits, T-006/T-007 practice).
    min_valid:
        Minimum number of valid (two-class) bootstrap replicates required;
        below that the CI is refused loudly. Replicates whose resample
        contains only one observed class have no defined AUC and are
        discarded and counted (``n_boot_skipped``) — never silently averaged.

    Returns
    -------
    dict with ``auc`` (point estimate), ``ci_low``/``ci_high`` (percentile
    95% CI over valid replicates), ``n`` (pairs), ``n_events``, ``n_units``,
    ``n_boot_valid``, ``n_boot_skipped``. Deterministic for a fixed ``seed``.
    """
    p, o = _validate_paired(p, o)
    if n_boot < 100:
        raise ValueError(f"n_boot must be >= 100, got {n_boot}")
    n = p.size
    if group_ids is None:
        if block_ids is not None:
            raise ValueError("block_ids require group_ids (blocks are blocks of resampling units)")
        units = None  # iid over individual pairs
        n_units = n
    else:
        pair_unit = np.asarray(group_ids).ravel()
        if pair_unit.shape[0] != n:
            raise ValueError(f"group_ids length {pair_unit.shape[0]} != p length {n}")
        units = np.unique(pair_unit)
        n_units = units.size
        unit_pos = np.searchsorted(units, pair_unit)
        pairs_of_unit = [np.flatnonzero(unit_pos == u) for u in range(n_units)]
        if block_ids is not None:
            block_ids = np.asarray(block_ids).ravel()
            if block_ids.shape[0] != n_units:
                raise ValueError(
                    f"block_ids must have one entry per resampling unit ({n_units}), got {block_ids.shape[0]}"
                )
            n_blocks = np.unique(block_ids).size
            units_of_block = [np.flatnonzero(block_ids == b) for b in range(n_blocks)]

    auc = roc_auc_score(p, o)
    rng = np.random.default_rng(seed)
    boots = np.full(n_boot, np.nan, dtype="float64")
    n_valid = 0
    n_skipped = 0
    pos = 0
    while pos < n_boot:
        m = min(100, n_boot - pos)
        if units is None:
            picks = rng.integers(0, n, size=(m, n))  # iid over pairs
            rows = [row for row in picks]
        elif block_ids is None:
            picks = rng.integers(0, n_units, size=(m, n_units))  # iid over units
            rows = [np.concatenate([pairs_of_unit[u] for u in row]) for row in picks]
        else:
            picks = rng.integers(0, n_blocks, size=(m, n_blocks))  # whole blocks of units
            rows = [
                np.concatenate([pairs_of_unit[u] for b in row for u in units_of_block[b]])
                for row in picks
            ]
        for idx in rows:
            n1, n0 = _class_counts(o[idx])
            if n1 == 0 or n0 == 0:
                n_skipped += 1  # single-class resample: AUC undefined — discarded, counted
            else:
                boots[pos] = roc_auc_score(p[idx], o[idx])
                n_valid += 1
            pos += 1
    if n_valid < min_valid:
        raise ValueError(
            f"only {n_valid} valid (two-class) bootstrap replicates out of {n_boot} "
            f"(< min_valid={min_valid}) — the sample is too small for an AUC CI (loud stop; "
            f"n={n}, n_events={int((o == 1.0).sum())})"
        )
    valid = boots[~np.isnan(boots)]
    ci_lo, ci_hi = np.percentile(valid, _CI_PERCENTILES)
    return {
        "auc": float(auc),
        "ci_low": float(ci_lo),
        "ci_high": float(ci_hi),
        "n": int(n),
        "n_events": int((o == 1.0).sum()),
        "n_units": int(n_units),
        "n_boot_valid": int(n_valid),
        "n_boot_skipped": int(n_skipped),
    }


# --------------------------------------------------------------------------- #
# Murphy decomposition of the Brier score                                       #
# --------------------------------------------------------------------------- #


def murphy_decomposition(
    p: np.ndarray,
    o: np.ndarray,
    *,
    identity_tol: float = 1e-12,
) -> dict[str, float | int]:
    """Exact Murphy decomposition ``BS = Reliability − Resolution + Uncertainty``.

    The decomposition groups the pairs by their DISTINCT forecast values
    (for 50-member fractions: at most 51 groups) — the exact (unbinned)
    form, so the identity holds to float precision and is VERIFIED on every
    call (raises loudly on violation, L-006 rule):

    - ``UNC = ō·(1−ō)`` — uncertainty, base rate only (the score of the
      climatological constant forecast ``p ≡ ō``),
    - ``REL = Σ_k (n_k/N)·(p_k − ō_k)²`` — reliability (calibration),
    - ``RES = Σ_k (n_k/N)·(ō_k − ō)²`` — resolution (discrimination-like:
      how far the observed frequencies of the forecast groups are from the
      base rate),

    with ``k`` indexing the distinct forecast values, ``n_k`` the group
    counts, ``p_k`` the forecast value, ``ō_k`` the observed frequency
    within group ``k`` and ``ō`` the overall base rate.

    A strictly monotone recalibration of ``p`` leaves the groups (and hence
    RES and UNC) unchanged and moves only REL — and therefore BS — while
    :func:`roc_auc_score` stays exactly invariant. That asymmetry is the
    T-009 demonstration case (pinned in ``tests/test_t009_roc_auc.py``).

    Returns dict with ``bs``, ``rel``, ``res``, ``unc``, ``base_rate``,
    ``n``, ``n_groups`` and ``identity_residual``
    (``bs − (rel − res + unc)``, always ~0; the function raises when
    ``|residual| > identity_tol``).
    """
    p, o = _validate_paired(p, o)
    n = p.size
    values, inverse, counts = np.unique(p, return_inverse=True, return_counts=True)
    obs_sum = np.zeros(values.size, dtype="float64")
    np.add.at(obs_sum, inverse, o)
    obs_freq = obs_sum / counts  # ō_k per distinct forecast value
    base_rate = float(o.mean())
    w = counts / n  # n_k / N
    rel = float((w * (values - obs_freq) ** 2).sum())
    res = float((w * (obs_freq - base_rate) ** 2).sum())
    unc = base_rate * (1.0 - base_rate)
    bs = float(np.mean((p - o) ** 2))
    residual = bs - (rel - res + unc)
    if not np.isfinite(residual) or abs(residual) > identity_tol:
        raise ValueError(
            f"Murphy identity violated: BS={bs!r} vs REL−RES+UNC={rel - res + unc!r} "
            f"(residual {residual:.3e} > tol {identity_tol:.3e}) — loud stop (L-006)"
        )
    return {
        "bs": bs,
        "rel": rel,
        "res": res,
        "unc": float(unc),
        "base_rate": base_rate,
        "n": int(n),
        "n_groups": int(values.size),
        "identity_residual": float(residual),
    }


# --------------------------------------------------------------------------- #
# Base-rate probe: measured base-rate dependence of AUC vs BS                   #
# --------------------------------------------------------------------------- #


def base_rate_subsampling_probe(
    p: np.ndarray,
    o: np.ndarray,
    *,
    event_fractions: tuple[float, ...] = (1.0, 0.5, 0.25),
    n_replicates: int = 25,
    seed: int = DEFAULT_SEED,
) -> dict[float, dict[str, float | int]]:
    """Labeled synthetic probe: MEASURED base-rate dependence of AUC vs BS.

    Keeps ALL non-event pairs and thins the event pairs to the given
    fractions (seeded subsampling without replacement, ``n_replicates``
    replicates per fraction; fraction 1.0 = the full sample). Returns
    ``{fraction: {base_rate, auc_mean, auc_std, bs_mean, bs_std, unc_mean,
    n_events, n_pairs}}`` — means/stds over the replicates.

    What it shows (T-009 follow-up): AUC is ~base-rate-invariant (thinning
    events does not systematically change the ranking quality), while BS
    follows UNC = ō·(1−ō) — raw BS is base-rate-dominated (measured), AUC is
    base-rate-independent (by construction AND measured here). The
    subsampling is a synthetic transformation of stored pairs, not new
    forecasts; callers must label it as such. Deterministic for a fixed
    ``seed``. Raises loudly on invalid fractions or single-class input.
    """
    p, o = _validate_paired(p, o)
    for f in event_fractions:
        if not (0.0 < f <= 1.0):
            raise ValueError(f"event_fractions must be in (0, 1], got {f} (loud)")
    if n_replicates < 1:
        raise ValueError(f"n_replicates must be >= 1, got {n_replicates}")
    events = np.flatnonzero(o == 1.0)
    nonevents = np.flatnonzero(o == 0.0)
    if events.size == 0 or nonevents.size == 0:
        raise ValueError("probe needs both observed classes present (loud)")
    rng = np.random.default_rng(seed)
    out: dict[float, dict[str, float | int]] = {}
    for f in event_fractions:
        if f == 1.0:
            idx_list = [np.arange(p.size)]
            k = int(events.size)
        else:
            k = min(events.size, max(2, int(round(events.size * f))))
            idx_list = [
                np.concatenate([nonevents, rng.choice(events, size=k, replace=False)])
                for _ in range(n_replicates)
            ]
        aucs, bss, uncs, brs = [], [], [], []
        for idx in idx_list:
            aucs.append(roc_auc_score(p[idx], o[idx]))
            m = murphy_decomposition(p[idx], o[idx])
            bss.append(m["bs"])
            uncs.append(m["unc"])
            brs.append(m["base_rate"])
        out[float(f)] = {
            "base_rate": float(np.mean(brs)),
            "auc_mean": float(np.mean(aucs)),
            "auc_std": float(np.std(aucs)),
            "bs_mean": float(np.mean(bss)),
            "bs_std": float(np.std(bss)),
            "unc_mean": float(np.mean(uncs)),
            "n_events": int(k),
            "n_pairs": int(idx_list[0].size),
        }
    return out


# --------------------------------------------------------------------------- #
# Divergence demonstration: monotone recalibration                              #
# --------------------------------------------------------------------------- #


def monotone_recalibration_comparison(
    p: np.ndarray,
    o: np.ndarray,
    transforms: dict[str, Callable[[np.ndarray], np.ndarray]],
) -> dict[str, dict[str, float | int]]:
    """Labeled synthetic demonstration: AUC vs BS under recalibration.

    Applies each named transformation to the SAME stored probabilities and
    tabulates AUC, BS and the Murphy components per variant. For strictly
    monotone transforms the function VERIFIES loudly that AUC, RES and UNC
    are invariant and reports how REL and BS move — the concrete case where
    the two metrics tell different stories (T-009 deliverable 3). The
    transforms are synthetic demonstrations on stored probabilities, not new
    forecasts; callers must label them as such.

    Returns ``{name: {auc, bs, rel, res, unc, base_rate, n}}`` including the
    untransformed ``"identity"`` baseline (prepended automatically).
    """
    p, o = _validate_paired(p, o)
    out: dict[str, dict[str, float | int]] = {}
    base = murphy_decomposition(p, o)
    out["identity"] = {
        "auc": roc_auc_score(p, o),
        "bs": base["bs"],
        "rel": base["rel"],
        "res": base["res"],
        "unc": base["unc"],
        "base_rate": base["base_rate"],
        "n": base["n"],
    }
    for name, func in transforms.items():
        if name == "identity":
            raise ValueError("transform name 'identity' is reserved for the untransformed baseline")
        p2 = np.asarray(func(p), dtype="float64").ravel()
        if p2.shape != p.shape:
            raise ValueError(f"transform {name!r} changed the shape {p.shape} -> {p2.shape} (loud)")
        m = murphy_decomposition(p2, o)
        auc2 = roc_auc_score(p2, o)
        # strictly monotone transforms must preserve the ranking exactly:
        # verify invariance loudly instead of assuming it. Strict monotonicity
        # ON THE DATA means: the transform maps the distinct values of p to
        # strictly increasing distinct values (no ties created or merged).
        up = np.unique(p)
        mapped = np.asarray(func(up), dtype="float64").ravel()
        strictly_monotone = bool(
            mapped.shape == up.shape
            and np.unique(p2).size == up.size
            and np.all(np.diff(mapped) > 0)
        )
        if strictly_monotone:
            if abs(auc2 - out["identity"]["auc"]) > 1e-12:
                raise ValueError(
                    f"transform {name!r} claims strict monotonicity but AUC changed "
                    f"({out['identity']['auc']!r} -> {auc2!r}) — loud stop"
                )
            if abs(m["res"] - base["res"]) > 1e-12 or abs(m["unc"] - base["unc"]) > 1e-12:
                raise ValueError(
                    f"transform {name!r}: RES/UNC must be invariant under a strictly monotone "
                    f"recalibration (RES {base['res']!r} -> {m['res']!r}, UNC {base['unc']!r} -> {m['unc']!r}) — loud stop"
                )
        out[name] = {
            "auc": float(auc2),
            "bs": m["bs"],
            "rel": m["rel"],
            "res": m["res"],
            "unc": m["unc"],
            "base_rate": m["base_rate"],
            "n": m["n"],
        }
    return out
