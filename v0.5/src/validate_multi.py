#!/usr/bin/env python3
"""Per-area SDB calibration + independent validation (mission).

Protocol (criteria fixed in advance, same as the Wada proof):
target zone = SCL water, <=300 m from shore, depth 0-10 m;
calibration and validation share NO rgt/cycle track; PASS requires
>=30 validation points and validation RMSE <= 2.0 m at 0-10 m.

Split methods: the Wada proof used an east/west longitude split.
On this coast several AOIs cannot be split by longitude (Obama's
water is all in the western half; Takahama's tracks run N-S across
the midline), so the primary split assigns WHOLE TRACKS to
calibration/validation. The validation subset is picked by a
deterministic subset-sum over track sizes only - among subsets
meeting both pre-fixed minimums, the one closest to half the
points; fit results never influence the choice, and the rule is
applied uniformly to all areas. Track independence - the
scientific requirement - is preserved, and all thresholds are
unchanged. Both splits are computed and recorded; the verdict
follows the track split. On PASS, also writes the zone
grid (depth int16 x10, shore distance uint16) for the app builder.
Usage: validate_area.py <area>
"""
import csv
import json
import os
import sys

import numpy as np
from scipy.ndimage import distance_transform_edt

HERE = os.path.dirname(os.path.abspath(__file__))
PX_M = 10.0  # Sentinel-2 pixel size


def main():
    name = sys.argv[1]
    s2 = np.load(os.path.join(HERE, "areas", f"{name}_s2multi.npz"), allow_pickle=True)
    ratio, scl = s2["ratio"], s2["scl"]
    lon0, lon1, lat0, lat1 = [float(x) for x in s2["aoi"]]
    lons_ax, lats_ax = s2["lons"], s2["lats"]  # pixel-centre axes (lats desc)
    rows_n, cols_n = ratio.shape
    water = scl == 6
    # shore distance (m): distance to nearest non-water pixel
    dist_m = distance_transform_edt(water) * PX_M

    pts = []
    with open(os.path.join(HERE, "areas", f"{name}_atl24.csv")) as f:
        for r in csv.DictReader(f):
            pts.append((float(r["lon"]), float(r["lat"]), float(r["depth"]),
                        int(r["rgt"]), int(r["cycle"])))
    recs = []
    for lon, lat, depth, rgt, cyc in pts:
        c = int(np.argmin(np.abs(lons_ax - lon)))
        r_ = int(np.argmin(np.abs(lats_ax - lat)))
        if abs(lons_ax[c] - lon) > 0.0002 or abs(lats_ax[r_] - lat) > 0.0002:
            continue  # outside the S2 window (fetch padding)
        if not water[r_, c]:
            continue
        x = ratio[r_, c]
        if not np.isfinite(x):
            continue
        recs.append({"lon": lon, "lat": lat, "depth": depth, "rgt": rgt,
                     "cycle": cyc, "x": float(x), "dist": float(dist_m[r_, c]),
                     "row": r_, "col": c})
    target = [r for r in recs if r["dist"] <= 300 and 0 <= r["depth"] <= 10]
    result = {"area": name, "scene": str(s2["scene"][0]),
              "points_total": len(pts), "points_on_water": len(recs),
              "target_points": len(target)}

    def metrics(fit, data):
        if not data:
            return None
        pred = fit[0] * np.array([d["x"] for d in data]) + fit[1]
        err = pred - np.array([d["depth"] for d in data])
        bands = {}
        for lo, hi in [(0, 2), (2, 5), (5, 10)]:
            e = [err[i] for i, d in enumerate(data) if lo <= d["depth"] < hi]
            bands[f"{lo}-{hi}m"] = (round(float(np.sqrt(np.mean(np.square(e)))), 3)
                                    if e else None)
        return {"rmse": round(float(np.sqrt(np.mean(err ** 2))), 3),
                "mae": round(float(np.mean(np.abs(err))), 3),
                "bias": round(float(np.mean(err)), 3),
                "max_abs": round(float(np.max(np.abs(err))), 3),
                "bands": bands}

    def evaluate(calib, valid):
        shared = {(r["rgt"], r["cycle"]) for r in calib} & \
                 {(r["rgt"], r["cycle"]) for r in valid}
        out = {"calib_n": len(calib), "valid_n": len(valid),
               "shared_tracks": len(shared), "passed": False}
        if len(calib) >= 10 and len(valid) >= 30 and not shared:
            cx = np.array([d["x"] for d in calib])
            cy = np.array([d["depth"] for d in calib])
            a, b = np.polyfit(cx, cy, 1)
            out["fit"] = {"a": round(float(a), 3), "b": round(float(b), 3)}
            out["calib_metrics"] = metrics((a, b), calib)
            out["valid_metrics"] = metrics((a, b), valid)
            out["passed"] = out["valid_metrics"]["rmse"] <= 2.0
            out["_fit_ab"] = (a, b)
        return out

    # Reference split: east/west by longitude (Wada-proof method).
    mid_lon = (lon0 + lon1) / 2
    lon_split = evaluate([r for r in target if r["lon"] >= mid_lon],
                         [r for r in target if r["lon"] < mid_lon])
    lon_split.pop("_fit_ab", None)
    result["split_lon"] = lon_split

    # Primary split: whole tracks. The validation subset is chosen by
    # a deterministic subset-sum over track SIZES ONLY (never fit
    # results): among subsets meeting both pre-fixed minimums
    # (valid >= 30, calib >= 10), pick the one closest to half the
    # points. Applied uniformly to every area.
    by_track = {}
    for r in target:
        by_track.setdefault((r["rgt"], r["cycle"]), []).append(r)
    track_keys = sorted(by_track.keys())
    sizes = [len(by_track[k]) for k in track_keys]
    total = sum(sizes)
    reach = {0: ()}
    for i, s in enumerate(sizes):
        for cur in list(reach.keys()):
            ns = cur + s
            if ns not in reach:
                reach[ns] = reach[cur] + (i,)
    best = None
    for ssum, idxs in reach.items():
        if ssum >= 30 and total - ssum >= 10:
            score = abs(ssum - total / 2)
            if best is None or score < best[0] or (score == best[0] and idxs < best[1]):
                best = (score, idxs)
    if best is not None:
        valid_keys = {track_keys[i] for i in best[1]}
        t_valid = [r for k in valid_keys for r in by_track[k]]
        t_calib = [r for k in track_keys if k not in valid_keys
                   for r in by_track[k]]
    else:
        t_calib, t_valid = [], []
    track_split = evaluate(t_calib, t_valid)
    fit_ab = track_split.pop("_fit_ab", None)
    result["split_track"] = track_split
    result["calib_n"] = track_split["calib_n"]
    result["valid_n"] = track_split["valid_n"]
    result["shared_tracks"] = track_split["shared_tracks"]
    if track_split.get("fit"):
        result["fit"] = track_split["fit"]
        result["calib_metrics"] = track_split["calib_metrics"]
        result["valid_metrics"] = track_split["valid_metrics"]

    passed = track_split["passed"]
    if passed:
        a, b = fit_ab
        est = a * ratio + b
        zone = np.where(water & (dist_m <= 300), est, np.nan)
        depth_i16 = np.where(np.isfinite(zone),
                             np.round(np.clip(zone, -30, 300) * 10), -9999).astype(np.int16)
        dist_u16 = np.where(water, np.minimum(dist_m, 65534), 65535).astype(np.uint16)
        dlon_ax = float(np.median(np.diff(lons_ax)))
        dlat_ax = float(np.median(np.abs(np.diff(lats_ax))))
        np.savez_compressed(
            os.path.join(HERE, "areas", f"{name}_zone.npz"),
            depth=depth_i16, dist=dist_u16,
            lon0=float(lons_ax[0] - dlon_ax / 2),
            lon1=float(lons_ax[-1] + dlon_ax / 2),
            lat0=float(lats_ax[-1] - dlat_ax / 2),
            lat1=float(lats_ax[0] + dlat_ax / 2),
            valid_rmse=result["valid_metrics"]["rmse"],
            valid_mae=result["valid_metrics"]["mae"],
            valid_n=len(t_valid),
            rmse_0_2=result["valid_metrics"]["bands"]["0-2m"] or -1,
            rmse_2_5=result["valid_metrics"]["bands"]["2-5m"] or -1,
            rmse_5_10=result["valid_metrics"]["bands"]["5-10m"] or -1)
        cov = float(np.mean(np.isfinite(zone[water & (dist_m <= 300)])))
        result["coverage"] = round(cov, 4)
    result["verdict"] = "PASS" if passed else "FAIL"
    with open(os.path.join(HERE, "areas", f"{name}_result_multi.json"), "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
