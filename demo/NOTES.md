# Demo notes

## What it is
A 7-step guided tour over a frozen SLO run (1 m 3DEP lidar DEM, 8% slope limit, per-cell combined score), then free explore (color mode, score/area/canopy filters, layer toggles, map/satellite). The study area is all eligible public land in SLO County (BLM and Forest Service, wilderness included as an optional layer); the map is kept near `meta.bbox`.

## Files
- `public/index.html`, `css/{tokens,app}.css`, `js/{main,layers,tour,popup,basemap,theme,config}.js`. Tour copy and camera/layer settings are all in `js/tour.js` (data only).
- `public/snapshot/`: ~130 MB in ~4,500 files, kept small by `tools/freeze_demo.py`: patch tiles z9-13, cell tiles z13-14 re-cut with six fields, roads and developed land as vector tiles, small GeoJSON for land, inholdings, MVUM and bins, `spots.json` (patch-level fields, columnar) and `meta.json` (snapshot date). Regenerate: `python -m dispersed --res 1 --bbox -121.35 34.89 -119.47 35.80 --out out_county`, then `python tools/freeze_demo.py out_county`. Limits: Workers static assets allow 20,000 files and 25 MiB each (a test checks).
- `wrangler.jsonc`: Worker `dispersed-demo`, custom domain `dispersed-demo.nick.burgnon.com`, assets `./public`.

## Basemap and token
`js/config.js` `MAPBOX_TOKEN` is a public `pk.` token (URL-restricted; currently allowed for `http://localhost:8765` only, so the deployed host must be added before launch). It drives the satellite basemap only (Mapbox satellite-streets-v12); without it, Esri imagery is used. The Topo basemap is OpenTopoMap (as in the POC; keyless, light use only) and the dark theme dims those same tiles via raster paint. Mapbox takes no wildcards: allow `https://dispersed-demo.nick.burgnon.com` and an exact localhost origin such as `http://localhost:8765`.

## Deploy checklist (owner)
1. Push branch `demo`; in Cloudflare create the Worker from this repo with root directory `demo`, branch `demo`, deploy command `npx wrangler deploy` (build: none).
2. Add `https://dispersed-demo.nick.burgnon.com` to the token's allowed URLs.
3. In the `burgnon` repo add the hub entry (`slug: "dispersed-demo"`, category "Map tools"), run `node sync.mjs` and `npm test`.
4. curl the host: status 200, `_headers` applied.

## Known limits
- Dark mode dims OpenTopoMap rather than using a separate style, so labels get dim too.
- Demo UI is deliberately small (3 color modes, min-score slider, 5 layer toggles); the full viewer in `viewer/` has area and canopy filters and more layers.
- Layout is map-first: full-bleed map, floating cards 12 px off every edge, camera padding set from the panel size. No `maxBounds` (it fought padded flyTo); `moveend` eases back into the study area instead.
- Popups use `spots.json` for patch-level fields (matched by `id`). Wilderness (`wild` = 1) is an optional, off-by-default layer scored on terrain alone (on foot only), hidden in the access view.
- Frozen means frozen: roads, MVUM and land change; check the snapshot date.
- Overview (zoom < ~12.5) is `bins.geojson` (600 m squares, hectares of good ground per score/threshold; `src/dispersed/bins.py`, written by the pipeline), not a heatmap. The slider picks the threshold, so the overview matches the cells. `viewer/` on `main` still uses the old heatmap.
