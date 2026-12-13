import { tok, rgba } from "./theme.js";
import { SNAPSHOT } from "./config.js";

// Each mode colors by a different property. Cells (zoom 11+) carry per-cell values; patches (lower zoom) are colored
// by their typical (area-weighted) value but stay visible when their BEST cell passes the filter (pf).
export const MODES = {
  combined: { cell: "cell_score", patch: "score", pf: "score_best", label: "Min combined score", leg: "low combined score", ramp: [40, 62, 80, 94], pal: "s",
    hint: "Terrain and access blended per ~25 m cell: flat ground that is easy to reach scores highest." },
  terrain: { cell: "cell_terrain", patch: "terrain_score", pf: "terrain_score", label: "Min terrain score", leg: "low terrain score", ramp: [40, 62, 80, 94], pal: "s",
    hint: "Only the ground: how flat it is and how big the patch is. Roads are ignored." },
  access: { cell: "cell_access", patch: "access_score", pf: "access_score", label: "Min access score", leg: "low access score", ramp: [5, 50, 95], pal: "a",
    hint: "Only reach: distance from each cell to the nearest road or trail. Never hides anything by itself." },
};
export const state = { mode: "combined", min: 0, area: 300, canopy: 100, sat: false, wild: false }; // area/canopy stay at defaults in the demo
export const GROUPS = {
  flat: ["bins", "patches", "cells"], land: ["land", "land-casing", "land-line"], excl: ["inh", "inh-line", "dev"],
  roads: ["roads", "trails"], mvum: ["mvum"], water: ["water", "streams"], wild: ["wild-bins", "wild-patches", "wild-cells"],
};
const LAND_W = { line: 2.2, casing: 5 };
// The public-land outline "builds in": start thin and clear, then ease to full width and opacity (paint transitions).
export function buildIn(map, ms = 1800) {
  const set = (l, k, v) => map.setPaintProperty(l, k, v);
  const target = { "land": ["fill-opacity", 0.08], "land-casing": ["line-opacity", 0.85], "land-line": ["line-opacity", 1] };
  for (const [l, [k]] of Object.entries(target)) { set(l, `${k}-transition`, { duration: 0, delay: 0 }); set(l, k, 0); }
  set("land-line", "line-width-transition", { duration: 0, delay: 0 }); set("land-line", "line-width", 0.5);
  set("land-casing", "line-width-transition", { duration: 0, delay: 0 }); set("land-casing", "line-width", 1);
  for (const g of GROUPS.land) map.setLayoutProperty(g, "visibility", "visible");
  requestAnimationFrame(() => requestAnimationFrame(() => {
    for (const [l, [k, v]] of Object.entries(target)) { set(l, `${k}-transition`, { duration: ms, delay: 0 }); set(l, k, v); }
    set("land-line", "line-width-transition", { duration: ms, delay: 0 }); set("land-line", "line-width", LAND_W.line);
    set("land-casing", "line-width-transition", { duration: ms, delay: 0 }); set("land-casing", "line-width", LAND_W.casing);
  }));
}
export const defaultMin = (meta) => Math.round(state.mode === "terrain" ? meta.terrain_p60 : state.mode === "access" ? 0 : meta.score_p60);

// One 4-stop ramp over the useful range (patches below ~40 are filtered out anyway), so the colors spread out.
const palette = (pal, n) => Array.from({ length: n }, (_, i) => tok(`--${pal}-${i}`));
const ramp = (prop, d, pal) => ["interpolate", ["linear"], ["get", prop], ...d.flatMap((v, i) => [v, tok(`--${pal}-${i}`)])];

export function addLayers(map, meta, spots, base) {
  for (const n of ["land", "inholdings", "mvum", "bins"])
    map.addSource(n, { type: "geojson", data: SNAPSHOT + n + ".geojson" });
  const tiles = (l) => new URL(`${SNAPSHOT}tiles/${l}/{z}/{x}/{y}.pbf`, location.href).href.replace(/%7B/g, "{").replace(/%7D/g, "}");
  // Tiles are frozen only for the zooms the demo needs (tools/freeze_demo.py); finer zooms are overzoomed.
  map.addSource("patches", { type: "vector", minzoom: 9, maxzoom: 13, tiles: [tiles("patches")] });
  map.addSource("cells", { type: "vector", minzoom: 13, maxzoom: 14, tiles: [tiles("cells")] });
  map.addSource("roads", { type: "vector", minzoom: 8, maxzoom: 13, tiles: [tiles("roads")] });
  map.addSource("developed", { type: "vector", minzoom: 9, maxzoom: 13, tiles: [tiles("developed")] });
  map.addSource("streams", { type: "vector", minzoom: 8, maxzoom: 13, tiles: [tiles("streams")] });
  map.addSource("water", { type: "vector", minzoom: 8, maxzoom: 13, tiles: [tiles("water")] });
  map.addSource("focus", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  const L = (l) => map.addLayer(l);
  L({ id: "land", type: "fill", source: "land", paint: {} });
  // A light casing under the colored line keeps the boundary readable on both the busy topo and the satellite basemap.
  L({ id: "land-casing", type: "line", source: "land", layout: { "line-join": "round" }, paint: {} });
  L({ id: "land-line", type: "line", source: "land", layout: { "line-join": "round" }, paint: {} });
  L({ id: "inh", type: "fill", source: "inholdings", paint: {} });
  L({ id: "inh-line", type: "line", source: "inholdings", paint: { "line-width": 1, "line-dasharray": [3, 2] } });
  L({ id: "dev", type: "fill", source: "developed", "source-layer": "developed", paint: {} });
  L({ id: "water", type: "fill", source: "water", "source-layer": "water", paint: {} });
  L({ id: "streams", type: "line", source: "streams", "source-layer": "streams", paint: { "line-width": ["interpolate", ["linear"], ["zoom"], 10, 1, 15, 2.2] } });
  L({ id: "roads", type: "line", source: "roads", "source-layer": "roads", filter: ["!=", ["get", "code"], 3], paint: { "line-width": 1.2 } });
  L({ id: "trails", type: "line", source: "roads", "source-layer": "roads", filter: ["==", ["get", "code"], 3], paint: { "line-width": 1.2, "line-dasharray": [2, 2] } });
  L({ id: "mvum", type: "line", source: "mvum", paint: { "line-opacity": 0.85, "line-width": ["interpolate", ["linear"], ["zoom"], 10, 1.5, 15, 4] } });
  // Overview (zoom < ~12): squares of good ground, colored by hectares at/above the slider's score. Fades as patches appear.
  L({ id: "bins", type: "fill", source: "bins", maxzoom: 12.8, paint: {
    "fill-opacity": ["interpolate", ["linear"], ["zoom"], 11.2, 0.95, 12.8, 0], "fill-outline-color": "rgba(0,0,0,0)" } });
  L({ id: "patches", type: "fill", source: "patches", "source-layer": "patches", minzoom: 11.4, maxzoom: 13.4, paint: {
    "fill-opacity": ["interpolate", ["linear"], ["zoom"], 11.4, 0, 12, 0.85, 12.8, 0.85, 13.4, 0] } });
  L({ id: "cells", type: "fill", source: "cells", "source-layer": "cells", minzoom: 13, paint: {
    "fill-opacity": ["interpolate", ["linear"], ["zoom"], 13, 0.35, 13.5, 0.9, 15, 0.92] } });
  // Wilderness is on foot only, so access does not apply: optional layers, colored by terrain alone (hidden in the access view).
  L({ id: "wild-bins", type: "fill", source: "bins", maxzoom: 12.8, layout: { visibility: "none" }, paint: {
    "fill-opacity": ["interpolate", ["linear"], ["zoom"], 11.2, 0.95, 12.8, 0], "fill-outline-color": "rgba(0,0,0,0)" } });
  L({ id: "wild-patches", type: "fill", source: "patches", "source-layer": "patches", minzoom: 11.4, maxzoom: 13.4, layout: { visibility: "none" }, paint: {
    "fill-opacity": ["interpolate", ["linear"], ["zoom"], 11.4, 0, 12, 0.85, 12.8, 0.85, 13.4, 0] } });
  L({ id: "wild-cells", type: "fill", source: "cells", "source-layer": "cells", minzoom: 13, layout: { visibility: "none" }, paint: {
    "fill-opacity": ["interpolate", ["linear"], ["zoom"], 13, 0.35, 13.5, 0.9, 15, 0.92] } });
  L({ id: "focus", type: "circle", source: "focus", paint: { "circle-radius": 30, "circle-color": "rgba(0,0,0,0)", "circle-stroke-width": 2.5 } });
  paintTheme(map, meta);
  applyFilter(map, spots, meta);
}

// Everything that depends on the theme (all values come from the CSS tokens).
export function paintTheme(map) {
  const M = MODES[state.mode], P = (l, k, v) => map.setPaintProperty(l, k, v);
  P("cells", "fill-color", ramp(M.cell, M.ramp, M.pal)); P("patches", "fill-color", ramp(M.patch, M.ramp, M.pal));
  P("patches", "fill-outline-color", rgba(tok("--ink"), 0.35));
  const T = MODES.terrain;
  P("wild-cells", "fill-color", ramp(T.cell, T.ramp, T.pal)); P("wild-patches", "fill-color", ramp(T.patch, T.ramp, T.pal));
  P("wild-patches", "fill-outline-color", tok("--m-wild")); P("wild-cells", "fill-outline-color", rgba(tok("--m-wild"), 0.3));
  P("cells", "fill-outline-color", rgba(tok("--ink"), 0.08));
  P("land", "fill-color", tok("--m-land")); P("land", "fill-opacity", 0.08); P("land-line", "line-color", tok("--m-land")); P("land-line", "line-width", LAND_W.line); P("land-line", "line-opacity", 1);
  P("land-casing", "line-color", tok("--surface")); P("land-casing", "line-width", LAND_W.casing); P("land-casing", "line-opacity", 0.85);
  P("water", "fill-color", tok("--m-water")); P("water", "fill-opacity", 0.55); P("streams", "line-color", tok("--m-water"));
  P("inh", "fill-color", tok("--m-excl")); P("inh", "fill-opacity", 0.28); P("inh-line", "line-color", tok("--m-excl"));
  P("dev", "fill-color", tok("--m-dev")); P("dev", "fill-opacity", 0.4);
  P("roads", "line-color", tok("--m-road")); P("trails", "line-color", tok("--m-trail")); P("mvum", "line-color", tok("--m-mvum"));
  P("focus", "circle-stroke-color", tok("--m-focus"));
  const c = palette(M.pal, M.ramp.length);
  paintBins(map);
  document.getElementById("ramp").style.background = `linear-gradient(90deg,${c.join(",")})`;
  document.getElementById("legl").textContent = M.leg;
}

export function applyFilter(map, spots, meta) {
  const M = MODES[state.mode], { min, area, canopy } = state;
  const canOk = canopy >= 100 ? [] : [["any", ["!", ["has", "canopy_pct"]], ["<=", ["get", "canopy_pct"], canopy]]];
  const common = [[">=", ["get", "area_m2"], area], ...canOk];
  const notWild = ["!=", ["get", "wild"], 1], isWild = ["==", ["get", "wild"], 1];
  const fPatch = ["all", notWild, [">=", ["get", M.pf], min], ...common];
  map.setFilter("patches", fPatch);
  // Cell tiles carry only the cell scores (area and canopy are fixed in the demo), so cells filter on score alone.
  map.setFilter("cells", ["all", notWild, [">=", ["get", M.cell], min]]);
  map.setFilter("wild-patches", ["all", isWild, [">=", ["get", "terrain_score"], min], ...common]);
  map.setFilter("wild-cells", ["all", isWild, [">=", ["get", "cell_terrain"], min]]);
  refreshWild(map);
  paintBins(map);
  const n = spots.filter((p) => {
    return p[M.pf] >= min && p.area_m2 >= area && (canopy >= 100 || p.canopy_pct == null || p.canopy_pct <= canopy); }).length;
  return { n, total: spots.length };
}

// Hectares of good ground per bin: the property for this mode and the largest threshold at or below the slider.
export const BIN_CLASSES = [0.5, 2, 5, 10];
export function paintBins(map) {
  const tag = { combined: "c", terrain: "t", access: "a" }[state.mode];
  const th = [0, 40, 50, 60, 70, 80, 90].filter((t) => t <= state.min).pop();
  const d = [0, 1, 2, 3].map((i) => tok(`--d-${i}`));
  map.setPaintProperty("bins", "fill-color", ["step", ["get", `${tag}${th}`], "rgba(0,0,0,0)",
    ...BIN_CLASSES.flatMap((v, i) => [v, d[i]])]);
  const w = [0, 1, 2, 3].map((i) => tok(`--w-${i}`));
  map.setPaintProperty("wild-bins", "fill-color", ["step", ["get", `w${th}`], "rgba(0,0,0,0)", ...BIN_CLASSES.flatMap((v, i) => [v, w[i]])]);
}

// Wilderness layers follow their checkbox, and hide in the access view (access does not apply on foot).
export function refreshWild(map) {
  const v = state.wild && state.mode !== "access" ? "visible" : "none";
  for (const l of GROUPS.wild) map.setLayoutProperty(l, "visibility", v);
}

export function setVisible(map, group, on) {
  if (group === "wild") { state.wild = on; return refreshWild(map); }
  for (const l of GROUPS[group]) map.setLayoutProperty(l, "visibility", on ? "visible" : "none");
}
