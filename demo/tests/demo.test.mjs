import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync, existsSync } from "node:fs";
import { join, relative } from "node:path";
import { STEPS, COUNTY, fill } from "../public/js/tour.js";

const PUB = new URL("../public/", import.meta.url).pathname;
const read = (p) => readFileSync(join(PUB, p), "utf8");
const walk = (d) => readdirSync(d).flatMap((n) => { const p = join(d, n); return statSync(p).isDirectory() ? walk(p) : [p]; });
const files = walk(PUB);

test("required files exist", () => {
  for (const f of ["index.html", "_headers", "robots.txt", "sitemap.xml", "favicon.svg", "vendor/maplibre-gl.js", "vendor/maplibre-gl.css",
    "snapshot/meta.json", "snapshot/stats.json", "snapshot/monument.geojson", "snapshot/camps.geojson", "snapshot/tiles/roads"]) assert.ok(existsSync(join(PUB, f)), f);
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

const all = JSON.parse(read("snapshot/stats.json")), LIMITS = Object.keys(all.by);
test("snapshot covers the county and its numbers agree with each other", () => {
  const [w, s, e, n] = JSON.parse(read("snapshot/meta.json")).bbox;
  assert.ok(w >= -121.4 && e <= -119.4 && s >= 34.8 && n <= 35.85, "bbox is the county");
  assert.deepEqual(LIMITS, ["4", "6", "8", "10", "12"]);
  assert.ok(all.slope6_loss > 0 && all.slope10_gain > 0);
  let last = 0;
  for (const n of LIMITS) {
    const stats = all.by[n], { cols, rows } = JSON.parse(read(`snapshot/s${n}/sites.json`));
    for (const f of ["bins.geojson", "tiles/cells", "tiles/patches"]) assert.ok(existsSync(join(PUB, `snapshot/s${n}/${f}`)), `${n}% ${f}`);
    assert.equal(rows.length, stats.sites);
    assert.deepEqual(cols, ["id", "t", "a", "area", "slope", "r", "w", "lon", "lat"]);
    assert.ok(stats.left_mi2 > last, "a steeper limit leaves more ground"); last = stats.left_mi2;
    assert.ok(all.land_mi2 > stats.flat_mi2 && stats.flat_mi2 > stats.left_mi2);
    assert.ok(Math.abs(stats.by_road.reduce((a, r) => a + r[1], 0) - 100) <= 2, "distances add up to 100%");
    assert.ok(stats.camps_hit <= all.camps);
    // the chart's numbers, worked out again from the sites
    const top = (k) => new Set(rows.map((r) => [k * r[1] + (1 - k) * r[2], r[0]]).sort((a, b) => +b[0].toFixed(6) - +a[0].toFixed(6) || a[1] - b[1]).slice(0, 100).map((x) => x[1]));
    const ref = top(0.55);
    for (const [k, kept] of stats.overlap) assert.ok(Math.abs([...top(k)].filter((x) => ref.has(x)).length - kept) <= 1, `${n}%, weight ${k}`);
  }
});

test("the example route has its line and all five search distances", () => {
  const f = JSON.parse(read("route.json")).features, mi = (k) => f.filter((x) => x.properties.kind === k).map((x) => x.properties.mi);
  assert.equal(mi("line").length, 1);
  for (const k of ["edge", "outside"]) assert.deepEqual(mi(k), [0.25, 0.5, 1, 2, 3]);
});

test("size budget (Workers static assets: 20,000 files, 25 MiB each)", () => {
  const total = files.reduce((a, f) => a + statSync(f).size, 0);
  assert.ok(files.length < 12000, `${files.length} files`);
  assert.ok(Math.max(...files.map((f) => statSync(f).size)) < 20 * 2 ** 20, "a file is near the 25 MiB limit");
  assert.ok(total < 200e6, `demo is ${(total / 1e6).toFixed(1)} MB`);
});

test("every step has words with real numbers, a known view and an in-county camera", () => {
  const map = read("js/map.js") + read("js/main.js"), figs = read("js/figures.js"), [w, s, e, n] = JSON.parse(read("snapshot/meta.json")).bbox;
  for (const st of STEPS) for (const lim of LIMITS) {
    const stats = { ...all, ...all.by[lim] };
    assert.ok(!/[{}]|undefined|NaN/.test(fill(st.title, stats) + fill(st.body, stats) + (st.note || "")), st.title);
    assert.ok(st.view === "flat" || map.includes(`"${st.view}"`), st.view);
    assert.ok(st.fig === "explore" || figs.includes(`name === "${st.fig}"`), st.fig);
    if (st.camera && st.camera !== COUNTY) { const [x, y] = st.camera.center; assert.ok(x > w && x < e && y > s && y < n, st.title); }
    if (st.link) { assert.match(st.link[1], /^https:/); assert.ok(st.body.includes(st.link[0]), `the link's words are not in the text: ${st.title}`); }
  }
});

test("every colour in components comes from a token (no hex outside tokens.css)", () => {
  for (const f of ["css/app.css"]) assert.ok(!/#[0-9a-fA-F]{3,8}\b/.test(read(f)), f);
});
