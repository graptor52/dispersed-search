import { SNAPSHOT, PAD } from "./config.js";
import { initTheme, isDark } from "./theme.js";
import { sourceDef, paintBase, credit, MAX_ZOOM } from "./basemap.js";
import { MODES, state, GROUPS, addLayers, paintTheme, applyFilter, setVisible, defaultMin, buildIn } from "./layers.js";
import { bindPopups, popupNear } from "./popup.js";
import { STEPS } from "./tour.js";

const $ = (id) => document.getElementById(id);
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
let map, meta, spots, step = 0, ready = false;
// Explore has its own state, independent of how far the tour got: flat patches always on plus these layers.
const explore = { mode: "combined", min: null, layers: { land: true, excl: false, roads: false, mvum: false, water: false, wild: false } };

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
  map.setMinZoom(Math.max(9, map.getZoom() - 0.4)); // the area is small on purpose: do not zoom out past it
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
    syncControls(); refilter(); showStep(0);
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
let run = 0, timers = [];
const later = (fn, ms) => { const id = setTimeout(fn, ms); timers.push(id); };
// Resolve when the map has finished moving and loading (or after `max` ms), then run fn. Dropped if the user has moved on.
function whenSettled(token, fn, max = 3000) {
  let done = false;
  const go = () => { if (done || token !== run) return; done = true; fn(); };
  map.once("idle", go); later(go, max);
}
function showStep(i, { jump = false } = {}) {
  step = Math.max(0, Math.min(STEPS.length - 1, i));
  const S = STEPS[step], token = ++run;
  timers.forEach(clearTimeout); timers = [];
  $("step-no").textContent = `${String(step + 1).padStart(2, "0")} / ${String(STEPS.length).padStart(2, "0")}`;
  $("step-title").textContent = S.title; $("step-body").textContent = S.body;
  $("step-note").textContent = S.note || ""; $("step-note").hidden = !S.note;
  $("back").disabled = step === 0;
  $("next").textContent = S.last ? "Explore" : "Next";
  [...$("dots").children].forEach((b, k) => { b.className = k < step ? "done" : ""; k === step ? b.setAttribute("aria-current", "step") : b.removeAttribute("aria-current"); });
  if (!ready) return;
  document.querySelectorAll(".maplibregl-popup").forEach((p) => p.remove());
  // Groups that "build in" wait for the camera, unless they are already showing (e.g. coming back from the next step).
  const hold = (S.reveal || []).filter((g) => map.getLayoutProperty(GROUPS[g][0], "visibility") !== "visible");
  applyLayers(S.layers.filter((g) => !hold.includes(g)));
  if (S.sat !== undefined && S.sat !== state.sat) { state.sat = S.sat; setBase(); }
  setMode(S.mode); if (S.min !== undefined) { state.min = S.min; syncControls(); refilter(); }
  map.getSource("focus").setData({ type: "FeatureCollection", features: S.focus ? [{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: S.focus } }] : [] });
  const still = jump || reduced, opts = { padding: pad(), duration: still ? 0 : 2400, essential: false };
  if (S.camera.bounds) map.fitBounds(S.camera.bounds, opts);
  else still ? map.jumpTo({ ...S.camera, ...opts }) : map.flyTo({ ...S.camera, ...opts });
  // After the camera arrives: build in held groups, open the short popup.
  whenSettled(token, () => {
    for (const g of hold) { if (g === "land") buildIn(map, reduced ? 0 : 1800); else setVisible(map, g, true); syncCheck(g, true); }
    if (S.popup) later(() => { if (token === run) popupNear(map, S.popup.at, S.popup.layers); }, hold.length ? 700 : 150);
  }, still ? 400 : 5000);
  // Second phase (after the basemap has swapped and its tiles are in): turn these layers on, the rest off.
  if (S.then) later(() => whenSettled(token, () => later(() => { if (token === run) applyLayers(S.then.layers); }, 500), 3500), reduced ? 0 : 2500);
}
const syncCheck = (g, on) => { const cb = document.querySelector(`input[data-layer=${g}]`); if (cb) cb.checked = on; };
function applyLayers(on) {
  for (const g of Object.keys(GROUPS)) { setVisible(map, g, on.includes(g)); syncCheck(g, on.includes(g)); }
  $("legend").hidden = !on.includes("flat"); // nothing colored yet, nothing to explain
}
function enterExplore() {
  applyLayers(["flat", ...Object.keys(explore.layers).filter((g) => explore.layers[g])]);
  state.mode = explore.mode; state.min = explore.min ?? defaultMin(meta);
  paintTheme(map); syncControls(); refilter();
}
function tab(which) {
  map.stop(); run++; timers.forEach(clearTimeout); timers = [];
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
