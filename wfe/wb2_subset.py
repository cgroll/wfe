"""WB2 remote subset builders for the T-007 Germany-box downloads.

Shared helpers for the T-007 download stages (protocol probe + main
download): anonymous remote opens, metadata readers, exact timestamp
position lookup, **L-001-safe positional box slicing** on de-noised
coordinates, canonical local-store layout, and aligned Zarr writes.

Why positional slicing (L-001, measured 2026-12-24): the WB2 ``ifs_ens`` and
``era5`` stores carry ~1e-14 float noise on latitude/longitude (e.g.
latitude ``47.99999999999999`` instead of ``48.0``, longitude
``14.999999999999998`` instead of ``15.0``; the ``ifs_extended_range``
float32 store is clean). A label slice ``sel(latitude=slice(48.0, 55.5))``
would **silently drop the noisy edge rows** — the T-005 native box bounds are
exact grid points, so the selection must be positional on de-noised
coordinates (:func:`box_positions`), never a raw label slice.

Canonical local layout (both member stores and ERA5):
- member stores: dims ``(time, number, prediction_timedelta, latitude,
  longitude)`` — the remote Ext store has latitude/longitude SWAPPED vs
  ifs_ens (L-004 finding); the canonical order removes that difference;
- ERA5: dims ``(time, latitude, longitude)``;
- de-noised float64 lat/lon (rounded to 9 decimals), exact T-005 native box
  (6 lat x 9 lon, 48-55.5 N / 3-15 E) asserted loudly;
- ``latitude_weights`` attached: cell-area weights computed on the FULL grid
  and sliced to the box (:func:`wfe.member_brier.full_grid_weights_sliced`,
  L-006 rule);
- units ``K`` asserted on the data variable.

All functions are loud: missing timestamps/box values, wrong selection sizes
or coordinate mismatches raise instead of silently dropping data.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import xarray as xr

from wfe.germany_mean import denoise_spatial_coordinates
from wfe.member_brier import full_grid_weights_sliced

# T-005 native domain (the p10 climatology domain — hard requirement T-007):
# WB2 1.5 deg box 48-55.5 N, 3-15 E = 6 lat x 9 lon.
BOX_LAT = (48.0, 55.5)
BOX_LON = (3.0, 15.0)
EXPECTED_BOX_LATS = np.array([48.0, 49.5, 51.0, 52.5, 54.0, 55.5])
EXPECTED_BOX_LONS = np.array([3.0, 4.5, 6.0, 7.5, 9.0, 10.5, 12.0, 13.5, 15.0])
BOX_DESCRIPTION = f"T-005 native domain lat {BOX_LAT} lon {BOX_LON} (6x9, WB2 1.5 deg grid)"

ROUND_DECIMALS = 9


# --------------------------------------------------------------------------- #
# Remote helpers (metadata / coordinates only unless downloading)              #
# --------------------------------------------------------------------------- #


def open_remote(url: str) -> xr.Dataset:
    """Open a remote Zarr store anonymously (read-only)."""
    import gcsfs

    fs = gcsfs.GCSFileSystem(token="anon")
    ds = xr.open_zarr(fs.get_mapper(url), consolidated=True)
    ds.attrs["wfe_source"] = url
    return ds


def remote_zarray(fs: Any, url: str, variable: str) -> dict:
    """The .zarray metadata of one remote variable (chunk geometry)."""
    return json.loads(fs.cat(f"{url.rstrip('/')}/{variable}/.zarray"))


def remote_zattrs(fs: Any, url: str, variable: str) -> dict:
    """The .zattrs metadata of one remote variable (dimension names/order)."""
    return json.loads(fs.cat(f"{url.rstrip('/')}/{variable}/.zattrs"))


def time_positions(ds: xr.Dataset, targets: Iterable[str], *, label: str) -> np.ndarray:
    """Positional indices of exact timestamps in ``ds.time`` (loud on miss)."""
    times = ds.time.values.astype("datetime64[ns]")
    out = []
    for t in targets:
        target = np.datetime64(t, "ns")
        i = int(np.searchsorted(times, target))
        if i >= times.size or times[i] != target:
            raise ValueError(f"{label}: {t} not exactly present in the time coordinate (nearest index {i})")
        out.append(i)
    return np.asarray(out, dtype=np.int64)


# --------------------------------------------------------------------------- #
# L-001-safe positional box slicing                                            #
# --------------------------------------------------------------------------- #


def box_positions(full_coord: Iterable[float], expected: Iterable[float], *, label: str, coord_name: str) -> np.ndarray:
    """Positional indices of the expected box values in a full grid coordinate.

    The coordinate is de-noised (rounded to :data:`ROUND_DECIMALS`) FIRST,
    then matched exactly — a label slice on the raw noisy coordinate would
    silently drop edge points (L-001; measured on the WB2 ENS/ERA5 stores).
    Raises loudly on any miss or duplicate.
    """
    clean = np.round(np.asarray(list(full_coord), dtype="float64"), ROUND_DECIMALS)
    exp = np.round(np.asarray(list(expected), dtype="float64"), ROUND_DECIMALS)
    pos = np.searchsorted(clean, exp)
    pos = np.clip(pos, 0, clean.size - 1)
    if not np.array_equal(clean[pos], exp):
        bad = exp[clean[pos] != exp][:5]
        raise ValueError(f"{label}: box {coord_name} values {bad} not exactly present in the de-noised full grid (loud)")
    if np.unique(pos).size != pos.size:
        raise ValueError(f"{label}: duplicate {coord_name} positions {pos} (loud)")
    return pos


# --------------------------------------------------------------------------- #
# Canonical subset builders (lazy; data is only read at write time)            #
# --------------------------------------------------------------------------- #


def _finish_subset(sub: xr.Dataset, ds: xr.Dataset, variable: str, *, label: str) -> xr.Dataset:
    """De-noise, assert the exact T-005 box, attach full-grid-sliced weights, set attrs."""
    if sub.sizes["latitude"] != EXPECTED_BOX_LATS.size or sub.sizes["longitude"] != EXPECTED_BOX_LONS.size:
        raise ValueError(f"{label}: box selection is {dict(sub.sizes)} — expected 6 lat x 9 lon (loud)")
    sub = denoise_spatial_coordinates(sub)
    if not np.array_equal(sub.latitude.values, EXPECTED_BOX_LATS) or not np.array_equal(
        sub.longitude.values, EXPECTED_BOX_LONS
    ):
        raise ValueError(f"{label}: box coordinates {sub.latitude.values} / {sub.longitude.values} != T-005 native box (loud)")
    full_lat = np.round(ds.latitude.values.astype("float64"), ROUND_DECIMALS)
    w = full_grid_weights_sliced(full_lat, sub.latitude.values)
    sub = sub.assign(latitude_weights=("latitude", w))
    sub[variable].attrs = dict(ds[variable].attrs)
    sub[variable].attrs["units"] = "K"
    sub.attrs["wfe_source"] = str(ds.attrs.get("wfe_source", label))
    sub.attrs["box"] = BOX_DESCRIPTION
    return sub


def canonical_member_subset(ds: xr.Dataset, time_indices: np.ndarray, variable: str, *, label: str) -> xr.Dataset:
    """Box subset of a member store in canonical dim order
    ``(time, number, prediction_timedelta, latitude, longitude)`` (the remote
    Ext store has latitude/longitude swapped vs ifs_ens — L-004), with
    positional box slicing (L-001) and full-grid-sliced weights (L-006)."""
    sub = ds[[variable]].isel(time=[int(i) for i in time_indices])
    lat_pos = box_positions(ds.latitude.values, EXPECTED_BOX_LATS, label=label, coord_name="latitude")
    lon_pos = box_positions(ds.longitude.values, EXPECTED_BOX_LONS, label=label, coord_name="longitude")
    sub = sub.isel(latitude=lat_pos, longitude=lon_pos)
    sub = sub.transpose("time", "number", "prediction_timedelta", "latitude", "longitude")
    return _finish_subset(sub, ds, variable, label=label)


def canonical_era5_subset(ds: xr.Dataset, step_start: int, step_end: int, variable: str, *, label: str) -> xr.Dataset:
    """Box subset of the ERA5 store in canonical dim order
    ``(time, latitude, longitude)``, positional box slicing (L-001),
    full-grid-sliced weights (L-006)."""
    sub = ds[[variable]].isel(time=slice(int(step_start), int(step_end) + 1))
    lat_pos = box_positions(ds.latitude.values, EXPECTED_BOX_LATS, label=label, coord_name="latitude")
    lon_pos = box_positions(ds.longitude.values, EXPECTED_BOX_LONS, label=label, coord_name="longitude")
    sub = sub.isel(latitude=lat_pos, longitude=lon_pos)
    sub = sub.transpose("time", "latitude", "longitude")
    return _finish_subset(sub, ds, variable, label=label)


# --------------------------------------------------------------------------- #
# Local store writing                                                          #
# --------------------------------------------------------------------------- #


def write_store(sub: xr.Dataset, staging: Path, workers: int, chunks: dict[str, int]) -> None:
    """Write the subset store with dask chunks aligned to the zarr encoding.

    The encoding chunks are derived from the Dask chunking of EVERY variable
    (including 2D coordinates such as the Ext ``valid_time``) — the inherited
    remote encoding (e.g. ``valid_time`` chunks (365, 46)) would otherwise
    overlap the local Dask chunks and xarray refuses the write loudly.
    """
    import dask

    sub = sub.chunk(chunks)
    encoding: dict[str, dict] = {}
    for name in sub.variables:
        var = sub[name]
        if var.dims:
            encoding[name] = {"chunks": tuple(int(sub.chunksizes[d][0]) for d in var.dims)}
    with dask.config.set(scheduler="threads", num_workers=workers):
        sub.to_zarr(staging, mode="w", consolidated=True, encoding=encoding)


def local_size_bytes(path: Path) -> int:
    """Total size of all files under ``path`` (file or directory store)."""
    path = Path(path)
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def replace_with_staging(staging: Path, final: Path) -> None:
    """Move a completed staging path into place, restoring the previous copy on failure."""
    final.parent.mkdir(parents=True, exist_ok=True)
    backup = final.parent / (final.name + ".previous")
    if backup.exists():
        shutil.rmtree(backup) if backup.is_dir() else backup.unlink()
    had_previous = final.exists()
    if had_previous:
        final.rename(backup)
    try:
        staging.rename(final)
    except OSError:
        if had_previous and backup.exists() and not final.exists():
            backup.rename(final)
        raise
    if backup.exists():
        shutil.rmtree(backup) if backup.is_dir() else backup.unlink()
