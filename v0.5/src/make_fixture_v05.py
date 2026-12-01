#!/usr/bin/env python3
"""Export test fixtures from the SOURCE npz data (independent of the
app payload files) for the Node test suite."""
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
rng = np.random.default_rng(42)
fx = {}

b = np.load(os.path.join(HERE, "..", "mission", "base_grid.npz"))
g = b["base"]
sea = np.argwhere(g != 255)
pick = sea[rng.choice(len(sea), 40, replace=False)]
fx["base"] = {"rows": int(g.shape[0]), "cols": int(g.shape[1]),
              "sea_cells": int(len(sea)),
              "samples": [[int(r), int(c), int(g[r, c])] for r, c in pick]}
# a land point inside the region (mountains W of Obama) must be nodata
fx["base"]["land_rc"] = None
for r in range(g.shape[0]):
    for c in range(g.shape[1]):
        lon = float(b["lon0"]) + (c + 0.5) * float(b["dlon"])
        lat = float(b["lat_top"]) - (r + 0.5) * float(b["dlat"])
        if abs(lon - 135.65) < 0.01 and abs(lat - 35.55) < 0.01 and g[r, c] == 255:
            fx["base"]["land_rc"] = [r, c]
            break
    if fx["base"]["land_rc"]:
        break

fx["zones"] = {}
for zid in ["maizuru", "takahama", "wada", "obama"]:
    z = np.load(os.path.join(HERE, "..", "mission", "areas", f"{zid}_zone.npz"))
    d, dist = z["depth"], z["dist"]
    valid = np.argwhere(d != -9999)
    # build_payloads crops to the valid-data bbox; reproduce that
    # crop here directly from the source npz.
    r0, r1 = valid[:, 0].min(), valid[:, 0].max()
    c0, c1 = valid[:, 1].min(), valid[:, 1].max()
    pick = valid[rng.choice(len(valid), 40, replace=False)]
    fx["zones"][zid] = {
        "rows": int(r1 - r0 + 1), "cols": int(c1 - c0 + 1),
        "valid_cells": int(len(valid)),
        "max_depth_m": float(d[d != -9999].max()) / 10,
        "neg_cells": int(((d < 0) & (d != -9999)).sum()),
        "samples": [[int(r - r0), int(c - c0), float(d[r, c]) / 10,
                     (None if dist[r, c] == 65535 else int(dist[r, c]))]
                    for r, c in pick],
    }
# --- strip fixture (V0.5): expected payload values from strip50.npz ---
S = np.load(os.path.join(HERE, "strip50.npz"))
sdepth, sdist = S["depth"], S["dist"]
smask = np.isfinite(sdepth) & (sdist <= 520)
sidx = np.flatnonzero(smask)
sdep = np.clip(np.round(sdepth.ravel()[sidx]), 0, 250).astype(np.uint8)
sdst = np.clip(np.round(sdist.ravel()[sidx]), 0, 65535).astype("<u2")
spick = sidx[rng.choice(len(sidx), 60, replace=False)]
srows, scols = sdepth.shape
fx["strip"] = {
    "rows": int(srows), "cols": int(scols), "count": int(len(sidx)),
    "dep_sum": int(sdep.sum()), "dst_sum": int(sdst.astype(np.uint64).sum()),
    "samples": [[int(i // scols), int(i % scols),
                 int(sdep[np.searchsorted(sidx, i)]), int(sdst[np.searchsorted(sidx, i)])]
                for i in spick],
}
out = os.path.join(HERE, "test_fixture_v05.json")
with open(out, "w") as f:
    json.dump(fx, f)
print("fixture written:", out, "base land_rc:", fx["base"]["land_rc"])
