#!/usr/bin/env python3
"""Independent verifier for the V0.4 mission app (separate
implementation from the builder): decodes the payload JS files in
Python and compares EVERY cell against the source npz data, checks
the HTML structure and required UI strings."""
import base64
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "files", "night-depth-v0.4")
checks = []


def check(cond, name):
    checks.append((bool(cond), name))
    if not cond:
        print("FAIL:", name)


def js_json(path, varname):
    txt = open(path, encoding="utf-8").read()
    m = re.search(re.escape(varname) + r"\s*=\s*(\{.*?\});?\s*$", txt, re.S | re.M)
    return json.loads(m.group(1))


# --- base payload: full comparison vs base_grid.npz ---
base_txt = open(os.path.join(OUT, "data-base.js"), encoding="utf-8").read()
meta = json.loads(re.search(r"window\.BASE_META = (\{.*?\});", base_txt).group(1))
b64 = re.search(r'window\.BASE_B64 = "([^"]+)"', base_txt).group(1)
arr = np.frombuffer(base64.b64decode(b64), dtype=np.uint8).reshape(meta["rows"], meta["cols"])
src = np.load(os.path.join(HERE, "base_grid.npz"))
check(np.array_equal(arr, src["base"]), "base grid identical to source npz")
check(abs(meta["lon0"] - float(src["lon0"])) < 1e-9, "base lon0")
check(abs(meta["lat1"] - float(src["lat_top"])) < 1e-9, "base lat1")

# --- zone payloads: full comparison vs cropped source npz ---
manifest = json.load(open(os.path.join(OUT, "zones-manifest.json"), encoding="utf-8"))
check([m["id"] for m in manifest] == ["maizuru", "wada", "obama"],
      "manifest zones = maizuru/wada/obama (validation PASS areas only)")
for m in manifest:
    zid = m["id"]
    z = js_json(os.path.join(OUT, f"zone-{zid}.js"), f'window.ZONE_DATA["{zid}"]')
    srcz = np.load(os.path.join(HERE, "areas", f"{zid}_zone.npz"))
    d, dist = srcz["depth"], srcz["dist"]
    valid = np.argwhere(d != -9999)
    r0, r1 = valid[:, 0].min(), valid[:, 0].max()
    c0, c1 = valid[:, 1].min(), valid[:, 1].max()
    dec_d = np.frombuffer(base64.b64decode(z["depthB64"]), dtype="<i2").reshape(z["rows"], z["cols"])
    dec_s = np.frombuffer(base64.b64decode(z["distB64"]), dtype="<u2").reshape(z["rows"], z["cols"])
    check(np.array_equal(dec_d, d[r0:r1 + 1, c0:c1 + 1]), f"{zid} depth grid identical")
    check(np.array_equal(dec_s, dist[r0:r1 + 1, c0:c1 + 1]), f"{zid} dist grid identical")
    check(z["rows"] == r1 - r0 + 1 and z["cols"] == c1 - c0 + 1, f"{zid} cropped dims")
    check(abs(z["rmse"] - float(srcz["valid_rmse"])) < 1e-6, f"{zid} rmse matches validation")
    check(z["n"] == int(srcz["valid_n"]), f"{zid} valid_n matches")
    check(len(z["points"]) > 0, f"{zid} has measured points")

# failed areas must NOT have zone files
for zid in ["otoumi", "takahama", "tsunegami", "tsuruga", "echizen"]:
    check(not os.path.exists(os.path.join(OUT, f"zone-{zid}.js")),
          f"no zone file for failed area {zid}")
    r = json.load(open(os.path.join(HERE, "areas", f"{zid}_result.json")))
    vm = r["split_track"].get("valid_metrics")
    check(vm is None or vm["rmse"] > 2.0, f"{zid} indeed failed (RMSE > 2 or insufficient)")

# --- HTML structure ---
html = open(os.path.join(OUT, "index.html"), encoding="utf-8").read()
check("__ZONE_MANIFEST__" not in html, "manifest placeholder replaced")
man = json.loads(re.search(r"var ZONE_MANIFEST = (\{.*?\});", html).group(1))
check(len(man["zones"]) == 3 and len(man["failed"]) == 5, "injected manifest 3 zones + 5 failed")
for token in ["NIGHT DEPTH｜舞鶴〜越前", "推定データ・航海利用不可", "データ未取得",
              "詳細ゾーン", "広域データ", "検証RMSE", "data-base.js",
              "leaflet@1.9.4", "cyberjapandata.gsi.go.jp"]:
    check(token in html, f"token present: {token}")
scripts = re.findall(r"<script(?![^>]*src=)[^>]*>([\s\S]*?)</script>", html)
check(len(scripts) == 2, "exactly 2 inline scripts (core + UI)")
check(html.count("</script>") == 4, "script tags balanced (2 external + 2 inline)")

failed = [n for ok_, n in checks if not ok_]
print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed")
sys.exit(1 if failed else 0)
