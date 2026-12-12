import { SNAPSHOT, PAD } from "./config.js";
import { initTheme, isDark } from "./theme.js";
import { sourceDef, maxZoom, credit } from "./basemap.js";
import { MODES, state, GROUPS, addLayers, paintTheme, applyFilter, setVisible, defaultMin } from "./layers.js";
import { bindPopups } from "./popup.js";
import { STEPS } from "./tour.js";

const $ = (id) => document.getElementById(id);
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
let map, meta, spots, step = 0, ready = false;

async function boot() {
  [meta, spots] = await Promise.all(["meta.json", "spots.geojson"].map((f) => fetch(SNAPSHOT + f).then((r) => r.json())));
  if (matchMedia("(min-width: 900px)").matches) $("credits").open = true;
  $("snap").textContent = meta.snapshot; $("credit").textContent = credit();
  const [w, s, e, n] = meta.bbox;
  map = new maplibregl.Map({
    container: "map", attributionControl: { compact: true }, bounds: [[w, s], [e, n]], fitBoundsOptions: { padding: 20 },
    maxBounds: [[w - PAD, s - PAD], [e + PAD, n + PAD]], minZoom: 9, maxZoom: maxZoom(), pitchWithRotate: false, dragRotate: false,
    style: { version: 8, sources: { base: sourceDef(state.sat) }, layers: [{ id: "base", type: "raster", source: "base" }] } });
  map.touchZoomRotate.disableRotation();
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  window.__map = map; // for the test and demo pages
  map.on("load", () => {
    state.min = defaultMin(meta);
    addLayers(map, meta, spots);
    bindPopups(map, spots);
    ready = true;
    syncControls(); refilter(); showStep(0, { jump: true });
    document.body.dataset.ready = "1";
  });
}

const refilter = () => {
  if (!ready) return;
  const { n, total } = applyFilter(map, spots, meta);
  $("count").textContent = `${n} of ${total} candidate patches match (a patch counts if any cell passes).`;
  $("minv").textContent = state.min; $("areav").textContent = state.area; $("canopyv").textContent = state.canopy;
};
function setBase() { map.getSource("base").setTiles(sourceDef(state.sat).tiles); }
function retheme() { if (ready) { paintTheme(map); setBase(); } }

function setMode(m, resetMin = true) {
  state.mode = m;
  if (resetMin) state.min = defaultMin(meta);
  paintTheme(map); syncControls(); refilter();
}
function syncControls() {
  document.querySelector(`input[name=mode][value=${state.mode}]`).checked = true;
  document.querySelector(`input[name=base][value=${state.sat ? "sat" : "map"}]`).checked = true;
  $("min").value = state.min; $("area").value = state.area; $("canopy").value = state.canopy;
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
  for (const g of Object.keys(GROUPS)) { const on = S.layers.includes(g); setVisible(map, g, on);
    const cb = document.querySelector(`input[data-layer=${g}]`); if (cb) cb.checked = on; }
  state.area = 300; state.canopy = 100;
  setMode(S.mode);
  map.getSource("focus").setData({ type: "FeatureCollection", features: S.focus ? [{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: S.focus } }] : [] });
  const cam = { ...S.camera, duration: jump || reduced ? 0 : 2400, essential: false };
  jump || reduced ? map.jumpTo(cam) : map.flyTo(cam);
}
function tab(which) {
  for (const t of ["tour", "explore"]) { $(`tab-${t}`).setAttribute("aria-selected", String(t === which)); $(`pane-${t}`).hidden = t !== which; }
  if (which === "explore") map.getSource("focus").setData({ type: "FeatureCollection", features: [] });
}

function wire() {
  STEPS.forEach((s, k) => { const b = document.createElement("button"); b.type = "button"; b.setAttribute("aria-label", `Step ${k + 1}: ${s.title}`);
    b.onclick = () => showStep(k); $("dots").append(b); });
  $("back").onclick = () => showStep(step - 1);
  $("next").onclick = () => (STEPS[step].last ? tab("explore") : showStep(step + 1));
  $("tab-tour").onclick = () => { tab("tour"); showStep(step); };
  $("tab-explore").onclick = () => tab("explore");
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { document.querySelectorAll(".maplibregl-popup").forEach((p) => p.remove()); }
    if (e.target.matches("input,button,textarea")) return;
    if (!$("pane-tour").hidden) { if (e.key === "ArrowRight") showStep(step + 1); if (e.key === "ArrowLeft") showStep(step - 1); }
  });
  for (const r of document.querySelectorAll("input[name=mode]")) r.onchange = (e) => setMode(e.target.value);
  for (const r of document.querySelectorAll("input[name=base]")) r.onchange = (e) => { state.sat = e.target.value === "sat"; setBase(); };
  for (const [id, key] of [["min", "min"], ["area", "area"], ["canopy", "canopy"]]) $(id).oninput = (e) => { state[key] = +e.target.value; refilter(); };
  $("showall").onclick = () => { state.min = 0; state.area = 300; state.canopy = 100; syncControls(); refilter(); };
  for (const cb of document.querySelectorAll("input[data-layer]")) cb.onchange = (e) => setVisible(map, e.target.dataset.layer, e.target.checked);
  initTheme(retheme);
}
wire();
boot();
