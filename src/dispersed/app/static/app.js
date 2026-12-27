"use strict";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const TOKEN = new URLSearchParams(location.search).get("t");
// the one score scale, for spots and squares (same as export.CLASSES)
const RAMP = [[0, "#f1e6b0"], [30, "#e3c84f"], [45, "#a9c455"], [60, "#4f9a45"], [75, "#14602f"]];
const ramp = (expr) => ["step", expr, RAMP[0][1], ...RAMP.slice(1).flat()];
const color = (score) => RAMP.filter(([lo]) => score >= lo).pop()[1];
const badge = (tag, score) => { const b = el(tag, "score" + (score >= 75 ? " hi" : ""), fmt(score)); b.style.setProperty("--c", color(score)); return b; };
const special = (name) => { const d = el("p", "special"); d.append(el("b", "", "Special area: check local rules"), el("span", "", name)); return d; };
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const sz = (mb) => (mb < 1 ? `${Math.max(1, Math.round(mb * 1000))} KB` : mb < 1000 ? `${Math.round(mb)} MB` : `${(mb / 1000).toFixed(1)} GB`);

async function api(path, body, method) {
  const r = await fetch(path, { method: method || (body === undefined ? "GET" : "POST"), headers: { "X-Token": TOKEN, "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  const j = await r.json().catch(() => ({ error: "The app stopped answering. Is the terminal still running dispersed?" }));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
const withT = (p, q = {}) => p + "?" + new URLSearchParams({ t: TOKEN, ...q });
const notice = (msg) => { const n = $("#notice"); n.textContent = msg || ""; n.hidden = !msg; if (msg) n.scrollIntoView({ block: "nearest" }); };
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const dur = (ms) => (REDUCED ? 0 : ms);
const debounce = (f, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => f(...a), ms); }; };
const fmt = (n, d = 0) => Number(n).toLocaleString(undefined, { maximumFractionDigits: d });

// ---- units: imperial first; everything stored and sent is metric, only what is shown or typed is converted ----------------
const M_FT = 3.28084, M2_FT2 = 10.7639, KM2_MI2 = 0.386102;
let units = "imperial"; try { if (localStorage.getItem("dispersed.units") === "metric") units = "metric"; } catch { /* private mode */ }
const imp = () => units === "imperial";
const lenU = () => (imp() ? "ft" : "m"), areaU = () => (imp() ? "ft²" : "m²");
const dLen = (m) => (imp() ? m * M_FT : m), dArea = (m2) => (imp() ? m2 * M2_FT2 : m2);
const fLen = (m) => `${fmt(dLen(m))} ${lenU()}`;
// sizes a person can picture: acres past a quarter acre, miles past 1,000 ft (hectares and km in metric)
const fArea = (m2, short) => {
  const big = imp() ? m2 / 4046.86 : m2 / 10000, v = +big.toFixed(big < 10 ? 1 : 0);
  if (big < 0.25) return `${fmt(Number(dArea(m2).toPrecision(2)))} ${areaU()}`;
  return `${fmt(v, 1)} ${!imp() ? "ha" : short ? "ac" : v === 1 ? "acre" : "acres"}`;
};
const fDist = (m) => (dLen(m) < 1000 ? fLen(m) : `${fmt(m / (imp() ? 1609.344 : 1000), 1)} ${farU()}`);
const fSmall = (km2) => { if (imp()) { const ac = km2 * KM2_MI2 * 640; return ac < 640 ? `${fmt(ac)} acres` : `${fmt(km2 * KM2_MI2, 1)} mi²`; } return km2 < 1 ? `${fmt(km2 * 100)} ha` : `${fmt(km2, 1)} km²`; };
const fBig = (km2) => { const v = imp() ? km2 * KM2_MI2 : km2; return `${fmt(v, v < 10 ? 1 : 0)} ${imp() ? "mi²" : "km²"}`; };
// A distance's grade falls off smoothly (e-fold = the stored value) and is down to 5% at three times that, which is what "maximum distance" shows.
const FAR = 3, dFar = (m) => { const v = (m * FAR) / (imp() ? 1609.344 : 1000), n = Math.round(v * 20) / 20; return Math.abs(n - v) < v * 0.01 ? +n.toFixed(2) : +v.toFixed(2); };
const farU = () => (imp() ? "mi" : "km"), fFar = (m) => `${dFar(m)} ${farU()}`;
const FIELDS = { rd: "far", td: "far", minpatch: "area", sidepatch: "area" };  // typed values: the metric value lives in data-m
const toM = (v, kind) => (kind === "far" ? (v * (imp() ? 1609.344 : 1000)) / FAR : imp() ? v / M2_FT2 : v);
function showField(id) { const el = $("#" + id), m = el.dataset.m; el.value = m === "" || m == null ? "" : FIELDS[id] === "far" ? dFar(+m) : Math.round(dArea(+m)); }
for (const id of Object.keys(FIELDS)) { const el = $("#" + id); el.dataset.m = el.value; el.addEventListener("input", () => { el.dataset.m = el.value === "" ? "" : String(toM(+el.value, FIELDS[id])); }); }

// ---- hover notes: on [data-tip], by mouse, keyboard or touch ---------------------------------------------------------------
const TIPS = {
  exclude: () => "Upload polygons to exclude from search. (GeoJSON, KML, GeoPackage, zipped shapefile)",
  far: () => "Distance at which accessibility score is near 0.",
  weight: () => "Percentage of road proximity score",
  list: () => "The list stops at 300 to stay fast. The rest are on the map and in the downloads.",
  folder: () => `Where this search is saved, with its settings and your uploaded files: ${st.info ? st.info.folder : ""}`,
};
const tipOn = (e, key) => { e.dataset.tip = key; if (!e.matches("button,a,input,.file")) e.tabIndex = 0; };
$$("[data-tip]").forEach((e) => tipOn(e, e.dataset.tip));
const hint = el("div"); hint.id = "hint"; hint.role = "tooltip"; hint.hidden = true; document.body.append(hint);
let hintFor = null;
function showHint(e) {
  const t = e.target.closest && e.target.closest("[data-tip]"); if (!t || t === hintFor) return;
  hideHint(); hintFor = t; (t.closest("dialog") || document.body).append(hint);  // an open dialog covers everything outside it
  hint.textContent = (TIPS[t.dataset.tip] || (() => t.dataset.tip))(); hint.hidden = false; t.setAttribute("aria-describedby", "hint");
  const r = t.getBoundingClientRect(), h = hint.getBoundingClientRect();
  hint.style.left = Math.max(8, Math.min(r.left, innerWidth - h.width - 8)) + "px"; hint.style.top = (r.top - h.height - 6 > 8 ? r.top - h.height - 6 : r.bottom + 6) + "px";
}
function hideHint() { if (hintFor) hintFor.removeAttribute("aria-describedby"); hintFor = null; hint.hidden = true; }
document.addEventListener("pointerover", showHint); document.addEventListener("focusin", showHint);
document.addEventListener("pointerout", (e) => { if (hintFor && !hintFor.contains(e.relatedTarget)) hideHint(); });
document.addEventListener("focusout", hideHint); document.addEventListener("scroll", hideHint, true);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") hideHint(); });

// ---- map ------------------------------------------------------------------------------------------------------
const map = window.__map = new maplibregl.Map({
  container: "map", bounds: [[-125, 31], [-102, 49]],  // the West, where nearly all of this land is
  attributionControl: false,
  style: { version: 8, sources: { topo: { type: "raster", tileSize: 256, maxzoom: 17, tiles: ["a", "b", "c"].map((s) => `https://${s}.tile.opentopomap.org/{z}/{x}/{y}.png`) },
    imagery: { type: "raster", tileSize: 256, maxzoom: 17, tiles: ["https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}"] } },
    // the topo map is drawn muted so results stand out
    layers: [{ id: "topo", type: "raster", source: "topo", paint: { "raster-saturation": -0.8, "raster-contrast": -0.25, "raster-brightness-min": 0.12 } }, { id: "imagery", type: "raster", source: "imagery", layout: { visibility: "none" } }] },
});
map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
const scaleCtl = new maplibregl.ScaleControl({ unit: "imperial" });
map.addControl(scaleCtl, "bottom-right");
map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: "© OpenTopoMap, © OpenStreetMap contributors, USGS National Map" }));
const ready = new Promise((res) => map.once("style.load", res));  // not "load": that waits for every map tile, and a slow tile server would hide your route
if (innerWidth <= 760) ready.then(() => $(".maplibregl-ctrl-attrib").classList.remove("maplibregl-compact-show"));  // credits behind the (i) on small screens
const EMPTY = { type: "FeatureCollection", features: [] };

// ---- state ----------------------------------------------------------------------------------------------------
const st = { kind: null, path: null, bbox: null, excl: [], area: null, est: null, estSeq: 0, job: null, rid: null, info: null, scores: null, base: null, cellSeq: 0, short: [], page: "where", drawing: false, base_map: "topo" };
const PAGES = ["where", "rules", "run", "working", "review"];
const STEP_OF = { where: "where", rules: "rules", run: "run", working: "run", review: "review" };
const ORDER = ["where", "rules", "run", "review"];

function go(page) {
  if (st.drawing) cancelDrawing();
  st.page = page; notice(""); document.body.classList.toggle("review", page === "review"); map.resize();
  PAGES.forEach((p) => ($("#p-" + p).hidden = p !== page));
  const cur = ORDER.indexOf(STEP_OF[page]);
  $$("#steps li").forEach((li, i) => { li.className = i < cur ? "done" : i === cur ? "now" : ""; i === cur ? li.setAttribute("aria-current", "step") : li.removeAttribute("aria-current"); });
  const back = $("#back"), next = $("#next"), nav = $("#nav");
  nav.hidden = page === "working";
  back.hidden = ["where", "working"].includes(page);
  back.textContent = page !== "review" ? "Back" : st.kind ? "Adjust search" : "New search";
  $("#new").hidden = !st.kind;
  next.hidden = ["run", "working"].includes(page); $("#run").hidden = page !== "run";
  syncNext();
  const results = page === "review" ? "visible" : "none";
  for (const id of ["pts", "cand-case", "cand-fill", "cand-line", "cell-fill", "sel-case", "sel-fill", "sel-line", "short-line", "cmp-line"]) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", results);
  if (["where", "rules", "run"].includes(page)) drawArea(false);
  $("#legend").hidden = page !== "review"; $("#tip").hidden = true;
  if (results === "none") closeDetail();
  if (page === "rules") routeMode();
  if (page === "run") { suggestName(); recap(); estimate(); }
  if (page === "where") { loadRecent(); if (!st.area && !st.reading) pickWay(); }
  $("#body").scrollTop = 0;
  if (st.started) { const h2 = $("#p-" + page + " h2"); if (h2) h2.focus({ preventScroll: true }); }
}
function syncNext() {
  const off = st.page === "where" && !st.area;
  $("#next").disabled = off;
  $("#next").textContent = st.page === "review" ? "Download results" : !off ? "Continue" : st.reading ? "Reading…" : "Choose an area";
}
$("#back").addEventListener("click", () => (st.page !== "review" ? go(page_back()) : st.kind ? changeRules() : go("where")));
$("#next").addEventListener("click", () => (st.page === "review" ? openSave() : go(page_next())));
const page_next = () => ({ where: "rules", rules: "run" })[st.page];
const page_back = () => ({ rules: "where", run: "rules" })[st.page];

// ---- 1. where -------------------------------------------------------------------------------------------------
function spec() {
  if (st.kind === "route") return { kind: "route", path: st.path, within: $("#within-n").value + $("#within-u").value };
  if (st.kind === "boundary") return { kind: "boundary", path: st.path };
  if (st.kind === "county") return { kind: "county", value: $("#county").value.trim() };
  return { kind: "bbox", bbox: st.bbox };
}
const specReady = () => { const s = spec(); return s.kind === "county" ? !!s.value : s.kind === "bbox" ? !!s.bbox : !!s.path; };
function chosen(kind) {
  st.kind = kind;
  $("#c-file").classList.toggle("on", kind === "route" || kind === "boundary");
  $("#route-opts").hidden = kind !== "route";
  if (!st.drawing) $("#draw").textContent = kind === "bbox" ? "Draw again" : "Draw a box on the map";
}
// one way of choosing at a time; switching back to a way you already used brings its area back
const WAYS = { file: () => (st.path ? st.fileKind : null), county: () => ($("#county").value.trim() ? "county" : null), box: () => (st.bbox ? "bbox" : null) };
function pickWay() {
  const way = $("#way input:checked").value; if (st.drawing) cancelDrawing();
  for (const w of Object.keys(WAYS)) $("#c-" + w).hidden = w !== way;
  const kind = WAYS[way]();
  if (kind !== st.kind || (kind && !st.area)) { chosen(kind); areaChanged(true); }
}
$$("#way input").forEach((i) => i.addEventListener("change", pickWay));
async function upload(file, sniff) {
  const r = await fetch(withT("/api/upload", sniff ? { name: file.name, sniff: 1 } : { name: file.name }), { method: "POST", headers: { "X-Token": TOKEN }, body: file });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error);
  return j;
}
$("#f-area").addEventListener("change", async (e) => {
  const f = e.target.files[0]; if (!f) return;
  try {
    notice(""); const j = await upload(f, true);
    st.path = j.path; st.fileName = f.name; st.fileKind = j.kind; chosen(j.kind);
    $("#n-area").replaceChildren(el("b", "", f.name), el("small", "", "Change file"));
    areaChanged(true);
  } catch (err) { notice(err.message); }
});
$("#f-excl").addEventListener("change", async (e) => {
  try { for (const f of e.target.files) st.excl.push({ name: f.name, path: (await upload(f)).path }); e.target.value = ""; renderExcl(); areaChanged(false); }
  catch (err) { notice(err.message); }
});
function renderExcl() {
  const ul = $("#excl"); ul.innerHTML = "";
  st.excl.forEach((x, i) => { const li = document.createElement("li"); li.textContent = x.name; const b = document.createElement("button"); b.textContent = "×"; b.setAttribute("aria-label", "Remove " + x.name); b.onclick = () => { st.excl.splice(i, 1); renderExcl(); areaChanged(false); }; li.append(b); ul.append(li); });
}
const syncWithin = (v) => { $("#within-n").value = v; $("#within-r").value = v; };
const UNIT_M = { km: 1000, mi: 1609.344, m: 1, ft: 0.3048 }, UNIT_LIM = { m: [100, 25000, 100], ft: [500, 80000, 250], mi: [0.25, 15, 0.25], km: [0.25, 25, 0.25] };
let withinUnit = "mi";
let withinM = 1.5 * 1609.344;  // the distance in metres, so switching units never drifts
const typedWithin = (e) => { syncWithin(e.target.value); withinM = (+e.target.value || 0) * UNIT_M[withinUnit]; areaChangedSoon(); };
$("#within-n").addEventListener("input", typedWithin);
$("#within-r").addEventListener("input", typedWithin);
$("#within-u").addEventListener("change", () => {  // keep the same distance when the unit changes
  const u = $("#within-u").value, r = $("#within-r"), n = $("#within-n"), meters = withinM, [lo, hi, step] = UNIT_LIM[u];
  withinUnit = u; r.min = n.min = lo; r.max = hi; r.step = step; n.step = u === "m" || u === "ft" ? 50 : 0.25;
  syncWithin(Math.min(hi, Math.max(lo, +(meters / UNIT_M[u]).toFixed(u === "m" || u === "ft" ? 0 : 2)))); areaChanged();
});
$("#county").addEventListener("input", debounce(() => { if ($("#county").value.trim()) { chosen("county"); areaChanged(true); } }, 700));

// draw a box: drag on the map
const box = { a: null };
$("#draw").addEventListener("click", () => setDrawing(!st.drawing));
function setDrawing(on) {
  if (on) ensureArea();
  st.drawing = on; document.body.classList.toggle("drawing", on); 
  on ? map.dragPan.disable() : map.dragPan.enable();
  $("#draw").textContent = on ? "Drag on the map…" : st.bbox ? "Draw again" : "Draw a box on the map";
}
const rect = (a, b) => ({ type: "Feature", properties: { kind: "area" }, geometry: { type: "Polygon", coordinates: [[[a.lng, a.lat], [b.lng, a.lat], [b.lng, b.lat], [a.lng, b.lat], [a.lng, a.lat]]] } });
map.on("mousedown", (e) => { if (st.drawing) { box.a = e.lngLat; e.preventDefault(); } });
map.on("mousemove", (e) => { if (st.drawing && box.a && map.getSource("search")) map.getSource("search").setData(rect(box.a, e.lngLat)); });
function finishBox(b) {
  if (!st.drawing || !box.a || !b) return;
  const a = box.a; box.a = null;
  if (Math.abs(a.lng - b.lng) < 1e-4 || Math.abs(a.lat - b.lat) < 1e-4) return;
  st.bbox = [Math.min(a.lng, b.lng), Math.min(a.lat, b.lat), Math.max(a.lng, b.lng), Math.max(a.lat, b.lat)].map((v) => +v.toFixed(4));
  setDrawing(false); chosen("bbox"); areaChanged(false);
}
map.on("mouseup", (e) => finishBox(e.lngLat));
map.on("touchstart", (e) => { if (st.drawing && e.points.length === 1) { box.a = e.lngLat; box.last = e.lngLat; } });
map.on("touchmove", (e) => { if (st.drawing && box.a) { box.last = e.lngLat; map.getSource("search").setData(rect(box.a, e.lngLat)); } });
map.on("touchend", () => finishBox(box.last));
function cancelDrawing() { setDrawing(false); box.a = null; drawArea(false); }
$("#bx-go").addEventListener("click", () => {
  const [w, e, s, n] = ["w", "e", "s", "n"].map((k) => parseFloat($("#bx-" + k).value));
  if ([w, e, s, n].some(Number.isNaN)) return notice("Fill in all four corners.");
  if (!(w < e && s < n) || Math.abs(w) > 180 || Math.abs(e) > 180 || Math.abs(s) > 90 || Math.abs(n) > 90) return notice("Check the corners: west must be less than east, south less than north, and latitude between -90 and 90.");
  notice(""); st.bbox = [w, s, e, n].map((v) => +v.toFixed(4)); chosen("bbox"); areaChanged(true);
});

async function ensureArea() {
  await ready;
  if (map.getSource("search")) return;
  map.addSource("search", { type: "geojson", data: EMPTY });
  // what is being searched, drawn the same way from the moment you choose it to the results: area, route, anything excluded
  const kind = (k) => ["==", ["get", "kind"], k];
  map.addLayer({ id: "s-excl", type: "fill", source: "search", filter: kind("exclude"), paint: { "fill-color": "#6F6453", "fill-opacity": 0.4 } });
  map.addLayer({ id: "s-fill", type: "fill", source: "search", filter: kind("area"), paint: { "fill-color": "#2B2620", "fill-opacity": 0.07 } });
  map.addLayer({ id: "s-line", type: "line", source: "search", filter: ["any", kind("area"), kind("exclude")], paint: { "line-color": "#2B2620", "line-width": 2.2, "line-dasharray": [3, 2] } });
  map.addLayer({ id: "s-route", type: "line", source: "search", filter: kind("route"), layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": "#1f4f99", "line-width": 3.5 } });
  setBase(st.base_map);
}
async function drawArea(fit) {
  await ensureArea();
  map.getSource("search").setData(st.area ? st.area.geojson : EMPTY);
  if (fit && st.area) { const [w, s, e, n] = st.area.bounds; map.fitBounds([[w, s], [e, n]], { padding: 60, duration: dur(600) }); }
}
let areaSeq = 0;
async function areaChanged(fit) {
  const seq = ++areaSeq; notice("");
  if (!st.kind || !specReady()) { st.reading = false; st.area = null; syncNext(); drawArea(false); return; }
  st.area = null; st.reading = true; syncNext();  // the old outline stays until the new one is ready
  try {
    const a = await api("/api/area", { ...spec(), exclude: st.excl.map((x) => x.path) });
    if (seq !== areaSeq) return;
    st.area = a; drawArea(fit); warmUp();
  } catch (err) { if (seq === areaSeq) { notice(err.message); drawArea(false); } }
  if (seq === areaSeq) { st.reading = false; syncNext(); }
}
// start the slow part of the size check while the rules are being set, so Search is ready sooner
const warmUp = debounce(() => { if (st.area && ["where", "rules"].includes(st.page)) api("/api/estimate", { spec: spec(), settings: rules() }).catch(() => {}); }, 1200);
const areaChangedSoon = debounce(() => areaChanged(false), 300);

let routeOn = false;
function useRoute(on) {  // access measured to the route: roads and trails drop out, so hide their settings
  routeOn = on; $$(".trail-only").forEach((e) => (e.hidden = on)); labels();
}
function labels() {
  const from = routeOn ? "your route" : "a road";
  for (const id of ["#l-rd", "#l-srd"]) $(id).textContent = `Maximum distance from ${from}`;
}
function routeMode() {
  $("#access-from").hidden = st.kind !== "route";
  useRoute(st.kind === "route" && $("#afrom").value === "route");
}
$("#afrom").addEventListener("change", routeMode);
// ---- 2. rules -------------------------------------------------------------------------------------------------
function mix(slider, a, f) {  // the two ends of the slider carry the numbers
  const v = Math.round($(slider).value * 100); $(a).textContent = `Accessibility ${100 - v}%`; $(f).textContent = `Flatness ${v}%`;
  $(slider).setAttribute("aria-valuetext", `flatness ${v}%, accessibility ${100 - v}%`);
}
const tw = () => mix("#tw", "#tw-a", "#tw-f");
$("#tw").addEventListener("input", tw); tw();
function rules() {
  const s = { "terrain.max_slope_pct": +$("#slope").value, "score.terrain": +$("#tw").value, "score.access": +(1 - $("#tw").value).toFixed(3), "land.wilderness": $("#wild").checked,
    "land.exclude": st.excl.map((x) => x.path), "access.road_decay_m": +$("#rd").dataset.m, "access.trail_decay_m": +$("#td").dataset.m, "access.trail_factor": +$("#tf").value / 100,
    "output.formats": ["gpkg"] };  // the app keeps this one; everything else is made when you save
  if (st.kind === "route") s["access.measure"] = $("#afrom").value;
  if ($("#minpatch").dataset.m !== "") s["terrain.min_patch_m2"] = +$("#minpatch").dataset.m;
  if (!$("#side-on").checked) s["terrain.roadside_min_patch_m2"] = 0; else if ($("#sidepatch").dataset.m !== "") s["terrain.roadside_min_patch_m2"] = +$("#sidepatch").dataset.m;
  s["output.units"] = units;
  if (!s["land.exclude"].length) delete s["land.exclude"];
  return s;
}

function areaHints() {  // the defaults
  const near = (v) => fmt(Number(v.toPrecision(2)));
  $("#minpatch").placeholder = near(dArea(150)); $("#sidepatch").placeholder = near(dArea(30));
  $("#sidepatch").disabled = !$("#side-on").checked;
}
$("#side-on").addEventListener("change", areaHints);

// ---- 3. run ---------------------------------------------------------------------------------------------------
function recap() {
  const s = spec(), r = rules();  // where, then only what differs from the defaults
  const li = [s.kind === "route" ? `Within ${s.within.replace(/([a-z]+)$/, " $1")} of your route` : s.kind === "boundary" ? "Your uploaded area" : s.kind === "county" ? s.value : "The box you drew"];
  if (r["terrain.max_slope_pct"] !== 8) li.push(`up to ${r["terrain.max_slope_pct"]}% slope`);
  if (!r["land.wilderness"]) li.push("no wilderness");
  if (st.excl.length) li.push(`${st.excl.length} area${st.excl.length > 1 ? "s" : ""} excluded`);
  $("#recap").textContent = li.join(", ");
}
async function estimate() {
  const seq = ++st.estSeq, bx = $("#est"), run = $("#run"), msg = $("#est-err");
  const busy = (on) => { bx.classList.toggle("wait", on); run.setAttribute("aria-busy", on); run.disabled = on; };
  st.est = null; msg.hidden = true; for (const id of ["time", "size", "land"]) $("#e-" + id).textContent = "";
  busy(true); $("#run-t").textContent = "Checking the area…"; st.retry = false;
  try {
    const e = await api("/api/estimate", { spec: spec(), settings: rules() });
    if (seq !== st.estSeq) return;
    st.est = e;
    const mb = e.download_mb + (e.osm && !e.osm.have ? e.osm.mb || 0 : 0), m = Math.max(1, Math.round(e.minutes_hi));
    $("#e-time").textContent = m < 90 ? `≤ ${m} min` : `≤ ${(m / 60).toFixed(1)} h`; $("#e-size").textContent = `≤ ${sz(mb)}`; $("#e-land").textContent = fBig(e.legal_km2);
    busy(false); $("#run-t").textContent = "Start search";
    if (mb / 1000 > e.free_gb) { run.disabled = true; msg.hidden = false; msg.textContent = `Not enough disk space: ${sz(e.free_gb * 1000)} free.`; }
  } catch (err) {
    if (seq !== st.estSeq) return;
    busy(false); msg.hidden = false; msg.textContent = err.message; st.retry = true; $("#run-t").textContent = "Try again";
  }
}
function suggestName() {
  if ($("#name").dataset.touched) return;
  const from = st.kind === "county" ? $("#county").value : st.kind === "bbox" ? "" : st.fileName || "";
  $("#name").value = from.replace(/\.[a-z]+$/i, "").replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60) || "camping";
  if (!$("#folder").dataset.touched) $("#folder").placeholder = "~/dispersed/" + $("#name").value;
}
$("#name").addEventListener("input", () => { $("#name").dataset.touched = "1"; if (!$("#folder").dataset.touched) $("#folder").placeholder = "~/dispersed/" + ($("#name").value || "camping"); });
$("#folder").addEventListener("input", () => ($("#folder").dataset.touched = "1"));
$("#run").addEventListener("click", async () => {
  if (st.retry) return estimate();
  notice("");
  try {
    $("#run").setAttribute("aria-busy", true); $("#run").disabled = true; $("#run-t").textContent = "Starting…";
    const r = await api("/api/run", { spec: spec(), settings: rules(), name: $("#name").value, folder: $("#folder").value });
    st.job = r.job; rememberJob(r.job); go("working"); poll();
  } catch (err) { notice(err.message); estimate(); }
});
$("#cancel").addEventListener("click", () => api(`/api/job/${st.job}/cancel`, {}));
const JOBKEY = "dispersed.job";
const rememberJob = (id) => { try { id ? sessionStorage.setItem(JOBKEY, id) : sessionStorage.removeItem(JOBKEY); } catch { /* private mode */ } };
let pollFails = 0;
async function poll() {
  let s;
  try { s = await api("/api/job/" + st.job); pollFails = 0; }
  catch (err) {
    if (++pollFails < 6) { $("#quiet").hidden = false; $("#quiet").textContent = "Lost touch with the app. Retrying."; return setTimeout(poll, 2000); }
    rememberJob(null); notice(err.message); return;
  }
  $("#bar-fill").style.width = Math.round(s.frac * 100) + "%";
  $("#stage").textContent = s.stage;
  $("#elapsed").textContent = `${Math.floor(s.seconds / 60)}m ${s.seconds % 60}s`;
  $("#quiet").hidden = s.quiet_s < 45;
  $("#quiet").textContent = `Still running. Nothing new for ${s.quiet_s} s.`;
  $("#log").textContent = s.log.join("\n");
  if (s.state === "done") { rememberJob(null); return openResult({ job: st.job }); }
  if (s.state === "failed") { rememberJob(null); go(st.kind ? "run" : "where"); notice("The run stopped: " + (s.error || "unknown error")); return; }
  if (s.state === "cancelled") { rememberJob(null); go(st.kind ? "run" : "where"); notice("Cancelled."); return; }
  setTimeout(poll, 1500);
}

$("#open-btn").addEventListener("click", async () => {
  try { const r = await api("/api/open", { path: $("#open-path").value.trim() }); openResult({ rid: r.rid, info: r.info }); } catch (err) { notice(err.message); }
});


// ---- results --------------------------------------------------------------------------------------------------
const SLIDERS = { tw: ["s-tw"], rd: ["s-rd", "o-rd", fFar], td: ["s-td", "o-td", fFar], tf: ["s-tf", "o-tf", (v) => Math.round(v * 100) + "%"] };
const params = () => Object.fromEntries(Object.entries(SLIDERS).map(([k, [id]]) => [k, +$("#" + id).value]));

async function openResult({ job, rid, info }) {
  try {
    if (job) { rid = job; }
    st.rid = rid;
    st.info = info || await api(`/api/results/${rid}/info`);
    if (!job) { st.area = null; chosen(null); }  // opened from a file: the area on the first page is not this one
    notice("");
  } catch (err) { notice(err.message); go("where"); return; }
  const i = st.info; st.base = i.base;
  for (const [k, [id]] of Object.entries(SLIDERS)) { const r = $("#" + id); if (+r.max < i.base[k]) r.max = i.base[k] * 2; r.value = i.base[k]; }
  $("#rtabs [data-t=tune]").hidden = !i.has_cells;
  useRoute(i.access_from === "route"); heads();
  $("#l-scope").value = "all"; $("#l-scope").hidden = !i.n_wild || i.n_wild === i.n;
  lst.sort = "score"; lst.dir = "desc";
  summary();
  await ready; go("review");
  await loadCandidates();
  await loadShort(); clearCompare(); closeDetail(); await loadRan(); showTab("list");
  const [w, s, e, n] = i.bounds; map.fitBounds([[w, s], [e, n]], { padding: 50, duration: dur(800) });
  await applyScores();
}
function summary() {
  const i = st.info; if (!i) return;
  const scope = $("#l-scope").value, some = scope === "all" ? "" : `${fmt(scope === "wild" ? i.n_wild : i.n - i.n_wild)} of `;
  $("#r-n").textContent = i.n ? `${some}${fmt(i.n)} site${i.n === 1 ? "" : "s"}` : "No sites found";
  $("#summary").textContent = "Adjust search area and score parameters"; $("#summary").hidden = !!i.n;
}
async function loadCandidates() {
  const get = async (w) => (await fetch(withT(`/api/results/${st.rid}/${w}`), { headers: { "X-Token": TOKEN } })).json();
  const [geo, pts] = await Promise.all([get("candidates"), get("points")]);
  ["cell-fill", "cand-line", "cand-fill", "cand-case", "pts", "sel-case", "sel-fill", "sel-line", "short-line"].forEach((id) => map.getLayer(id) && map.removeLayer(id));
  ["cands", "cells", "ptsrc"].forEach((id) => map.getSource(id) && map.removeSource(id));
  st.areas = new Map(geo.features.map((f) => [f.properties.id, f.properties.area_m2]));
  map.addSource("cands", { type: "geojson", data: geo });
  map.addSource("ptsrc", { type: "geojson", data: pts });
  map.addSource("cells", { type: "geojson", data: EMPTY });
  // a dark casing under everything so every colour, pale ones too, separates from both basemaps; dots stand in until polygons are big enough to see
  map.addLayer({ id: "cand-case", type: "line", source: "cands", minzoom: 11, paint: { "line-color": "#2B2620", "line-width": ["interpolate", ["linear"], ["zoom"], 11, 2, 15, 4], "line-opacity": 0.8 } });
  map.addLayer({ id: "cand-fill", type: "fill", source: "cands", minzoom: 11, paint: { "fill-color": RAMP[0][1], "fill-opacity": ["interpolate", ["linear"], ["zoom"], 11, 0.9, 14.5, 0.1] } });
  map.addLayer({ id: "cell-fill", type: "fill", source: "cells", minzoom: 12.5, paint: { "fill-color": "#888", "fill-opacity": 0.85, "fill-outline-color": "rgba(255,255,255,0.4)" } });
  map.addLayer({ id: "cand-line", type: "line", source: "cands", minzoom: 11, paint: { "line-color": RAMP[0][1], "line-width": ["interpolate", ["linear"], ["zoom"], 11, 1, 15, 2.5] } });
  const none = ["==", ["get", "id"], -1];
  map.addLayer({ id: "short-line", type: "line", source: "cands", filter: ["in", ["get", "id"], ["literal", []]], paint: { "line-color": "#ffffff", "line-width": 3 } });
  map.addLayer({ id: "pts", type: "circle", source: "ptsrc", maxzoom: 13, paint: { "circle-color": RAMP[0][1], "circle-radius": ["interpolate", ["linear"], ["zoom"], 6, 3.5, 11, 5.5, 13, 8], "circle-stroke-color": "#2B2620", "circle-stroke-width": 1, "circle-opacity": 0.95 } });
  // the selected candidate: its own outline, always drawn (even zoomed out), so it is clear which one you clicked
  map.addLayer({ id: "sel-case", type: "line", source: "cands", filter: none, layout: { "line-join": "round" }, paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 24, 13, 15, 15, 9] } });
  map.addLayer({ id: "sel-fill", type: "fill", source: "cands", filter: none, paint: { "fill-color": "#B5452B", "fill-opacity": ["interpolate", ["linear"], ["zoom"], 12.5, 0.4, 14, 0] } });
  map.addLayer({ id: "sel-line", type: "line", source: "cands", filter: none, layout: { "line-join": "round" }, paint: { "line-color": "#B5452B", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 14, 13, 8, 15, 4.5] } });
  if (st.sel) selectCandidate(st.sel);
}
const NONE = ["==", ["get", "id"], -1];
// the list's wilderness filter decides what the map shows too
const inScope = (wild, scope) => scope === "all" || !!wild === (scope === "wild");
function mapFilter() {
  const scope = $("#l-scope").value, w = scope === "all" ? [] : [["==", ["get", "wild"], scope === "wild" ? 1 : 0]], set = (l, ...f) => map.getLayer(l) && map.setFilter(l, ["all", ...w, ...f]);
  for (const l of ["cand-case", "cand-fill", "cand-line", "cell-fill"]) set(l);
  if (st.sel != null) set("pts", ["!=", ["get", "id"], st.sel]); else set("pts");  // the selected one is drawn as its outline instead of a dot
  set("short-line", ["in", ["get", "id"], ["literal", st.short.map((x) => x.id)]]);
}
function selectCandidate(id) {
  st.sel = id; $$("#tbl tbody tr").forEach((tr) => tr.classList.toggle("sel", +tr.dataset.id === id));
  for (const l of ["sel-case", "sel-fill", "sel-line"]) if (map.getLayer(l)) map.setFilter(l, id == null ? NONE : ["==", ["get", "id"], id]);
  mapFilter();
}
function closeDetail() {
  const was = !$("#detail").hidden; $("#detail").hidden = true; selectCandidate(null);
  if (was && st.back && st.back.isConnected) st.back.focus();
  st.back = null;
}
$("#detail-x").addEventListener("click", closeDetail);
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#save").open) (st.drawing ? cancelDrawing() : closeDetail()); });
// where this search was
async function loadRan() {
  let g = EMPTY;
  try { g = await api(`/api/results/${st.rid}/area`); } catch { /* an older result has none */ }
  await ensureArea(); map.getSource("search").setData(g);
}
async function applyScores() {
  const seq = ++st.cellSeq;
  const sc = await api(`/api/results/${st.rid}/scores?` + new URLSearchParams(params()));
  if (seq !== st.cellSeq) return;
  st.scores = sc;
  const at = ["at", ["get", "i"], ["literal", sc.score.map((v) => (v == null ? 0 : v))]];
  map.setPaintProperty("cand-fill", "fill-color", ramp(at));
  map.setPaintProperty("cand-line", "line-color", ramp(at));
  map.setPaintProperty("pts", "circle-color", ramp(at));
  syncOut();
  loadCells();
  if (!$("#rt-list").hidden) loadList();
}
const applyScoresSoon = debounce(applyScores, 120);
function syncOut() {
  mix("#s-tw", "#stw-a", "#stw-f");
  for (const [, [id, out, f]] of Object.entries(SLIDERS)) if (out) { const t = f(+$("#" + id).value); $("#" + out).textContent = t; $("#" + id).setAttribute("aria-valuetext", t); }
}
for (const [, [id]] of Object.entries(SLIDERS)) $("#" + id).addEventListener("input", () => { syncOut(); applyScoresSoon(); });
$("#reset").addEventListener("click", () => { for (const [k, [id]] of Object.entries(SLIDERS)) $("#" + id).value = st.base[k]; applyScores(); });

async function loadCells() {
  if (!st.rid || !st.info || !st.info.has_cells || !map.getSource("cells")) return;
  if (map.getZoom() < 12.5) { map.getSource("cells").setData(EMPTY); return; }
  const seq = st.cellSeq, b = map.getBounds();
  const bbox = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].join(",");
  try {
    const r = await fetch(withT(`/api/results/${st.rid}/cells`, { bbox, ...params() }), { headers: { "X-Token": TOKEN } });
    const g = await r.json();
    if (seq !== st.cellSeq) return;
    if (g.truncated) { $("#tip").hidden = false; $("#tip").textContent = "Zoom in to see detail"; map.getSource("cells").setData(EMPTY); return; }
    $("#tip").hidden = true;
    map.setPaintProperty("cell-fill", "fill-color", ramp(["get", "cell_score"]));
    map.getSource("cells").setData(g);
  } catch { /* the next move retries */ }
}
map.on("moveend", debounce(loadCells, 250));

// click a candidate (or a cell inside one) for details
const isShort = (id) => st.short.some((x) => x.id === id);
async function showCandidate(id, focus) {
  try {
    const d = await api(`/api/results/${st.rid}/candidate/${id}?` + new URLSearchParams(params())), p = d.props, body = $("#detail-body");
    const h = el("h3");
    const sc = badge("span", p.score), w = Math.round(params().tw * 100);
    if (st.info.has_cells) tipOn(sc, `(${fmt(p.terrain_score)} × ${w}%) + (${fmt(p.access_score)} × ${100 - w}%) = ${fmt(p.score)}`);
    h.append("Score ", sc, el("small", "", `#${p.rank} of ${fmt(st.info.n)}`));
    const m = el("div", "meters");
    for (const [name, v] of [["Flatness", p.terrain_score], ["Accessibility", p.access_score]]) { const i = el("i"); i.style.setProperty("--w", v + "%"); m.append(el("span", "", name), i, el("span", "", fmt(v))); }
    const lead = el("dl", "lead"), facts = el("dl", "facts"), route = p.access_from === "route", road = route ? p.nearest_road_m : p.dist_road_m;
    const mvum = !p.road_status || p.road_status.startsWith("n/a") ? null : p.road_status.startsWith("Not on") ? "Not listed" : p.road_status.replace(/^MVUM /, "");
    for (const [k, v] of [["Flat area", fArea(p.area_m2)], ["Avg. slope", fmt(p.mean_slope_pct, 1) + "%"], ["Distance to route", route ? fDist(p.dist_road_m) : null],
      [p.road_class === "paved road" ? "Nearest road (paved)" : "Nearest road (dirt)", road == null ? null : fDist(road)], ["Nearest trail", p.dist_trail_m == null ? null : fDist(p.dist_trail_m)], ["Access on MVUM?", mvum],
      ["Elevation", fLen(p.elev_m)], ["Tree cover", p.canopy_pct == null ? null : fmt(p.canopy_pct) + "%"],
      ["Jurisdiction", (p.land_owner === "USFS" ? "Forest Service" : p.land_owner) + (p.land_designation && !p.wild ? `, ${p.land_designation}` : "")], ["Wilderness", p.wild ? "Yes" : "No"]]) if (v != null) {
      const top = ["Flat area", "Avg. slope", "Wilderness", route ? "Distance to route" : "Nearest road"].some((t) => k.startsWith(t));
      if (top) { const d = el("div"); d.append(el("dt", "", k), el("dd", "", v)); lead.append(d); } else facts.append(el("dt", "", k), el("dd", "", v));
    }
    const star = el("button", "btn"), paint = () => (star.textContent = isShort(id) ? "★ Shortlisted" : "☆ Shortlist"); star.type = "button";
    paint(); star.onclick = () => { toggleShort(id); paint(); };
    const a = el("a", "btn", "Google Maps"); a.href = `https://www.google.com/maps/search/?api=1&query=${d.lat},${d.lng}`; a.target = "_blank"; a.rel = "noopener";
    const acts = el("div", "acts"); acts.append(star, a); body.replaceChildren(h, m, lead, ...(p.special_area ? [special(p.special_area)] : []), facts, acts);
    $("#detail").hidden = false; selectCandidate(id);
    if (focus) { st.back = document.activeElement; const h3 = $("#detail-body h3"); h3.tabIndex = -1; h3.focus(); }
  } catch (err) { notice(err.message); }
}
map.on("click", (e) => {
  if (!st.rid || st.page !== "review" || st.drawing) return;
  const q = (l) => map.queryRenderedFeatures(e.point, { layers: [l] })[0];
  const f = q("pts") || q("cand-fill") || q("cell-fill");
  if (f) showCandidate(f.properties.id ?? f.properties.candidate_id, false); else closeDetail();  // a blank bit of map clears the selection
});
map.on("mousemove", (e) => { if (st.page === "review") map.getCanvas().style.cursor = map.queryRenderedFeatures(e.point, { layers: ["cand-fill", "pts"] }).length ? "pointer" : ""; });

// ---- save spots: always the spots and scores on screen ------------------------------------------------------------------
const TYPES = [["KML", "kml"], ["GPX", "gpx"], ["GeoJSON", "geojson"], ["GeoPackage", "gpkg"], ["CSV", "csv"]];
const MANY = 1000;  // more than this is slow in CalTopo and on phones, so the best ones are offered first
const save = { set: null, seq: 0 };
function saveSets() {
  const scope = $("#save-scope").value, n = scope === "all" ? st.info.n : scope === "wild" ? st.info.n_wild : st.info.n - st.info.n_wild;
  const wild = scope !== "all" && st.scores ? new Map(st.scores.id.map((id, i) => [id, st.scores.wild[i]])) : null;
  const k = wild ? st.short.filter((x) => inScope(wild.get(x.id), scope)).length : st.short.length, short = ["short", `Shortlist ${k || ""}`.trim(), !k];
  return n > MANY ? [["top", `Top ${fmt(MANY)}`], ["all", `All ${fmt(n)}`], short] : [["all", `All ${fmt(n)}`], short];
}
const saveQuery = () => ({ ...params(), units, scope: $("#save-scope").value, set: save.set === "short" ? "short" : "all", top: save.set === "top" ? MANY : 0 });
async function openSave() {
  if (!st.info.n) return notice("There are no sites to download.");
  $("#save-settings").href = withT(`/api/results/${st.rid}/settings`, params());
  $("#save-scope").value = "all"; $("#save-more").open = false; $("#save-inc").hidden = $("#l-scope").hidden;  // everything, unless asked otherwise
  $("#save").showModal(); renderSave();
}
$("#save-scope").addEventListener("change", () => renderSave());
function renderSave() {
  const sets = saveSets();
  if (!sets.some(([k, , off]) => k === save.set && !off)) save.set = sets[0][0];
  const box = $("#save-set"); box.innerHTML = "";
  for (const [k, text, off] of saveSets()) {
    const l = document.createElement("label"), i = document.createElement("input"), s = document.createElement("span");
    i.type = "radio"; i.name = "save-set"; i.checked = k === save.set; i.disabled = !!off; s.textContent = text;
    i.addEventListener("change", () => { save.set = k; saveRows(); }); l.append(i, s); box.append(l);
  }
  saveRows();
}
async function saveRows() {
  const seq = ++save.seq, ul = $("#save-rows"); ul.innerHTML = ""; $("#save-msg").className = "sr"; $("#save-msg").textContent = "";
  $("#save-all").textContent = "Download all"; $("#save-all").disabled = false;
  for (const [name, ext] of TYPES) {
    const li = el("li"), b = el("button"), size = el("small"), mark = el("em", "", "↓"); b.type = "button"; b.dataset.ext = ext;
    b.append(el("b", "", name), size, mark); b.addEventListener("click", () => download(ext, name, b, mark)); li.append(b); ul.append(li);
  }
  try {
    await flushShort();
    for (const [, f] of TYPES) {
      const s = await api(`/api/results/${st.rid}/sizes?` + new URLSearchParams({ ...saveQuery(), formats: f }));
      if (seq !== save.seq || !$("#save").open) return;
      $(`#save-rows [data-ext=${f}] small`).textContent = sz(s[f] / 1e6);
    }
  } catch { /* a size is only a nicety; the download itself reports problems */ }
}
async function download(ext, name, b, mark) {
  const say = (t) => { mark.textContent = t; $("#save-msg").className = "sr"; $("#save-msg").textContent = `${name}: ${t}`; };
  b.disabled = true; b.classList.remove("failed"); say("Preparing…");
  try {
    await flushShort();
    const r = await fetch(withT(`/api/results/${st.rid}/download/${ext}`, saveQuery()));
    if (!r.ok) throw new Error((await r.json()).error);
    const a = el("a"), url = URL.createObjectURL(await r.blob());
    a.href = url; a.download = /filename="(.+)"/.exec(r.headers.get("Content-Disposition"))[1]; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    say("Downloaded ✓");
  } catch (err) { say("Try again"); b.classList.add("failed"); $("#save-msg").textContent = err.message; $("#save-msg").className = "err"; }
  b.disabled = false; b.focus();
}
$("#save-all").addEventListener("click", (e) => download("zip", "All files", e.currentTarget, e.currentTarget));
$("#save-x").addEventListener("click", () => $("#save").close());
$("#save").addEventListener("click", (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); });  // a click outside
$("#reveal").addEventListener("click", () => api("/api/reveal", { path: st.info.folder }));
function changeRules() {
  const p = params(); $("#tw").value = p.tw; tw(); $("#rd").dataset.m = p.rd; $("#td").dataset.m = p.td; showField("rd"); showField("td"); $("#tf").value = Math.round(p.tf * 100);
  go("rules");
}
$("#new").addEventListener("click", () => { go("where"); });

// ---- review tabs ---------------------------------------------------------------------------------------------
function showTab(t) {
  if (t === "tune" && $("#rtabs [data-t=tune]").hidden) t = "list";  // no squares stored: nothing to tune
  $$("#rtabs button").forEach((b) => { b.setAttribute("aria-selected", b.dataset.t === t); b.tabIndex = b.dataset.t === t ? 0 : -1; });
  for (const x of ["tune", "list", "short", "compare"]) $("#rt-" + x).hidden = x !== t;
  if (t === "list") loadList();
  if (t === "short") renderShort();
  if (t === "compare") loadCompareChoices();
}
$$("#rtabs button").forEach((b) => {
  b.id = "tab-" + b.dataset.t; b.setAttribute("aria-controls", "rt-" + b.dataset.t);
  const p = $("#rt-" + b.dataset.t); p.setAttribute("role", "tabpanel"); p.setAttribute("aria-labelledby", b.id);
  b.addEventListener("click", () => showTab(b.dataset.t));
});
$("#rtabs").addEventListener("keydown", (e) => {  // arrow keys move between tabs
  const tabs = $$("#rtabs button").filter((b) => !b.hidden), i = tabs.indexOf(document.activeElement);
  if (i < 0 || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
  e.preventDefault();
  const n = e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : (i + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
  tabs[n].focus(); showTab(tabs[n].dataset.t);
});

// ---- list -----------------------------------------------------------------------------------------------------
const lst = { sort: "score", dir: "desc", seq: 0 };
const HEAD = { area_m2: "Area", dist_road_m: "To road", elev_m: "Elev" };
function heads() { $$("#tbl th[data-k] button").forEach((b) => { const k = b.parentElement.dataset.k; if (HEAD[k]) b.textContent = `${k === "dist_road_m" && routeOn ? "To route" : HEAD[k]} ${k === "elev_m" ? lenU() : ""}`.trim(); }); }
$$("#tbl th[data-k]").forEach((th) => {
  const b = document.createElement("button"); b.type = "button"; b.textContent = th.textContent; th.textContent = ""; th.append(b);
  b.addEventListener("click", () => {
    const k = th.dataset.k;
    lst.dir = lst.sort === k ? (lst.dir === "asc" ? "desc" : "asc") : (k === "dist_road_m" || k === "rank" ? "asc" : "desc"); lst.sort = k; loadList();
  });
});
$("#l-scope").addEventListener("change", () => {
  const s = st.scores, i = s && st.sel != null ? s.id.indexOf(st.sel) : -1;
  if (i >= 0 && !inScope(s.wild[i], $("#l-scope").value)) closeDetail();  // the open site was just filtered out
  mapFilter(); summary(); loadList();
});
async function loadList() {
  const seq = ++lst.seq, scope = $("#l-scope").value;
  const q = { ...params(), sort: lst.sort, dir: lst.dir, scope, limit: 300 };
  const t = await api(`/api/results/${st.rid}/table?` + new URLSearchParams(q));
  if (seq !== lst.seq) return;
  $$("#tbl th[data-k]").forEach((th) => { th.classList.toggle("on", th.dataset.k === lst.sort); th.setAttribute("aria-sort", th.dataset.k === lst.sort ? (lst.dir === "asc" ? "ascending" : "descending") : "none"); });
  const body = $("#tbl tbody"); body.innerHTML = ""; let tr0 = null;
  for (const r of t.rows) {
    const tr = document.createElement("tr");
    const star = document.createElement("button"); star.className = "star" + (isShort(r.id) ? " on" : ""); star.textContent = isShort(r.id) ? "★" : "☆"; star.setAttribute("aria-label", "Add or remove site " + r.id + " on the shortlist");
    star.onclick = (e) => { e.stopPropagation(); toggleShort(r.id); star.className = "star" + (isShort(r.id) ? " on" : ""); star.textContent = isShort(r.id) ? "★" : "☆"; };
    const c0 = document.createElement("td"); c0.append(star); tr.append(c0);
    for (const v of [r.rank, r.score, r.area_m2 == null ? null : fArea(r.area_m2, true), r.dist_road_m == null ? null : fDist(r.dist_road_m), r.elev_m == null ? null : dLen(r.elev_m)]) { const td = document.createElement("td"); td.textContent = v == null ? "-" : typeof v === "string" ? v : fmt(v); tr.append(td); }
    const open = (kb) => { map.flyTo({ center: [r.lng, r.lat], zoom: Math.max(map.getZoom(), 15.5), duration: dur(700) }); setTimeout(() => showCandidate(r.id, kb), dur(800)); };
    const b = badge("button", r.score); b.type = "button"; b.tabIndex = tr0 ? -1 : 0; tr0 = tr0 || b; b.setAttribute("aria-label", `Site ${r.rank}, score ${fmt(r.score)}. Show details`); tr.children[2].replaceChildren(b); star.tabIndex = -1;
    tr.dataset.id = r.id; tr.classList.toggle("sel", r.id === st.sel); tr.onclick = (e) => open(e.detail === 0);  // 0: pressed from the keyboard
    body.append(tr);
  }
  $("#l-note").textContent = t.total > t.rows.length ? `First ${t.rows.length} of ${fmt(t.total)}` : "";
}

// the list is one Tab stop: up and down move between sites, left and right between a site and its star
$("#tbl tbody").addEventListener("keydown", (e) => {
  const tr = e.target.closest("tr"), rows = $$("#tbl tbody tr"), i = rows.indexOf(tr), star = e.target.matches(".star");
  const to = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: rows.length - 1 }[e.key];
  const next = to !== undefined ? rows[Math.max(0, Math.min(rows.length - 1, to))].querySelector(star ? ".star" : ".score") : e.key === "ArrowLeft" ? $(".star", tr) : e.key === "ArrowRight" ? $(".score", tr) : null;
  if (!next) return;
  e.preventDefault(); $$("#tbl tbody [tabindex='0']").forEach((b) => (b.tabIndex = -1)); next.tabIndex = 0; next.focus();
});

// ---- shortlist ------------------------------------------------------------------------------------------------
const flushShort = async () => { if (st.shortDirty) { st.shortDirty = false; await api(`/api/results/${st.rid}/shortlist`, { items: st.short }); } };
const saveShortSoon = debounce(() => flushShort().catch((e) => notice(e.message)), 400);
const saveShort = () => { st.shortDirty = true; saveShortSoon(); };
async function loadShort() { st.short = (await api(`/api/results/${st.rid}/shortlist`)).items; shortChanged(false); }
function toggleShort(id) {
  const i = st.short.findIndex((x) => x.id === id);
  if (i >= 0) st.short.splice(i, 1); else st.short.push({ id, label: "", note: "" });
  shortChanged(true);
}
function shortChanged(save) {
  const ids = st.short.map((x) => x.id);
  mapFilter();
  $("#short-n").textContent = ids.length || "";
  if (save) saveShort();
  if (!$("#rt-short").hidden) renderShort();
}
function renderShort() {
  const ul = $("#short"); ul.innerHTML = "";
  if (!st.short.length) { ul.append(el("li", "none", "Star a site to add it.")); return; }
  st.short.forEach((x, i) => {
    const li = document.createElement("li");
    const inp = document.createElement("input"); inp.type = "text"; inp.value = x.label; inp.placeholder = `Candidate ${i + 1}`; inp.setAttribute("aria-label", "Name for site " + x.id);
    inp.oninput = () => { x.label = inp.value; saveShort(); };
    const go2 = document.createElement("button"); go2.className = "btn"; go2.textContent = "Show"; go2.onclick = async () => { const d = await api(`/api/results/${st.rid}/candidate/${x.id}?` + new URLSearchParams(params())); map.flyTo({ center: [d.lng, d.lat], zoom: 16, duration: dur(700) }); setTimeout(() => showCandidate(x.id, true), dur(800)); };
    const rm = document.createElement("button"); rm.className = "star on"; rm.textContent = "★"; rm.setAttribute("aria-label", "Remove from shortlist"); rm.onclick = () => toggleShort(x.id);
    const k = st.scores ? st.scores.id.indexOf(x.id) : -1, a = st.areas && st.areas.get(x.id);
    li.append(rm); if (k >= 0) li.append(badge("span", st.scores.score[k])); li.append(inp); if (a != null) li.append(el("small", "", fArea(a, true))); li.append(go2); ul.append(li);
  });
}
// ---- compare --------------------------------------------------------------------------------------------------
async function loadCompareChoices() {
  const items = (await api("/api/recent")).items.filter((i) => i.path !== (st.info && st.info.path));
  const sel = $("#cmp-with"); sel.innerHTML = "";
  if (!items.length) sel.innerHTML = "<option value=''>No search history</option>";
  items.forEach((i) => { const o = document.createElement("option"); o.value = i.path; o.textContent = `${i.name} (${fmt(i.n || 0)} sites)`; sel.append(o); });
}
function clearCompare() { ["cmp-line"].forEach((id) => map.getLayer(id) && map.removeLayer(id)); map.getSource("cmp") && map.removeSource("cmp"); $("#cmp-out").innerHTML = ""; }
$("#cmp-clear").addEventListener("click", clearCompare);
$("#cmp-go").addEventListener("click", async () => {
  const path = $("#cmp-with").value; if (!path) return;
  try {
    notice(""); clearCompare(); $("#cmp-out").textContent = "Comparing...";
    const o = await api("/api/open", { path });
    const [geo, c] = await Promise.all([
      fetch(withT(`/api/results/${o.rid}/candidates`), { headers: { "X-Token": TOKEN } }).then((r) => r.json()),
      api(`/api/results/${st.rid}/compare?other=${o.rid}`)]);
    map.addSource("cmp", { type: "geojson", data: geo });
    map.addLayer({ id: "cmp-line", type: "line", source: "cmp", paint: { "line-color": "#1f5fd1", "line-width": ["interpolate", ["linear"], ["zoom"], 9, 1.5, 15, 3], "line-dasharray": [2, 1.5] } });
    const row = (l, a, b) => `<tr><td>${l}</td><td>${a ?? "-"}</td><td>${b ?? "-"}</td></tr>`;
    const f = (v, d = 0) => (v == null ? null : fmt(v, d));
    $("#cmp-out").innerHTML = `<table class="cmp"><thead><tr><th></th><th>Current search</th><th class="other"></th></tr></thead><tbody>` +
      row("Sites", f(c.a.n), f(c.b.n)) + row("Score 75+", f(c.a.excellent), f(c.b.excellent)) + row("Highest score", f(c.a.best), f(c.b.best)) + row("Average score", f(c.a.typical), f(c.b.typical)) +
      row("Flat area", c.a.km2 == null ? null : fSmall(c.a.km2), c.b.km2 == null ? null : fSmall(c.b.km2)) + row("Wilderness sites", f(c.a.wild), f(c.b.wild)) + `</tbody></table>` +
      `<p class="hint">${fmt(c.a_in_b)} of this search's ${fmt(c.n_a)} sites overlap the other search; ${fmt(c.b_in_a)} of the other's ${fmt(c.n_b)} sites overlap this search.</p>`;
    $("#cmp-out .other").textContent = c.b.name;
  } catch (err) { $("#cmp-out").textContent = ""; notice(err.message); }
});

// ---- recent searches ------------------------------------------------------------------------------------------
async function loadRecent() {
  let items = [];
  try { items = (await api("/api/recent")).items; } catch { return; }
  $("#recent-box").hidden = !items.length;
  const ul = $("#recent"); ul.innerHTML = "";
  for (const i of items.slice(0, 6)) {
    const li = document.createElement("li");
    const b = el("button", "open"); b.type = "button";
    const d = new Date(i.when * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
    b.innerHTML = ""; const n = document.createElement("b"); n.textContent = i.name; const m = document.createElement("small"); m.textContent = `${fmt(i.n || 0)} sites, ${d}`; b.append(n, m);
    b.onclick = async () => { try { const r = await api("/api/open", { path: i.path }); openResult({ rid: r.rid, info: r.info }); } catch (err) { notice(err.message); } };
    li.append(b); ul.append(li);
  }
}

// ---- start ----------------------------------------------------------------------------------------------------
// units and basemap switches
function applyUnits() {
  $("#units").value = units; scaleCtl.setUnit(imp() ? "imperial" : "metric");
  $$(".u-area").forEach((e) => (e.textContent = areaU()));
  Object.keys(FIELDS).forEach(showField);
  $$(".u-far").forEach((e) => (e.textContent = farU())); areaHints();
  labels(); heads(); syncOut(); summary();
  if (st.page === "run") estimate();
  if (st.rid && !$("#rt-list").hidden) loadList();
  if (!$("#detail").hidden && st.sel != null) showCandidate(st.sel, false);
}
$("#units").addEventListener("change", (e) => { units = e.target.value; try { localStorage.setItem("dispersed.units", units); } catch { /* private mode */ } applyUnits();
  const u = $("#within-u"); if (u.value === (imp() ? "km" : "mi")) { u.value = imp() ? "mi" : "km"; u.dispatchEvent(new Event("change")); } });
const INK = { topo: ["#2B2620", "#1f4f99"], imagery: ["#ffffff", "#7db3ff"] };
function setBase(m) {
  st.base_map = m;
  for (const l of ["topo", "imagery"]) map.setLayoutProperty(l, "visibility", l === m ? "visible" : "none");
  if (map.getLayer("s-line")) { map.setPaintProperty("s-line", "line-color", INK[m][0]); map.setPaintProperty("s-fill", "fill-color", INK[m][0]); map.setPaintProperty("s-route", "line-color", INK[m][1]); }
  thumb();
}
function thumb() {  // the tile of the other map under the middle of this one
  const other = st.base_map === "topo" ? "imagery" : "topo", z = Math.max(2, Math.min(15, Math.round(map.getZoom()))), c = map.getCenter(), n = 2 ** z, r = (c.lat * Math.PI) / 180;
  const x = Math.floor(((c.lng + 180) / 360) * n), y = Math.floor(((1 - Math.asinh(Math.tan(r)) / Math.PI) / 2) * n), b = $("#basemap");
  b.style.backgroundImage = `url("${map.getStyle().sources[other].tiles[0].replace("{z}", z).replace("{x}", x).replace("{y}", y)}")`;
  b.title = other === "imagery" ? "Satellite" : "Topo map"; b.setAttribute("aria-label", other === "imagery" ? "Switch to satellite" : "Switch to topo map");
}
$("#basemap").addEventListener("click", () => setBase(st.base_map === "topo" ? "imagery" : "topo"));
map.on("moveend", debounce(thumb, 400));
RAMP.forEach(([lo, c]) => { const li = el("li", "", lo); li.style.setProperty("--c", c); $("#legend ol").append(li); });
const openId = new URLSearchParams(location.search).get("open");
$$(".page h2").forEach((h) => (h.tabIndex = -1));
go("where");
applyUnits();  // not after the map: a slow map must not leave metric numbers under feet labels
ready.then(() => setBase(st.base_map));
st.started = true;
if (openId) ready.then(() => openResult({ rid: openId }));
else {
  let saved = null; try { saved = sessionStorage.getItem(JOBKEY); } catch { /* private mode */ }
  if (saved) api("/api/job/" + saved).then((s) => { if (!["done", "failed", "cancelled"].includes(s.state)) { st.job = saved; go("working"); poll(); } else rememberJob(null); }).catch(() => rememberJob(null));
}
