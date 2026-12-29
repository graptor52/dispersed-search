import { tok } from "./theme.js";
import { SNAPSHOT } from "./config.js";
import { sourceDef, paintBase } from "./basemap.js";

// Same colors and cut-offs as the tool itself: 0, 30, 45, 60, 75.
export const CUTS = [30, 45, 60, 75];
export const grade = (s) => CUTS.filter((c) => s >= c).length;
export const score = (p, w) => w * p.t + (1 - w) * p.a;
export const state = { limit: 8, view: "land", w: 0.55, min: 0, wild: true, roads: false, camps: false, sat: false, route: false, miles: 1 };

// How much of a square mile is flat: under 0.2%, 1%, 5%, and over. Most squares have very little, so even steps would all look alike.
const DENSE = [0.002, 0.01, 0.05];
const dense = (c) => ["step", ["get", "f"], tok(`--${c}-0`), ...DENSE.flatMap((v, i) => [v, tok(`--${c}-${i + 1}`)])];
const SOLID = 0.92;
const isWild = ["==", ["get", "w"], 1];
const scoreExp = () => ["+", ["*", state.w, ["get", "t"]], ["*", 1 - state.w, ["get", "a"]]];

// Browsers keep the data for good (see _headers), so its address carries the build it came from.
export const build = { id: "" };
export const url = (f) => new URL(`${SNAPSHOT}${f}?v=${build.id}`, location.href).href.replace(/%7B/g, "{").replace(/%7D/g, "}");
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
  L({ id: "monument-fill", type: "fill", source: "monument", paint: { "fill-opacity": 0.22 } });   // counted but not ranked, so plain
  L({ id: "land-line", type: "line", source: "land", paint: { "line-width": 1 } });
  L({ id: "wild-line", type: "line", source: "land", filter: isWild, paint: { "line-width": 1.6, "line-dasharray": [3, 2], "line-opacity": z(10, 0, 11, 1) } });
  L({ id: "county", type: "line", source: "county", paint: { "line-width": 1.4, "line-opacity": 0.7 } });
  L({ id: "monument", type: "line", source: "monument", paint: { "line-width": 2.4 } });
  L({ id: "roads", type: "line", source: "roads", "source-layer": "roads", paint: { "line-width": z(9, 0.4, 14, 1.4), "line-opacity": z(9.5, 0.2, 11.5, 1) } });
  // From far away, one square per square mile.
  L({ id: "bins", type: "fill", source: "bins", maxzoom: 12, layout: { "fill-sort-key": ["get", "f"] } });
  L({ id: "bins-nm", type: "fill", source: "bins", minzoom: 11, paint: { "fill-opacity": SOLID } });  // the monument is only drawn this way, at every zoom
  L({ id: "patches", type: "fill", source: "patches", "source-layer": "patches", minzoom: 11, maxzoom: 14, paint: { "fill-opacity": z(11, 0, 11.8, 1, 13.2, 1, 14, 0) } });
  L({ id: "patches-line", type: "line", source: "patches", "source-layer": "patches", minzoom: 11, maxzoom: 14, paint: { "line-width": 1.4 } });  // keeps small sites visible from far out
  L({ id: "cells", type: "fill", source: "cells", "source-layer": "cells", minzoom: 13, paint: { "fill-opacity": z(13, 0, 13.4, 0.9) } });
  // The drive: everything outside the search distance is dimmed.
  map.addSource("route", { type: "geojson", data: new URL("route.json", location.href).href });
  L({ id: "route-out", type: "fill", source: "route", paint: { "fill-opacity": 0.6 } });
  L({ id: "route-edge", type: "line", source: "route", paint: { "line-width": 2 } });
  L({ id: "route-case", type: "line", source: "route", filter: ["==", ["get", "kind"], "line"], layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-width": 7 } });
  L({ id: "route-line", type: "line", source: "route", filter: ["==", ["get", "kind"], "line"], layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-width": 3.5 } });
  L({ id: "camps", type: "circle", source: "camps", paint: { "circle-radius": z(8, 5, 13, 9), "circle-stroke-width": 2.5 } });
  L({ id: "picked", type: "line", source: "patches", "source-layer": "patches", minzoom: 11, filter: ["==", ["get", "id"], -1], paint: { "line-width": 3 } });  // the open site's own outline
  paint(map);
}

export function paint(map) {
  const P = (l, k, v) => map.setPaintProperty(l, k, v), { view } = state, land = tok("--m-land");
  paintBase(map, state.sat);
  P("land", "fill-color", land); P("monument-fill", "fill-color", tok("--muted"));
  // Under the squares the land would only muddy their colors, so it comes back once they give way to the sites.
  P("land", "fill-opacity", view === "land" ? 0.62 : ["interpolate", ["linear"], ["zoom"], 10.5, 0, 11.5, 0.14]);
  P("land-line", "line-color", land); P("land-line", "line-opacity", view === "land" ? 1 : ["interpolate", ["linear"], ["zoom"], 10, 0, 11, 0.35]); P("wild-line", "line-color", tok("--ink")); P("county", "line-color", tok("--ink")); P("monument", "line-color", tok("--poppy"));
  P("roads", "line-color", tok("--ink")); P("picked", "line-color", tok("--poppy"));
  P("camps", "circle-color", ["match", ["get", `h${state.limit}`], 1, land, tok("--surface")]);
  P("camps", "circle-stroke-color", ["match", ["get", `h${state.limit}`], 1, tok("--surface"), tok("--poppy")]);
  const ramp = [0, 1, 2, 3, 4].map((i) => tok(`--s-${i}`));
  const byScore = ["step", scoreExp(), ramp[0], ...CUTS.flatMap((c, i) => [c, ramp[i + 1]])];
  const color = view === "score" ? byScore : view === "rules" ? ["case", ["==", ["get", "n"], 1], tok("--poppy"), land] : land;
  for (const l of ["patches", "cells"]) P(l, "fill-color", color);
  // Squares say one thing at a time: how much flat ground, or how good it is.
  P("bins", "fill-color", view === "score" ? byScore : view === "rules" ? ["case", ["==", ["get", "n"], 1], dense("dr"), dense("d")] : dense("d"));
  P("patches-line", "line-color", color);
  // Squares give way to the sites themselves, sooner along a route, where the sites are the point.
  const z = (...s) => ["interpolate", ["linear"], ["zoom"], ...s], solid = state.route ? [11, 1, 13.2, 1, 14, 0] : [11, 0, 11.8, 1, 13.2, 1, 14, 0];
  P("bins", "fill-opacity", state.route ? z(10.9, SOLID, 11, 0) : z(11, SOLID, 12, 0)); P("patches", "fill-opacity", z(...solid)); P("patches-line", "line-opacity", z(...solid));
  P("bins-nm", "fill-color", dense(view === "rules" ? "dr" : "d")); map.setFilter("bins-nm", ["==", ["get", "n"], 1]);
  map.setLayoutProperty("bins-nm", "visibility", view === "flat" || view === "rules" ? "visible" : "none");
  P("cells", "fill-outline-color", tok("--surface"));
  const show = (l, on) => map.setLayoutProperty(l, "visibility", on ? "visible" : "none");
  for (const l of ["bins", "patches", "patches-line", "cells"]) {
    show(l, view !== "land");
    map.setFilter(l, ["all", [">=", scoreExp(), view === "score" ? state.min : 0], ...(l === "bins" && view === "score" ? [["==", ["get", "n"], 0]] : []), ...(state.wild ? [] : [["!", isWild]])]);
  }
  show("wild-line", view === "score" && !state.route); show("monument", view === "rules"); show("monument-fill", view === "score"); show("roads", state.roads);
  for (const [l, kind] of [["route-out", "outside"], ["route-edge", "edge"]]) map.setFilter(l, ["all", ["==", ["get", "kind"], kind], ["==", ["get", "mi"], state.miles]]);
  for (const l of ["route-out", "route-edge", "route-case", "route-line"]) show(l, state.route);
  P("route-out", "fill-color", tok("--surface")); P("route-edge", "line-color", tok("--ink")); P("route-case", "line-color", tok("--surface")); P("route-line", "line-color", tok("--ink")); show("camps", state.camps);
}
// The tiles a later step will need, fetched quietly beforehand so they are already here when the map arrives.
export function preload(map, views) {
  if (navigator.connection && navigator.connection.saveData) return;
  const { clientWidth: w, clientHeight: h } = map.getContainer(), list = new Set();
  for (const { dir, zooms, camera: { center: [lon, lat], zoom } } of views) for (const z of zooms) {
    const n = 2 ** z, size = 512 * 2 ** (z === Math.floor(zoom) ? zoom - z : 0), r = (lat * Math.PI) / 180;
    const cx = ((lon + 180) / 360) * n, cy = ((1 - Math.asinh(Math.tan(r)) / Math.PI) / 2) * n;
    for (let x = Math.floor(cx - w / 2 / size); x <= Math.floor(cx + w / 2 / size); x++)
      for (let y = Math.floor(cy - h / 2 / size); y <= Math.floor(cy + h / 2 / size); y++) list.add(url(`${dir}/${z}/${x}/${y}.pbf`));
  }
  for (const u of list) fetch(u, { priority: "low" }).then((r) => r.arrayBuffer()).catch(() => {});
}
export const setBase = (map) => { map.getSource("base").setTiles(sourceDef(state.sat).tiles); paintBase(map, state.sat); };
export const pick = (map, id) => map.setFilter("picked", ["==", ["get", "id"], id ?? -1]);
