#!/usr/bin/env python3
"""V0.5 step 1: build the 50 m coastal strip from the GMRT grid.
Outputs strip50.npz: depth (float32, +m, NaN where no data),
dist (float32 m from shore), axes. Sea = elevation < 0."""
import numpy as np
from PIL import Image
from scipy import ndimage

M = "/home/hatch/workspace/goals/night-depth-v1-0/hidden_files/mission"
im = Image.open(f"{M}/gmrt_region.tif")
a = np.array(im, dtype=np.float32)          # elevation, sea negative
DLON = 0.000549567694633463
DLAT = 0.00044631866231961887
LON0 = 135.14913927865268                    # left edge
LAT1 = 36.12079447623293                     # top edge
CELL_LAT = DLAT * 110960.0                   # ~49.5 m
CELL_LON = DLON * 111320.0 * np.cos(np.radians(35.8))  # ~49.6 m
print(f"grid {a.shape}, cell {CELL_LAT:.1f} x {CELL_LON:.1f} m")

sea = a < 0
# distance from shore for sea cells (distance to nearest land cell)
dist = ndimage.distance_transform_edt(sea, sampling=(CELL_LAT, CELL_LON))
depth = np.where(sea, -a, np.nan).astype(np.float32)

strip = sea & (dist <= 520)
print("strip cells (<=520m):", int(strip.sum()))
print("strip depth percentiles:", np.nanpercentile(depth[strip], [5, 50, 95]).round(1))
# gaps: NaN inside the sea area near shore (should be none if mask==data)
gaps = np.isnan(a) & (ndimage.distance_transform_edt(~np.isnan(a), sampling=(CELL_LAT, CELL_LON)) <= 520)
print("NaN cells within 520m of data edge:", int(gaps.sum()))

np.savez_compressed("/home/hatch/workspace/goals/night-depth-v1-0/hidden_files/v05/strip50.npz",
                    depth=depth, dist=dist.astype(np.float32), sea=sea,
                    lon0=LON0, lat1=LAT1, dlon=DLON, dlat=DLAT)
print("saved strip50.npz")

# Compare current 200 m base vs 50 m strip along shore-normal samples:
# count valid depth samples at target distances on a coarse set of shore points
b = np.load(f"{M}/base_grid.npz")
base = b["base"]
print("base grid:", base.shape, "sea cells:", int((base != 255).sum()))
