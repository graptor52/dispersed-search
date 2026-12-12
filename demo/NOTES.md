# Demo notes

## What it is
A 7-step guided tour over a frozen SLO run (1 m 3DEP lidar DEM, 8% slope limit, per-cell combined score), then free explore (color mode, score/area/canopy filters, layer toggles, map/satellite). The study area is the ~20 x 20 km SLO backcountry box (-120.40..-120.20, 35.28..35.46), not the whole county. `maxBounds` pins the map to it.

## Files
- `public/index.html`, `css/{tokens,app}.css`, `js/{main,layers,tour,popup,basemap,theme,config}.js`. Tour copy and camera/layer settings are all in `js/tour.js` (data only).
- `public/snapshot/`: `tiles/{patches,cells}` (uncompressed MVT), GeoJSON overlays, `meta.json` (with snapshot date). Regenerate: run the pipeline (`python -m dispersed --res 1`), then `python tools/freeze_demo.py`. About 8 MB.
- `wrangler.jsonc`: Worker `dispersed-demo`, custom domain `dispersed-demo.nick.burgnon.com`, assets `./public`.

## Basemap and token
`js/config.js` `MAPBOX_TOKEN` is empty, so the demo uses keyless tiles (OpenTopoMap light, Esri Dark Gray dark, Esri imagery) with credits. With a public `pk.` token, Mapbox raster tiles (outdoors-v12 / dark-v11 / satellite-streets-v12) are used instead. Mapbox takes no wildcards: allow `https://dispersed-demo.nick.burgnon.com` and an exact localhost origin such as `http://localhost:8765`.

## Deploy checklist (owner)
1. Push branch `demo`; in Cloudflare create the Worker from this repo with root directory `demo`, branch `demo`, deploy command `npx wrangler deploy` (build: none).
2. Add the Mapbox token (optional) and its allowed URLs.
3. In the `burgnon` repo add the hub entry (`slug: "dispersed-demo"`, category "Map tools"), run `node sync.mjs` and `npm test`.
4. curl the host: status 200, `_headers` applied.

## Known limits
- The keyless dark basemap has no terrain; Mapbox dark is better.
- Popups use `spots.geojson` for patch-level fields (matched by `id`).
- Frozen means frozen: roads, MVUM and land change; check the snapshot date.
