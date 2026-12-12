import { MAPBOX_TOKEN } from "./config.js";
import { isDark } from "./theme.js";

// Topo is OpenTopoMap (what the POC used: contours, hillshade, trails and names in one tile). Satellite is Mapbox
// when a token is set, Esri imagery otherwise. All sources are 256 px so switching never changes the tile grid.
const TOPO = ["https://tile.opentopomap.org/{z}/{x}/{y}.png"];
const sat = () => (MAPBOX_TOKEN
  ? [`https://api.mapbox.com/styles/v1/mapbox/satellite-streets-v12/tiles/256/{z}/{x}/{y}@2x?access_token=${MAPBOX_TOKEN}`]
  : ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"]);
export const MAX_ZOOM = 17;
export const credit = (isSat) => (isSat ? (MAPBOX_TOKEN ? "Mapbox, Maxar, OpenStreetMap" : "Esri") : "OpenTopoMap, OpenStreetMap");
export const sourceDef = (isSat) => ({ type: "raster", tileSize: 256, tiles: isSat ? sat() : TOPO, maxzoom: MAX_ZOOM });

// The dark theme dims the same tiles (no separate dark style, so the information stays identical).
export function paintBase(map, isSat) {
  const dark = isDark();
  const set = (k, v) => map.setPaintProperty("base", k, v);
  set("raster-brightness-max", dark ? (isSat ? 0.8 : 0.42) : 1);
  set("raster-brightness-min", 0);
  set("raster-saturation", dark ? (isSat ? -0.1 : -0.35) : 0);
  set("raster-contrast", dark ? 0.1 : 0);
}
