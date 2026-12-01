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
OUT = os.path.join(HERE, "..", "..", "files", "night-depth-v0.5")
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
src = np.load(os.path.join(HERE, "..", "mission", "base_grid.npz"))
check(np.array_equal(arr, src["base"]), "base grid identical to source npz")
check(abs(meta["lon0"] - float(src["lon0"])) < 1e-9, "base lon0")
check(abs(meta["lat1"] - float(src["lat_top"])) < 1e-9, "base lat1")

# --- zone payloads: full comparison vs cropped source npz ---
manifest = json.load(open(os.path.join(OUT, "zones-manifest.json"), encoding="utf-8"))
check([m["id"] for m in manifest] == ["maizuru", "takahama", "wada", "obama"],
      "manifest zones = maizuru/takahama/wada/obama (validation PASS areas only)")
for m in manifest:
    zid = m["id"]
    z = js_json(os.path.join(OUT, f"zone-{zid}.js"), f'window.ZONE_DATA["{zid}"]')
    srcz = np.load(os.path.join(HERE, "..", "mission", "areas", f"{zid}_zone.npz"))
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
for zid in ["otoumi", "tsunegami", "tsuruga", "echizen"]:
    check(not os.path.exists(os.path.join(OUT, f"zone-{zid}.js")),
          f"no zone file for failed area {zid}")
    r = json.load(open(os.path.join(HERE, "..", "mission", "areas", f"{zid}_result.json")))
    vm = r["split_track"].get("valid_metrics")
    check(vm is None or vm["rmse"] > 2.0, f"{zid} indeed failed (RMSE > 2 or insufficient)")

# --- HTML structure ---
html = open(os.path.join(OUT, "index.html"), encoding="utf-8").read()
check("__ZONE_MANIFEST__" not in html, "manifest placeholder replaced")
man = json.loads(re.search(r"var ZONE_MANIFEST = (\{.*?\});", html).group(1))
check(len(man["zones"]) == 4 and len(man["failed"]) == 4, "injected manifest 4 zones + 4 failed")
for token in ["NIGHT DEPTH｜舞鶴〜越前", "推定データ・航海利用不可", "データ未取得",
              "詳細ゾーン", "広域データ", "検証RMSE", "data-base.js", "岸際データ", "data-strip.js", "strip-lines.js",
              "leaflet@1.9.4", "cyberjapandata.gsi.go.jp"]:
    check(token in html, f"token present: {token}")
scripts = re.findall(r"<script(?![^>]*src=)[^>]*>([\s\S]*?)</script>", html)
check(len(scripts) == 2, "exactly 2 inline scripts (core + UI)")
check(html.count("</script>") == 4, "script tags balanced (2 external + 2 inline)")

# --- V0.5 strip payload: full comparison vs strip50.npz ---
strip_txt = open(os.path.join(OUT, "data-strip.js"), encoding="utf-8").read()
smeta = json.loads(re.search(r"window\.STRIP_META = (\{.*?\});", strip_txt).group(1))
S = np.load(os.path.join(HERE, "strip50.npz"))
sdepth, sdist = S["depth"], S["dist"]
smask = np.isfinite(sdepth) & (sdist <= 520)
exp_idx = np.flatnonzero(smask).astype("<i4")
exp_dep = np.clip(np.round(sdepth.ravel()[exp_idx.astype(np.int64)]), 0, 250).astype(np.uint8)
exp_dst = np.clip(np.round(sdist.ravel()[exp_idx.astype(np.int64)]), 0, 65535).astype("<u2")
dec_idx = np.frombuffer(base64.b64decode(
    re.search(r'window\.STRIP_IDX = "([^"]+)"', strip_txt).group(1)), dtype="<i4")
dec_dep = np.frombuffer(base64.b64decode(
    re.search(r'window\.STRIP_DEP = "([^"]+)"', strip_txt).group(1)), dtype=np.uint8)
dec_dst = np.frombuffer(base64.b64decode(
    re.search(r'window\.STRIP_DST = "([^"]+)"', strip_txt).group(1)), dtype="<u2")
check(np.array_equal(dec_idx, exp_idx), "strip cell index set identical to source")
check(np.array_equal(dec_dep, exp_dep), "strip depths identical to source (every cell)")
check(np.array_equal(dec_dst, exp_dst), "strip shore distances identical to source (every cell)")
check(smeta["count"] == len(exp_idx), "strip meta count")
check(abs(smeta["lon0"] - float(S["lon0"])) < 1e-9 and abs(smeta["lat1"] - float(S["lat1"])) < 1e-9,
      "strip meta axes")

# --- V0.5 strip lines: decode (Python port of the shipped decoder) ---
lines_txt = open(os.path.join(OUT, "strip-lines.js"), encoding="utf-8").read()
enc = json.loads(re.search(r"window\.STRIP_LINES_ENC = (\{.*?\});\s*$", lines_txt, re.S | re.M).group(1))


def dec_lines(b64):
    a = np.frombuffer(base64.b64decode(b64), dtype="<i4")
    segs, px, py = [], 0, 0
    for j in range(0, len(a), 4):
        x0, y0 = px + int(a[j]), py + int(a[j + 1])
        x1, y1 = x0 + int(a[j + 2]), y0 + int(a[j + 3])
        px, py = x1, y1
        segs.append(((x0 / 1e5, y0 / 1e5), (x1 / 1e5, y1 / 1e5)))
    return segs


for lv in ["10", "30", "50", "100", "200", "300"]:
    segs = dec_lines(enc["dist"][lv])
    check(len(segs) > 500, f"strip dist lines {lv}m present ({len(segs)})")
check(len(dec_lines(enc["dist"]["10"])) > 1000, "strip 10 m distance line exists")
for lv in ["5", "10", "20"]:
    segs = dec_lines(enc["depth"][lv])
    check(len(segs) > 300, f"strip depth lines {lv}m present ({len(segs)})")
all_in = True
for grp in enc.values():
    for b64 in grp.values():
        for s in dec_lines(b64):
            for lon, lat in s:
                if not (135.1 <= lon <= 136.4 and 35.2 <= lat <= 36.2):
                    all_in = False
check(all_in, "strip line coords within region bounds")

# --- V0.5 method-improvement provenance ---
tm = json.load(open(os.path.join(HERE, "..", "mission", "areas", "takahama_result_multi.json")))
check(tm["split_track"]["valid_metrics"]["rmse"] <= 2.0,
      "takahama PASSED with multi-scene+deglint (RMSE <= 2, criterion unchanged)")
tz = np.load(os.path.join(HERE, "..", "mission", "areas", "takahama_zone.npz"))
check(abs(float(tz["valid_rmse"]) - tm["split_track"]["valid_metrics"]["rmse"]) < 1e-6,
      "takahama zone provenance = multi-scene validation")
tg = json.load(open(os.path.join(HERE, "..", "mission", "areas", "tsunegami_result_multi.json")))
check(tg["split_track"]["valid_metrics"]["rmse"] > 2.0,
      "tsunegami still fails even with multi-scene+deglint (honestly not a zone)")

failed = [n for ok_, n in checks if not ok_]
print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed")
sys.exit(1 if failed else 0)
