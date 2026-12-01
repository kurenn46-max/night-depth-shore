#!/usr/bin/env python3
"""Static preview of the V0.4 payloads: region base + 3 zone panels,
using the app's exact band colours (median-filtered zone colours)."""
import os

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
BAND = [(247, 251, 255), (222, 235, 247), (198, 219, 239), (158, 202, 225),
        (107, 174, 214), (66, 146, 198), (33, 113, 181), (8, 81, 156),
        (8, 48, 107), (4, 31, 74)]
DEEP = [(3, 26, 64), (3, 22, 54), (2, 18, 44), (2, 14, 34), (1, 9, 24)]


def color(d):
    if d is None or np.isnan(d):
        return (255, 255, 255)
    d = max(0.0, d)
    if d < 10:
        return BAND[int(d)]
    if d < 15:
        return DEEP[0]
    if d < 20:
        return DEEP[1]
    if d < 30:
        return DEEP[2]
    if d < 50:
        return DEEP[3]
    return DEEP[4]


def median3(d):
    out = np.full(d.shape, np.nan)
    p = np.pad(d, 1, constant_values=np.nan)
    for r in range(d.shape[0]):
        for c in range(d.shape[1]):
            w = p[r:r + 3, c:c + 3]
            v = w[np.isfinite(w)]
            if len(v):
                out[r, c] = np.median(v)
    return out


panels = []
b = np.load(os.path.join(HERE, "base_grid.npz"))
g = b["base"].astype(np.float64)
g[g == 255] = np.nan
img = np.zeros((g.shape[0], g.shape[1], 3), dtype=np.uint8)
for r in range(g.shape[0]):
    for c in range(g.shape[1]):
        img[r, c] = color(g[r, c])
panels.append(("base", img))

for zid in ["maizuru", "wada", "obama"]:
    z = np.load(os.path.join(HERE, "areas", f"{zid}_zone.npz"))
    d = z["depth"].astype(np.float64) / 10
    d[z["depth"] == -9999] = np.nan
    d = median3(d)
    img = np.zeros((d.shape[0], d.shape[1], 3), dtype=np.uint8)
    for r in range(d.shape[0]):
        for c in range(d.shape[1]):
            img[r, c] = color(d[r, c])
    panels.append((zid, img))

W = 1500
scaled = []
for name, img in panels:
    im = Image.fromarray(img)
    scale = 340 / im.height
    im = im.resize((int(im.width * scale), 340), Image.NEAREST)
    scaled.append((name, im))
canvas = Image.new("RGB", (sum(im.width for _, im in scaled) + 30, 340), (255, 255, 255))
x = 0
for name, im in scaled:
    canvas.paste(im, (x, 0))
    x += im.width + 10
out = os.path.join(HERE, "..", "..", "files", "night-depth-v0.4", "app_preview_v04.png")
canvas.save(out)
print("preview:", out, canvas.size)
