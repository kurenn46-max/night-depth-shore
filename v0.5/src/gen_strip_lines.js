#!/usr/bin/env node
/* V0.5: strip contour segments via the PROVEN V0.4 core marching
 * squares. Distance contours use the SIGNED shore-distance field (so
 * the 10 m line exists); depth contours use a 3x3-smoothed depth
 * field (contour-only smoothing, disclosed). Segments are delta
 * encoded (Int32, degrees x1e5) into strip-lines.js. */
"use strict";
const fs = require("fs");

const V05 = __dirname;
const meta = JSON.parse(fs.readFileSync(V05 + "/strip_meta.json", "utf8"));
const N = meta.rows * meta.cols;
function loadF32(name) {
  const b = fs.readFileSync(V05 + "/" + name);
  return new Float32Array(b.buffer, b.byteOffset, N);
}
const R100 = meta.rows100, C100 = meta.cols100;
function loadF32b(name, n) { const b = fs.readFileSync(V05 + "/" + name);
  return new Float32Array(b.buffer, b.byteOffset, n); }
const depthSm = loadF32b("strip_depth_smooth_100.bin", R100 * C100);
const sdist = loadF32b("strip_sdist_100.bin", R100 * C100);

const html = fs.readFileSync(
  "/home/hatch/workspace/goals/night-depth-v1-0/files/night-depth-v0.4/index.html", "utf8");
const coreSrc = html.match(/<script id="core">([\s\S]*?)<\/script>/)[1];
const windowShim = {};
const baseJs = fs.readFileSync(
  "/home/hatch/workspace/goals/night-depth-v1-0/files/night-depth-v0.4/data-base.js", "utf8");
new Function("window", baseJs)(windowShim);
new Function("window", coreSrc)(windowShim);
const CORE = windowShim.DEPTH_CORE;

const grid = {
  rows: R100, cols: C100,
  depthAt(r, c) { const v = depthSm[r * C100 + c]; return Number.isFinite(v) ? v : null; },
  distAt(r, c) { const v = sdist[r * C100 + c]; return Number.isFinite(v) ? v : null; },
  lonOfCol(c) { return meta.lon0 + (c + 0.5) * meta.dlon * 2; },
  latOfRow(r) { return meta.lat1 - (r + 0.5) * meta.dlat * 2; },
};

function encode(segs) {
  const arr = new Int32Array(segs.length * 4);
  let px = 0, py = 0;
  segs.forEach((s, i) => {
    const x0 = Math.round(s[0][0] * 1e5), y0 = Math.round(s[0][1] * 1e5);
    const x1 = Math.round(s[1][0] * 1e5), y1 = Math.round(s[1][1] * 1e5);
    arr[i * 4] = x0 - px; arr[i * 4 + 1] = y0 - py;
    arr[i * 4 + 2] = x1 - x0; arr[i * 4 + 3] = y1 - y0;
    px = x1; py = y1;
  });
  return Buffer.from(arr.buffer, arr.byteOffset, arr.byteLength).toString("base64");
}

const out = { dist: {}, depth: {} };
for (const lv of [10, 30, 50, 100, 200, 300]) {
  const segs = CORE.marchingField(grid, (r, c) => {
    const v = grid.distAt(r, c);
    return (v !== null && v >= -60 && v <= 520) ? v : null;
  }, lv);
  out.dist[lv] = encode(segs);
  console.log("dist", lv, segs.length, "segments");
}
for (const lv of [5, 10, 20]) {
  const segs = CORE.marchingField(grid, (r, c) => {
    const d = grid.depthAt(r, c); const v = grid.distAt(r, c);
    return (d !== null && v !== null && v >= -10 && v <= 520) ? d : null;
  }, lv);
  out.depth[lv] = encode(segs);
  console.log("depth", lv, segs.length, "segments");
}
const js = "window.STRIP_LINES_ENC = " + JSON.stringify(out) + ";\n" +
  "window.decodeStripLines = function(){\n" +
  "  function dec(b64){ var bin = atob(b64); var buf = new Uint8Array(bin.length);\n" +
  "    for (var i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);\n" +
  "    var a = new Int32Array(buf.buffer); var segs = []; var px = 0, py = 0;\n" +
  "    for (var j = 0; j < a.length; j += 4){ var x0 = px + a[j], y0 = py + a[j+1];\n" +
  "      var x1 = x0 + a[j+2], y1 = y0 + a[j+3]; px = x1; py = y1;\n" +
  "      segs.push([[x0/1e5, y0/1e5],[x1/1e5, y1/1e5]]); } return segs; }\n" +
  "  var out = {dist: {}, depth: {}};\n" +
  "  for (var k in window.STRIP_LINES_ENC.dist) out.dist[k] = dec(window.STRIP_LINES_ENC.dist[k]);\n" +
  "  for (var k in window.STRIP_LINES_ENC.depth) out.depth[k] = dec(window.STRIP_LINES_ENC.depth[k]);\n" +
  "  return out; };\n";
const OUT = "/home/hatch/workspace/goals/night-depth-v1-0/files/night-depth-v0.5/strip-lines.js";
fs.writeFileSync(OUT, js);
console.log("strip-lines.js", fs.statSync(OUT).size, "bytes");
