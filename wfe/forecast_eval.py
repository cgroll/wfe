"""Paired forecast-comparison helpers (ticket T-006: IFS ENS vs IFS Extended Range).

Conventions pinned here (and by ``tests/test_forecast_eval.py``):

- **Lead day numbering.** Lead day ``L`` (1-based) is the L-th 24 h period
  after the initialization: the window ``(init + 24*(L-1) h, init + 24*L h]``,
  which for a 00 UTC init is exactly the UTC calendar day ``init + (L-1)``.
  This matches the local holdings' native labeling: the IFS Extended Range
  files store their t2m as the S2S daily-mean product "mean over the 24 h
  ending at ``lead_hours_t2m``" with ``lead_hours_t2m = 24*L`` (verified
  empirically against ERA5 in the T-006 grid checks: valid day = init + L - 1
  gives the clear RMSE minimum vs the +/-1 day alternatives), and the IFS ENS
  files cover leads 0..360 h in 3 h steps, i.e. lead days 1..15 completely
  (lead day 15 needs the synoptic steps 336/342/348/354 h; lead day 16 would
  need 366 h, which does not exist).
- **Daily mean of an instantaneous sub-daily series.** The mean of the four
  synoptic steps {00, 06, 12, 18} UTC of the valid day (the T-005
  ``daily_means`` convention, applied on the lead axis). An 8-step variant
  (all 3-hourly steps {00, 03, ..., 21} UTC) is provided as a sensitivity for
  the temporal-sampling residual vs the Ext native daily-mean product.
- **Paired RMSE comparison.** Both models are evaluated on IDENTICAL
  (init, valid-day) samples; the difference Ext - ENS is quantified per lead
  day with a paired bootstrap over inits (iid and calendar-month block
  variants — consecutive inits overlap in valid time, so the iid bootstrap is
  optimistic at long leads and the block variant is reported alongside).

All functions are loud: missing leads, non-finite values or empty samples
raise instead of silently dropping data (L-001/L-005 culture).
"""

from __future__ import annotations

from typing import Iterable, Sequence

import numpy as np

# Synoptic steps of a UTC day (T-005 daily_means convention) and the full
# 3-hourly step set of the local IFS ENS holding.
SYNOPTIC_STEPS_H: tuple[int, ...] = (0, 6, 12, 18)
THREE_HOURLY_STEPS_H: tuple[int, ...] = tuple(range(0, 24, 3))

DEFAULT_N_BOOT = 5000
DEFAULT_SEED = 20261224
_CI_PERCENTILES = (2.5, 97.5)


# --------------------------------------------------------------------------- #
# Lead-day <-> valid-day / lead-hour conventions                                #
# --------------------------------------------------------------------------- #


def valid_day_for_lead_day(init_date, lead_day: int) -> np.datetime64:
    """UTC calendar day of lead day ``L``: ``init + (L-1)`` days (00 UTC inits).

    Lead day 1 is the init day itself (the first 24 h after a 00 UTC init);
    the Ext file lead ``24*L`` h is the 24 h mean ending at ``init + 24*L`` h,
    i.e. the mean of this UTC day.
    """
    if int(lead_day) < 1:
        raise ValueError(f"lead_day must be >= 1, got {lead_day}")
    init = np.datetime64(init_date, "D")
    return init + np.timedelta64(int(lead_day) - 1, "D")


def step_lead_hours(lead_day: int, steps: Sequence[int] = SYNOPTIC_STEPS_H) -> list[int]:
    """Lead hours (since init) of the given UTC-day steps for lead day ``L``.

    For lead day ``L`` the valid UTC day is ``init + (L-1)``, so a step of
    ``s`` hours UTC falls at lead ``24*(L-1) + s`` hours.
    """
    if int(lead_day) < 1:
        raise ValueError(f"lead_day must be >= 1, got {lead_day}")
    return [24 * (int(lead_day) - 1) + int(s) for s in steps]


def month_block_ids(init_dates: Iterable) -> np.ndarray:
    """Calendar-month block id per init date (for the block bootstrap).

    Consecutive inits share valid times (a day-10 forecast of Monday's init
    verifies on the same day as day-7 of Thursday's init), so inits are
    serially correlated; resampling whole calendar months preserves that
    correlation structure approximately.
    """
    t = np.asarray(list(init_dates)).astype("datetime64[D]")
    months = t.astype("datetime64[M]")
    uniq, inverse = np.unique(months, return_inverse=True)
    return inverse.astype(np.int64)


# --------------------------------------------------------------------------- #
# Lead-day aggregation of forecast series                                       #
# --------------------------------------------------------------------------- #


def lead_day_means_from_instantaneous(
    values: Iterable[float],
    lead_hours: Iterable[int],
    lead_days: Iterable[int],
    *,
    steps: Sequence[int] = SYNOPTIC_STEPS_H,
) -> np.ndarray:
    """Daily means per lead day from an instantaneous sub-daily 1D series.

    ``values``/``lead_hours`` describe one init's series (e.g. the Germany-mean
    of the IFS ENS t2m at 3-hourly leads). For each lead day ``L`` the mean of
    the values at ``step_lead_hours(L, steps)`` is returned. Raises loudly on
    a missing lead hour or a non-finite value — no silent partial days.
    """
    v = np.asarray(list(values), dtype="float64")
    lh = np.asarray(list(lead_hours), dtype="int64")
    if v.shape != lh.shape:
        raise ValueError(f"values and lead_hours shapes differ: {v.shape} vs {lh.shape}")
    if not np.isfinite(v).all():
        raise ValueError(f"series contains {int((~np.isfinite(v)).sum())} NaN/inf values — loud stop")
    index = {int(h): i for i, h in enumerate(lh)}
    if len(index) != lh.size:
        raise ValueError("lead_hours contains duplicates")
    days = [int(d) for d in lead_days]
    out = np.full(len(days), np.nan, dtype="float64")
    for j, d in enumerate(days):
        needed = step_lead_hours(d, steps)
        missing = [h for h in needed if h not in index]
        if missing:
            raise ValueError(
                f"lead day {d} needs lead hours {needed} but {missing} are missing from the series "
                f"(available {int(lh.min())}..{int(lh.max())}) — loud stop"
            )
        out[j] = float(np.mean([v[index[h]] for h in needed]))
    return out


def lead_day_values_from_daily(
    values: Iterable[float],
    lead_hours: Iterable[int],
    lead_days: Iterable[int],
) -> np.ndarray:
    """Values per lead day from a native daily-mean series (Ext t2m product).

    The Ext holding stores the 24 h mean ending at ``lead_hours = 24*L`` for
    lead day ``L``; this selects exactly those entries. Raises loudly on a
    missing lead or non-finite value.
    """
    v = np.asarray(list(values), dtype="float64")
    lh = np.asarray(list(lead_hours), dtype="int64")
    if v.shape != lh.shape:
        raise ValueError(f"values and lead_hours shapes differ: {v.shape} vs {lh.shape}")
    if not np.isfinite(v).all():
        raise ValueError(f"series contains {int((~np.isfinite(v)).sum())} NaN/inf values — loud stop")
    index = {int(h): i for i, h in enumerate(lh)}
    if len(index) != lh.size:
        raise ValueError("lead_hours contains duplicates")
    days = [int(d) for d in lead_days]
    out = np.full(len(days), np.nan, dtype="float64")
    for j, d in enumerate(days):
        h = 24 * d
        if h not in index:
            raise ValueError(
                f"lead day {d} needs lead hour {h} but it is missing from the series "
                f"(available {int(lh.min())}..{int(lh.max())}) — loud stop"
            )
        out[j] = v[index[h]]
    return out


# --------------------------------------------------------------------------- #
# Paired RMSE per lead day + uncertainty                                        #
# --------------------------------------------------------------------------- #


def rmse_per_lead(sq_err: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """RMSE per lead day (column) of a (n_init, n_lead) squared-error matrix.

    NaN entries are excluded per column; a column with no finite sample
    returns NaN with n=0 (the caller reports it — no silent dropping).
    """
    sq = np.asarray(sq_err, dtype="float64")
    if sq.ndim != 2:
        raise ValueError(f"expected a 2D (n_init, n_lead) matrix, got shape {sq.shape}")
    finite = np.isfinite(sq)
    n = finite.sum(axis=0).astype(np.int64)
    with np.errstate(invalid="ignore"):
        mean = np.where(n > 0, np.nansum(np.where(finite, sq, 0.0), axis=0) / np.maximum(n, 1), np.nan)
    return np.sqrt(mean), n


def _bootstrap_rmse_diff_1d(
    a: np.ndarray,
    b: np.ndarray,
    rng: np.random.Generator,
    n_boot: int,
    block_ids: np.ndarray | None,
    chunk: int = 500,
) -> np.ndarray:
    """Bootstrap replicates of (RMSE_b - RMSE_a) for one lead day.

    ``a``/``b`` are the finite squared errors of the two models on the same
    rows. iid: rows resampled with replacement. block: whole blocks resampled
    with replacement — computed exactly from per-block sums/counts (the mean
    over concatenated sampled rows = total sum / total count), which keeps the
    block variant fully vectorized.
    """
    n = a.size
    out = np.empty(n_boot, dtype="float64")
    pos = 0
    if block_ids is None:
        while pos < n_boot:
            m = min(chunk, n_boot - pos)
            idx = rng.integers(0, n, size=(m, n))
            out[pos : pos + m] = np.sqrt(b[idx].mean(axis=1)) - np.sqrt(a[idx].mean(axis=1))
            pos += m
    else:
        blocks = np.asarray(block_ids)
        uniq, inverse = np.unique(blocks, return_inverse=True)
        sum_a = np.zeros(uniq.size)
        sum_b = np.zeros(uniq.size)
        cnt = np.zeros(uniq.size)
        np.add.at(sum_a, inverse, a)
        np.add.at(sum_b, inverse, b)
        np.add.at(cnt, inverse, 1.0)
        while pos < n_boot:
            m = min(chunk, n_boot - pos)
            pick = rng.integers(0, uniq.size, size=(m, uniq.size))
            cnt_s = cnt[pick].sum(axis=1)
            out[pos : pos + m] = np.sqrt(sum_b[pick].sum(axis=1) / cnt_s) - np.sqrt(
                sum_a[pick].sum(axis=1) / cnt_s
            )
            pos += m
    return out


def paired_rmse_diff_with_ci(
    sq_a: np.ndarray,
    sq_b: np.ndarray,
    *,
    n_boot: int = DEFAULT_N_BOOT,
    seed: int = DEFAULT_SEED,
    block_ids: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """Paired RMSE comparison per lead day: RMSE_a, RMSE_b, diff (b - a) + CI.

    Both inputs are (n_init, n_lead) squared-error matrices on IDENTICAL
    samples (same inits, same valid times — paired). Per lead day the
    bootstrap resamples inits (rows) with replacement — iid, or whole
    ``block_ids`` blocks when given — and recomputes both RMSEs and their
    difference; the returned interval is the percentile 95% CI of the
    difference distribution. Columns where either side has fewer than 2
    finite paired samples return NaN. Deterministic for a fixed ``seed``.
    """
    a = np.asarray(sq_a, dtype="float64")
    b = np.asarray(sq_b, dtype="float64")
    if a.shape != b.shape or a.ndim != 2:
        raise ValueError(f"sq_a/sq_b must be equally shaped 2D matrices, got {a.shape} vs {b.shape}")
    if n_boot < 100:
        raise ValueError(f"n_boot must be >= 100 for percentile intervals, got {n_boot}")
    if block_ids is not None and np.asarray(block_ids).shape[0] != a.shape[0]:
        raise ValueError("block_ids must have one entry per row (init) of sq_a/sq_b")
    n_lead = a.shape[1]
    rmse_a, n_a = rmse_per_lead(a)
    rmse_b, n_b = rmse_per_lead(b)
    diff = rmse_b - rmse_a
    ci_lo = np.full(n_lead, np.nan)
    ci_hi = np.full(n_lead, np.nan)
    rng = np.random.default_rng(seed)
    for j in range(n_lead):
        ok = np.isfinite(a[:, j]) & np.isfinite(b[:, j])
        if int(ok.sum()) < 2:
            continue
        boots = _bootstrap_rmse_diff_1d(
            a[ok, j], b[ok, j], rng, n_boot, None if block_ids is None else np.asarray(block_ids)[ok]
        )
        ci_lo[j], ci_hi[j] = np.percentile(boots, _CI_PERCENTILES)
    return {
        "rmse_a": rmse_a,
        "rmse_b": rmse_b,
        "diff": diff,
        "ci_low": ci_lo,
        "ci_high": ci_hi,
        "n": np.minimum(n_a, n_b),
    }
