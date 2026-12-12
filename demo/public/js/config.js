// A Mapbox public token (pk.…) restricted to the demo hostname turns on Mapbox raster tiles. Without it the demo
// falls back to keyless OpenTopoMap / CARTO / Esri tiles so it still works (and local dev isn't blocked).
export const MAPBOX_TOKEN = "pk.eyJ1IjoiZ3JhcHRvcjUyIiwiYSI6ImNteGswbWl1dTBzZ2YyeW9yZnluNmk3NmgifQ.sP1GhjoDtQWBDkLneYEh9Q"; // public pk. token, URL-restricted in Mapbox
export const SNAPSHOT = "snapshot/";
export const REPO = "https://github.com/graptor52/dispersed-search";
export const PAD = 0.06; // degrees of slack around the study area (maxBounds)
