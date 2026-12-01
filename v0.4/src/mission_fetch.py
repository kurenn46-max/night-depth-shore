#!/usr/bin/env python3
"""One-process mission fetch: device-flow auth, cache backup, then
atl24x for all areas in the SAME session (no scaleout call - the
provisioner 401 is what cleared the token cache last time).

Saves mission/areas/<name>_atl24.csv per area. Token values are
never printed.
"""
import csv
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
S3 = os.path.join(HERE, "..", "survey003")
sys.path.insert(0, os.path.join(S3, "pylibs"))

from sliderule import sliderule  # noqa: E402

AREAS = {
    "maizuru":  (135.360, 135.410, 35.490, 35.520),
    "otoumi":   (135.480, 135.530, 35.520, 35.550),
    "takahama": (135.520, 135.570, 35.480, 35.510),
    "obama":    (135.725, 135.785, 35.485, 35.525),
    "tsunegami": (135.805, 135.865, 35.605, 35.645),
    "tsuruga":  (136.020, 136.085, 35.635, 35.685),
    "echizen":  (136.030, 136.100, 35.950, 36.000),
}
PAD = 0.03


def main():
    session = sliderule.create_session(is_public=True, trust_env=True)
    login_url = "https://login.slideruleearth.io"
    rsps = session._Session__deviceflow(login_url, timeout=850, force_login=False)
    if not rsps or rsps.get("status") != "success":
        print(json.dumps({"auth": "FAILED"}), flush=True)
        return 1
    session.ps_metadata = rsps["metadata"]
    session.ps_access_token = rsps["token"]
    import time
    now = time.time()
    session.ps_token_exp = int(((rsps["metadata"]["exp"] - now) / 2) + now)
    print(json.dumps({"auth": "success"}), flush=True)
    # Backup the cache immediately (the client clears it on a 401).
    cache = os.path.expanduser("~/.cache/sliderule/ps_access_token.json")
    backup = os.path.join(S3, "token_backup.json")
    if os.path.exists(cache):
        shutil.copyfile(cache, backup)
        os.chmod(backup, 0o600)
        print(json.dumps({"cache_backup": "saved"}), flush=True)

    outdir = os.path.join(HERE, "areas")
    os.makedirs(outdir, exist_ok=True)
    for name, (lon0, lon1, lat0, lat1) in AREAS.items():
        poly = [{"lon": lon0 - PAD, "lat": lat0 - PAD},
                {"lon": lon1 + PAD, "lat": lat0 - PAD},
                {"lon": lon1 + PAD, "lat": lat1 + PAD},
                {"lon": lon0 - PAD, "lat": lat1 + PAD},
                {"lon": lon0 - PAD, "lat": lat0 - PAD}]
        parms = {"poly": poly, "atl24": {"class_ph": [40], "compact": False}}
        try:
            gdf = sliderule.run("atl24x", parms, session=session)
        except Exception as e:
            print(json.dumps({"area": name, "status": f"error: {e}"[:160]}), flush=True)
            continue
        rows = []
        if gdf is not None and len(gdf):
            import pandas as pd

            df = pd.DataFrame(gdf.drop(columns="geometry"))
            lons = gdf.geometry.x.values
            lats = gdf.geometry.y.values
            for i in range(len(df)):
                sh, oh = df["surface_h"].iloc[i], df["ortho_h"].iloc[i]
                if sh is None or oh is None:
                    continue
                rows.append({"lon": float(lons[i]), "lat": float(lats[i]),
                             "depth": float(sh) - float(oh),
                             "rgt": int(df["rgt"].iloc[i]) if "rgt" in df else -1,
                             "cycle": int(df["cycle"].iloc[i]) if "cycle" in df else -1})
        path = os.path.join(outdir, f"{name}_atl24.csv")
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["lon", "lat", "depth", "rgt", "cycle"])
            w.writeheader()
            w.writerows(rows)
        print(json.dumps({"area": name, "status": "ok", "points": len(rows)}), flush=True)
    print(json.dumps({"done": True}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
