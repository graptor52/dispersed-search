import { SNAPSHOT } from "./config.js";
import { initTheme } from "./theme.js";
import { sourceDef, credit, MAX_ZOOM } from "./basemap.js";
import { state, addLayers, useLimit, paint, setBase, pick, score } from "./map.js";
import { STEPS, COUNTY, fill } from "./tour.js";
import { figure, badge, units } from "./figures.js";

const $ = (id) => document.getElementById(id), LAST = STEPS.length - 1;
const el = (tag, cls = "", text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const still = matchMedia("(prefers-reduced-motion: reduce)");
let map, meta, all, stats, sites, byId, step = 0, ready = false, queued = 0;

const repaint = () => { if (!ready || queued) return; queued = requestAnimationFrame(() => { queued = 0; paint(map); legend(); if (openSite) details(openSite); }); };
const base = () => { if (ready) { setBase(map); thumb(); } $("credit").textContent = credit(state.sat); };
// The corner square shows the other map, from the tile under the middle of this one.
function thumb() {
  const z = Math.max(2, Math.min(15, Math.round(map.getZoom()))), c = map.getCenter(), n = 2 ** z, r = (c.lat * Math.PI) / 180, b = $("basemap");
  const x = Math.floor(((c.lng + 180) / 360) * n), y = Math.floor(((1 - Math.asinh(Math.tan(r)) / Math.PI) / 2) * n);
  b.style.backgroundImage = `url("${sourceDef(!state.sat).tiles[0].replace("{z}", z).replace("{x}", x).replace("{y}", y)}")`;
  b.title = state.sat ? "Topo map" : "Satellite"; b.setAttribute("aria-label", state.sat ? "Switch to topo map" : "Switch to satellite");
}
const tables = {};
async function loadSites() {
  const n = state.limit, t = await (tables[n] ||= fetch(`${SNAPSHOT}s${n}/sites.json`).then((r) => r.json()));
  if (n !== state.limit) return false;   // the slider has moved on
  sites = t.rows.map((r) => Object.fromEntries(t.cols.map((c, i) => [c, r[i]]))); byId = new Map(sites.map((p) => [p.id, p])); ctx.sites = sites;
  stats = { ...all, ...all.by[n] }; return true;
}
async function limit(n) {
  state.limit = n; if (!(await loadSites())) return;
  closeSite(); if (ready) { useLimit(map); paint(map); }
  words(); const i = $("fig").querySelector("input"); if (i) i.focus();   // the figure was redrawn: stay on the slider
}
const ctx = { state, repaint, base, limit, open: (p, fly) => openAt(p, fly) };

function legend() {
  const rows = { land: [["land", "Forest Service and BLM land"]], flat: [["land", "Flat ground"]], rules: [["poppy", "Flat, inside the monument"], ["land", "Flat, everywhere else"]],
    reach: [["land", "Flat, within 300 ft of a road"], ["far", "Flat, farther away"], ["dash", "Wilderness"]],
    score: null }[state.view];
  const box = $("legend"); box.replaceChildren();
  if (rows) for (const [c, t] of rows) { const r = el("div", "row"); r.append(el("i", c), el("span", "", t)); box.append(r); }
  else { const r = el("div", "ramp"); [0, 30, 45, 60, 75].forEach((n, i) => { const k = el("span", "", n); k.prepend(el("i", "s" + i)); r.append(k); }); box.append(el("b", "", "Score"), r); }
  if (state.view !== "land" && map.getZoom() < 11.5) { const d = el("div", "dens"); d.setAttribute("aria-label", "Fainter squares have less flat ground in them"); d.append(el("span", "", "Less flat ground")); for (const o of [0.5, 0.75, 1]) { const i = el("i"); i.style.opacity = o; d.append(i); } d.append(el("span", "", "More")); box.append(d); }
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
  Object.assign(state, { view: s.view, camps: !!s.camps, min: 0, wild: true, roads: false }); if (step < 4) state.w = 0.55;
  if (step === 0 && state.limit !== all.default) return limit(all.default).then(() => show(0, focus));
  words();
  $("back").disabled = step === 0; $("next").textContent = step === LAST ? "Start over" : "Next"; $("skip").hidden = step === LAST;
  $("scroll").scrollTop = 0; if (focus) $("title").focus({ preventScroll: true });
  if (ready) { paint(map); legend(); move(s.camera); }
}
function words() {
  const s = STEPS[step];
  $("step-no").textContent = `${step + 1} of ${STEPS.length}`; $("title").textContent = fill(s.title, stats); $("body").textContent = fill(s.body, stats);
  $("note").hidden = !s.note; $("note").textContent = s.note || "";
  if (s.link) { const a = el("a", "", s.link[0]); a.href = s.link[1]; a.target = "_blank"; a.rel = "noopener"; $("body").append(" ", a, "."); }
  $("fig").replaceChildren(figure(s.fig, stats, ctx)); $("more").hidden = step !== LAST;
}

async function boot() {
  const get = (f) => fetch(SNAPSHOT + f).then((r) => r.json());
  [meta, all] = await Promise.all([get("meta.json"), get("stats.json")]); state.limit = all.default; await loadSites();
  $("snap").textContent = `Measured ${new Date(meta.snapshot + "T12:00").toLocaleDateString("en-US", { month: "long", year: "numeric" })}.`; base();
  $("next").onclick = () => show(step === LAST ? 0 : step + 1); $("back").onclick = () => show(step - 1); $("skip").onclick = () => show(LAST);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") return closeSite();
    if (e.target.closest("input,#map,svg")) return;
    if (e.key === "ArrowRight" && step < LAST) show(step + 1); if (e.key === "ArrowLeft" && step) show(step - 1);
  });
  show(0, false);
  const [w, s, e, n] = meta.bbox;
  map = new maplibregl.Map({ container: "map", attributionControl: false, bounds: [[w, s], [e, n]], fitBoundsOptions: { padding: 24 }, minZoom: 6.5, maxZoom: MAX_ZOOM,
    maxBounds: [[w - 1.5, s - 1.2], [e + 1.5, n + 1.2]], pitchWithRotate: false, dragRotate: false,
    style: { version: 8, sources: { base: sourceDef(false) }, layers: [{ id: "base", type: "raster", source: "base" }] } });
  map.touchZoomRotate.disableRotation(); window.__map = map;
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
  map.once("style.load", () => {   // not "load": that waits for every map tile
    addLayers(map); ready = true; thumb(); map.on("moveend", thumb); $("basemap").onclick = () => { state.sat = !state.sat; base(); }; paint(map); legend(); if (step) move(STEPS[step].camera); document.body.dataset.ready = "1";
    let far = map.getZoom() < 11.5; map.on("zoom", () => { const f = map.getZoom() < 11.5; if (f !== far) { far = f; legend(); } });
    map.on("click", (ev) => {
      if (state.view === "land") return;
      const hit = map.queryRenderedFeatures(ev.point, { layers: ["cells", "patches"] })[0], p = hit && byId.get(hit.properties.id);
      if (p) openAt({ ...p, lon: ev.lngLat.lng, lat: ev.lngLat.lat }, false);
      else if (map.getZoom() < 11.5 && map.queryRenderedFeatures(ev.point, { layers: ["bins"] })[0]) move({ center: ev.lngLat, zoom: 13 }); else closeSite();
    });
  });
  initTheme(() => { if (ready) { paint(map); legend(); } });
}
boot();
