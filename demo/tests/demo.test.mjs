import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync, existsSync } from "node:fs";
import { join, relative } from "node:path";
import { STEPS } from "../public/js/tour.js";

const PUB = new URL("../public/", import.meta.url).pathname;
const read = (p) => readFileSync(join(PUB, p), "utf8");
const walk = (d) => readdirSync(d).flatMap((n) => { const p = join(d, n); return statSync(p).isDirectory() ? walk(p) : [p]; });
const files = walk(PUB);

test("required files exist", () => {
  for (const f of ["index.html", "_headers", "robots.txt", "sitemap.xml", "favicon.svg", "vendor/maplibre-gl.js", "vendor/maplibre-gl.css",
    "snapshot/meta.json", "snapshot/spots.json", "snapshot/bins.geojson", "snapshot/tiles/cells", "snapshot/tiles/patches"]) assert.ok(existsSync(join(PUB, f)), f);
});

test("page is self-hosted apart from fonts and map tiles", () => {
  const html = read("index.html");
  assert.ok(!/unpkg|jsdelivr|cdnjs/.test(html), "no CDN scripts");
  assert.match(html, /<html lang="en">/);
  for (const m of html.matchAll(/<a [^>]*href="https?:[^"]*"[^>]*>/g)) assert.match(m[0], /target="_blank"[^>]*rel="[^"]*noopener/, m[0]);
});

test("public-safe: no email, phone, workers.dev or secret tokens", () => {
  for (const f of files.filter((f) => /\.(html|js|css|json|jsonc|md|txt|xml|svg)$/.test(f) && !f.includes("/vendor/") && !f.includes("/snapshot/tiles/"))) {
    const t = readFileSync(f, "utf8"), rel = relative(PUB, f);
    assert.ok(!/[\w.+-]+@[\w-]+\.[\w.]+/.test(t), `email in ${rel}`);
    assert.ok(!/\b\d{3}[-. ]\d{3}[-. ]\d{4}\b/.test(t), `phone in ${rel}`);
    assert.ok(!/workers\.dev/.test(t), `workers.dev in ${rel}`);
    assert.ok(!/\bsk\.[A-Za-z0-9_-]{20,}/.test(t), `secret token in ${rel}`);
  }
});

test("Mapbox token, if set, is a public pk. token", () => {
  const m = read("js/config.js").match(/MAPBOX_TOKEN = "([^"]*)"/);
  assert.ok(m, "MAPBOX_TOKEN declared");
  assert.ok(m[1] === "" || /^pk\./.test(m[1]));
});

test("snapshot is SLO County-locked and complete", () => {
  const meta = JSON.parse(read("snapshot/meta.json"));
  const [w, s, e, n] = meta.bbox;
  assert.ok(w >= -121.4 && e <= -119.4 && s >= 34.8 && n <= 35.85, "bbox inside SLO County area");
  assert.ok(meta.n_spots > 500 && meta.snapshot);
  const { cols, rows } = JSON.parse(read("snapshot/spots.json"));
  assert.equal(rows.length, meta.n_spots);
  for (const k of ["id", "score", "score_best", "terrain_score", "access_score", "area_m2", "acc_near_pct", "acc_far_pct", "land_owner", "land_designation", "wild", "road_status"])
    assert.ok(cols.includes(k), k);
  assert.ok(rows.every((r) => r.length === cols.length));
});

test("size budget (Workers static assets: 20,000 files, 25 MiB each)", () => {
  const total = files.reduce((a, f) => a + statSync(f).size, 0);
  assert.ok(files.length < 12000, `${files.length} files`);
  assert.ok(Math.max(...files.map((f) => statSync(f).size)) < 20 * 2 ** 20, "a file is near the 25 MiB limit");
  assert.ok(total < 200e6, `demo is ${(total / 1e6).toFixed(1)} MB`);
});

test("tour steps reference real modes, layer groups and in-bounds cameras", () => {
  const layersSrc = read("js/layers.js");
  const groups = [...layersSrc.match(/export const GROUPS = \{([\s\S]*?)\};/)[1].matchAll(/(\w+):/g)].map((m) => m[1]);
  const modes = [...layersSrc.match(/export const MODES = \{([\s\S]*?)\n\};/)[1].matchAll(/^  (\w+): \{/gm)].map((m) => m[1]);
  const [w, s, e, n] = JSON.parse(read("snapshot/meta.json")).bbox;
  assert.ok(STEPS.length >= 5);
  assert.equal(STEPS.filter((x) => x.last).length, 1);
  for (const st of STEPS) {
    assert.ok(st.title && st.body);
    assert.ok(modes.includes(st.mode), st.mode);
    for (const g of st.layers) assert.ok(groups.includes(g), g);
    const pts = st.camera.bounds ?? [st.camera.center];
    for (const [x, y] of pts) assert.ok(x > w && x < e && y > s && y < n, `${st.title} camera outside study area`);
  }
});

test("every colour in components comes from a token (no hex outside tokens.css)", () => {
  for (const f of ["css/app.css"]) assert.ok(!/#[0-9a-fA-F]{3,8}\b/.test(read(f)), f);
});
