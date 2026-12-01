#!/usr/bin/env python3
"""V0.5 gap analysis: what the current V0.4 (200 m base + SDB zones)
shows near the shore vs what the 50 m GMRT strip holds.
- Coast-wide coverage by distance band for both grids.
- Shore-normal transects at the named Tsunegami-peninsula spots:
  depth at 10/30/50/100/200/300 m from shore in each grid."""
import json

import numpy as np
from scipy import ndimage

V05 = "/home/hatch/workspace/goals/night-depth-v1-0/hidden_files/v05"
MIS = "/home/hatch/workspace/goals/night-depth-v1-0/hidden_files/mission"
S = np.load(f"{V05}/strip50.npz")
depth50 = S["depth"]
dist50 = np.clip(S["dist"] - 25.0, 0, None)  # centre-to-centre EDT minus half a cell ~ distance to the shoreline
LON0, LAT1 = float(S["lon0"]), float(S["lat1"])
DLON, DLAT = float(S["dlon"]), float(S["dlat"])
B = np.load(f"{MIS}/base_grid.npz")
base = B["base"]
BLON0, BLAT1 = float(B["lon0"]), float(B["lat_top"])
BDLON, BDLAT = float(B["dlon"]), float(B["dlat"])


def base_at(lon, lat):
    c = int((lon - BLON0) / BDLON)
    r = int((BLAT1 - lat) / BDLAT)
    if 0 <= r < base.shape[0] and 0 <= c < base.shape[1]:
        v = base[r, c]
        return None if v == 255 else float(v)
    return None


def cell_of(lon, lat):
    return (int((LAT1 - lat) / DLAT), int((lon - LON0) / DLON))


def lonlat(r, c):
    return LON0 + (c + 0.5) * DLON, LAT1 - (r + 0.5) * DLAT


# --- coast-wide coverage by distance band ---
bands = [(0, 25), (25, 75), (75, 125), (125, 175), (175, 225), (225, 275), (275, 325)]
sea = dist50 > 0
rows, cols = np.where(sea)
# sample every 7th sea cell for speed in the base lookup
sel = np.arange(0, len(rows), 7)
cov = {}
for lo, hi in bands:
    m = (dist50[rows[sel], cols[sel]] >= lo) & (dist50[rows[sel], cols[sel]] < hi)
    idx = sel[m]
    tot = len(idx)
    d50 = sum(1 for i in idx if np.isfinite(depth50[rows[i], cols[i]]))
    db = 0
    for i in idx:
        lon, lat = lonlat(rows[i], cols[i])
        if base_at(lon, lat) is not None:
            db += 1
    cov[f"{lo}-{hi}m"] = {"cells_sampled": int(tot),
                          "strip50_pct": round(100 * d50 / max(tot, 1), 1),
                          "base200_pct": round(100 * db / max(tot, 1), 1)}
print(json.dumps(cov, indent=1))

# --- transects at named spots ---
SPOTS = {
    "tsunegami_tip": (135.845, 35.645),
    "miko_west":     (135.806, 35.620),
    "ogawa_east":    (135.853, 35.610),
    "sekumi_se":     (135.863, 35.590),
    "wada_control":  (135.575, 35.493),
}
TARGETS = [10, 30, 50, 100, 200, 300]
out = {}
for name, (lon, lat) in SPOTS.items():
    r0, c0 = cell_of(lon, lat)
    # snap to the nearest sea cell within 25 cells
    best = None
    for r in range(max(0, r0 - 25), min(depth50.shape[0], r0 + 25)):
        for c in range(max(0, c0 - 25), min(depth50.shape[1], c0 + 25)):
            if dist50[r, c] > 0 and (best is None or dist50[r, c] < best[0]):
                best = (dist50[r, c], r, c)
    _, r, c = best
    # walk offshore following the distance gradient; prepend the
    # shoreline point (dist 0, depth of the first sea cell)
    path = [(0.0, r, c), (float(dist50[r, c]), r, c)]
    seen = {(r, c)}
    while path[-1][0] < 330:
        _, cr, cc = path[-1]
        nxt = None
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                nr, nc = cr + dr, cc + dc
                if (nr, nc) in seen or not (0 <= nr < dist50.shape[0] and 0 <= nc < dist50.shape[1]):
                    continue
                if dist50[nr, nc] > path[-1][0] and (nxt is None or dist50[nr, nc] > nxt[0]):
                    nxt = (float(dist50[nr, nc]), nr, nc)
        if nxt is None:
            break
        seen.add((nxt[1], nxt[2]))
        path.append(nxt)
    prof = {}
    for t in TARGETS:
        # interpolate strip depth at dist == t along the path
        d50 = None
        for i in range(len(path) - 1):
            d0, d1 = path[i][0], path[i + 1][0]
            if d0 <= t <= d1:
                v0, v1 = depth50[path[i][1], path[i][2]], depth50[path[i + 1][1], path[i + 1][2]]
                if np.isfinite(v0) and np.isfinite(v1):
                    d50 = float(v0 + (v1 - v0) * (t - d0) / max(d1 - d0, 1e-6))
                break
        # base value at the path point closest to t
        pb = min(path, key=lambda p: abs(p[0] - t))
        lonp, latp = lonlat(pb[1], pb[2])
        prof[f"{t}m"] = {"strip50": None if d50 is None else round(d50, 1),
                         "base200": base_at(lonp, latp)}
    out[name] = {"anchor_lonlat": [round(lon, 4), round(lat, 4)], "profile": prof}
    print(name, json.dumps(prof))
json.dump({"coverage": cov, "transects": out},
          open(f"{V05}/gap_analysis.json", "w"), indent=1, ensure_ascii=False)
print("saved gap_analysis.json")
