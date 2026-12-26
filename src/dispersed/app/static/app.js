"use strict";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const TOKEN = new URLSearchParams(location.search).get("t");
const COLORS = { ex: "#1a7a3a", good: "#6db35b", fair: "#d9c24a" };
const sz = (mb) => (mb < 1 ? `${Math.round(mb * 1000)} KB` : mb < 1000 ? `${Math.round(mb)} MB` : `${(mb / 1000).toFixed(1)} GB`);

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
const lenU = () => (imp() ? "ft" : "m"), areaU = () => (imp() ? "sq ft" : "m²");
const dLen = (m) => (imp() ? m * M_FT : m), dArea = (m2) => (imp() ? m2 * M2_FT2 : m2);
const fLen = (m) => `${fmt(dLen(m))} ${lenU()}`;
const fSmall = (km2) => { if (imp()) { const ac = km2 * KM2_MI2 * 640; return ac < 640 ? `${fmt(ac)} acres` : `${fmt(km2 * KM2_MI2, 1)} mi²`; } return km2 < 1 ? `${fmt(km2 * 100)} ha` : `${fmt(km2, 1)} km²`; };
const fBig = (km2) => { const v = imp() ? km2 * KM2_MI2 : km2; return `${fmt(v, v < 10 ? 1 : 0)} ${imp() ? "mi²" : "km²"}`; };
const FIELDS = { rd: "len", td: "len", minpatch: "area", sidepatch: "area" };  // typed values: the metric value lives in data-m
const toM = (v, kind) => (imp() ? (kind === "len" ? v / M_FT : v / M2_FT2) : v);
function showField(id) { const el = $("#" + id), m = el.dataset.m; el.value = m === "" || m == null ? "" : Math.round(FIELDS[id] === "len" ? dLen(+m) : dArea(+m)); }
for (const id of Object.keys(FIELDS)) { const el = $("#" + id); el.dataset.m = el.value; el.addEventListener("input", () => { el.dataset.m = el.value === "" ? "" : String(toM(+el.value, FIELDS[id])); }); }

// ---- map ------------------------------------------------------------------------------------------------------
const map = window.__map = new maplibregl.Map({
  container: "map", center: [-98, 39], zoom: 3.4, attributionControl: false,
  style: { version: 8, sources: { topo: { type: "raster", tileSize: 256, maxzoom: 17, tiles: ["a", "b", "c"].map((s) => `https://${s}.tile.opentopomap.org/{z}/{x}/{y}.png`) },
    imagery: { type: "raster", tileSize: 256, maxzoom: 17, tiles: ["https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}"] } },
    layers: [{ id: "topo", type: "raster", source: "topo" }, { id: "imagery", type: "raster", source: "imagery", layout: { visibility: "none" } }] },
});
map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
const scaleCtl = new maplibregl.ScaleControl({ unit: "imperial" });
map.addControl(scaleCtl, "bottom-right");
map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: "© OpenTopoMap, © OpenStreetMap contributors, USGS National Map" }));
const ready = new Promise((res) => map.on("load", res));
const EMPTY = { type: "FeatureCollection", features: [] };

// ---- state ----------------------------------------------------------------------------------------------------
const st = { kind: null, path: null, bbox: null, excl: [], area: null, est: null, estSeq: 0, job: null, rid: null, info: null, scores: null, base: null, cellSeq: 0, short: [], page: "where", drawing: false };
const PAGES = ["where", "rules", "run", "working", "review"];
const STEP_OF = { where: "where", rules: "rules", run: "run", working: "run", review: "review" };
const ORDER = ["where", "rules", "run", "review"];

function go(page) {
  if (st.drawing) cancelDrawing();
  st.page = page; notice("");
  PAGES.forEach((p) => ($("#p-" + p).hidden = p !== page));
  const cur = ORDER.indexOf(STEP_OF[page]);
  $$("#steps li").forEach((li, i) => { li.className = i < cur ? "done" : i === cur ? "now" : ""; i === cur ? li.setAttribute("aria-current", "step") : li.removeAttribute("aria-current"); });
  const back = $("#back"), next = $("#next"), nav = $("#nav");
  nav.hidden = page === "working";
  back.hidden = ["where", "working"].includes(page);
  back.textContent = page === "review" ? "Change rules" : "Back";
  next.hidden = ["run", "working"].includes(page);
  next.textContent = page === "review" ? "Save spots" : "Continue";
  syncNext();
  const results = page === "review" ? "visible" : "none", setup = results === "visible" ? "none" : "visible";
  for (const id of ["pts", "cand-case", "cand-fill", "cand-line", "cell-fill", "sel-case", "sel-fill", "sel-line", "short-line", "cmp-line", "ran-fill", "ran-line", "ran-route", "ran-excl"]) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", results);
  for (const id of ["area-line", "area-fill"]) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", setup);
  if (results === "none") closeDetail();
  if (page === "rules") routeMode();
  if (page === "run") { suggestName(); recap(); estimate(); }
  if (page === "where") loadRecent();
  $("#panel").scrollTop = 0;
  if (st.started) { const h2 = $("#p-" + page + " h2"); if (h2) h2.focus({ preventScroll: true }); }
}
function syncNext() {
  const off = st.page === "where" && !st.area;
  $("#next").disabled = off;
  $("#need").hidden = !(off && $("#area-info").hidden);
}
$("#back").addEventListener("click", () => (st.page === "review" ? changeRules() : go(page_back())));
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
  $("#c-county").classList.toggle("on", kind === "county");
  $("#c-box").classList.toggle("on", kind === "bbox");
  $("#route-opts").hidden = kind !== "route";
  if (!st.drawing) $("#draw").firstElementChild.textContent = kind === "bbox" ? "Draw the box again" : "Or draw a box on the map";
}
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
    st.path = j.path; st.fileName = f.name; chosen(j.kind);
    $("#n-area").innerHTML = `<b>${f.name}</b><small>${j.kind === "route" ? "A trail or route: searching along it." : "An area: searching inside it."} Click to choose a different file.</small>`;
    areaChanged(true);
  } catch (err) { notice(err.message); }
});
$("#f-excl").addEventListener("change", async (e) => {
  try { for (const f of e.target.files) st.excl.push({ name: f.name, path: (await upload(f)).path }); e.target.value = ""; renderExcl(); }
  catch (err) { notice(err.message); }
});
function renderExcl() {
  const ul = $("#excl"); ul.innerHTML = "";
  st.excl.forEach((x, i) => { const li = document.createElement("li"); li.textContent = x.name; const b = document.createElement("button"); b.textContent = "×"; b.setAttribute("aria-label", "Remove " + x.name); b.onclick = () => { st.excl.splice(i, 1); renderExcl(); }; li.append(b); ul.append(li); });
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
  st.drawing = on; document.body.classList.toggle("drawing", on); $("#draw-hint").hidden = !on;
  on ? map.dragPan.disable() : map.dragPan.enable();
  $("#draw").firstElementChild.textContent = on ? "Drawing... drag on the map" : (st.bbox ? "Draw the box again" : "Or draw a box on the map");
}
const rect = (a, b) => ({ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[[a.lng, a.lat], [b.lng, a.lat], [b.lng, b.lat], [a.lng, b.lat], [a.lng, a.lat]]] } });
map.on("mousedown", (e) => { if (st.drawing) { box.a = e.lngLat; e.preventDefault(); } });
map.on("mousemove", (e) => { if (st.drawing && box.a && map.getSource("area")) map.getSource("area").setData(rect(box.a, e.lngLat)); });
function finishBox(b) {
  if (!st.drawing || !box.a || !b) return;
  const a = box.a; box.a = null;
  if (Math.abs(a.lng - b.lng) < 1e-4 || Math.abs(a.lat - b.lat) < 1e-4) return;
  st.bbox = [Math.min(a.lng, b.lng), Math.min(a.lat, b.lat), Math.max(a.lng, b.lng), Math.max(a.lat, b.lat)].map((v) => +v.toFixed(4));
  setDrawing(false); chosen("bbox"); areaChanged(false);
}
map.on("mouseup", (e) => finishBox(e.lngLat));
map.on("touchstart", (e) => { if (st.drawing && e.points.length === 1) { box.a = e.lngLat; box.last = e.lngLat; } });
map.on("touchmove", (e) => { if (st.drawing && box.a) { box.last = e.lngLat; map.getSource("area").setData(rect(box.a, e.lngLat)); } });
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
  if (map.getSource("area")) return;
  map.addSource("area", { type: "geojson", data: EMPTY });
  map.addLayer({ id: "area-fill", type: "fill", source: "area", paint: { "fill-color": "#B5452B", "fill-opacity": 0.14 } });
  map.addLayer({ id: "area-line", type: "line", source: "area", paint: { "line-color": "#B5452B", "line-width": 2.5 } });
}
async function drawArea(fit) {
  await ensureArea();
  map.getSource("area").setData(st.area ? st.area.geojson : EMPTY);
  if (fit && st.area) { const [w, s, e, n] = st.area.bounds; map.fitBounds([[w, s], [e, n]], { padding: 60, duration: dur(600) }); }
}
let areaSeq = 0;
async function areaChanged(fit) {
  const seq = ++areaSeq; notice("");
  st.area = null; syncNext();
  if (!specReady()) { drawArea(false); return; }
  const info = $("#area-info"); info.hidden = false; info.style.color = ""; info.textContent = "Reading the area..."; syncNext();
  try {
    const a = await api("/api/area", spec());
    if (seq !== areaSeq) return;
    st.area = a; info.hidden = true; syncNext(); drawArea(fit);
  } catch (err) { if (seq === areaSeq) { info.textContent = err.message; info.style.color = "var(--poppy)"; } }
}
const areaChangedSoon = debounce(() => areaChanged(false), 300);

let routeOn = false;
function useRoute(on) {  // access measured to the route: roads and trails drop out, so hide their settings
  routeOn = on; $$(".trail-only").forEach((e) => (e.hidden = on)); labels();
}
function labels() {
  $("#l-rd").textContent = `How far access reaches from ${routeOn ? "your route" : "a road"} (${lenU()})`;
  $("#l-td").textContent = `How far access reaches from a trail (${lenU()})`;
  $("#l-srd").textContent = `How far access reaches from ${routeOn ? "your route" : "a road"}`;
}
function routeMode() {
  $("#access-from").hidden = st.kind !== "route";
  useRoute(st.kind === "route" && $("#afrom").value === "route");
}
$("#afrom").addEventListener("change", routeMode);
// ---- 2. rules -------------------------------------------------------------------------------------------------
function tw() { const v = +$("#tw").value, t = `flat ground ${Math.round(v * 100)}, access ${Math.round((1 - v) * 100)}`; $("#tw-v").textContent = t; $("#tw").setAttribute("aria-valuetext", t); }
$("#tw").addEventListener("input", tw); tw();
function rules() {
  const s = { "terrain.max_slope_pct": +$("#slope").value, "score.terrain": +$("#tw").value, "score.access": +(1 - $("#tw").value).toFixed(3), "land.wilderness": $("#wild").checked,
    "land.exclude": st.excl.map((x) => x.path), "terrain.resolution_m": +$("#res").value, "access.road_decay_m": +$("#rd").dataset.m, "access.trail_decay_m": +$("#td").dataset.m, "access.trail_factor": +$("#tf").value,
    "output.formats": ["gpkg"] };  // the app keeps this one; everything else is made when you save
  if (st.kind === "route") s["access.measure"] = $("#afrom").value;
  if ($("#minpatch").dataset.m !== "") s["terrain.min_patch_m2"] = +$("#minpatch").dataset.m;
  if ($("#sidepatch").dataset.m !== "") s["terrain.roadside_min_patch_m2"] = +$("#sidepatch").dataset.m;
  s["output.units"] = units;
  if (!s["land.exclude"].length) delete s["land.exclude"];
  return s;
}

// ---- 3. run ---------------------------------------------------------------------------------------------------
function recap() {
  const s = spec(), r = rules(), li = [];
  li.push(s.kind === "route" ? `Along your trail, within ${s.within.replace(/(\d)([a-z]+)$/, "$1 $2")}` : s.kind === "boundary" ? "Inside your area" : s.kind === "county" ? s.value : "Inside the box you drew");
  li.push(`Flat means under ${r["terrain.max_slope_pct"]}% slope (up to ${Math.round(r["terrain.max_slope_pct"] * 1.5)}% right beside a road or trail at 1 m)`);
  const t = Math.round(r["score.terrain"] * 100); li.push(t === 55 ? "Flat ground 55%, access 45% (the default mix)" : `Flat ground ${t}%, access ${100 - t}%`);
  li.push(r["land.wilderness"] ? "Wilderness included (on foot)" : "Wilderness left out");
  li.push(st.kind === "route" ? (r["access.measure"] === "route" ? "Access judged from your route" : "Access judged from roads and trails") : "Access judged from roads and trails");
  li.push(r["terrain.resolution_m"] === 1 ? "1 m elevation data" : `${r["terrain.resolution_m"]} m elevation data (coarse: small flat spots are missed)`);
  if (st.excl.length) li.push(`${st.excl.length} excluded area file${st.excl.length > 1 ? "s" : ""}`);
  $("#recap").innerHTML = ""; li.forEach((x) => { const e = document.createElement("li"); e.textContent = x; $("#recap").append(e); });
}
async function estimate() {
  const seq = ++st.estSeq, bx = $("#est"); st.est = null; $("#run").disabled = true;
  bx.className = "est"; bx.textContent = "Working out the size of the job...";
  try {
    const e = await api("/api/estimate", { spec: spec(), settings: rules() });
    if (seq !== st.estSeq) return;
    st.est = e;
    const t = (m) => (m < 90 ? `${Math.round(m)} min` : `${(m / 60).toFixed(1)} h`);
    let h = `<b>${fBig(e.legal_km2)}</b> of Forest Service and BLM land, in ${fmt(e.tiles)} elevation tiles.<br>`;
    h += `First run: about <b>${sz(e.download_mb)}</b> of elevation downloaded and kept (${fmt(e.free_gb)} GB free), roughly ${t(e.minutes_lo)} to ${t(e.minutes_hi)}.`;
    if (e.osm) h += `<br>OpenStreetMap: ${e.osm.name} extract, ` + (e.osm.have ? "already downloaded." : `about ${fmt(e.osm.mb)} MB, downloaded once.`);
    if (e.download_mb / 1000 > e.free_gb) h += `<br><b>Not enough free disk space.</b>`;
    bx.innerHTML = h; $("#run").disabled = e.download_mb / 1000 > e.free_gb;
  } catch (err) { if (seq === st.estSeq) { bx.className = "est err"; bx.textContent = err.message; } }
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
  notice("");
  try {
    const r = await api("/api/run", { spec: spec(), settings: rules(), name: $("#name").value, folder: $("#folder").value });
    st.job = r.job; rememberJob(r.job); go("working"); poll();
  } catch (err) { notice(err.message); }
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
  $("#elapsed").textContent = `${Math.floor(s.seconds / 60)}m ${s.seconds % 60}s elapsed`;
  $("#quiet").hidden = s.quiet_s < 45;
  $("#quiet").textContent = `No new output for ${s.quiet_s} s. Large downloads and slow servers do this. The search is still running.`;
  $("#log").textContent = s.log.join("\n");
  if (s.state === "done") { rememberJob(null); return openResult({ job: st.job }); }
  if (s.state === "failed") { rememberJob(null); go(st.kind ? "run" : "where"); notice("The run stopped: " + (s.error || "unknown error")); return; }
  if (s.state === "cancelled") { rememberJob(null); go(st.kind ? "run" : "where"); notice("Cancelled."); return; }
  setTimeout(poll, 1500);
}

$("#open-btn").addEventListener("click", async () => {
  try { const r = await api("/api/open", { path: $("#open-path").value.trim() }); openResult({ rid: r.rid, info: r.info }); } catch (err) { notice(err.message); }
});

// basemap: muted by default so results stand out
function mute() { if (!map.getLayer("topo")) return; const on = $("#muted").checked; map.setPaintProperty("topo", "raster-saturation", on ? -0.8 : 0); map.setPaintProperty("topo", "raster-contrast", on ? -0.25 : 0); map.setPaintProperty("topo", "raster-brightness-min", on ? 0.12 : 0); }
$("#muted").addEventListener("change", mute); ready.then(mute);

// ---- results --------------------------------------------------------------------------------------------------
const SLIDERS = { tw: ["s-tw", "o-tw", (v) => `flat ground ${Math.round(v * 100)}, access ${Math.round((1 - v) * 100)}`], rd: ["s-rd", "o-rd", (v) => fLen(v)], td: ["s-td", "o-td", (v) => fLen(v)], tf: ["s-tf", "o-tf", (v) => Math.round(v * 100) + "% of a road"] };
const params = () => Object.fromEntries(Object.entries(SLIDERS).map(([k, [id]]) => [k, +$("#" + id).value]));

async function openResult({ job, rid, info }) {
  try {
    if (job) { rid = job; }
    st.rid = rid;
    st.info = info || await api(`/api/results/${rid}/info`);
    notice("");
  } catch (err) { notice(err.message); go("where"); return; }
  const i = st.info; st.base = i.base;
  for (const [k, [id]] of Object.entries(SLIDERS)) { const el = $("#" + id); if (+el.max < i.base[k]) el.max = i.base[k] * 2; el.value = i.base[k]; }
  $("#rtabs [data-t=tune]").hidden = !i.has_cells;
  useRoute(i.access_from === "route");
  summary();
  await ready; go("review");
  await loadCandidates();
  await loadShort(); clearCompare(); showTab("tune"); closeDetail(); await loadRan();
  const [w, s, e, n] = i.bounds; map.fitBounds([[w, s], [e, n]], { padding: 50, duration: dur(800) });
  await applyScores();
}
function summary() {
  const i = st.info; if (!i) return;
  $("#summary").innerHTML = `<b>${fmt(i.n)}</b> spots` + (i.n_wild ? ` (${fmt(i.n_wild)} in wilderness, on foot only)` : "") + `, ${fSmall(i.km2)} of flat ground.` + (i.best != null ? ` Best score ${i.best.toFixed(0)}.` : "");
}
async function loadCandidates() {
  const get = async (w) => (await fetch(withT(`/api/results/${st.rid}/${w}`), { headers: { "X-Token": TOKEN } })).json();
  const [geo, pts] = await Promise.all([get("candidates"), get("points")]);
  ["cell-fill", "cand-line", "cand-fill", "cand-case", "pts", "sel-case", "sel-fill", "sel-line", "short-line"].forEach((id) => map.getLayer(id) && map.removeLayer(id));
  ["cands", "cells", "ptsrc"].forEach((id) => map.getSource(id) && map.removeSource(id));
  map.addSource("cands", { type: "geojson", data: geo });
  map.addSource("ptsrc", { type: "geojson", data: pts });
  map.addSource("cells", { type: "geojson", data: EMPTY });
  // a white casing under everything so shapes separate from the map; dots stand in until polygons are big enough to see
  map.addLayer({ id: "cand-case", type: "line", source: "cands", minzoom: 11, paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 11, 2.5, 15, 4.5], "line-opacity": 0.95 } });
  map.addLayer({ id: "cand-fill", type: "fill", source: "cands", minzoom: 11, paint: { "fill-color": COLORS.fair, "fill-opacity": ["interpolate", ["linear"], ["zoom"], 11, 0.9, 14.5, 0.1] } });
  map.addLayer({ id: "cell-fill", type: "fill", source: "cells", minzoom: 12.5, paint: { "fill-color": "#888", "fill-opacity": 0.85, "fill-outline-color": "rgba(255,255,255,0.4)" } });
  map.addLayer({ id: "cand-line", type: "line", source: "cands", minzoom: 11, paint: { "line-color": COLORS.fair, "line-width": ["interpolate", ["linear"], ["zoom"], 11, 1, 15, 2.5] } });
  const none = ["==", ["get", "id"], -1];
  map.addLayer({ id: "short-line", type: "line", source: "cands", filter: ["in", ["get", "id"], ["literal", []]], paint: { "line-color": "#2B2620", "line-width": 3 } });
  map.addLayer({ id: "pts", type: "circle", source: "ptsrc", maxzoom: 13, paint: { "circle-color": COLORS.fair, "circle-radius": ["interpolate", ["linear"], ["zoom"], 6, 3.5, 11, 5.5, 13, 8], "circle-stroke-color": "#fff", "circle-stroke-width": 1.6, "circle-opacity": 0.95 } });
  // the selected candidate: its own outline, always drawn (even zoomed out), so it is clear which one you clicked
  map.addLayer({ id: "sel-case", type: "line", source: "cands", filter: none, layout: { "line-join": "round" }, paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 24, 13, 15, 15, 9] } });
  map.addLayer({ id: "sel-fill", type: "fill", source: "cands", filter: none, paint: { "fill-color": "#B5452B", "fill-opacity": 0.4 } });
  map.addLayer({ id: "sel-line", type: "line", source: "cands", filter: none, layout: { "line-join": "round" }, paint: { "line-color": "#B5452B", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 14, 13, 8, 15, 4.5] } });
  if (st.sel) selectCandidate(st.sel);
}
const NONE = ["==", ["get", "id"], -1];
function selectCandidate(id) {
  st.sel = id;
  for (const l of ["sel-case", "sel-fill", "sel-line"]) if (map.getLayer(l)) map.setFilter(l, id == null ? NONE : ["==", ["get", "id"], id]);
  if (map.getLayer("pts")) map.setFilter("pts", id == null ? null : ["!=", ["get", "id"], id]);  // the selected one is drawn as its outline instead of a dot
}
function closeDetail() {
  const was = !$("#detail").hidden; $("#detail").hidden = true; selectCandidate(null);
  if (was && st.back && st.back.isConnected) st.back.focus();
  st.back = null;
}
$("#detail-x").addEventListener("click", closeDetail);
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#save").open) (st.drawing ? cancelDrawing() : closeDetail()); });
// where the search was: the area (dashed), the route you gave, and anything you ruled out
async function loadRan() {
  for (const l of ["ran-fill", "ran-line", "ran-route", "ran-excl"]) if (map.getLayer(l)) map.removeLayer(l);
  if (map.getSource("ran")) map.removeSource("ran");
  let g = { type: "FeatureCollection", features: [] };
  try { g = await (await fetch(withT(`/api/results/${st.rid}/area`), { headers: { "X-Token": TOKEN } })).json(); } catch { /* an older result has none */ }
  if (!g.features.length && st.area && st.area.geojson) g = { type: "FeatureCollection", features: [{ type: "Feature", properties: { kind: "area" }, geometry: st.area.geojson.features ? st.area.geojson.features[0].geometry : st.area.geojson.geometry || st.area.geojson }] };
  $("#ran-row").hidden = !g.features.length;
  if (!g.features.length) return;
  map.addSource("ran", { type: "geojson", data: g });
  const kind = (k) => ["==", ["get", "kind"], k], before = "cand-case";
  map.addLayer({ id: "ran-excl", type: "fill", source: "ran", filter: kind("exclude"), paint: { "fill-color": "#6F6453", "fill-opacity": 0.35 } }, before);
  map.addLayer({ id: "ran-fill", type: "fill", source: "ran", filter: kind("area"), paint: { "fill-color": "#2B2620", "fill-opacity": 0.05 } }, before);
  map.addLayer({ id: "ran-line", type: "line", source: "ran", filter: ["any", kind("area"), kind("exclude")], paint: { "line-color": "#2B2620", "line-width": 2.2, "line-dasharray": [3, 2] } }, before);
  map.addLayer({ id: "ran-route", type: "line", source: "ran", filter: kind("route"), layout: { "line-join": "round" }, paint: { "line-color": "#1f4f99", "line-width": 3 } }, before);
  setRanVisible($("#ran").checked); setBase(st.base_map || "topo");
}
function setRanVisible(on) { for (const l of ["ran-fill", "ran-line", "ran-route", "ran-excl"]) if (map.getLayer(l)) map.setLayoutProperty(l, "visibility", on ? "visible" : "none"); }
$("#ran").addEventListener("change", (e) => setRanVisible(e.target.checked));
function classColor(scoreExpr) {
  return ["step", scoreExpr, COLORS.fair, 60, COLORS.good, 75, COLORS.ex];
}
const CELL_RAMP = ["step", ["get", "cell_score"], "#d73027", 30, "#f46d43", 40, "#fdae61", 50, "#fee08b", 60, "#d9ef8b", 70, "#91cf60", 80, "#1a9850"];
async function applyScores() {
  const seq = ++st.cellSeq;
  const sc = await api(`/api/results/${st.rid}/scores?` + new URLSearchParams(params()));
  if (seq !== st.cellSeq) return;
  st.scores = sc;
  const at = ["at", ["get", "i"], ["literal", sc.score.map((v) => (v == null ? 0 : v))]];
  const color = classColor(at);
  map.setPaintProperty("cand-fill", "fill-color", color);
  map.setPaintProperty("cand-line", "line-color", color);
  map.setPaintProperty("pts", "circle-color", color);
  syncOut();
  loadCells();
  if (!$("#rt-list").hidden) loadList();
}
const applyScoresSoon = debounce(applyScores, 120);
function syncOut() { for (const [, [id, out, f]] of Object.entries(SLIDERS)) { const t = f(+$("#" + id).value); $("#" + out).textContent = t; $("#" + id).setAttribute("aria-valuetext", t); } }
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
    if (g.truncated) { $("#tip").hidden = false; $("#tip").textContent = "Zoom in a little more to see the scored squares."; map.getSource("cells").setData(EMPTY); return; }
    $("#tip").hidden = true;
    map.setPaintProperty("cell-fill", "fill-color", CELL_RAMP);
    map.getSource("cells").setData(g);
  } catch { /* the next move retries */ }
}
map.on("moveend", debounce(loadCells, 250));

// click a candidate (or a cell inside one) for details
const isShort = (id) => st.short.some((x) => x.id === id);
async function showCandidate(id, focus) {
  try {
    const d = await api(`/api/results/${st.rid}/candidate/${id}?` + new URLSearchParams({ ...params(), units }));
    const el = $("#detail-body"); el.innerHTML = "";
    const h = document.createElement("h3"); h.textContent = d.name; el.append(h);
    d.description.split("\n").forEach((line) => { const p = document.createElement("p"); p.textContent = line; el.append(p); });
    const star = document.createElement("button"); star.className = "star";
    const paint = () => (star.textContent = isShort(id) ? "★ On your shortlist (remove)" : "☆ Add to shortlist");
    paint(); star.onclick = () => { toggleShort(id); paint(); }; el.append(star);
    el.append(document.createElement("br"));
    const a = document.createElement("a"); a.href = `https://www.google.com/maps/search/?api=1&query=${d.lat},${d.lng}`; a.target = "_blank"; a.rel = "noopener"; a.textContent = "Open in Google Maps"; el.append(a);
    $("#detail").hidden = false; selectCandidate(id);
    if (focus) { st.back = document.activeElement; const h3 = $("#detail-body h3"); h3.tabIndex = -1; h3.focus(); }
  } catch (err) { notice(err.message); }
}
map.on("click", (e) => {
  if (!st.rid || st.page !== "review" || st.drawing) return;
  const q = (l) => map.queryRenderedFeatures(e.point, { layers: [l] })[0];
  const f = q("pts") || q("cand-fill") || q("cell-fill");
  if (f) showCandidate(f.properties.id ?? f.properties.candidate_id, false);
});
map.on("mousemove", (e) => { if (st.page === "review") map.getCanvas().style.cursor = map.queryRenderedFeatures(e.point, { layers: ["cand-fill", "pts"] }).length ? "pointer" : ""; });

// ---- save spots: always the spots and scores on screen ------------------------------------------------------------------
const APPS = [["CalTopo", "kml"], ["Google Earth", "kml"], ["Gaia or phone", "gpx"], ["QGIS", "gpkg"], ["Spreadsheet", "csv"]];
const MANY = 1000;  // more than this is slow in CalTopo and on phones, so the best ones are offered first
const save = { set: null, seq: 0 };
function saveSets() {
  const n = st.info.n, short = ["short", `Shortlist ${st.short.length}`, !st.short.length];
  return n > MANY ? [["top", `Top ${fmt(MANY)}`], ["all", `All ${fmt(n)}`], short] : [["all", `All ${fmt(n)}`], short];
}
const saveQuery = () => ({ ...params(), units, set: save.set === "short" ? "short" : "all", top: save.set === "top" ? MANY : 0 });
async function openSave() {
  if (!st.info.n) return notice("There are no spots to save.");
  const sets = saveSets();
  if (!sets.some(([k, , off]) => k === save.set && !off)) save.set = sets[0][0];
  $("#save").showModal(); renderSave();
}
function renderSave() {
  const box = $("#save-set"); box.innerHTML = "";
  for (const [k, text, off] of saveSets()) {
    const l = document.createElement("label"), i = document.createElement("input"), s = document.createElement("span");
    i.type = "radio"; i.name = "save-set"; i.checked = k === save.set; i.disabled = !!off; s.textContent = text;
    i.addEventListener("change", () => { save.set = k; saveRows(); }); l.append(i, s); box.append(l);
  }
  saveRows();
}
async function saveRows() {
  const seq = ++save.seq, ul = $("#save-rows"); ul.innerHTML = ""; $("#save-msg").textContent = "";
  for (const [app, ext] of APPS) {
    const li = document.createElement("li"), n = document.createElement("b"), m = document.createElement("span"), b = document.createElement("button");
    n.textContent = app; m.textContent = ext.toUpperCase(); m.dataset.ext = ext;
    b.type = "button"; b.className = "btn"; b.textContent = "Download"; b.setAttribute("aria-label", `Download for ${app}`);
    b.addEventListener("click", () => download(b, app, ext)); li.append(n, m, b); ul.append(li);
  }
  try {
    await flushShort();
    for (const f of ["kml", "gpx", "csv", "gpkg"]) {  // quick ones first
      const s = await api(`/api/results/${st.rid}/sizes?` + new URLSearchParams({ ...saveQuery(), formats: f }));
      if (seq !== save.seq || !$("#save").open) return;
      $$(`#save-rows [data-ext=${f}]`).forEach((m) => (m.textContent = `${f.toUpperCase()} · ${sz(s[f] / 1e6)}`));
    }
  } catch { /* a size is only a nicety; the download itself reports problems */ }
}
async function download(b, app, ext) {
  const say = (t, cls) => { $("#save-msg").className = "sr"; b.textContent = t; b.className = "btn " + cls; $("#save-msg").textContent = `${app}: ${t}`; };
  b.disabled = true; say("Preparing…", "");
  try {
    await flushShort();
    const r = await fetch(withT(`/api/results/${st.rid}/download/${ext}`, saveQuery()));
    if (!r.ok) throw new Error((await r.json()).error);
    const a = document.createElement("a"), url = URL.createObjectURL(await r.blob());
    a.href = url; a.download = /filename="(.+)"/.exec(r.headers.get("Content-Disposition"))[1]; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    say("Downloaded ✓", "done");
  } catch (err) { say("Try again", "failed"); $("#save-msg").textContent = err.message; $("#save-msg").className = "err"; }
  b.disabled = false; b.focus();
}
$("#save-x").addEventListener("click", () => $("#save").close());
$("#save").addEventListener("click", (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); });  // a click outside
$("#save-settings").addEventListener("click", (e) => { e.currentTarget.href = withT(`/api/results/${st.rid}/settings`, params()); });
$("#reveal").addEventListener("click", () => api("/api/reveal", { path: st.info.folder }));
function changeRules() {
  const p = params(); $("#tw").value = p.tw; tw(); $("#rd").dataset.m = p.rd; $("#td").dataset.m = p.td; showField("rd"); showField("td"); $("#tf").value = p.tf;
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
const lst = { sort: "rank", dir: "asc", seq: 0 };
const HEAD = { area_m2: "Area", dist_road_m: "Road", elev_m: "Elev" };
function heads() { $$("#tbl th[data-k] button").forEach((b) => { const k = b.parentElement.dataset.k; if (HEAD[k]) b.textContent = `${HEAD[k]} ${k === "area_m2" ? (imp() ? "ft²" : "m²") : lenU()}`; }); }
$$("#tbl th[data-k]").forEach((th) => {
  const b = document.createElement("button"); b.type = "button"; b.textContent = th.textContent; th.textContent = ""; th.append(b);
  b.addEventListener("click", () => {
    const k = th.dataset.k;
    lst.dir = lst.sort === k ? (lst.dir === "asc" ? "desc" : "asc") : (k === "rank" || k === "dist_road_m" ? "asc" : "desc"); lst.sort = k; loadList();
  });
});
$("#l-scope").addEventListener("change", loadList);
async function loadList() {
  const seq = ++lst.seq, scope = $("#l-scope").value;
  const q = { ...params(), sort: lst.sort, dir: lst.dir, scope, limit: 300 };
  const t = await api(`/api/results/${st.rid}/table?` + new URLSearchParams(q));
  if (seq !== lst.seq) return;
  $$("#tbl th[data-k]").forEach((th) => { th.classList.toggle("on", th.dataset.k === lst.sort); th.setAttribute("aria-sort", th.dataset.k === lst.sort ? (lst.dir === "asc" ? "ascending" : "descending") : "none"); });
  const body = $("#tbl tbody"); body.innerHTML = "";
  for (const r of t.rows) {
    const tr = document.createElement("tr");
    const star = document.createElement("button"); star.className = "star" + (isShort(r.id) ? " on" : ""); star.textContent = isShort(r.id) ? "★" : "☆"; star.setAttribute("aria-label", "Add or remove spot " + r.id + " on the shortlist");
    star.onclick = (e) => { e.stopPropagation(); toggleShort(r.id); star.className = "star" + (isShort(r.id) ? " on" : ""); star.textContent = isShort(r.id) ? "★" : "☆"; };
    const c0 = document.createElement("td"); c0.append(star); tr.append(c0);
    for (const v of [r.rank, r.score, r.area_m2 == null ? null : dArea(r.area_m2), r.dist_road_m == null ? null : dLen(r.dist_road_m), r.elev_m == null ? null : dLen(r.elev_m)]) { const td = document.createElement("td"); td.textContent = v == null ? "-" : fmt(v); tr.append(td); }
    const open = (kb) => { map.flyTo({ center: [r.lng, r.lat], zoom: Math.max(map.getZoom(), 15.5), duration: dur(700) }); setTimeout(() => showCandidate(r.id, kb), dur(800)); };
    tr.tabIndex = 0; tr.onclick = () => open(false);
    tr.onkeydown = (e) => { if (e.target === tr && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); open(true); } };
    body.append(tr);
  }
  $("#l-note").textContent = t.total > t.rows.length ? `Showing ${t.rows.length} of ${fmt(t.total)}. Save spots has the rest.` : `${fmt(t.total)} spots.`;
}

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
  for (const l of ["short-line"]) if (map.getLayer(l)) map.setFilter(l, ["in", ["get", "id"], ["literal", ids]]);
  $("#short-n").textContent = ids.length;
  if (save) saveShort();
  if (!$("#rt-short").hidden) renderShort();
}
function renderShort() {
  const ul = $("#short"); ul.innerHTML = "";
  if (!st.short.length) { ul.innerHTML = '<li class="hint">Nothing yet. Use the ☆ in the List tab or in a spot\'s details.</li>'; return; }
  st.short.forEach((x, i) => {
    const li = document.createElement("li");
    const inp = document.createElement("input"); inp.type = "text"; inp.value = x.label; inp.placeholder = `Camp ${i + 1} (spot ${x.id})`; inp.setAttribute("aria-label", "Name for spot " + x.id);
    inp.oninput = () => { x.label = inp.value; saveShort(); };
    const go2 = document.createElement("button"); go2.className = "btn"; go2.textContent = "Show"; go2.onclick = async () => { const d = await api(`/api/results/${st.rid}/candidate/${x.id}?` + new URLSearchParams(params())); map.flyTo({ center: [d.lng, d.lat], zoom: 16, duration: dur(700) }); setTimeout(() => showCandidate(x.id, true), dur(800)); };
    const rm = document.createElement("button"); rm.className = "star on"; rm.textContent = "★"; rm.setAttribute("aria-label", "Remove from shortlist"); rm.onclick = () => toggleShort(x.id);
    li.append(rm, inp, go2); ul.append(li);
  });
}
// ---- compare --------------------------------------------------------------------------------------------------
async function loadCompareChoices() {
  const items = (await api("/api/recent")).items.filter((i) => i.path !== (st.info && st.info.path));
  const sel = $("#cmp-with"); sel.innerHTML = "";
  if (!items.length) sel.innerHTML = "<option value=''>No other searches yet</option>";
  items.forEach((i) => { const o = document.createElement("option"); o.value = i.path; o.textContent = `${i.name} (${fmt(i.n || 0)} spots)`; sel.append(o); });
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
    $("#cmp-out").innerHTML = `<table class="cmp"><thead><tr><th></th><th>This (${c.a.name})</th><th style="color:#1f5fd1">Other (${c.b.name})</th></tr></thead><tbody>` +
      row("Spots", f(c.a.n), f(c.b.n)) + row("Score 75+", f(c.a.excellent), f(c.b.excellent)) + row("Best score", f(c.a.best), f(c.b.best)) + row("Average score", f(c.a.typical), f(c.b.typical)) +
      row("Flat ground", c.a.km2 == null ? null : fSmall(c.a.km2), c.b.km2 == null ? null : fSmall(c.b.km2)) + row("Wilderness", f(c.a.wild), f(c.b.wild)) + `</tbody></table>` +
      `<p class="hint">${fmt(c.a_in_b)} of this search's ${fmt(c.n_a)} spots overlap one in the other search; ${fmt(c.b_in_a)} of the other's ${fmt(c.n_b)} overlap one here. Scores are the stored ones from each run.</p>`;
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
    const b = document.createElement("button"); b.className = "btn wide"; b.style.justifyContent = "space-between";
    const d = new Date(i.when * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
    b.innerHTML = ""; const n = document.createElement("b"); n.textContent = i.name; const m = document.createElement("small"); m.textContent = `${fmt(i.n || 0)} spots, ${d}`; b.append(n, m);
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
  $("#minpatch").placeholder = "default"; $("#sidepatch").placeholder = `default (${fmt(dArea(30))} at 1 m; 0 = off)`;
  labels(); heads(); syncOut(); summary();
  if (st.page === "run") estimate();
  if (st.rid && !$("#rt-list").hidden) loadList();
  if (!$("#detail").hidden && st.sel != null) showCandidate(st.sel, false);
}
$("#units").addEventListener("change", (e) => { units = e.target.value; try { localStorage.setItem("dispersed.units", units); } catch { /* private mode */ } applyUnits();
  const u = $("#within-u"); if (u.value === (imp() ? "km" : "mi")) { u.value = imp() ? "mi" : "km"; u.dispatchEvent(new Event("change")); } });
const RANINK = { topo: ["#2B2620", "#1f4f99"], imagery: ["#ffffff", "#7db3ff"] };
function setBase(m) {
  const topo = m === "topo";
  map.setLayoutProperty("topo", "visibility", topo ? "visible" : "none"); map.setLayoutProperty("imagery", "visibility", topo ? "none" : "visible");
  $("#mute-l").hidden = !topo;
  const [ink, route] = RANINK[m];
  for (const l of ["ran-line"]) if (map.getLayer(l)) map.setPaintProperty(l, "line-color", ink);
  if (map.getLayer("ran-route")) map.setPaintProperty("ran-route", "line-color", route);
  st.base_map = m;
}
$$("input[name=bm]").forEach((r) => r.addEventListener("change", () => setBase(r.value)));
const openId = new URLSearchParams(location.search).get("open");
$$(".page h2").forEach((h) => (h.tabIndex = -1));
go("where");
ready.then(() => { applyUnits(); });
st.started = true;
if (openId) ready.then(() => openResult({ rid: openId }));
else {
  let saved = null; try { saved = sessionStorage.getItem(JOBKEY); } catch { /* private mode */ }
  if (saved) api("/api/job/" + saved).then((s) => { if (!["done", "failed", "cancelled"].includes(s.state)) { st.job = saved; go("working"); poll(); } else rememberJob(null); }).catch(() => rememberJob(null));
}
