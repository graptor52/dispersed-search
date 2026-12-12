import { SNAPSHOT, PAD } from "./config.js";
import { initTheme, isDark } from "./theme.js";
import { sourceDef, paintBase, credit, MAX_ZOOM } from "./basemap.js";
import { MODES, state, GROUPS, addLayers, paintTheme, applyFilter, setVisible, defaultMin } from "./layers.js";
import { bindPopups } from "./popup.js";
import { STEPS } from "./tour.js";

const $ = (id) => document.getElementById(id);
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
let map, meta, spots, step = 0, ready = false;
// Explore has its own state, independent of how far the tour got: flat patches always on plus these layers.
const explore = { mode: "combined", min: null, layers: { land: true, excl: false, roads: false, mvum: false, wild: false } };

// The map is full bleed and the cards float above it, so the "free" part of the view is what the camera should center on.
const wide = () => matchMedia("(min-width: 900px)").matches;
function pad() {
  const p = $("panel").getBoundingClientRect(), top = $("legend").getBoundingClientRect();
  return wide() ? { top: 12, bottom: 12, left: 12, right: p.width + 24 } : { top: top.bottom + 12, left: 12, right: 12, bottom: p.height + 24 };
}

async function boot() {
  let cols, rows;
  [meta, { cols, rows }] = await Promise.all(["meta.json", "spots.json"].map((f) => fetch(SNAPSHOT + f).then((r) => r.json())));
  spots = rows.map((r) => Object.fromEntries(cols.map((c, i) => [c, r[i]]))); // patch-level fields by id (popups, counts)
  $("snap").textContent = meta.snapshot; setCredit();
  const [w, s, e, n] = meta.bbox;
  map = new maplibregl.Map({
    container: "map", attributionControl: false, bounds: [[w, s], [e, n]], fitBoundsOptions: { padding: pad() },
    minZoom: 9, maxZoom: MAX_ZOOM, pitchWithRotate: false, dragRotate: false,
    style: { version: 8, sources: { base: sourceDef(state.sat) }, layers: [{ id: "base", type: "raster", source: "base" }] } });
  map.touchZoomRotate.disableRotation();
  // Keep the study area in reach: after a DRAG (never after a zoom, which would cancel the gesture and block zooming)
  // ease the center back inside the padded box if it was dragged out.
  map.on("dragend", () => {
    const c = map.getCenter(), x = Math.min(Math.max(c.lng, w - PAD), e + PAD), y = Math.min(Math.max(c.lat, s - PAD), n + PAD);
    if (x !== c.lng || y !== c.lat) map.easeTo({ center: [x, y], duration: reduced ? 0 : 400 });
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-left");
  window.__map = map; // for the test and demo pages
  map.on("load", () => {
    state.min = defaultMin(meta);
    addLayers(map, meta, spots);
    paintBase(map, state.sat);
    bindPopups(map, spots);
    // Overview: click a square to zoom into it. The legend swaps between bins and cell scores with zoom.
    map.on("click", "bins", (e) => { if (map.getZoom() < 12.2) map.easeTo({ center: e.lngLat, zoom: 12.8, padding: pad(), duration: reduced ? 0 : 900 }); });
    map.on("mouseenter", "bins", () => { if (map.getZoom() < 12.2) map.getCanvas().style.cursor = "zoom-in"; });
    map.on("mouseleave", "bins", () => (map.getCanvas().style.cursor = ""));
    map.on("zoom", syncLegend); syncLegend();
    ready = true;
    syncControls(); refilter(); showStep(0, { jump: true });
    document.body.dataset.ready = "1";
  });
}
function syncLegend() { const overview = map.getZoom() < 12.2; $("leg-bins").hidden = !overview; $("leg-score").hidden = overview; }
const setCredit = () => { $("credit").textContent = credit(state.sat); };

const refilter = () => {
  if (!ready) return;
  const { n, total } = applyFilter(map, spots, meta);
  $("count").textContent = `${n} of ${total} candidate patches match.`;
  $("minv").textContent = state.min;
};
function setBase() { map.getSource("base").setTiles(sourceDef(state.sat).tiles); paintBase(map, state.sat); setCredit(); }
function retheme() { if (ready) { paintTheme(map); paintBase(map, state.sat); } }

function setMode(m, resetMin = true) {
  state.mode = m;
  if (resetMin) state.min = defaultMin(meta);
  paintTheme(map); syncControls(); refilter();
}
function syncControls() {
  document.querySelector(`input[name=mode][value=${state.mode}]`).checked = true;
  document.querySelector(`input[name=base][value=${state.sat ? "sat" : "map"}]`).checked = true;
  $("min").value = state.min;
  $("minlabel").textContent = MODES[state.mode].label; $("mode-hint").textContent = MODES[state.mode].hint;
}

// --- tour -------------------------------------------------------------------------------------------------------
function showStep(i, { jump = false } = {}) {
  step = Math.max(0, Math.min(STEPS.length - 1, i));
  const S = STEPS[step];
  $("step-no").textContent = `${String(step + 1).padStart(2, "0")} / ${String(STEPS.length).padStart(2, "0")}`;
  $("step-title").textContent = S.title; $("step-body").textContent = S.body;
  $("step-note").textContent = S.note || ""; $("step-note").hidden = !S.note;
  $("back").disabled = step === 0;
  $("next").textContent = S.last ? "Explore" : "Next";
  [...$("dots").children].forEach((b, k) => { b.className = k < step ? "done" : ""; k === step ? b.setAttribute("aria-current", "step") : b.removeAttribute("aria-current"); });
  if (!ready) return;
  document.querySelectorAll(".maplibregl-popup").forEach((p) => p.remove());
  applyLayers(S.layers);
  setMode(S.mode); if (S.min !== undefined) { state.min = S.min; syncControls(); refilter(); }
  map.getSource("focus").setData({ type: "FeatureCollection", features: S.focus ? [{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: S.focus } }] : [] });
  const cam = { ...S.camera, padding: pad(), duration: jump || reduced ? 0 : 2400, essential: false };
  jump || reduced ? map.jumpTo(cam) : map.flyTo(cam);
}
function applyLayers(on) {
  for (const g of Object.keys(GROUPS)) { setVisible(map, g, on.includes(g));
    const cb = document.querySelector(`input[data-layer=${g}]`); if (cb) cb.checked = on.includes(g); }
}
function enterExplore() {
  applyLayers(["flat", ...Object.keys(explore.layers).filter((g) => explore.layers[g])]);
  state.mode = explore.mode; state.min = explore.min ?? defaultMin(meta);
  paintTheme(map); syncControls(); refilter();
}
function tab(which) {
  map.stop();
  for (const t of ["tour", "explore"]) { $(`tab-${t}`).setAttribute("aria-selected", String(t === which)); $(`pane-${t}`).hidden = t !== which; }
  if (which === "explore") { map.getSource("focus").setData({ type: "FeatureCollection", features: [] }); enterExplore(); }
}

function wire() {
  STEPS.forEach((s, k) => { const b = document.createElement("button"); b.type = "button"; b.setAttribute("aria-label", `Step ${k + 1}: ${s.title}`);
    b.onclick = () => showStep(k); $("dots").append(b); });
  $("back").onclick = () => showStep(step - 1);
  $("next").onclick = () => (STEPS[step].last ? tab("explore") : showStep(step + 1));
  $("tab-tour").onclick = () => { tab("tour"); showStep(step, { jump: false }); };
  $("tab-explore").onclick = () => tab("explore");
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { document.querySelectorAll(".maplibregl-popup").forEach((p) => p.remove()); }
    if (e.target.matches("input,button,textarea")) return;
    if (!$("pane-tour").hidden) { if (e.key === "ArrowRight") showStep(step + 1); if (e.key === "ArrowLeft") showStep(step - 1); }
  });
  for (const r of document.querySelectorAll("input[name=mode]")) r.onchange = (e) => { setMode(e.target.value); explore.mode = state.mode; explore.min = state.min; };
  for (const r of document.querySelectorAll("input[name=base]")) r.onchange = (e) => { state.sat = e.target.value === "sat"; setBase(); };
  $("min").oninput = (e) => { state.min = +e.target.value; explore.min = state.min; refilter(); };
  for (const cb of document.querySelectorAll("input[data-layer]")) cb.onchange = (e) => { explore.layers[e.target.dataset.layer] = e.target.checked; setVisible(map, e.target.dataset.layer, e.target.checked); };
  initTheme(retheme);
}
wire();
boot();
