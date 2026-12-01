#!/usr/bin/env python3
"""Build the V0.4 multi-area app: inject the zone manifest into the
template and write files/night-depth-v0.4/index.html. Payload files
(data-base.js, zone-<id>.js) are produced by build_payloads.py."""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "files", "night-depth-v0.4")
FAILED_NAMES = {"otoumi": "音海", "takahama": "高浜", "tsunegami": "常神",
                "tsuruga": "敦賀", "echizen": "越前"}


def main():
    metas = json.load(open(os.path.join(OUT, "zones-manifest.json"),
                           encoding="utf-8"))
    failed = []
    for zid, nm in FAILED_NAMES.items():
        rp = os.path.join(HERE, "areas", f"{zid}_result.json")
        rmse = None
        if os.path.exists(rp):
            r = json.load(open(rp))
            vm = r.get("split_track", {}).get("valid_metrics")
            if vm:
                rmse = vm["rmse"]
        failed.append({"id": zid, "name": nm, "rmse": rmse})
    manifest = {"zones": metas, "failed": failed}
    tpl = open(os.path.join(HERE, "app_template_v04.html"), encoding="utf-8").read()
    assert "__ZONE_MANIFEST__" in tpl
    html = tpl.replace("__ZONE_MANIFEST__",
                       json.dumps(manifest, ensure_ascii=False))
    path = os.path.join(OUT, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print("built", path, len(html), "bytes; zones:",
          [m["id"] for m in metas], "; failed:", [f["id"] for f in failed])


if __name__ == "__main__":
    main()
