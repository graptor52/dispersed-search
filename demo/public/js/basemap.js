import { MAPBOX_TOKEN } from "./config.js";
import { isDark } from "./theme.js";

const mb = (style) => [`https://api.mapbox.com/styles/v1/mapbox/${style}/tiles/256/{z}/{x}/{y}@2x?access_token=${MAPBOX_TOKEN}`];
const KEYLESS = {
  light: ["https://tile.opentopomap.org/{z}/{x}/{y}.png"],
  dark: ["https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}"],
  sat: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
};
export const usingMapbox = () => !!MAPBOX_TOKEN;
export const credit = () => usingMapbox()
  ? "Basemap © Mapbox, © OpenStreetMap contributors, Maxar."
  : "Basemap © OpenTopoMap, Esri, © OpenStreetMap contributors.";

export function tilesFor(sat) {
  if (usingMapbox()) return mb(sat ? "satellite-streets-v12" : isDark() ? "dark-v11" : "outdoors-v12");
  return sat ? KEYLESS.sat : isDark() ? KEYLESS.dark : KEYLESS.light;
}
export const maxZoom = () => (usingMapbox() ? 20 : 16);
export const sourceDef = (sat) => ({ type: "raster", tileSize: usingMapbox() ? 512 : 256, tiles: tilesFor(sat), maxzoom: maxZoom(),
  attribution: credit().replace(/\.$/, "") });
