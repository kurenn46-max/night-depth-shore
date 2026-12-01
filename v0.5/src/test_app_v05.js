"use strict";
/* NIGHT DEPTH V0.4 (mission) Node test suite.
 * Cross-checks the built app's core + payload files against fixtures
 * generated from the source npz data. Run: node test_app_v04.js */
const fs = require("fs");
const path = require("path");
const OUT = path.join(__dirname, "..", "..", "files", "night-depth-v0.5");
const FX = JSON.parse(fs.readFileSync(path.join(__dirname, "test_fixture_v05.json"), "utf8"));

global.window = globalThis;
eval(fs.readFileSync(path.join(OUT, "data-base.js"), "utf8"));
for (const zid of ["maizuru", "takahama", "wada", "obama"])
  eval(fs.readFileSync(path.join(OUT, `zone-${zid}.js`), "utf8"));

const html = fs.readFileSync(path.join(OUT, "index.html"), "utf8");
const coreSrc = html.match(/<script id="core">([\s\S]*?)<\/script>/)[1];
eval(coreSrc);
const C = window.DEPTH_CORE;

let pass = 0, fail = 0;
function ok(cond, name) {
  if (cond) { pass++; }
  else { fail++; console.log("FAIL:", name); }
}
function eq(a, b, name) { ok(a === b, `${name} (got ${a}, want ${b})`); }
function near(a, b, tol, name) { ok(a !== null && Math.abs(a - b) <= tol, `${name} (got ${a}, want ${b}±${tol})`); }

// --- base grid decode vs source ---
eq(C.BASE.rows, FX.base.rows, "base rows");
eq(C.BASE.cols, FX.base.cols, "base cols");
let seaCount = 0;
for (let r = 0; r < C.BASE.rows; r++) for (let c = 0; c < C.BASE.cols; c++)
  if (C.BASE.depthAt(r, c) !== null) seaCount++;
eq(seaCount, FX.base.sea_cells, "base sea cell count");
for (const [r, c, v] of FX.base.samples)
  eq(C.BASE.depthAt(r, c), v, `base sample r${r} c${c}`);
if (FX.base.land_rc)
  eq(C.BASE.depthAt(FX.base.land_rc[0], FX.base.land_rc[1]), null, "base land is nodata");

// --- zones decode vs source ---
const grids = {};
for (const zid of Object.keys(FX.zones)) {
  const z = C.addZoneFieldMethods(C.makeZoneGrid(window.ZONE_DATA[zid]));
  grids[zid] = z;
  const fx = FX.zones[zid];
  eq(z.rows, fx.rows, `${zid} rows`);
  eq(z.cols, fx.cols, `${zid} cols`);
  let valid = 0, neg = 0;
  for (let r = 0; r < z.rows; r++) for (let c = 0; c < z.cols; c++) {
    const d = z.depthAt(r, c);
    if (d !== null) { valid++; if (d < 0) neg++; }
  }
  eq(valid, fx.valid_cells, `${zid} valid cells`);
  eq(neg, fx.neg_cells, `${zid} negative cells (source truth)`);
  for (const [r, c, dm, dist] of fx.samples) {
    near(z.depthAt(r, c), dm, 0.051, `${zid} depth r${r} c${c}`);
    eq(z.distAt(r, c), dist, `${zid} dist r${r} c${c}`);
  }
  // displayDepth clamps negatives for display only
  eq(C.displayDepth(-0.7), 0, `${zid} displayDepth clamp`);
  // medianAt exists and stays within the local range
  const [sr, sc] = fx.samples[0];
  const med = z.medianAt(sr, sc);
  ok(med !== null && Math.abs(med - z.depthAt(sr, sc)) <= 3, `${zid} medianAt sane`);
  // gradientAt finite where valid
  ok(z.gradientAt(sr, sc) !== null, `${zid} gradientAt finite`);
}

// --- marching squares: bilinear on-level endpoint property ---
function bilinearCheck(grid, level, name) {
  const segs = C.marching(grid, level);
  ok(segs.length > 0, `${name} level ${level} has segments`);
  let bad = 0;
  for (const s of segs) for (const p of s) {
    // p = [lon, lat]; sample the field bilinearly around the point's cell
    const fc = (p[0] - grid.lon0) / grid.dlon - 0.5;
    const fr = (grid.lat1 - p[1]) / grid.dlat - 0.5;
    const c0 = Math.floor(fc), r0 = Math.floor(fr);
    const v00 = grid.depthAt(r0, c0), v01 = grid.depthAt(r0, c0 + 1);
    const v10 = grid.depthAt(r0 + 1, c0), v11 = grid.depthAt(r0 + 1, c0 + 1);
    if ([v00, v01, v10, v11].some(v => v === null)) continue;
    const tx = fc - c0, ty = fr - r0;
    const val = (v00 * (1 - tx) + v01 * tx) * (1 - ty) + (v10 * (1 - tx) + v11 * tx) * ty;
    if (Math.abs(val - level) > 0.35) bad++;
  }
  eq(bad, 0, `${name} level ${level} endpoints on-level`);
  return segs.length;
}
bilinearCheck(grids.obama, 5, "obama");
bilinearCheck(grids.maizuru, 5, "maizuru");
bilinearCheck(grids.wada, 2, "wada");
// base 20 m contour exists offshore; 10 m contour must not cross land cells
const baseSegs20 = bilinearCheck(C.BASE, 20, "base");
// wada max depth 8.47 m: level 10 must be empty, level 8 nearly empty
eq(C.marching(grids.wada, 10).length, 0, "wada 10m contour honestly empty");
ok(C.marching(grids.wada, 8).length <= 6, "wada 8m contour tiny");

// --- tiers (same fixed design as V0.3) ---
eq(C.tierForZoom(13), "wide", "tier z13");
eq(C.tierForZoom(14), "mid", "tier z14");
eq(C.tierForZoom(16), "detail", "tier z16");
eq(JSON.stringify(C.levelsForTier("wide")), "[5]", "wide levels");
eq(JSON.stringify(C.levelsForTier("detail")), "[1,2,3,5,7]", "detail levels");
eq(JSON.stringify(C.BASE_LEVELS), "[10,20,30,50]", "base levels");

// --- colours: bands + deep extension, monotone darkening ---
const lum = rgb => 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2];
let prev = Infinity, mono = true;
for (const d of [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 17, 25, 40, 80]) {
  const L = lum(C.colorForDepth(d));
  if (L > prev + 0.01) mono = false;
  prev = L;
}
ok(mono, "colour luminance decreases with depth");
eq(C.colorForDepth(null), null, "colour of nodata");

// --- label sampler invariants on obama (full bounds) ---
{
  const z = grids.obama;
  const labels = C.sampleLabels(z, 90, C.cellPxAtZoom(z, 17), 50,
    z.bounds[1], z.bounds[0], z.bounds[3], z.bounds[2]);
  ok(labels.length > 0 && labels.length <= 50, "obama labels within cap");
  let spacingOk = true;
  const stride = Math.max(3, Math.min(240, Math.round(90 / Math.max(0.2, C.cellPxAtZoom(z, 17)))));
  for (let i = 0; i < labels.length; i++) for (let j = i + 1; j < labels.length; j++) {
    const dx = labels[i]._c - labels[j]._c, dy = labels[i]._r - labels[j]._r;
    if (dx * dx + dy * dy < Math.pow(stride * 0.85, 2)) spacingOk = false;
  }
  ok(spacingOk, "obama label min spacing");
  ok(labels.every(l => l.depth >= 0), "labels clamped non-negative");
}

// --- tap priority geometry: zone contains / base offshore / land ---
{
  const ob = grids.obama;
  const ctr = [ (ob.bounds[1] + ob.bounds[3]) / 2, (ob.bounds[0] + ob.bounds[2]) / 2 ];
  ok(ob.contains(ctr[0], ctr[1]), "obama contains its centre");
  const offshore = C.BASE.cellAt(135.90, 35.75);
  ok(offshore && offshore.depth >= 30, "offshore base depth >= 30 m");
  if (FX.base.land_rc) {
    const lr = FX.base.land_rc;
    eq(C.BASE.cellAt(C.BASE.lonOfCol(lr[1]), C.BASE.latOfRow(lr[0])), null,
       "inland cell centre has no base depth");
  }
}

// --- profile: reversal symmetry + same-point guard (metamorphic) ---
{
  const z = grids.wada;
  // find two valid cells ~200 m apart inside wada
  let a = null, b = null;
  outer:
  for (let r = 10; r < z.rows - 10; r += 7) for (let c = 10; c < z.cols - 10; c += 7) {
    if (z.depthAt(r, c) === null) continue;
    for (let c2 = c + 15; c2 < Math.min(z.cols - 5, c + 30); c2++) {
      if (z.depthAt(r, c2) !== null) {
        a = [z.latOfRow(r), z.lonOfCol(c)]; b = [z.latOfRow(r), z.lonOfCol(c2)];
        break outer;
      }
    }
  }
  ok(a && b, "profile endpoints found");
  const p1 = C.sampleProfile(z, a, b, 10);
  const p2 = C.sampleProfile(z, b, a, 10);
  near(p1.length, p2.length, 0.01, "profile length symmetric");
  let sym = p1.pts.length === p2.pts.length;
  if (sym) for (let i = 0; i < p1.pts.length; i++) {
    const q = p2.pts[p2.pts.length - 1 - i];
    if ((p1.pts[i].depth === null) !== (q.depth === null)) sym = false;
    else if (p1.pts[i].depth !== null && Math.abs(p1.pts[i].depth - q.depth) > 0.051) sym = false;
  }
  ok(sym, "profile reversal symmetry");
  const p0 = C.sampleProfile(z, a, a, 10);
  eq(p0.length, 0, "same-point profile length 0");
  ok(p0.pts.every(p => p.depth === null || isFinite(p.depth)), "same-point profile finite");
}

// --- UTM distance sanity (vs haversine-grade references) ---
near(C.distM([35.49, 135.56], [35.49, 135.57]), 906, 12, "0.01 deg lon at 35.5N ~ 906 m");
near(C.distM([35.49, 135.56], [35.50, 135.56]), 1109, 12, "0.01 deg lat ~ 1109 m");

// --- mutation kill: tier boundary tampering must be caught ---
{
  const mutated = coreSrc.replace('if (z <= 13) return "wide";', 'if (z <= 12) return "wide";');
  ok(mutated !== coreSrc, "mutation applied");
  const fn = new Function("window", mutated + "\nreturn window.DEPTH_CORE;");
  const MC = fn({ BASE_META: window.BASE_META, BASE_B64: window.BASE_B64, ZONE_DATA: window.ZONE_DATA });
  ok(MC.tierForZoom(13) !== "wide", "mutation killed: tier boundary detected");
}

// --- manifest sanity ---
eq(C.ZONE_MANIFEST.zones.length, 4, "manifest has 4 zones");
eq(C.ZONE_MANIFEST.failed.length, 4, "manifest lists 4 non-zone areas");
ok(C.ZONE_MANIFEST.failed.every(f => f.rmse === null || f.rmse > 2.0),
   "every non-zone area indeed failed the 2 m criterion");

// --- V0.5 strip payload: decode + tap lookup vs source fixture ---
eval(fs.readFileSync(path.join(OUT, "data-strip.js"), "utf8"));
eval(fs.readFileSync(path.join(OUT, "strip-lines.js"), "utf8"));
// extract the shipped UI helpers (b64Bytes, stripCellAt) verbatim
const uiScripts = [...html.matchAll(/<script(?![^>]*src=)[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const uiSrc = uiScripts[uiScripts.length - 1];
const fnSrc = uiSrc.slice(uiSrc.indexOf("function b64Bytes"),
                          uiSrc.indexOf("function renderStripCanvas"));
eval(fnSrc + "\nglobal.b64Bytes = b64Bytes; global.stripCellAt = stripCellAt;");   // shipped code, verbatim
const SM = window.STRIP_META;
eq(SM.rows, FX.strip.rows, "strip rows");
eq(SM.cols, FX.strip.cols, "strip cols");
eq(SM.count, FX.strip.count, "strip cell count");
const sIdxB = b64Bytes(window.STRIP_IDX), sDstB = b64Bytes(window.STRIP_DST);
const stripObj = {
  meta: SM,
  idx: new Int32Array(sIdxB.buffer, 0, sIdxB.length / 4),
  dep: b64Bytes(window.STRIP_DEP),
  dst: new Uint16Array(sDstB.buffer, 0, sDstB.length / 2),
};
global.strip = stripObj;
let depSum = 0, dstSum = 0, increasing = true;
for (let k = 0; k < stripObj.idx.length; k++) {
  depSum += stripObj.dep[k]; dstSum += stripObj.dst[k];
  if (k && stripObj.idx[k] <= stripObj.idx[k - 1]) increasing = false;
}
eq(depSum, FX.strip.dep_sum, "strip depth sum matches source");
eq(dstSum, FX.strip.dst_sum, "strip dist sum matches source");
ok(increasing, "strip index strictly increasing (binary search valid)");
for (const [r, c, dep, dst] of FX.strip.samples) {
  const lon = SM.lon0 + (c + 0.5) * SM.dlon, lat = SM.lat1 - (r + 0.5) * SM.dlat;
  const cell = stripCellAt(lon, lat);
  ok(cell !== null && cell.depth === dep && cell.dist === dst,
     `strip tap at r${r} c${c} (got ${JSON.stringify(cell)}, want ${dep}m/${dst}m)`);
}
eq(stripCellAt(135.60, 35.42), null, "strip: inland point has no cell");
// strip contour lines decode (shipped decoder)
const SL = window.decodeStripLines();
for (const lv of [10, 30, 50, 100, 200, 300])
  ok(SL.dist[lv] && SL.dist[lv].length > 500, `strip dist lines ${lv}m present`);
ok(SL.dist[10].length > 1000, "strip 10 m shore-distance line exists");
for (const lv of [5, 10, 20])
  ok(SL.depth[lv] && SL.depth[lv].length > 300, `strip depth lines ${lv}m present`);
let inBounds = true;
for (const grp of [SL.dist, SL.depth]) for (const lv of Object.keys(grp))
  for (const s of grp[lv]) for (const p of s)
    if (p[0] < 135.1 || p[0] > 136.4 || p[1] < 35.2 || p[1] > 36.2) inBounds = false;
ok(inBounds, "strip line coords within region bounds");

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
