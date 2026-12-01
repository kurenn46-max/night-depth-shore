#!/usr/bin/env python3
"""Per-area Sentinel-2 preparation for the mission SDB zones.

For one area: search Earth Search STAC for the lowest-cloud summer
Sentinel-2 L2A scene covering the AOI, read B02/B03/SCL via the
proven minimal COG reader (survey003/cog.py), and save the Stumpf
ratio grid + SCL + axes to mission/areas/<name>_s2.npz.
No account needed. Usage: prep_s2.py <area-name>
"""
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
S3 = os.path.join(HERE, "..", "survey003")
sys.path.insert(0, S3)
from cog import read_cog_window  # noqa: E402

AREAS = {
    "maizuru":  (135.360, 135.410, 35.490, 35.520),
    "otoumi":   (135.480, 135.530, 35.520, 35.550),
    "takahama": (135.520, 135.570, 35.480, 35.510),
    "obama":    (135.725, 135.785, 35.485, 35.525),
    "tsunegami": (135.805, 135.865, 35.605, 35.645),
    "tsuruga":  (136.020, 136.085, 35.635, 35.685),
    "echizen":  (135.920, 135.990, 35.945, 35.995),
}
STAC = "https://earth-search.aws.element84.com/v1/search"


def search(aoi):
    lon0, lon1, lat0, lat1 = aoi
    feats = []
    # Summer windows only (Jun-Sep), matching the Wada proof conditions.
    for year in (2024, 2025, 2026):
        body = {
            "collections": ["sentinel-2-l2a"],
            "bbox": [lon0, lat0, lon1, lat1],
            "datetime": f"{year}-06-01T00:00:00Z/{year}-09-30T23:59:59Z",
            "limit": 100,
            "query": {"eo:cloud_cover": {"lt": 15}},
        }
        req = urllib.request.Request(STAC, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            feats += json.load(r)["features"]
    feats.sort(key=lambda f: f["properties"]["eo:cloud_cover"])
    return feats


def main():
    import numpy as np

    name = sys.argv[1]
    aoi = AREAS[name]
    feats = search(aoi)
    if not feats:
        print(json.dumps({"area": name, "status": "no-scene"}))
        return 1
    f = feats[0]
    props = f["properties"]
    assets = f["assets"]
    out = {}
    grids = {}
    axes = {}
    for band in ["blue", "green", "scl"]:
        url = assets[band]["href"]
        arr, lons, lats = read_cog_window(url, aoi[0], aoi[2], aoi[1], aoi[3])
        grids[band] = arr
        axes[band] = (lons, lats)
        out[f"{band}_shape"] = arr.shape
    blue = grids["blue"].astype(np.float64)
    green = grids["green"].astype(np.float64)
    # SCL is 20 m native, the bands are 10 m: resample SCL onto the
    # blue grid by nearest neighbour on the returned coordinate axes.
    blons, blats = axes["blue"]
    slons, slats = axes["scl"]
    ci = np.clip(np.searchsorted(slons, blons), 0, len(slons) - 1)
    ri = np.clip(np.searchsorted(-slats, -blats), 0, len(slats) - 1)
    scl_on_blue = grids["scl"][np.ix_(ri, ci)]
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.log(blue) / np.log(green)
    os.makedirs(os.path.join(HERE, "areas"), exist_ok=True)
    np.savez_compressed(
        os.path.join(HERE, "areas", f"{name}_s2.npz"),
        ratio=ratio, scl=scl_on_blue, blue=grids["blue"], green=grids["green"],
        lons=blons, lats=blats,
        aoi=np.array(aoi), scene=np.array([f["id"]]),
        cloud=np.array([props["eo:cloud_cover"]]),
        datetime=np.array([props["datetime"]]))
    print(json.dumps({"area": name, "status": "ok", "scene": f["id"],
                      "cloud": props["eo:cloud_cover"],
                      "datetime": props["datetime"],
                      "shape": list(ratio.shape)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
