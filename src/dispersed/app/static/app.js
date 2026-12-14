"use strict";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const TOKEN = new URLSearchParams(location.search).get("t");
const COLORS = { ex: "#1a7a3a", good: "#6db35b", fair: "#d9c24a", wild: "#7a4bb0" };

async function api(path, body, method) {
  const r = await fetch(path, { method: method || (body === undefined ? "GET" : "POST"), headers: { "X-Token": TOKEN, "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  const j = await r.json().catch(() => ({ error: "The app stopped answering. Is the terminal still running dispersed?" }));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
const withT = (p, q = {}) => p + "?" + new URLSearchParams({ t: TOKEN, ...q });
const notice = (msg) => { const n = $("#notice"); n.textContent = msg || ""; n.hidden = !msg; };
const debounce = (f, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => f(...a), ms); }; };
const fmt = (n, d = 0) => Number(n).toLocaleString(undefined, { maximumFractionDigits: d });

// ---- map ------------------------------------------------------------------------------------------------------
const map = window.__map = new maplibregl.Map({
  container: "map", center: [-98, 39], zoom: 3.4, attributionControl: false,
  style: { version: 8, sources: { topo: { type: "raster", tileSize: 256, maxzoom: 17, tiles: ["a", "b", "c"].map((s) => `https://${s}.tile.opentopomap.org/{z}/{x}/{y}.png`) } }, layers: [{ id: "topo", type: "raster", source: "topo" }] },
});
map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
map.addControl(new maplibregl.ScaleControl({ unit: "imperial" }), "bottom-right");
map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: "© OpenTopoMap, © OpenStreetMap contributors" }));
const ready = new Promise((res) => map.on("load", res));
const EMPTY = { type: "FeatureCollection", features: [] };

// ---- state ----------------------------------------------------------------------------------------------------
const st = { kind: "route", paths: { route: null, boundary: null }, excl: [], bbox: null, area: null, est: null, estSeq: 0, job: null, rid: null, info: null, scores: null, base: null, cellSeq: 0 };

function mode(m) {
  $("#setup").hidden = m !== "setup"; $("#running").hidden = m !== "running"; $("#results").hidden = m !== "results";
  const resultsOn = m === "results" ? "visible" : "none";
  for (const id of ["cand-fill", "cand-line", "cell-fill"]) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", resultsOn);
  if (map.getLayer("area-line")) map.setLayoutProperty("area-line", "visibility", m === "results" ? "none" : "visible");
  if (map.getLayer("area-fill")) map.setLayoutProperty("area-fill", "visibility", m === "results" ? "none" : "visible");
}

// ---- 1. where -------------------------------------------------------------------------------------------------
function spec() {
  if (st.kind === "route") return { kind: "route", path: st.paths.route, within: $("#within-n").value + $("#within-u").value };
  if (st.kind === "boundary") return { kind: "boundary", path: st.paths.boundary };
  if (st.kind === "county") return { kind: "county", value: $("#county").value.trim() };
  return { kind: "bbox", bbox: st.bbox };
}
const specReady = () => { const s = spec(); return s.kind === "county" ? !!s.value : s.kind === "bbox" ? !!s.bbox : !!s.path; };

$$("#kinds button").forEach((b) => b.addEventListener("click", () => {
  st.kind = b.dataset.kind;
  $$("#kinds button").forEach((x) => x.setAttribute("aria-selected", x === b));
  $$(".kind").forEach((k) => (k.hidden = k.dataset.for !== st.kind));
  areaChanged();
}));

async function upload(file) {
  const r = await fetch(withT("/api/upload", { name: file.name }), { method: "POST", headers: { "X-Token": TOKEN }, body: file });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error);
  return j.path;
}
for (const k of ["route", "boundary"]) {
  $("#f-" + k).addEventListener("change", async (e) => {
    const f = e.target.files[0]; if (!f) return;
    try { notice(""); $("#n-" + k).textContent = f.name; st.paths[k] = await upload(f); areaChanged(true); } catch (err) { notice(err.message); }
  });
}
$("#f-excl").addEventListener("change", async (e) => {
  try {
    for (const f of e.target.files) st.excl.push({ name: f.name, path: await upload(f) });
    e.target.value = ""; renderExcl(); estimateSoon();
  } catch (err) { notice(err.message); }
});
function renderExcl() {
  const ul = $("#excl"); ul.innerHTML = "";
  st.excl.forEach((x, i) => { const li = document.createElement("li"); li.textContent = x.name; const b = document.createElement("button"); b.textContent = "×"; b.setAttribute("aria-label", "Remove " + x.name); b.onclick = () => { st.excl.splice(i, 1); renderExcl(); estimateSoon(); }; li.append(b); ul.append(li); });
}
$("#use-view").addEventListener("click", () => { const b = map.getBounds(); st.bbox = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].map((v) => +v.toFixed(4)); areaChanged(true); });
// distance: number box and slider stay in step
const syncWithin = (from) => { const v = from.value; $("#within-n").value = v; $("#within-r").value = v; };
$("#within-n").addEventListener("input", (e) => { syncWithin(e.target); areaChangedSoon(); });
$("#within-r").addEventListener("input", (e) => { syncWithin(e.target); areaChangedSoon(); });
$("#within-u").addEventListener("change", () => { const u = $("#within-u").value; const r = $("#within-r"); r.max = u === "m" ? 25000 : u === "mi" ? 15 : 25; r.step = u === "m" ? 100 : 0.25; areaChanged(); });
$("#county").addEventListener("input", debounce(() => areaChanged(), 700));

async function drawArea(fit) {
  await ready;
  const geo = st.area ? st.area.geojson : EMPTY;
  if (map.getSource("area")) map.getSource("area").setData(geo);
  else {
    map.addSource("area", { type: "geojson", data: geo });
    map.addLayer({ id: "area-fill", type: "fill", source: "area", paint: { "fill-color": "#B5452B", "fill-opacity": 0.12 } });
    map.addLayer({ id: "area-line", type: "line", source: "area", paint: { "line-color": "#B5452B", "line-width": 2 } });
  }
  if (fit && st.area) { const [w, s, e, n] = st.area.bounds; map.fitBounds([[w, s], [e, n]], { padding: 50, duration: 600 }); }
}
let areaSeq = 0;
async function areaChanged(fit) {
  const seq = ++areaSeq; notice("");
  st.area = null; $("#area-info").hidden = true;
  if (!specReady()) { drawArea(false); estimateSoon(); return; }
  try {
    $("#area-info").hidden = false; $("#area-info").textContent = "Reading the area...";
    const a = await api("/api/area", spec());
    if (seq !== areaSeq) return;
    st.area = a; $("#area-info").hidden = true; drawArea(fit !== false && (fit || st.kind !== "route"));
  } catch (err) { if (seq === areaSeq) { $("#area-info").textContent = err.message; $("#area-info").style.color = "var(--poppy)"; } return; }
  $("#area-info").style.color = "";
  estimateSoon();
}
const areaChangedSoon = debounce(() => areaChanged(false), 300);

// ---- 2. rules / estimate --------------------------------------------------------------------------------------
$("#tw").addEventListener("input", () => { tw(); });
function tw() { const v = +$("#tw").value; $("#tw-v").textContent = `terrain ${Math.round(v * 100)} / access ${Math.round((1 - v) * 100)}`; }
tw();
function rules() {
  const s = { "terrain.max_slope_pct": +$("#slope").value, "score.terrain": +$("#tw").value, "score.access": +(1 - $("#tw").value).toFixed(3), "land.wilderness": $("#wild").checked,
    "land.exclude": st.excl.map((x) => x.path), "terrain.resolution_m": +$("#res").value, "access.road_decay_m": +$("#rd").value, "access.trail_decay_m": +$("#td").value, "access.trail_factor": +$("#tf").value,
    "output.formats": ["gpkg", ...$$(".fmt:checked").map((c) => c.value)] };
  if ($("#minpatch").value) s["terrain.min_patch_m2"] = +$("#minpatch").value;
  if (!s["land.exclude"].length) delete s["land.exclude"];
  return s;
}
const estimateSoon = debounce(estimate, 600);
async function estimate() {
  const seq = ++st.estSeq, box = $("#est"); st.est = null; $("#run").disabled = true;
  if (!specReady()) { box.className = "est"; box.textContent = "Choose an area to see how big the job is."; return; }
  box.className = "est"; box.textContent = "Working out the size of the job...";
  try {
    const e = await api("/api/estimate", { spec: spec(), settings: rules() });
    if (seq !== st.estSeq) return;
    st.est = e;
    const t = (m) => (m < 90 ? `${Math.round(m)} min` : `${(m / 60).toFixed(1)} h`);
    let h = `<b>${fmt(e.legal_km2)} km²</b> of Forest Service and BLM land, in ${fmt(e.tiles)} elevation tiles.<br>`;
    h += `First run: about <b>${(e.download_mb / 1000).toFixed(1)} GB</b> of elevation downloaded and kept (${fmt(e.free_gb)} GB free), roughly ${t(e.minutes_lo)} to ${t(e.minutes_hi)}.`;
    if (e.osm) h += `<br>OpenStreetMap: ${e.osm.name} extract, ` + (e.osm.have ? "already downloaded." : `about ${fmt(e.osm.mb)} MB, downloaded once.`);
    if (e.download_mb / 1000 > e.free_gb) h += `<br><b>Not enough free disk space.</b>`;
    box.innerHTML = h;
    $("#run").disabled = e.download_mb / 1000 > e.free_gb;
  } catch (err) { if (seq === st.estSeq) { box.className = "est err"; box.textContent = err.message; } }
}
["slope", "wild", "res", "minpatch"].forEach((id) => $("#" + id).addEventListener("change", estimateSoon));
$("#tw").addEventListener("change", estimateSoon);

// ---- 3. run ---------------------------------------------------------------------------------------------------
$("#name").addEventListener("input", () => { if (!$("#folder").dataset.touched) $("#folder").placeholder = "~/dispersed/" + ($("#name").value || "camping"); });
$("#folder").addEventListener("input", () => ($("#folder").dataset.touched = "1"));
$("#run").addEventListener("click", async () => {
  notice("");
  try {
    const r = await api("/api/run", { spec: spec(), settings: rules(), name: $("#name").value, folder: $("#folder").value });
    st.job = r.job; mode("running"); poll();
  } catch (err) { notice(err.message); }
});
$("#cancel").addEventListener("click", async () => { await api(`/api/job/${st.job}/cancel`, {}); });
async function poll() {
  let s;
  try { s = await api("/api/job/" + st.job); } catch (err) { notice(err.message); return; }
  $("#bar-fill").style.width = Math.round(s.frac * 100) + "%";
  $("#stage").textContent = s.stage;
  $("#elapsed").textContent = `${Math.floor(s.seconds / 60)}m ${s.seconds % 60}s elapsed. Keep the terminal running.`;
  $("#log").textContent = s.log.join("\n");
  if (s.state === "done") return openResult({ job: st.job });
  if (s.state === "failed") { mode("setup"); notice("The run stopped: " + (s.error || "unknown error")); return; }
  if (s.state === "cancelled") { mode("setup"); notice("Cancelled."); return; }
  setTimeout(poll, 1500);
}
$("#open-btn").addEventListener("click", async () => {
  try { const r = await api("/api/open", { path: $("#open-path").value.trim() }); openResult({ rid: r.rid, info: r.info }); } catch (err) { notice(err.message); }
});

// ---- results --------------------------------------------------------------------------------------------------
const SLIDERS = { tw: ["s-tw", "o-tw", (v) => `terrain ${Math.round(v * 100)} / access ${Math.round((1 - v) * 100)}`], rd: ["s-rd", "o-rd", (v) => v + " m"], td: ["s-td", "o-td", (v) => v + " m"], tf: ["s-tf", "o-tf", (v) => Math.round(v * 100) + "% of a road"] };
const params = () => Object.fromEntries(Object.entries(SLIDERS).map(([k, [id]]) => [k, +$("#" + id).value]));

async function openResult({ job, rid, info }) {
  try {
    if (job) { rid = job; }
    st.rid = rid;
    st.info = info || await api(`/api/results/${rid}/info`);
    notice("");
  } catch (err) { notice(err.message); mode("setup"); return; }
  const i = st.info; st.base = i.base;
  for (const [k, [id]] of Object.entries(SLIDERS)) { const el = $("#" + id); if (+el.max < i.base[k]) el.max = i.base[k] * 2; el.value = i.base[k]; }
  $("#tune").hidden = !i.has_cells;
  $("#summary").innerHTML = `<b>${fmt(i.n - i.n_wild)}</b> candidates` + (i.n_wild ? ` and <b>${fmt(i.n_wild)}</b> in wilderness` : "") + `, ${i.km2.toFixed(1)} km² of flat ground.` + (i.best != null ? ` Best score ${i.best.toFixed(0)}.` : "");
  $("#files").innerHTML = i.files.map((f) => `<li><a href="${withT(`/api/results/${rid}/file/${encodeURIComponent(f)}`)}" download>${f}</a></li>`).join("");
  $("#exported").hidden = true;
  await ready; mode("results");
  await loadCandidates();
  const [w, s, e, n] = i.bounds; map.fitBounds([[w, s], [e, n]], { padding: 50, duration: 800 });
  await applyScores();
}
async function loadCandidates() {
  const geo = await (await fetch(withT(`/api/results/${st.rid}/candidates`), { headers: { "X-Token": TOKEN } })).json();
  const ids = ["cell-fill", "cand-line", "cand-fill"]; ids.forEach((id) => map.getLayer(id) && map.removeLayer(id));
  ["cands", "cells"].forEach((id) => map.getSource(id) && map.removeSource(id));
  map.addSource("cands", { type: "geojson", data: geo });
  map.addSource("cells", { type: "geojson", data: EMPTY });
  map.addLayer({ id: "cand-fill", type: "fill", source: "cands", paint: { "fill-color": COLORS.fair, "fill-opacity": ["interpolate", ["linear"], ["zoom"], 11, 0.75, 14, 0.12] } });
  map.addLayer({ id: "cell-fill", type: "fill", source: "cells", minzoom: 12.5, paint: { "fill-color": "#888", "fill-opacity": 0.78, "fill-outline-color": "rgba(255,255,255,0.35)" } });
  map.addLayer({ id: "cand-line", type: "line", source: "cands", paint: { "line-color": COLORS.fair, "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.4, 15, 2] } });
}
function classColor(scoreExpr, wildExpr) {
  return ["case", ["==", wildExpr, 1], COLORS.wild, ["step", scoreExpr, COLORS.fair, 60, COLORS.good, 75, COLORS.ex]];
}
const CELL_RAMP = ["step", ["get", "cell_score"], "#d73027", 30, "#f46d43", 40, "#fdae61", 50, "#fee08b", 60, "#d9ef8b", 70, "#91cf60", 80, "#1a9850"];
async function applyScores() {
  const seq = ++st.cellSeq;
  const sc = await api(`/api/results/${st.rid}/scores?` + new URLSearchParams(params()));
  if (seq !== st.cellSeq) return;
  st.scores = sc;
  const at = ["at", ["get", "i"], ["literal", sc.score.map((v) => (v == null ? 0 : v))]];
  const color = classColor(at, ["get", "wild"]);
  map.setPaintProperty("cand-fill", "fill-color", color);
  map.setPaintProperty("cand-line", "line-color", color);
  for (const [k, [id, out, f]] of Object.entries(SLIDERS)) $("#" + out).textContent = f(+$("#" + id).value);
  loadCells();
}
const applyScoresSoon = debounce(applyScores, 120);
for (const [, [id]] of Object.entries(SLIDERS)) $("#" + id).addEventListener("input", () => { for (const [k, [i2, o, f]] of Object.entries(SLIDERS)) $("#" + o).textContent = f(+$("#" + i2).value); applyScoresSoon(); });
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
    if (g.truncated) { $("#tip").hidden = false; $("#tip").textContent = "Zoom in a little more to see the cells."; map.getSource("cells").setData(EMPTY); return; }
    $("#tip").hidden = true;
    map.setPaintProperty("cell-fill", "fill-color", ["case", ["==", ["get", "wild"], 1], ["step", ["get", "cell_terrain"], "#cdb8e6", 50, "#a47fd0", 75, "#7a4bb0"], CELL_RAMP]);
    map.getSource("cells").setData(g);
  } catch { /* the next move retries */ }
}
map.on("moveend", debounce(loadCells, 250));

// click a candidate (or a cell inside one) for details
map.on("click", async (e) => {
  if (!st.rid || $("#results").hidden) return;
  const f = map.queryRenderedFeatures(e.point, { layers: ["cand-fill"] })[0] || map.queryRenderedFeatures(e.point, { layers: ["cell-fill"] })[0];
  if (!f) return;
  const id = f.properties.id ?? f.properties.candidate_id;
  try {
    const d = await api(`/api/results/${st.rid}/candidate/${id}?` + new URLSearchParams(params()));
    const el = document.createElement("div"); el.className = "pop";
    const h = document.createElement("h3"); h.textContent = d.name; el.append(h);
    d.description.split("\n").forEach((line) => { const p = document.createElement("p"); p.textContent = line; el.append(p); });
    const a = document.createElement("a"); a.href = `https://www.google.com/maps/search/?api=1&query=${d.lat},${d.lng}`; a.target = "_blank"; a.rel = "noopener"; a.textContent = "Open in Google Maps"; el.append(a);
    new maplibregl.Popup({ maxWidth: "300px" }).setLngLat(e.lngLat).setDOMContent(el).addTo(map);
  } catch (err) { notice(err.message); }
});
map.on("mousemove", (e) => { if (!$("#results").hidden) map.getCanvas().style.cursor = map.queryRenderedFeatures(e.point, { layers: ["cand-fill"] }).length ? "pointer" : ""; });

// take it away
$("#export").addEventListener("click", async () => {
  try {
    const r = await api(`/api/results/${st.rid}/export`, { params: params(), formats: ["kml", "geojson", "gpx"], top: 300 });
    $("#exported").hidden = false; $("#exported").textContent = `Wrote ${r.files.join(", ")} to ${r.folder}. The original files are untouched.`;
    $("#files").innerHTML += r.files.map((f) => `<li><a href="${withT(`/api/results/${st.rid}/file/${encodeURIComponent(f)}`)}" download>${f}</a></li>`).join("");
  } catch (err) { notice(err.message); }
});
$("#save-settings").addEventListener("click", (e) => { e.currentTarget.href = withT(`/api/results/${st.rid}/settings`, params()); });
$("#reveal").addEventListener("click", () => api("/api/reveal", { path: st.info.folder }));
$("#again").addEventListener("click", () => {
  const p = params(); $("#tw").value = p.tw; tw(); $("#rd").value = p.rd; $("#td").value = p.td; $("#tf").value = p.tf;
  mode("setup"); estimateSoon();
});
$("#new").addEventListener("click", () => { mode("setup"); });

// ---- start ----------------------------------------------------------------------------------------------------
mode("setup");
const openId = new URLSearchParams(location.search).get("open");
if (openId) ready.then(() => openResult({ rid: openId }));
