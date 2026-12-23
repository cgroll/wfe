"""EXP-003 step 02: identify the 5 non-public WB2 region boxes from the reference curves.

With the init-time range fixed by step 01, computes the per-gridpoint MSE map
(mean over the selected inits of (ens-mean forecast - ERA5)^2 per lead and
grid point, float32 errors accumulated in float64 — same arithmetic as WB2),
then:

1. verifies the publicly documented boxes against the reference (validates
   the whole chain: map + latitude weights + region semantics + init range),
2. exhaustively searches lat/lon grid-index ranges for the 5 regions whose
   boxes are not public (`northern-africa`, `southern-africa`, `south-america`,
   `west-asia`, `south-east-asia`), scoring each candidate box against all 61
   reference lead times (prefix-sum box queries — RMSE_box^2 is a weighted
   mean of the map over the box, so every box is O(1) per lead),
3. cross-checks each found box against its `_land` reference curve
   (fractional land-sea-mask weights).

Writes evidence to this experiment folder only. Grid assertions run BEFORE
any metric (L-001 rule).

Run: uv run python experiments/EXP-003-wb2-protocol-calibration/02_identify_regions.py \
         [--init-start TS] [--init-end TS]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import xarray as xr

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from wfe.catalog import resolve
from wfe.data_access import assert_grid, convert_prediction_timedelta, open_local
from wfe.regions import latitude_weights, wb2_regions, PUBLIC_BOX_SLICES, REFERENCE_BOX_NAMES
from wfe.wb2_metrics import build_region_averagers

EXP_DIR = Path(__file__).resolve().parent
OUT_DIR = EXP_DIR / "output"
OUT_DIR.mkdir(parents=True, exist_ok=True)

FORECAST_DATASET = "wb2_ifs_ens_t2m_2022"
TRUTH_DATASET = "wb2_era5_t2m_2022"
REFERENCE_DATASET = "wb2_ref_ens_mean_vs_era5_240x121_2022"
VARIABLE = "2m_temperature"

UNKNOWN_BOXES = ["northern-africa", "southern-africa", "south-america", "west-asia", "south-east-asia"]
PUBLIC_BOXES = [n for n in REFERENCE_BOX_NAMES if n in PUBLIC_BOX_SLICES]


def load_init_range() -> tuple[str, str]:
    scan = json.loads((OUT_DIR / "init_range_scan.json").read_text())
    best = scan["best_ranges"][0]
    return best["init_start"], best["init_end"]


def compute_gridpoint_mse_map(forecast, truth, init_start, init_end, progress_every=100):
    """Mean over selected inits of (forecast - truth)^2 per (lead, lat, lon)."""
    fc = forecast[VARIABLE].transpose("time", "prediction_timedelta", "latitude", "longitude")
    tr = truth[VARIABLE].transpose("time", "latitude", "longitude")
    init_times = fc.time.values
    leads_td = fc.prediction_timedelta.values.astype("timedelta64[ns]")
    truth_times = tr.time.values
    sel = (init_times >= np.datetime64(init_start)) & (init_times <= np.datetime64(init_end))
    sel_inits = init_times[sel]
    n_leads = leads_td.size
    lat = fc.latitude.values
    lon = fc.longitude.values
    acc = np.zeros((n_leads, lat.size, lon.size), dtype="float64")
    count = 0
    sel_idx = np.where(sel)[0]
    for n, i in enumerate(sel_idx):
        init = init_times[i]
        valid = init + leads_td
        avail = np.isin(valid, truth_times)
        if not avail.all():
            raise ValueError(f"init {init} has unavailable leads in the calibrated range — recalibrate")
        fc_i = fc.isel(time=i).values
        tr_i = tr.sel(time=valid).values
        acc += (fc_i - tr_i) ** 2
        count += 1
        if progress_every and (n + 1) % progress_every == 0:
            print(f"  ... {n + 1}/{sel_idx.size} inits", flush=True)
    return acc / count, init_times[sel], fc.prediction_timedelta.values, lat, lon


def box_search(map_, w2d, target_rmse, lat, lon, wrap=False, lead_subset=None):
    """Exhaustive box search. Returns (best_score, best_box, candidates) over lat/lon index ranges.

    map_: (n_leads, n_lat, n_lon) per-gridpoint MSE; w2d: (n_lat, n_lon) weights;
    target_rmse: (n_leads,) reference curve. RMSE_box(l)^2 = sum_{box} w*map / sum_{box} w.

    With 2D prefix sums PA[l, i, j] = sum_{i'<i, j'<j} w*map and
    PW[i, j] = sum_{i'<i, j'<j} w, the lat-band lon-prefix is
    colA(l, k, j) = PA[l, i0+k+1, j] - PA[l, i0, j] (sum over rows i0..i0+k, cols < j),
    so a box (i0..i1, j0..j1) costs O(1) per lead:
    S = colA(l, k, j1+1) - colA(l, k, j0), W = colW(k, j1+1) - colW(k, j0).

    ``lead_subset`` restricts scoring to those lead indices (fast filter pass);
    ``candidates`` lists all boxes whose score is below ``candidate_tol``.
    """
    n_leads, n_lat, n_lon = map_.shape
    if lead_subset is not None:
        map_ = map_[list(lead_subset)]
        target_rmse = target_rmse[list(lead_subset)]
        n_leads = map_.shape[0]
    A = w2d[None, :, :] * map_  # (n_leads, n_lat, n_lon)
    PA = np.zeros((n_leads, n_lat + 1, n_lon + 1))
    PA[:, 1:, 1:] = np.cumsum(np.cumsum(A, axis=1), axis=2)
    PW = np.zeros((n_lat + 1, n_lon + 1))
    PW[1:, 1:] = np.cumsum(np.cumsum(w2d, axis=0), axis=1)

    n_plain = n_lon * (n_lon + 1) // 2
    j0p, j1p = np.triu_indices(n_lon, k=0)          # plain ranges j0 <= j1
    if wrap:
        j0w, j1w = np.tril_indices(n_lon, k=-2)     # wrap ranges: [j0..end] + [0..j1], j0 >= j1+2
        j0_all = np.concatenate([j0p, j0w])
        j1_all = np.concatenate([j1p, j1w])
    else:
        j0_all, j1_all = j0p, j1p

    best_score = np.inf
    best_box = None
    candidates = []
    t = target_rmse[:, None]  # (n_leads, 1)
    for i0 in range(n_lat):
        # colA(l, k, j) = sum over rows i0..i0+k, cols < j  (k = i1 - i0)
        colA = PA[:, i0 + 1:, :] - PA[:, i0:i0 + 1, :]   # (n_leads, n_lat-i0, n_lon+1)
        colW = PW[i0 + 1:, :] - PW[i0:i0 + 1, :]          # (n_lat-i0, n_lon+1)
        for k in range(colA.shape[1]):
            i1 = i0 + k
            col = colA[:, k, :]                            # (n_leads, n_lon+1)
            wcol = colW[k, :]                              # (n_lon+1,)
            S = np.empty((n_leads, j0_all.size))
            W = np.empty(j0_all.size)
            S[:, :n_plain] = col[:, j1p + 1] - col[:, j0p]
            W[:n_plain] = wcol[j1p + 1] - wcol[j0p]
            if wrap:
                # wrap box [j0..end] + [0..j1] = band total - middle (j1+1 .. j0-1)
                total = col[:, -1:]
                mid = col[:, j0w] - col[:, j1w + 1]
                S[:, n_plain:] = total - mid
                W[n_plain:] = wcol[-1] - (wcol[j0w] - wcol[j1w + 1])
            with np.errstate(invalid="ignore", divide="ignore"):
                rmse = np.sqrt(S / W[None, :])
                rel = np.abs(rmse - t) / t
            score = np.max(rel, axis=0)                       # (n_pairs,)
            k_best = int(np.argmin(score))
            if score[k_best] < best_score:
                best_score = float(score[k_best])
                is_wrap = bool(wrap and k_best >= n_plain)
                best_box = (i0, i1, int(j0_all[k_best]), int(j1_all[k_best]), is_wrap)
            for cand in np.where(score < 1e-6)[0]:
                is_wrap_c = bool(wrap and cand >= n_plain)
                candidates.append((i0, i1, int(j0_all[cand]), int(j1_all[cand]), is_wrap_c,
                                   float(score[cand])))
        if (i0 + 1) % 20 == 0:
            print(f"    lat row {i0 + 1}/{n_lat} done, best so far {best_score:.3e}", flush=True)
    return best_score, best_box, candidates


def box_to_slices(box, lat, lon):
    """Convert an index-range box to WB2-style label slices (half-step bounds)."""
    i0, i1, j0, j1, is_wrap = box
    step_lat = float(lat[1] - lat[0])
    step_lon = float(lon[1] - lon[0])
    lat_slice = slice(float(lat[i0] - step_lat / 2), float(lat[i1] + step_lat / 2))
    if not is_wrap:
        lon_slice = slice(float(lon[j0] - step_lon / 2), float(lon[j1] + step_lon / 2))
    else:
        lon_slice = [
            slice(float(lon[j0] - step_lon / 2), None),
            slice(None, float(lon[j1] + step_lon / 2)),
        ]
    return lat_slice, lon_slice


def verify_box(map_, w2d, box, target):
    """Full all-lead score of one candidate box (direct weighted mean from the map)."""
    i0, i1, j0, j1, is_wrap = box
    if not is_wrap:
        sub_map = map_[:, i0:i1 + 1, j0:j1 + 1]
        sub_w = w2d[i0:i1 + 1, j0:j1 + 1]
    else:
        sub_map = np.concatenate([map_[:, i0:i1 + 1, j0:], map_[:, i0:i1 + 1, :j1 + 1]], axis=2)
        sub_w = np.concatenate([w2d[i0:i1 + 1, j0:], w2d[i0:i1 + 1, :j1 + 1]], axis=1)
    num = np.einsum("lij,ij->l", sub_map, sub_w)
    rmse = np.sqrt(num / sub_w.sum())
    rel = np.abs(rmse - target) / target
    return float(np.max(rel)), rmse


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--init-start", default=None)
    parser.add_argument("--init-end", default=None)
    parser.add_argument("--boxes", nargs="*", default=UNKNOWN_BOXES)
    args = parser.parse_args()

    init_start, init_end = (args.init_start, args.init_end) or load_init_range()
    print(f"[init] calibrated range: {init_start} .. {init_end}")

    t0 = time.time()
    forecast = open_local(resolve(FORECAST_DATASET))
    truth = open_local(resolve(TRUTH_DATASET))
    reference = open_local(resolve(REFERENCE_DATASET))

    report = assert_grid("forecast", forecast, "truth", truth, expect="same")
    print(f"[grid] OK ({len(report.checks)} checks)")
    forecast = convert_prediction_timedelta(forecast)

    print("[map] computing per-gridpoint MSE map over the calibrated init range ...")
    t1 = time.time()
    map_, sel_inits, leads_raw, lat, lon = compute_gridpoint_mse_map(
        forecast, truth, init_start, init_end
    )
    print(f"[map] done in {time.time() - t1:.1f}s over {sel_inits.size} inits; map {map_.shape}")
    lead_hours = (forecast.prediction_timedelta.values.astype("timedelta64[h]")
                  / np.timedelta64(1, "h")).astype(np.int64)

    map_da = xr.DataArray(
        map_, dims=("lead_time", "latitude", "longitude"),
        coords={"lead_time": lead_hours, "latitude": lat, "longitude": lon},
        name="gridpoint_mse",
    )
    map_da.to_dataset().to_netcdf(OUT_DIR / "gridpoint_mse_map.nc")
    print(f"[output] {OUT_DIR / 'gridpoint_mse_map.nc'}")

    # reference curves aligned to our leads
    ref = reference["rmse.2m_temperature"]
    ref_regions = [str(r) for r in ref.region.values]
    ref_leads = np.asarray(ref["lead_time"].values, dtype="int64")
    lead_pos = {int(l): i for i, l in enumerate(ref_leads)}
    our_lead_pos = np.array([lead_pos[int(l)] for l in lead_hours])

    def ref_curve(region: str) -> np.ndarray:
        return ref.values[ref_regions.index(region), our_lead_pos]

    # -------------------------------------------------------------- #
    # 1. verify public boxes against the reference                    #
    # -------------------------------------------------------------- #
    print("[verify] public boxes vs reference ...")
    w1d = latitude_weights(lat)
    lsm = truth["land_sea_mask"].transpose("latitude", "longitude")
    regions = wb2_regions(lsm, box_names=PUBLIC_BOXES)
    averagers = build_region_averagers(regions, lat, lon)
    verification = {}
    for name, avg in averagers.items():
        our = np.sqrt(avg.average(map_))
        tgt = ref_curve(name)
        rel = np.abs(our - tgt) / tgt
        verification[name] = {
            "max_rel_dev": float(np.max(rel)),
            "mean_rel_dev": float(np.mean(rel)),
        }
        print(f"  {name:<28} max rel dev {np.max(rel):.3e}")
    worst_public = max(v["max_rel_dev"] for v in verification.values())
    print(f"[verify] worst public-region max rel dev: {worst_public:.3e}")

    # -------------------------------------------------------------- #
    # 2. search the unknown boxes                                     #
    # -------------------------------------------------------------- #
    # Calibrated land semantics (EXP-003 step 01): boolean mask lsm > 0
    w2d = np.broadcast_to(w1d.values[:, None], (lat.size, lon.size)).copy()
    lsm_arr = np.asarray(lsm.values, dtype=np.float64)
    w2d_land = w2d * (lsm_arr > 0.0).astype(np.float64)
    FILTER_LEADS = [10, 30, 50]  # 60 h, 180 h, 300 h — fast filter pass
    ident = {}
    for name in args.boxes:
        print(f"[search] {name} ...")
        t2 = time.time()
        target = ref_curve(name)
        # stage A: filter all plain+wrap boxes on 3 leads (candidates < 1e-6)
        _, _, cands = box_search(map_, w2d, target, lat, lon, wrap=True,
                                 lead_subset=FILTER_LEADS)
        print(f"  stage A: {len(cands)} candidate boxes on filter leads ({time.time() - t2:.1f}s)")
        # stage B: verify candidates on all 61 leads
        best = None
        for cand in cands:
            box = cand[:5]
            score, _ = verify_box(map_, w2d, box, target)
            if best is None or score < best[0]:
                best = (score, box)
        if best is None or best[0] > 1e-6:
            print("  stage A found no convincing candidate — running full 61-lead search ...")
            score_full, box_full, _ = box_search(map_, w2d, target, lat, lon, wrap=True)
            best = (score_full, box_full)
        score, box = best
        print(f"  stage B: best box {box} max rel dev {score:.3e} ({time.time() - t2:.1f}s)")
        lat_slice, lon_slice = box_to_slices(box, lat, lon)
        # cross-check the _land variant with the calibrated boolean mask
        score_land, _ = verify_box(map_, w2d_land, box, ref_curve(f"{name}_land"))
        ident[name] = {
            "box_indices": {"lat_i0": box[0], "lat_i1": box[1], "lon_j0": box[2], "lon_j1": box[3],
                            "lon_wrap": box[4]},
            "lat_slice": [lat_slice.start, lat_slice.stop],
            "lon_slice": ([[s.start, s.stop] for s in lon_slice] if isinstance(lon_slice, list)
                          else [lon_slice.start, lon_slice.stop]),
            "selected_lat_values": [float(lat[box[0]]), float(lat[box[1]])],
            "selected_lon_values": ([float(lon[box[2]]), float(lon[box[3]])] if not box[4]
                                    else [float(lon[box[2]]), float(lon[-1]), float(lon[0]), float(lon[box[3]])]),
            "max_rel_dev_rmse": score,
            "land_variant_max_rel_dev": score_land,
            "n_filter_candidates": len(cands),
        }
        print(f"  => lat {lat_slice.start}..{lat_slice.stop}, lon {lon_slice}, "
              f"max rel dev {score:.3e}; land variant dev {score_land:.3e}")

    result = {
        "init_range": [init_start, init_end],
        "n_inits": int(sel_inits.size),
        "public_box_verification": verification,
        "worst_public_max_rel_dev": worst_public,
        "identified_boxes": ident,
        "elapsed_s": time.time() - t0,
    }
    (OUT_DIR / "region_identification.json").write_text(json.dumps(result, indent=2, default=str))

    lines = ["# EXP-003 step 02 — region box identification", ""]
    lines.append(f"Init range: {init_start} .. {init_end} ({sel_inits.size} inits)")
    lines.append("")
    lines.append("## Public box verification (validates map + weights + semantics + init range)")
    lines.append("")
    lines.append("| region | max rel dev | mean rel dev |")
    lines.append("|---|---|---|")
    for name, v in verification.items():
        lines.append(f"| {name} | {v['max_rel_dev']:.3e} | {v['mean_rel_dev']:.3e} |")
    lines.append("")
    lines.append("## Identified boxes (exhaustive grid-index search, all 61 leads)")
    lines.append("")
    for name, v in ident.items():
        lines.append(f"### {name}")
        lines.append(f"- lat slice: {v['lat_slice']} (grid values {v['selected_lat_values']})")
        lines.append(f"- lon slice: {v['lon_slice']} (grid values {v['selected_lon_values']})")
        lines.append(f"- max rel dev vs reference (all 61 leads): {v['max_rel_dev_rmse']:.3e}")
        lines.append(f"- _land cross-check (boolean mask lsm>0): max rel dev "
                     f"{v['land_variant_max_rel_dev']:.3e}")
        lines.append(f"- filter-pass candidates: {v['n_filter_candidates']}")
        lines.append("")
    (OUT_DIR / "region_identification.md").write_text("\n".join(lines))
    print("\n".join(lines))
    print(f"\n[output] {OUT_DIR / 'region_identification.json'} and .md")
    print(f"total elapsed: {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
