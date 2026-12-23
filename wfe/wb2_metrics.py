"""WB2-compatible metric computation (ticket T-003).

Replicates the exact averaging semantics Google WeatherBench 2 uses for its
published benchmark results, so our curves are comparable with
``gs://weatherbench2/benchmark_results/*.nc``:

- **Spatial average** (``weatherbench2/metrics.py`` ``_spatial_average``):
  latitude weights from :func:`wfe.regions.latitude_weights`, region applied
  to data + weights, points with zero weight set to 0
  (``dataset.where(weights > 0, 0)``), then
  ``dataset.weighted(weights).mean(['latitude', 'longitude'])`` — i.e.
  sum(w * x) / sum(w) over the selected points.
- **MSE** (``metrics.MSE``): spatial average of ``(forecast - truth) ** 2``
  per init-time chunk, then the mean over init times
  (``Metric.compute``: ``.mean('init_time')``).
- **RMSE of the published files**: verified numerically on
  ``ens_mean_vs_era5_240x121_2022.nc`` that ``rmse.* == sqrt(mse.*)`` exactly
  (max abs difference 0.0 over all regions/leads/variables) — i.e. the square
  root is taken AFTER the time averaging, not before
  (``RMSESqrtBeforeTimeAvg`` was NOT used for the published ``rmse.*``).

 :class:`RegionAverager` precomputes a region's selection + weights once and
averages many error fields with plain numpy — mathematically identical to the
xarray path (pinned by tests/test_wb2_metrics.py), but fast enough to stream
730 init times x 34 regions. Grid safety is NOT handled here: evaluation
stages must run ``wfe.data_access.assert_grid`` BEFORE any metric (L-001).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np
import xarray as xr

from wfe.regions import Region, latitude_weights

# --------------------------------------------------------------------------- #
# Reference implementation (xarray, verbatim WB2 semantics)                    #
# --------------------------------------------------------------------------- #


def spatial_average(
    data: xr.DataArray,
    weights: xr.DataArray,
    region: Region | None = None,
    skipna: bool = False,
) -> xr.DataArray:
    """WB2 ``_spatial_average``: region selection + weighted mean over lat/lon."""
    if region is not None:
        data, weights = region.apply(data, weights)
        # ignore NaN/Inf values in regions with zero weight (WB2 comment)
        data = data.where(weights > 0, 0)
    return data.weighted(weights).mean(["latitude", "longitude"], skipna=skipna)


def mse_chunk(
    forecast: xr.DataArray,
    truth: xr.DataArray,
    weights: xr.DataArray,
    region: Region | None = None,
    skipna: bool = False,
) -> xr.DataArray:
    """WB2 ``MSE.compute_chunk``: spatial average of (forecast - truth)**2."""
    return spatial_average((forecast - truth) ** 2, weights, region=region, skipna=skipna)


def rmse_from_mse(mse: xr.DataArray | np.ndarray) -> xr.DataArray | np.ndarray:
    """Published-WB2 RMSE: sqrt AFTER time averaging (verified on the reference file)."""
    return np.sqrt(mse)


# --------------------------------------------------------------------------- #
# Fast path: precomputed region averagers (numpy)                             #
# --------------------------------------------------------------------------- #


@dataclass
class RegionAverager:
    """Precomputed selection + weights of one region for repeated averaging.

    Built once from the grid coordinates; ``average(err2)`` then computes the
    WB2 spatial weighted mean for error fields of shape (..., latitude,
    longitude). Equivalent to :func:`spatial_average` (pinned by tests).

    Contiguous index ranges are stored as slices (numpy basic slicing -> views,
    no copies), which matters when streaming hundreds of init times.
    """

    name: str
    lat_idx: np.ndarray  # indices into the full latitude coordinate, in selection order
    lon_idx: np.ndarray  # indices into the full longitude coordinate, in selection order
    lat_sel: object  # slice (contiguous) or ndarray (fancy) — derived from lat_idx
    lon_sel: object  # slice or ndarray — derived from lon_idx
    weights2d: np.ndarray  # (n_lat_sel, n_lon_sel) float64, incl. land-sea mask if any
    weight_sum: float
    positive_mask: np.ndarray  # weights2d > 0 (zero-weight points are zeroed before averaging)
    all_positive: bool  # True when no zero-weight points (skip the where() copy)

    def average(self, err2: np.ndarray) -> np.ndarray:
        """Weighted mean of ``err2`` (..., lat, lon) over this region -> (...,) float64."""
        sub = err2[..., self.lat_sel, :][..., :, self.lon_sel]
        if not self.all_positive:
            sub = np.where(self.positive_mask, sub, 0.0)
        return np.einsum("...ij,ij->...", sub, self.weights2d) / self.weight_sum


def _sel_from_idx(idx: np.ndarray):
    """slice for contiguous index ranges, else the index array (fancy indexing)."""
    if idx.size and np.array_equal(idx, np.arange(idx[0], idx[0] + idx.size)):
        return slice(int(idx[0]), int(idx[0]) + int(idx.size))
    return idx


def build_region_averager(
    name: str,
    region: Region,
    latitude: Iterable[float],
    longitude: Iterable[float],
) -> RegionAverager:
    """Precompute a :class:`RegionAverager` for ``region`` on the given grid.

    The selection is derived by applying the region to a coordinate-only
    DataArray — i.e. with exactly the xarray label-slice semantics WB2 uses —
    then mapping the selected coordinate values back to integer indices.
    """
    lat = np.asarray(list(latitude), dtype="float64")
    lon = np.asarray(list(longitude), dtype="float64")
    coord_da = xr.DataArray(
        np.zeros((lat.size, lon.size), dtype="float32"),
        dims=("latitude", "longitude"),
        coords={"latitude": lat, "longitude": lon},
    )
    weights = latitude_weights(lat)
    sliced, sliced_w = region.apply(coord_da, weights)

    sel_lat = np.asarray(sliced.latitude.values, dtype="float64")
    sel_lon = np.asarray(sliced.longitude.values, dtype="float64")
    if sel_lat.size == 0 or sel_lon.size == 0:
        raise ValueError(f"region {name!r} selects no grid points")

    # Align the weights to the sliced data's coordinates. xarray's
    # ``data.weighted(w).mean(...)`` inner-joins BOTH numerator and denominator
    # to the data's coordinates (verified empirically 2026-12-23), so a
    # LandRegion applied after a SliceRegion effectively slices the land-sea
    # mask to the box as well. ``.sel`` raises loudly if a data coordinate is
    # missing from the weights (xarray would drop it silently — L-001 rule).
    indexers = {
        d: sliced[d].values for d in ("latitude", "longitude") if d in sliced_w.dims
    }
    if indexers:
        sliced_w = sliced_w.sel(indexers)

    # exact value -> index maps (selection is exact-label, values are copies)
    lat_pos = {v: i for i, v in enumerate(lat)}
    lon_pos = {v: i for i, v in enumerate(lon)}
    try:
        lat_idx = np.array([lat_pos[v] for v in sel_lat], dtype=np.int64)
        lon_idx = np.array([lon_pos[v] for v in sel_lon], dtype=np.int64)
    except KeyError as e:
        raise ValueError(
            f"region {name!r} selected coordinate value {e} not present on the grid "
            "(float-exact alignment, cf. L-001)"
        ) from None

    # weights aligned to (sel_lat, sel_lon) order, broadcast to 2D
    w = sliced_w
    if "longitude" not in w.dims:
        w = w.broadcast_like(sliced)
    w = w.transpose("latitude", "longitude")
    weights2d = np.asarray(w.values, dtype="float64")
    if weights2d.shape != (sel_lat.size, sel_lon.size):
        raise ValueError(
            f"region {name!r}: weight shape {weights2d.shape} != selection "
            f"{(sel_lat.size, sel_lon.size)}"
        )
    weight_sum = float(weights2d.sum())
    if not weight_sum > 0:
        raise ValueError(f"region {name!r}: weight sum is not positive ({weight_sum})")
    return RegionAverager(
        name=name,
        lat_idx=lat_idx,
        lon_idx=lon_idx,
        lat_sel=_sel_from_idx(lat_idx),
        lon_sel=_sel_from_idx(lon_idx),
        weights2d=weights2d,
        weight_sum=weight_sum,
        positive_mask=weights2d > 0,
        all_positive=bool((weights2d > 0).all()),
    )


def build_region_averagers(
    regions: dict[str, Region],
    latitude: Iterable[float],
    longitude: Iterable[float],
) -> dict[str, RegionAverager]:
    """Precompute averagers for all regions (fail loudly on any bad region)."""
    return {
        name: build_region_averager(name, region, latitude, longitude)
        for name, region in regions.items()
    }


# --------------------------------------------------------------------------- #
# Per-init-time streaming evaluation (WB2 by-init pipeline)                    #
# --------------------------------------------------------------------------- #


@dataclass
class PerInitResult:
    """Result of :func:`compute_per_init_spatial_mse`."""

    mse: np.ndarray  # (n_inits, n_leads, n_regions) float64, NaN where truth unavailable
    available: np.ndarray  # (n_inits, n_leads) bool — valid_time present in truth
    init_times: np.ndarray  # (n_inits,) datetime64
    lead_hours: np.ndarray  # (n_leads,) int, hours
    region_names: list[str]


def compute_per_init_spatial_mse(
    forecast: xr.DataArray,
    truth: xr.DataArray,
    averagers: dict[str, RegionAverager],
    *,
    lead_time_dim: str = "prediction_timedelta",
    init_time_dim: str = "time",
    truth_time_dim: str = "time",
    progress_every: int = 50,
) -> PerInitResult:
    """Stream over init times and compute the WB2 spatial MSE per init/lead/region.

    Replicates the WB2 by-init evaluation path: ``valid_time = init + lead``,
    truth selected at the valid times (exact labels), ``(forecast - truth)**2``
    in float32 (WB2 computes on the stores' float32 data), spatial weighted
    mean per region in float64. Init/lead pairs whose valid time is missing
    from the truth are marked in ``available`` and left NaN — **loudly**, never
    silently dropped (L-001 rule); callers must assert completeness for the
    init range they aggregate over.

    ``forecast`` must have dims (init_time, lead, latitude, longitude) with a
    timedelta64 lead coordinate (convert int ``prediction_timedelta`` first
    via ``wfe.data_access.convert_prediction_timedelta``); ``truth`` dims
    (time, latitude, longitude). Dim order is normalized internally.
    """
    fc = forecast.transpose(init_time_dim, lead_time_dim, "latitude", "longitude")
    tr = truth.transpose(truth_time_dim, "latitude", "longitude")

    init_times = fc[init_time_dim].values
    leads_td = fc[lead_time_dim].values.astype("timedelta64[ns]")
    lead_hours = (leads_td / np.timedelta64(1, "h")).astype(np.int64)
    truth_times = tr[truth_time_dim].values

    n_inits, n_leads = init_times.size, leads_td.size
    region_names = list(averagers)
    mse = np.full((n_inits, n_leads, len(region_names)), np.nan, dtype="float64")
    available = np.zeros((n_inits, n_leads), dtype=bool)

    lat = fc.latitude.values
    lon = fc.longitude.values
    for i, init in enumerate(init_times):
        valid_times = init + leads_td
        avail = np.isin(valid_times, truth_times)
        available[i] = avail
        fc_i = fc.isel({init_time_dim: i}).values  # (lead, lat, lon) float32
        err2 = np.full((n_leads, lat.size, lon.size), np.nan, dtype="float32")
        if avail.any():
            tr_i = (
                tr.sel({truth_time_dim: valid_times[avail]})
                .transpose(truth_time_dim, "latitude", "longitude")
                .values
            )  # (n_avail, lat, lon) float32
            err2[avail] = (fc_i[avail] - tr_i) ** 2
        for r, name in enumerate(region_names):
            mse[i, :, r] = averagers[name].average(err2)
        if progress_every and (i + 1) % progress_every == 0:
            print(f"  ... {i + 1}/{n_inits} init times processed", flush=True)

    return PerInitResult(
        mse=mse,
        available=available,
        init_times=init_times,
        lead_hours=lead_hours,
        region_names=region_names,
    )
