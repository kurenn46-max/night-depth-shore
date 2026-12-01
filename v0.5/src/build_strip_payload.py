#!/usr/bin/env python3
"""V0.5: export the 50 m strip as (a) sparse-cell payload for the app
(data-strip.js) and (b) raw float grids for the Node contour pass."""
import base64
import json

import numpy as np

V05 = "/home/hatch/workspace/goals/night-depth-v1-0/hidden_files/v05"
OUT = "/home/hatch/workspace/goals/night-depth-v1-0/files/night-depth-v0.5"
import os
os.makedirs(OUT, exist_ok=True)
S = np.load(f"{V05}/strip50.npz")
depth = S["depth"]
dist = S["dist"]  # already shoreline-referenced (signed EDT)
rows, cols = depth.shape

mask = np.isfinite(depth) & (dist <= 520)
idx = np.flatnonzero(mask)
dep = np.clip(np.round(depth.ravel()[idx]), 0, 250).astype(np.uint8)
dst = np.clip(np.round(dist.ravel()[idx]), 0, 65535).astype("<u2")
meta = {"rows": rows, "cols": cols, "count": int(len(idx)),
        "lon0": float(S["lon0"]), "lat1": float(S["lat1"]),
        "dlon": float(S["dlon"]), "dlat": float(S["dlat"])}
js = ("window.STRIP_META = " + json.dumps(meta) + ";\n"
      "window.STRIP_IDX = \"" + base64.b64encode(idx.astype("<i4").tobytes()).decode() + "\";\n"
      "window.STRIP_DEP = \"" + base64.b64encode(dep.tobytes()).decode() + "\";\n"
      "window.STRIP_DST = \"" + base64.b64encode(dst.tobytes()).decode() + "\";\n")
open(f"{OUT}/data-strip.js", "w").write(js)
print("data-strip.js", len(js), "bytes,", len(idx), "cells")

depth.astype("<f4").tofile(f"{V05}/strip_depth.bin")
dist.astype("<f4").tofile(f"{V05}/strip_dist.bin")
json.dump(meta, open(f"{V05}/strip_meta.json", "w"))
print("bins exported")
