#!/usr/bin/env python3
"""Assemble mission app payloads: base grid + per-zone data files.

Reads mission/base_grid.npz and mission/areas/<id>_zone.npz, crops
each zone to its valid-data bounding box, and writes into the app
output dir:
  data-base.js    window.BASE_B64 = "..."  (uint8 metres, 255=nodata)
  zone-<id>.js    window.ZONE_DATA["<id>"] = {...}  (lazy-loaded)
  zones-manifest.json  zone metadata for the builder/tests
Zone depth: int16 x10 (-9999 nodata). Zone dist: uint16 m (65535).
"""
import base64
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "files", "night-depth-v0.5")
ZONE_NAMES = {
    "maizuru": "舞鶴", "otoumi": "音海", "takahama": "高浜",
    "wada": "若狭和田", "obama": "小浜", "tsunegami": "常神",
    "tsuruga": "敦賀", "echizen": "越前",
}
ORDER = ["maizuru", "otoumi", "takahama", "wada", "obama",
         "tsunegami", "tsuruga", "echizen"]


def b64(arr):
    return base64.b64encode(arr.tobytes()).decode()


def load_points(zid, meta, cap=800):
    """Measured ATL24 points for the zone's point layer: [lon, lat, depth]."""
    import csv as _csv

    pts = []
    if zid == "wada":
        p = os.path.join(HERE, "..", "mission", "areas", "wada_points.json")
        if os.path.exists(p):
            pts = json.load(open(p))
    else:
        p = os.path.join(HERE, "..", "mission", "areas", f"{zid}_atl24.csv")
        if os.path.exists(p):
            with open(p) as f:
                for r in _csv.DictReader(f):
                    lon, lat, d = float(r["lon"]), float(r["lat"]), float(r["depth"])
                    if d > 0 and meta["bounds"][1] <= lon <= meta["bounds"][3] \
                            and meta["bounds"][0] <= lat <= meta["bounds"][2]:
                        pts.append([round(lon, 5), round(lat, 5), round(d, 1)])
    if len(pts) > cap:
        step = len(pts) / cap
        pts = [pts[int(i * step)] for i in range(cap)]
    return pts


def main():
    os.makedirs(OUT, exist_ok=True)
    base = np.load(os.path.join(HERE, "..", "mission", "base_grid.npz"))
    grid = base["base"]
    with open(os.path.join(OUT, "data-base.js"), "w") as f:
        f.write('window.BASE_META = ' + json.dumps({
            "rows": int(grid.shape[0]), "cols": int(grid.shape[1]),
            "lon0": float(base["lon0"]), "lat1": float(base["lat_top"]),
            "dlon": float(base["dlon"]), "dlat": float(base["dlat"]),
        }) + ';\nwindow.BASE_B64 = "' + b64(grid) + '";\n')

    manifest = []
    for zid in ORDER:
        path = os.path.join(HERE, "..", "mission", "areas", f"{zid}_zone.npz")
        if not os.path.exists(path):
            continue
        z = np.load(path)
        depth, dist = z["depth"], z["dist"]
        rows, cols = depth.shape
        lon0, lon1 = float(z["lon0"]), float(z["lon1"])
        lat0, lat1 = float(z["lat0"]), float(z["lat1"])
        dlon, dlat = (lon1 - lon0) / cols, (lat1 - lat0) / rows
        valid = depth != -9999
        if not valid.any():
            continue
        r_idx, c_idx = np.where(valid)
        r0, r1, c0, c1 = r_idx.min(), r_idx.max(), c_idx.min(), c_idx.max()
        depth_c = depth[r0:r1 + 1, c0:c1 + 1]
        dist_c = dist[r0:r1 + 1, c0:c1 + 1]
        meta = {
            "id": zid, "name": ZONE_NAMES[zid],
            "rows": int(depth_c.shape[0]), "cols": int(depth_c.shape[1]),
            "lon0": lon0 + c0 * dlon, "lat1": lat1 - r0 * dlat,
            "dlon": dlon, "dlat": dlat,
            "bounds": [lat0 + (rows - r1 - 1) * dlat, lon0 + c0 * dlon,
                       lat1 - r0 * dlat, lon0 + (c1 + 1) * dlon],
            "rmse": float(z["valid_rmse"]), "mae": float(z["valid_mae"]),
            "n": int(z["valid_n"]),
            "bands": {k: (float(z[k]) if k in z and float(z[k]) >= 0 else None)
                      for k in ("rmse_0_2", "rmse_2_5", "rmse_5_10")},
            "cells": int(valid.sum()),
        }
        with open(os.path.join(OUT, f"zone-{zid}.js"), "w") as f:
            f.write(f'window.ZONE_DATA = window.ZONE_DATA || {{}};\n'
                    f'window.ZONE_DATA["{zid}"] = ' + json.dumps({
                        **meta,
                        "points": load_points(zid, meta),
                        "depthB64": b64(depth_c.astype("<i2")),
                        "distB64": b64(dist_c.astype("<u2")),
                    }) + ";\n")
        manifest.append(meta)
        print(zid, "cells", meta["cells"], "file KB",
              os.path.getsize(os.path.join(OUT, f"zone-{zid}.js")) // 1024)
    with open(os.path.join(OUT, "zones-manifest.json"), "w") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print("zones:", [m["id"] for m in manifest])


if __name__ == "__main__":
    main()
