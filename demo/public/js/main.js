import { SNAPSHOT } from "./config.js";
import { initTheme } from "./theme.js";
import { sourceDef, small, credit, logo, MAX_ZOOM } from "./basemap.js";
import { state, addLayers, useLimit, paint, setBase, pick, score, build, url, preload } from "./map.js";
import { STEPS, COUNTY, ROUTE, fill } from "./tour.js";
import { figure, badge, units } from "./figures.js";
import { intro } from "./intro.js";

const $ = (id) => document.getElementById(id), LAST = STEPS.length - 1;
const el = (tag, cls = "", text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const still = matchMedia("(prefers-reduced-motion: reduce)");
let map, meta, all, drive, stats, byId = new Map(), step = 0, ready = false, queued = 0, driving;

const repaint = () => { if (!ready || queued) return; queued = requestAnimationFrame(() => { queued = 0; paint(map); legend(); if (openSite) details(openSite); }); };
const base = () => { setBase(map); thumb(); credits(); };
function credits() {
  const parts = credit(state.sat, map.getCenter(), map.getZoom()).map((c) => { if (typeof c === "string") return c; const a = el("a", "", c[0]); a.href = c[1]; a.target = "_blank"; a.rel = "noopener"; return a; });
  $("credit").replaceChildren(...parts.flatMap((c, i) => (i ? [", ", c] : [c])));
}
// The map stays on the county: it can move a little past what the whole-county view shows, and no further out.
function lock() {
  const [w, s, e, n] = meta.bbox, { clientWidth: x, clientHeight: y } = map.getContainer(), M = maplibregl.MercatorCoordinate;
  const a = M.fromLngLat([w, n]), b = M.fromLngLat([e, s]), pad = 48, zoom = Math.log2(Math.min((x - pad) / (b.x - a.x), (y - pad) / (b.y - a.y)) / 512), out = 0.25;
  const px = 512 * 2 ** (zoom - out), hx = (x / px / 2) * 1.05, hy = (y / px / 2) * 1.05, cx = (a.x + b.x) / 2, cy = (a.y + b.y) / 2;
  map.setMinZoom(zoom - out); map.setMaxBounds([new M(cx - hx, cy + hy).toLngLat(), new M(cx + hx, cy - hy).toLngLat()]);
}
// A step's text, with its link (if it has one) on the words themselves.
function prose(text, link) {
  const i = link ? text.indexOf(link[0]) : -1; $("body").textContent = i < 0 ? text : text.slice(0, i);
  if (i >= 0) { const a = el("a", "", link[0]); a.href = link[1]; a.target = "_blank"; a.rel = "noopener"; $("body").append(a, text.slice(i + link[0].length)); }
}
// The corner square shows the other map, from the tile under the middle of this one.
function thumb() {
  const z = Math.max(2, Math.min(15, Math.round(map.getZoom()))), c = map.getCenter(), n = 2 ** z, r = (c.lat * Math.PI) / 180, b = $("basemap");
  const x = Math.floor(((c.lng + 180) / 360) * n), y = Math.floor(((1 - Math.asinh(Math.tan(r)) / Math.PI) / 2) * n);
  b.style.backgroundImage = `url("${small(!state.sat).replace("{z}", z).replace("{x}", x).replace("{y}", y)}")`;
  b.title = state.sat ? "Topo map" : "Satellite"; b.setAttribute("aria-label", state.sat ? "Switch to topo map" : "Switch to satellite");
}
const tables = {};
async function loadSites() {
  const n = state.limit; ctx.sites = null;
  const t = await (tables[n] ||= fetch(url(`s${n}/sites.json`), { priority: "low" }).then((r) => r.json()).catch(() => { delete tables[n]; }));
  if (!t || n !== state.limit) return;   // the slider has moved on
  ctx.sites = t.rows.map((r) => Object.fromEntries(t.cols.map((c, i) => [c, r[i]]))); byId = new Map(ctx.sites.map((p) => [p.id, p]));
  if (["weigh", "explore"].includes(STEPS[step].fig)) redraw();
}
const redraw = () => { const at = document.activeElement && document.activeElement.id; words(); if (at === "limit") $("limit").focus(); };   // stay on the slider
function limit(n) {
  state.limit = n; stats = { ...all, ...all.by[n] }; closeSite(); loadSites();
  if (ready) { useLimit(map); paint(map); ahead(); }
  redraw();
}
// Sites for the close-up step and roads for the last one, while the first steps are being read.
function ahead() {
  const close = STEPS.find((s) => s.fig === "weigh").camera, d = `s${state.limit}/tiles/`;
  preload(map, [{ dir: d + "patches", zooms: [11, 12, 13], camera: close }, { dir: d + "cells", zooms: [13, 14], camera: close }, { dir: "tiles/roads", zooms: [11, 12, 13], camera: close }, { dir: "tiles/roads", zooms: [9], camera: STEPS[LAST].camera }]);
}
// Metres from every site to the drive, worked out once for each slope limit.
const away = new WeakMap();
function toRoute(list) {
  if (!away.has(list)) {
    const kx = 111320 * Math.cos((35.4 * Math.PI) / 180), ky = 110950, r = drive.map(([x, y]) => [x * kx, y * ky]);
    away.set(list, new Map(list.map((p) => {
      const x = p.lon * kx, y = p.lat * ky; let best = Infinity;
      for (let i = 1; i < r.length; i++) {
        const [ax, ay] = r[i - 1], dx = r[i][0] - ax, dy = r[i][1] - ay, t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1)));
        best = Math.min(best, (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2);
      }
      return [p.id, Math.sqrt(best)];
    })));
  }
  return away.get(list);
}
function routeView() {
  const x = drive.map((c) => c[0]), y = drive.map((c) => c[1]), d = (state.miles * 1.609344) / 111;   // the search distance, in degrees
  map.fitBounds([[Math.min(...x) - d * 1.2, Math.min(...y) - d], [Math.max(...x) + d * 1.2, Math.max(...y) + d]], { padding: { top: 24, left: 24, right: 24, bottom: 48 }, duration: still.matches ? 0 : 1200 });
}
async function mode(on) {
  if (on) await driving;
  Object.assign(state, { route: on, min: 0, wild: true }); closeSite(); words();
  $("fig").querySelector(".modes [aria-pressed=true]").focus({ preventScroll: true });
  if (ready) { paint(map); legend(); if (on) routeView(); else move(STEPS[LAST].camera); }
}
const ctx = { state, sites: null, repaint, base, limit, mode, toRoute, routeView: () => ready && routeView(), open: (p, fly) => openAt(p, fly) };

const squaresTo = () => (state.route ? 11 : 11.5);   // the zoom where squares give way to sites
function legend() {
  const rows = { land: [["land", "Forest Service and BLM land"]], flat: [["land", "Flat ground"]], rules: [["poppy", "Flat, inside the monument"], ["land", "Flat, everywhere else"]],
    score: null }[state.view];
  const box = $("legend"); box.replaceChildren(); box.classList.toggle("route", state.route);
  if (rows) for (const [c, t] of rows) { const r = el("div", "row"); r.append(el("i", c), el("span", "", t)); box.append(r); }
  else { const r = el("div", "ramp"); [0, 30, 45, 60, 75].forEach((n, i) => { const k = el("span", "", n); k.prepend(el("i", "s" + i)); r.append(k); }); box.append(el("b", "", "Score"), r); }
  if (["flat", "rules"].includes(state.view) && map.getZoom() < squaresTo()) { const d = el("div", "dens"); d.setAttribute("aria-label", "Squares go from little site area to a lot"); d.append(el("span", "", "Less site area")); for (let k = 0; k < 4; k++) d.append(el("i", "d" + k)); d.append(el("span", "", "More")); box.append(d); }
}

let openSite = null, from = null;
function details(p) {
  const s = score(p, state.w), box = $("site"), top = el("div", "top"), x = el("button", "x", "×"), dl = el("dl");
  x.type = "button"; x.setAttribute("aria-label", "Close site details"); x.onclick = closeSite;
  top.append(badge(s), el("b", "", "Score"), x);
  for (const [k, v] of [["Flatness", Math.round(p.t)], ["Accessibility", Math.round(p.a)], ["Flat area", units.acres(p.area)], ["Average slope", `${p.slope}%`], ["Nearest road", units.dist(p.r)], ["Wilderness", p.w ? "Yes, on foot only" : "No"]]) dl.append(el("dt", "", k), el("dd", "", v));
  const a = el("a", "", "Open in Google Maps"); a.href = `https://www.google.com/maps/search/?api=1&query=${p.lat},${p.lon}`; a.target = "_blank"; a.rel = "noopener";
  box.replaceChildren(top, dl, a); box.hidden = false;
}
function openAt(p, fly) {
  openSite = p; from = document.activeElement; details(p); pick(map, p.id);
  if (fly) move({ center: [p.lon, p.lat], zoom: 15 });
}
function closeSite() { if (!openSite) return; openSite = null; $("site").hidden = true; pick(map, null); if (from && from.isConnected) from.focus(); }

function move(cam) {
  if (!cam) return;
  const duration = still.matches ? 0 : 2200, b = meta.bbox;
  if (cam === COUNTY) map.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding: 24, duration });
  else map.flyTo({ ...cam, duration, essential: false });
}
function show(i, focus = true) {
  step = Math.max(0, Math.min(LAST, i)); const s = STEPS[step];
  closeSite();
  Object.assign(state, { view: s.view, camps: !!s.camps, min: 0, wild: true, roads: s.view === "score", route: false }); if (step < STEPS.findIndex((x) => x.fig === "weigh")) state.w = 0.55;
  if (step === 0 && state.limit !== all.default) limit(all.default);
  words();
  $("back").disabled = step === 0; $("next").textContent = step === LAST ? "Start over" : "Next"; $("skip").hidden = step === LAST;
  $("scroll").scrollTop = 0; if (focus) $("title").focus({ preventScroll: true });
  if (ready) { paint(map); legend(); move(s.camera); }
}
function words() {
  const s = STEPS[step];
  $("step-no").textContent = `${step + 1} of ${STEPS.length}`; $("title").textContent = fill(s.title, stats); prose(state.route ? ROUTE : fill(s.body, stats), s.link);
  $("note").hidden = !s.note; $("note").textContent = s.note || "";
  $("fig").replaceChildren(figure(s.fig, stats, ctx));
}

async function boot() {
  const line = document.querySelector(".credits");   // the credit can wrap: the key and corner square sit above it
  new ResizeObserver(() => line.parentElement.style.setProperty("--credit", `${line.offsetHeight}px`)).observe(line);
  const get = (f) => fetch(SNAPSHOT + f).then((r) => r.json());
  [meta, all] = await Promise.all([get("meta.json"), get("stats.json")]); build.id = meta.build; state.limit = all.default; stats = { ...all, ...all.by[all.default] };
  $("snap").textContent = `Analyzed ${new Date(meta.snapshot + "T12:00").toLocaleDateString("en-US", { month: "long", year: "numeric" })}.`;
  $("next").onclick = () => show(step === LAST ? 0 : step + 1); $("back").onclick = () => show(step - 1); $("skip").onclick = () => show(LAST);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") return closeSite();
    if (e.target.closest("input,#map,svg")) return;
    if (e.key === "ArrowRight" && step < LAST) show(step + 1); if (e.key === "ArrowLeft" && step) show(step - 1);
  });
  show(0, false); intro(); loadSites();
  driving = fetch("route.json", { priority: "low" }).then((r) => r.json()).then((g) => { drive = g.features.find((f) => f.properties.kind === "line").geometry.coordinates; });
  if (!window.maplibregl) await new Promise((r) => $("maplibre").addEventListener("load", r));   // the words don't wait for the map
  const [w, s, e, n] = meta.bbox;
  map = new maplibregl.Map({ container: "map", attributionControl: false, bounds: [[w, s], [e, n]], fitBoundsOptions: { padding: 24 }, maxZoom: MAX_ZOOM, renderWorldCopies: false, pitchWithRotate: false, dragRotate: false,
    style: { version: 8, sources: { base: sourceDef(false) }, layers: [{ id: "base", type: "raster", source: "base" }] } });
  map.touchZoomRotate.disableRotation(); window.__map = map; lock(); map.on("resize", lock); credits(); $("logo").hidden = !logo;
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
  map.once("style.load", () => {   // not "load": that waits for every map tile
    addLayers(map); ready = true; thumb(); map.on("moveend", () => { thumb(); credits(); }); $("basemap").onclick = () => { state.sat = !state.sat; base(); }; paint(map); legend(); if (step) move(STEPS[step].camera); document.body.dataset.ready = "1";
    let early = false; const once = () => { if (!early) { early = true; ahead(); } }; map.once("idle", once); setTimeout(once, 2500);
    let far = map.getZoom() < squaresTo(); map.on("zoom", () => { const f = map.getZoom() < squaresTo(); if (f !== far) { far = f; legend(); } });
    map.on("click", (ev) => {
      if (state.view === "land") return;
      const hit = map.queryRenderedFeatures(ev.point, { layers: ["cells", "patches"] })[0], p = hit && byId.get(hit.properties.id);
      if (p) openAt({ ...p, lon: ev.lngLat.lng, lat: ev.lngLat.lat }, false);
      else if (map.getZoom() < squaresTo() && map.queryRenderedFeatures(ev.point, { layers: ["bins"] })[0]) move({ center: ev.lngLat, zoom: 13 }); else closeSite();
    });
  });
  initTheme(() => { if (ready) { paint(map); legend(); } });
}
boot();
