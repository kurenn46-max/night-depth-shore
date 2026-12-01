#!/usr/bin/env python3
"""Diagnose the per-area validation failures: geometry vs accuracy."""
import csv
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
AREAS = ["maizuru", "otoumi", "takahama", "obama", "tsunegami", "tsuruga", "echizen"]

for name in AREAS:
    s2 = np.load(os.path.join(HERE, "areas", f"{name}_s2.npz"), allow_pickle=True)
    scl, ratio = s2["scl"], s2["ratio"]
    lon0, lon1, lat0, lat1 = [float(x) for x in s2["aoi"]]
    lons_ax, lats_ax = s2["lons"], s2["lats"]
    water_frac = float((scl == 6).mean())
    rows = []
    with open(os.path.join(HERE, "areas", f"{name}_atl24.csv")) as f:
        for r in csv.DictReader(f):
            rows.append((float(r["lon"]), float(r["lat"]), float(r["depth"]),
                         int(r["rgt"]), int(r["cycle"])))
    in_aoi = [p for p in rows if lon0 <= p[0] <= lon1 and lat0 <= p[1] <= lat1]
    d = np.array([p[2] for p in in_aoi]) if in_aoi else np.array([])
    shallow = [p for p in in_aoi if 0 < p[2] <= 10]
    tracks = {}
    for p in shallow:
        tracks.setdefault((p[3], p[4]), []).append(p)
    track_info = {f"{k[0]}/{k[1]}": (len(v), round(float(np.mean([x[0] for x in v])), 4))
                  for k, v in sorted(tracks.items())}
    # ratio vs depth relation on shallow points (sampled at nearest pixel)
    rel = []
    for lon, lat, dep, _, _ in shallow:
        c = int(np.argmin(np.abs(lons_ax - lon)))
        rr = int(np.argmin(np.abs(lats_ax - lat)))
        if scl[rr, c] == 6 and np.isfinite(ratio[rr, c]):
            rel.append((dep, float(ratio[rr, c])))
    corr = None
    if len(rel) > 10:
        a = np.array(rel)
        corr = round(float(np.corrcoef(a[:, 0], a[:, 1])[0, 1]), 3)
    print(json.dumps({
        "area": name, "water_frac_scl6": round(water_frac, 3),
        "points_total": len(rows), "in_aoi": len(in_aoi),
        "aoi_depth>0": int((d > 0).sum()) if len(d) else 0,
        "shallow_0_10": len(shallow), "tracks_shallow": track_info,
        "ratio_depth_corr": corr,
    }, ensure_ascii=False))
