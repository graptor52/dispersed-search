import { tok } from "./theme.js";
import { SNAPSHOT } from "./config.js";
import { sourceDef, paintBase } from "./basemap.js";

// Same colors and cut-offs as the tool itself: 0, 30, 45, 60, 75.
export const CUTS = [30, 45, 60, 75];
export const grade = (s) => CUTS.filter((c) => s >= c).length;
export const score = (p, w) => w * p.t + (1 - w) * p.a;
export const state = { limit: 8, view: "land", w: 0.55, min: 0, wild: true, roads: false, camps: false, sat: false };

const FRAC = ["interpolate", ["linear"], ["get", "f"], 0, 0.5, 0.2, 1];   // a square with little flat ground in it is fainter
const NEAR = 91;   // metres, 300 ft: "next to a road"
const isWild = ["==", ["get", "w"], 1];
const scoreExp = () => ["+", ["*", state.w, ["get", "t"]], ["*", 1 - state.w, ["get", "a"]]];

const url = (f) => new URL(SNAPSHOT + f, location.href).href.replace(/%7B/g, "{").replace(/%7D/g, "}");
// Each slope limit is its own run of the tool, so changing it swaps the data under the same layers.
export function useLimit(map) {
  const d = `s${state.limit}/`; map.getSource("bins").setData(url(d + "bins.geojson"));
  for (const id of ["patches", "cells"]) map.getSource(id).setTiles([url(`${d}tiles/${id}/{z}/{x}/{y}.pbf`)]);
}
export function addLayers(map) {
  const geo = (id) => map.addSource(id, { type: "geojson", data: url(id + ".geojson") });
  const vec = (id, minzoom, maxzoom, dir = "") => map.addSource(id, { type: "vector", minzoom, maxzoom, tiles: [url(`${dir}tiles/${id}/{z}/{x}/{y}.pbf`)] });
  ["county", "land", "monument", "camps"].forEach(geo); vec("roads", 9, 13);
  map.addSource("bins", { type: "geojson", data: url(`s${state.limit}/bins.geojson`) });
  vec("patches", 11, 13, `s${state.limit}/`); vec("cells", 13, 14, `s${state.limit}/`);
  const L = (l) => map.addLayer(l), z = (...stops) => ["interpolate", ["linear"], ["zoom"], ...stops];
  L({ id: "land", type: "fill", source: "land", paint: { "fill-opacity-transition": { duration: 1400 } } });
  L({ id: "land-line", type: "line", source: "land", paint: { "line-width": 1 } });
  L({ id: "wild-line", type: "line", source: "land", filter: isWild, paint: { "line-width": 1.6, "line-dasharray": [3, 2] } });
  L({ id: "county", type: "line", source: "county", paint: { "line-width": 2 } });
  L({ id: "monument", type: "line", source: "monument", paint: { "line-width": 2.4 } });
  L({ id: "roads", type: "line", source: "roads", "source-layer": "roads", paint: { "line-width": z(9, 0.4, 14, 1.4) } });
  // From far away, one square per kilometer, drawn at the true size of the flat ground inside it.
  L({ id: "bins", type: "fill", source: "bins", maxzoom: 12, paint: { "fill-opacity": z(11, FRAC, 12, 0) } });
  L({ id: "bins-nm", type: "fill", source: "bins", minzoom: 11, paint: { "fill-opacity": FRAC } });  // the monument is only drawn this way, at every zoom
  L({ id: "patches", type: "fill", source: "patches", "source-layer": "patches", minzoom: 11, maxzoom: 14, paint: { "fill-opacity": z(11, 0, 11.8, 1, 13.2, 1, 14, 0) } });
  L({ id: "cells", type: "fill", source: "cells", "source-layer": "cells", minzoom: 13, paint: { "fill-opacity": z(13, 0, 13.4, 0.9) } });
  L({ id: "camps", type: "circle", source: "camps", paint: { "circle-radius": z(8, 5, 13, 9), "circle-stroke-width": 2.5 } });
  L({ id: "picked", type: "line", source: "patches", "source-layer": "patches", minzoom: 11, filter: ["==", ["get", "id"], -1], paint: { "line-width": 3 } });  // the open site's own outline
  paint(map);
}

export function paint(map) {
  const P = (l, k, v) => map.setPaintProperty(l, k, v), { view } = state, land = tok("--m-land");
  paintBase(map, state.sat);
  P("land", "fill-color", land); P("land", "fill-opacity", view === "land" ? 0.62 : 0.14);
  P("land-line", "line-color", land); P("land-line", "line-opacity", view === "land" ? 1 : 0.35); P("wild-line", "line-color", tok("--ink")); P("county", "line-color", tok("--ink")); P("monument", "line-color", tok("--poppy"));
  P("roads", "line-color", tok("--ink")); P("picked", "line-color", tok("--poppy"));
  P("camps", "circle-color", ["match", ["get", `h${state.limit}`], 1, land, tok("--surface")]);
  P("camps", "circle-stroke-color", ["match", ["get", `h${state.limit}`], 1, tok("--surface"), tok("--poppy")]);
  const ramp = [0, 1, 2, 3, 4].map((i) => tok(`--s-${i}`));
  const byScore = ["step", scoreExp(), ramp[0], ...CUTS.flatMap((c, i) => [c, ramp[i + 1]])];
  const color = view === "score" ? byScore : view === "reach" ? ["case", ["<=", ["get", "r"], NEAR], land, tok("--far")] : view === "rules" ? ["case", ["==", ["get", "n"], 1], tok("--poppy"), land] : land;
  for (const l of ["bins", "patches", "cells"]) P(l, "fill-color", color);
  P("bins-nm", "fill-color", view === "rules" ? tok("--poppy") : land); map.setFilter("bins-nm", ["==", ["get", "n"], 1]);
  map.setLayoutProperty("bins-nm", "visibility", view === "flat" || view === "rules" ? "visible" : "none");
  P("cells", "fill-outline-color", tok("--surface"));
  const show = (l, on) => map.setLayoutProperty(l, "visibility", on ? "visible" : "none");
  for (const l of ["bins", "patches", "cells"]) {
    show(l, view !== "land");
    map.setFilter(l, ["all", [">=", scoreExp(), view === "score" ? state.min : 0], ...(l === "bins" && ["reach", "score"].includes(view) ? [["==", ["get", "n"], 0]] : []), ...(state.wild ? [] : [["!", isWild]])]);
  }
  show("wild-line", view === "reach" || view === "score"); show("monument", view === "rules"); show("roads", state.roads); show("camps", state.camps);
}
export const setBase = (map) => { map.getSource("base").setTiles(sourceDef(state.sat).tiles); paintBase(map, state.sat); };
export const pick = (map, id) => map.setFilter("picked", ["==", ["get", "id"], id ?? -1]);
