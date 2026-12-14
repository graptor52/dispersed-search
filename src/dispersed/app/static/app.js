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
const st = { kind: null, path: null, bbox: null, excl: [], area: null, est: null, estSeq: 0, job: null, rid: null, info: null, scores: null, base: null, cellSeq: 0, page: "where", drawing: false };
const PAGES = ["where", "rules", "run", "working", "review", "export"];
const STEP_OF = { where: "where", rules: "rules", run: "run", working: "run", review: "review", export: "export" };
const ORDER = ["where", "rules", "run", "review", "export"];

function go(page) {
  st.page = page; notice("");
  PAGES.forEach((p) => ($("#p-" + p).hidden = p !== page));
  const cur = ORDER.indexOf(STEP_OF[page]);
  $$("#steps li").forEach((li, i) => { li.className = i < cur ? "done" : i === cur ? "now" : ""; });
  const back = $("#back"), next = $("#next"), nav = $("#nav");
  nav.hidden = page === "working";
  back.hidden = ["where", "review", "working"].includes(page);
  next.hidden = ["run", "export", "working"].includes(page);
  next.textContent = page === "review" ? "Get the files" : "Continue";
  next.disabled = page === "where" && !st.area;
  const results = ["review", "export"].includes(page) ? "visible" : "none", setup = results === "visible" ? "none" : "visible";
  for (const id of ["pts", "cand-case", "cand-fill", "cand-line", "cell-fill"]) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", results);
  for (const id of ["area-line", "area-fill"]) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", setup);
  if (page === "run") { recap(); estimate(); }
  $("#panel").scrollTop = 0;
}
$("#back").addEventListener("click", () => go(page_back()));
$("#next").addEventListener("click", () => go(page_next()));
const page_next = () => ({ where: "rules", rules: "run", review: "export" })[st.page];
const page_back = () => ({ rules: "where", run: "rules", export: "review" })[st.page];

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
    st.path = j.path; chosen(j.kind);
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
$("#within-n").addEventListener("input", (e) => { syncWithin(e.target.value); areaChangedSoon(); });
$("#within-r").addEventListener("input", (e) => { syncWithin(e.target.value); areaChangedSoon(); });
$("#within-u").addEventListener("change", () => { const u = $("#within-u").value, r = $("#within-r"); r.max = u === "m" ? 25000 : u === "mi" ? 15 : 25; r.step = u === "m" ? 100 : 0.25; areaChanged(); });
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
map.on("mouseup", (e) => {
  if (!st.drawing || !box.a) return;
  const a = box.a, b = e.lngLat; box.a = null;
  if (Math.abs(a.lng - b.lng) < 1e-4 || Math.abs(a.lat - b.lat) < 1e-4) return;
  st.bbox = [Math.min(a.lng, b.lng), Math.min(a.lat, b.lat), Math.max(a.lng, b.lng), Math.max(a.lat, b.lat)].map((v) => +v.toFixed(4));
  setDrawing(false); chosen("bbox"); areaChanged(false);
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
  if (fit && st.area) { const [w, s, e, n] = st.area.bounds; map.fitBounds([[w, s], [e, n]], { padding: 60, duration: 600 }); }
}
let areaSeq = 0;
async function areaChanged(fit) {
  const seq = ++areaSeq; notice("");
  st.area = null; $("#next").disabled = true;
  if (!specReady()) { drawArea(false); return; }
  const info = $("#area-info"); info.hidden = false; info.style.color = ""; info.textContent = "Reading the area...";
  try {
    const a = await api("/api/area", spec());
    if (seq !== seq && false) return;
    if (seq !== areaSeq) return;
    st.area = a; info.hidden = true; $("#next").disabled = false; drawArea(fit);
  } catch (err) { if (seq === areaSeq) { info.textContent = err.message; info.style.color = "var(--poppy)"; } }
}
const areaChangedSoon = debounce(() => areaChanged(false), 300);

// ---- 2. rules -------------------------------------------------------------------------------------------------
function tw() { const v = +$("#tw").value; $("#tw-v").textContent = `terrain ${Math.round(v * 100)} / access ${Math.round((1 - v) * 100)}`; }
$("#tw").addEventListener("input", tw); tw();
function rules() {
  const s = { "terrain.max_slope_pct": +$("#slope").value, "score.terrain": +$("#tw").value, "score.access": +(1 - $("#tw").value).toFixed(3), "land.wilderness": $("#wild").checked,
    "land.exclude": st.excl.map((x) => x.path), "terrain.resolution_m": +$("#res").value, "access.road_decay_m": +$("#rd").value, "access.trail_decay_m": +$("#td").value, "access.trail_factor": +$("#tf").value,
    "output.formats": ["gpkg", ...$$(".fmt:checked").map((c) => c.value)] };
  if ($("#minpatch").value) s["terrain.min_patch_m2"] = +$("#minpatch").value;
  if (!s["land.exclude"].length) delete s["land.exclude"];
  return s;
}

// ---- 3. run ---------------------------------------------------------------------------------------------------
function recap() {
  const s = spec(), r = rules(), li = [];
  li.push(s.kind === "route" ? `Along your trail, within ${s.within.replace(/(\d)([a-z]+)$/, "$1 $2")}` : s.kind === "boundary" ? "Inside your area" : s.kind === "county" ? s.value : "Inside the box you drew");
  li.push(`Flat means under ${r["terrain.max_slope_pct"]}% slope`);
  const t = Math.round(r["score.terrain"] * 100); li.push(t === 55 ? "Flat ground and access weighed about evenly" : `${t}% flat ground, ${100 - t}% access`);
  li.push(r["land.wilderness"] ? "Wilderness included (on foot)" : "Wilderness left out");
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
    let h = `<b>${fmt(e.legal_km2)} km²</b> of Forest Service and BLM land, in ${fmt(e.tiles)} elevation tiles.<br>`;
    h += `First run: about <b>${(e.download_mb / 1000).toFixed(1)} GB</b> of elevation downloaded and kept (${fmt(e.free_gb)} GB free), roughly ${t(e.minutes_lo)} to ${t(e.minutes_hi)}.`;
    if (e.osm) h += `<br>OpenStreetMap: ${e.osm.name} extract, ` + (e.osm.have ? "already downloaded." : `about ${fmt(e.osm.mb)} MB, downloaded once.`);
    if (e.download_mb / 1000 > e.free_gb) h += `<br><b>Not enough free disk space.</b>`;
    bx.innerHTML = h; $("#run").disabled = e.download_mb / 1000 > e.free_gb;
  } catch (err) { if (seq === st.estSeq) { bx.className = "est err"; bx.textContent = err.message; } }
}
$("#name").addEventListener("input", () => { if (!$("#folder").dataset.touched) $("#folder").placeholder = "~/dispersed/" + ($("#name").value || "camping"); });
$("#folder").addEventListener("input", () => ($("#folder").dataset.touched = "1"));
$("#run").addEventListener("click", async () => {
  notice("");
  try {
    const r = await api("/api/run", { spec: spec(), settings: rules(), name: $("#name").value, folder: $("#folder").value });
    st.job = r.job; go("working"); poll();
  } catch (err) { notice(err.message); }
});
$("#cancel").addEventListener("click", () => api(`/api/job/${st.job}/cancel`, {}));
async function poll() {
  let s;
  try { s = await api("/api/job/" + st.job); } catch (err) { notice(err.message); return; }
  $("#bar-fill").style.width = Math.round(s.frac * 100) + "%";
  $("#stage").textContent = s.stage;
  $("#elapsed").textContent = `${Math.floor(s.seconds / 60)}m ${s.seconds % 60}s elapsed`;
  $("#log").textContent = s.log.join("\n");
  if (s.state === "done") return openResult({ job: st.job });
  if (s.state === "failed") { go("run"); notice("The run stopped: " + (s.error || "unknown error")); return; }
  if (s.state === "cancelled") { go("run"); notice("Cancelled."); return; }
  setTimeout(poll, 1500);
}
$("#open-btn").addEventListener("click", async () => {
  try { const r = await api("/api/open", { path: $("#open-path").value.trim() }); openResult({ rid: r.rid, info: r.info }); } catch (err) { notice(err.message); }
});

// basemap: muted by default so results stand out
function mute() { const on = $("#muted").checked; map.setPaintProperty("topo", "raster-saturation", on ? -0.8 : 0); map.setPaintProperty("topo", "raster-contrast", on ? -0.25 : 0); map.setPaintProperty("topo", "raster-brightness-min", on ? 0.12 : 0); }
$("#muted").addEventListener("change", mute); ready.then(mute);

// ---- results --------------------------------------------------------------------------------------------------
const SLIDERS = { tw: ["s-tw", "o-tw", (v) => `terrain ${Math.round(v * 100)} / access ${Math.round((1 - v) * 100)}`], rd: ["s-rd", "o-rd", (v) => v + " m"], td: ["s-td", "o-td", (v) => v + " m"], tf: ["s-tf", "o-tf", (v) => Math.round(v * 100) + "% of a road"] };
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
  $("#tune").hidden = !i.has_cells;
  $("#where-files").textContent = i.folder; $("#folder-out").textContent = i.folder;
  $("#summary").innerHTML = `<b>${fmt(i.n - i.n_wild)}</b> candidates` + (i.n_wild ? ` and <b>${fmt(i.n_wild)}</b> in wilderness` : "") + `, ${i.km2.toFixed(1)} km² of flat ground.` + (i.best != null ? ` Best score ${i.best.toFixed(0)}.` : "");
  $("#files").innerHTML = i.files.map(fileItem).join("");
  $("#exported").hidden = true;
  await ready; go("review");
  await loadCandidates();
  const [w, s, e, n] = i.bounds; map.fitBounds([[w, s], [e, n]], { padding: 50, duration: 800 });
  await applyScores();
}
async function loadCandidates() {
  const get = async (w) => (await fetch(withT(`/api/results/${st.rid}/${w}`), { headers: { "X-Token": TOKEN } })).json();
  const [geo, pts] = await Promise.all([get("candidates"), get("points")]);
  ["cell-fill", "cand-line", "cand-fill", "cand-case", "pts"].forEach((id) => map.getLayer(id) && map.removeLayer(id));
  ["cands", "cells", "ptsrc"].forEach((id) => map.getSource(id) && map.removeSource(id));
  map.addSource("cands", { type: "geojson", data: geo });
  map.addSource("ptsrc", { type: "geojson", data: pts });
  map.addSource("cells", { type: "geojson", data: EMPTY });
  // a white casing under everything so shapes separate from the map; dots stand in until polygons are big enough to see
  map.addLayer({ id: "cand-case", type: "line", source: "cands", minzoom: 11, paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 11, 2.5, 15, 4.5], "line-opacity": 0.95 } });
  map.addLayer({ id: "cand-fill", type: "fill", source: "cands", minzoom: 11, paint: { "fill-color": COLORS.fair, "fill-opacity": ["interpolate", ["linear"], ["zoom"], 11, 0.9, 14.5, 0.1] } });
  map.addLayer({ id: "cell-fill", type: "fill", source: "cells", minzoom: 12.5, paint: { "fill-color": "#888", "fill-opacity": 0.85, "fill-outline-color": "rgba(255,255,255,0.4)" } });
  map.addLayer({ id: "cand-line", type: "line", source: "cands", minzoom: 11, paint: { "line-color": COLORS.fair, "line-width": ["interpolate", ["linear"], ["zoom"], 11, 1, 15, 2.5] } });
  map.addLayer({ id: "pts", type: "circle", source: "ptsrc", maxzoom: 13, paint: { "circle-color": COLORS.fair, "circle-radius": ["interpolate", ["linear"], ["zoom"], 6, 3.5, 11, 5.5, 13, 8], "circle-stroke-color": "#fff", "circle-stroke-width": 1.6, "circle-opacity": 0.95 } });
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
  map.setPaintProperty("pts", "circle-color", color);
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
  if (!st.rid || !["review", "export"].includes(st.page) || st.drawing) return;
  const f = map.queryRenderedFeatures(e.point, { layers: ["pts"] })[0] || map.queryRenderedFeatures(e.point, { layers: ["cand-fill"] })[0] || map.queryRenderedFeatures(e.point, { layers: ["cell-fill"] })[0];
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
map.on("mousemove", (e) => { if (["review", "export"].includes(st.page)) map.getCanvas().style.cursor = map.queryRenderedFeatures(e.point, { layers: ["cand-fill", "pts"] }).length ? "pointer" : ""; });

// take it away
const WHAT = { gpkg: "For QGIS and ArcGIS. All layers, already styled.", kml: "For CalTopo, Google Earth and Gaia. Folders by score.", geojson: "For CalTopo and web maps.", gpx: "For phones and GPS units. One waypoint per candidate.", toml: "Your settings, to repeat or adjust this search." };
function fileItem(f) {
  const ext = f.split(".").pop(), tuned = /_tuned\./.test(f) ? " (with your slider scores)" : "";
  return `<li><a href="${withT(`/api/results/${st.rid}/file/${encodeURIComponent(f)}`)}" download>${f}</a><small>${(WHAT[ext] || "") + tuned}</small></li>`;
}
$("#export").addEventListener("click", async () => {
  try {
    const r = await api(`/api/results/${st.rid}/export`, { params: params(), formats: ["kml", "geojson", "gpx"], top: 300 });
    $("#exported").hidden = false; $("#exported").textContent = `Wrote ${r.files.join(", ")}. The originals are untouched.`;
    const have = new Set($$("#files a").map((a) => a.textContent));
    r.files.filter((f) => !have.has(f)).forEach((f) => $("#files").insertAdjacentHTML("beforeend", fileItem(f)));
  } catch (err) { notice(err.message); }
});
$("#save-settings").addEventListener("click", (e) => { e.currentTarget.href = withT(`/api/results/${st.rid}/settings`, params()); });
$("#reveal").addEventListener("click", () => api("/api/reveal", { path: st.info.folder }));
$("#again").addEventListener("click", () => {
  const p = params(); $("#tw").value = p.tw; tw(); $("#rd").value = p.rd; $("#td").value = p.td; $("#tf").value = p.tf;
  go("rules");
});
$("#new").addEventListener("click", () => { go("where"); });

// ---- start ----------------------------------------------------------------------------------------------------
const openId = new URLSearchParams(location.search).get("open");
go("where");
if (openId) ready.then(() => openResult({ rid: openId }));
