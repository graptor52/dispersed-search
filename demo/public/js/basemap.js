import { MAPBOX_TOKEN } from "./config.js";
import { isDark } from "./theme.js";

// Both maps are Mapbox pictures when a token is set. Without one the demo falls back to OpenTopoMap and Esri.
// Mapbox counts requests, so its tiles are 512 px (a quarter as many as 256). Double-sharp ones are heavy, so only satellite uses them.
const size = MAPBOX_TOKEN ? 512 : 256, sharp = window.devicePixelRatio > 1 ? "@2x" : "";
const mapbox = (style, px, x = "") => `https://api.mapbox.com/styles/v1/mapbox/${style}/tiles/${px}/{z}/{x}/{y}${x}?access_token=${MAPBOX_TOKEN}`;
const TOPO = "outdoors-v12", SAT = "satellite-streets-v12";
const tile = (isSat, px, x) => (MAPBOX_TOKEN ? mapbox(isSat ? SAT : TOPO, px, x)
  : isSat ? "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}" : "https://tile.opentopomap.org/{z}/{x}/{y}.png");
export const MAX_ZOOM = 17, logo = !!MAPBOX_TOKEN;
export const sourceDef = (isSat) => ({ type: "raster", tileSize: size, tiles: [tile(isSat, size, isSat ? sharp : "")], maxzoom: MAX_ZOOM });
export const small = (isSat) => tile(isSat, 256);   // one little tile, for the corner square
const OSM = ["© OpenStreetMap", "https://www.openstreetmap.org/copyright"];
// Words, or [words, link]. Mapbox asks for these three links and its logo.
export const credit = (isSat, { lng, lat }, zoom) => (MAPBOX_TOKEN
  ? [["© Mapbox", "https://www.mapbox.com/about/maps/"], OSM, ...(isSat ? [["© Maxar", "https://www.maxar.com/"]] : []), ["Improve this map", `https://apps.mapbox.com/feedback/#/${lng.toFixed(4)}/${lat.toFixed(4)}/${zoom.toFixed(1)}`]]
  : [isSat ? "Imagery © Esri" : "Map © OpenTopoMap (CC-BY-SA)", OSM]);

// Muted, so the results are what you see. The dark theme reuses the same tiles: Mapbox's map is flipped (dark ground,
// light names), the others are dimmed.
export function paintBase(map, isSat) {
  const dark = isDark(), flip = dark && !isSat && !!MAPBOX_TOKEN;
  const set = (k, v) => map.setPaintProperty("base", k, v);
  set("raster-brightness-max", flip ? 0.08 : dark ? (isSat ? 0.8 : 0.4) : 1);
  set("raster-brightness-min", flip ? 0.85 : dark || isSat ? 0 : MAPBOX_TOKEN ? 0.12 : 0.3);
  set("raster-saturation", isSat ? 0 : flip ? -1 : -0.88);
  set("raster-contrast", isSat || dark || MAPBOX_TOKEN ? 0 : -0.25);
}
