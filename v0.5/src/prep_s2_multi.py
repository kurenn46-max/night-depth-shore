#!/usr/bin/env python3
"""V0.5 SDB improvement: multi-scene median composite + Hedley
sun-glint correction, for areas that failed the single-scene proof.
Same AOIs and the same downstream validation protocol; only the
ratio grid changes. Usage: prep_s2_multi.py <area> [n_scenes]"""
import json
import os
import sys
import urllib.request

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MIS = os.path.join(HERE, "..", "mission")
sys.path.insert(0, os.path.join(MIS, "..", "survey003"))
sys.path.insert(0, MIS)
from cog import read_cog_window  # noqa: E402
from prep_s2 import AREAS, search  # noqa: E402

_S = np.load(os.path.join(HERE, "strip50.npz"))
STRIP = {"depth": _S["depth"], "lon0": _S["lon0"], "lat1": _S["lat1"], "dlon": _S["dlon"], "dlat": _S["dlat"]}


def gmrt_depth(lon, lat):
    c = int((lon - float(STRIP["lon0"])) / float(STRIP["dlon"]))
    r = int((float(STRIP["lat1"]) - lat) / float(STRIP["dlat"]))
    if 0 <= r < STRIP["depth"].shape[0] and 0 <= c < STRIP["depth"].shape[1]:
        return STRIP["depth"][r, c]
    return np.nan


def deglint(band, nir, deep_mask):
    """Hedley et al. (2005): regress band on NIR over deep water,
    subtract slope * (NIR - NIR_ref). Returns corrected band."""
    x = nir[deep_mask].astype(np.float64)
    y = band[deep_mask].astype(np.float64)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 200:
        return band.astype(np.float64), 0.0
    slope, _ = np.polyfit(x[ok], y[ok], 1)
    ref = np.percentile(x[ok], 5)
    return band.astype(np.float64) - slope * (nir.astype(np.float64) - ref), float(slope)


def main():
    name = sys.argv[1]
    n_scenes = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    aoi = AREAS[name]
    feats = search(aoi)
    # distinct dates only, lowest cloud first
    seen, chosen = set(), []
    for f in feats:
        d = f["properties"]["datetime"][:10]
        if d in seen:
            continue
        seen.add(d)
        chosen.append(f)
        if len(chosen) >= n_scenes:
            break
    print(f"{name}: {len(chosen)} scenes")
    ratios, waters, metas = [], [], []
    ref_axes = None
    for f in chosen:
        assets = f["assets"]
        grids, axes = {}, {}
        for band in ["blue", "green", "nir", "scl"]:
            arr, lons, lats = read_cog_window(assets[band]["href"],
                                              aoi[0], aoi[2], aoi[1], aoi[3])
            grids[band] = arr
            axes[band] = (lons, lats)
        blons, blats = axes["blue"]
        if ref_axes is None:
            ref_axes = (blons, blats)
        # SCL (20 m) onto the blue grid, as in prep_s2
        slons, slats = axes["scl"]
        ci = np.clip(np.searchsorted(slons, blons), 0, len(slons) - 1)
        ri = np.clip(np.searchsorted(-slats, -blats), 0, len(slats) - 1)
        scl = grids["scl"][np.ix_(ri, ci)]
        # deep-water mask for deglint: SCL water + GMRT depth > 20 m
        deep = np.zeros(scl.shape, dtype=bool)
        for r in range(scl.shape[0]):
            for c in range(scl.shape[1]):
                if scl[r, c] == 6:
                    d = gmrt_depth(blons[c], blats[r])
                    deep[r, c] = np.isfinite(d) and d > 20
        blue_c, s1 = deglint(grids["blue"], grids["nir"], deep)
        green_c, s2 = deglint(grids["green"], grids["nir"], deep)
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = np.log(np.clip(blue_c, 1, None)) / np.log(np.clip(green_c, 1, None))
        ratios.append(ratio)
        waters.append(scl == 6)
        metas.append({"scene": f["id"], "cloud": f["properties"]["eo:cloud_cover"],
                      "datetime": f["properties"]["datetime"],
                      "deglint_slopes": [round(s1, 4), round(s2, 4)],
                      "deep_px": int(deep.sum())})
        print("  ", metas[-1])
    R = np.stack(ratios)
    with np.errstate(invalid="ignore"):
        med = np.nanmedian(np.where(np.isfinite(R), R, np.nan), axis=0)
    water_votes = np.sum(waters, axis=0)
    scl_out = np.where(water_votes >= (len(chosen) // 2 + 1), 6, 0).astype(np.uint8)
    blons, blats = ref_axes
    np.savez_compressed(
        os.path.join(MIS, "areas", f"{name}_s2multi.npz"),
        ratio=med, scl=scl_out, lons=blons, lats=blats,
        aoi=np.array(aoi), scene=np.array([m["scene"] for m in metas]),
        meta=np.array([json.dumps(metas)]))
    print(json.dumps({"area": name, "status": "ok", "scenes": len(chosen),
                      "shape": list(med.shape)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
