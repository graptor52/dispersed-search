# Demo notes

## What it is
A 6-step tour of the tool's results for all of San Luis Obispo County, ending in a map to explore. Two things can be changed: the slope limit (4, 6, 8, 10 or 12%) and how much flatness counts against accessibility.

## Files
- `public/js/tour.js`: the words, camera and map view of each step. Numbers are `{placeholders}` filled from `snapshot/stats.json`; don't type a result into the text.
- `public/js/figures.js`: the charts, sliders and best-five list. `map.js`: layers and colors. `main.js`: the steps, site details and loading.
- `public/route.json`: the example drive on the last step, with an outline for each search distance. `tools/demo_route.py` traces it along the roads in `out_slo/`; the distances there and in `figures.js` must match.
- Opening (`js/intro.js`): plays once per browser session, never with reduced motion, and any press, key or scroll skips it. The map loads underneath.
- Squares on the county map: shaded by how much of the square mile is flat (cut-offs in `DENSE`, `js/map.js`) or colored by score, never both. They are cut along the monument's outline by `trim()` in the freeze script.
- Loading order: the words and step 1's map first, then the site list, then the tiles for the close-up and last steps (`ahead()` in `js/main.js`). Browsers keep `s*/` and `tiles/` for a year, so their addresses end in `?v=` plus `build` from `meta.json`; the freeze script sets a new one each time.
- `public/snapshot/`: about 80 MB in 5,200 files. A visitor loads about 0.5 MB compressed at first, then only the tiles in view. `s4` to `s12` hold one slope limit each (`bins.geojson`, `sites.json`, `tiles/`); the rest is shared. Git keeps every version, so commit new data only when it is final.

## Making the data
1. `python tools/demo_run.py` (the 8% run; downloads about 8 GB the first time, over an hour), then `python tools/demo_run.py camps`.
2. `python tools/demo_run.py slope N` for 4, 6, 10 and 12. Each is a full run, a little over 3 minutes once the elevation is downloaded.
3. `python tools/freeze_demo.py` (a minute or two), then `npm test` here. Results go through `out_slo/`, which git ignores.

## Choices behind the numbers
- Changing the slope limit changes which ground joins into a site, so it needs a run per setting. The flatness and accessibility mix is worked out in the browser. Beside a road or trail the limit is 12% at every setting.
- Carrizo Plain National Monument is counted, then set aside: BLM limits dispersed car camping there. Its sites are not ranked.
- Campground check: OpenStreetMap campgrounds on the public land, ones within 250 m of each other counted once, "found" if flat ground is within 150 ft. The comparison is random points on the same land. The roadside rules were loosened partly by looking at real campsites, so this is not an independent test. Two OpenStreetMap dots were in the wrong place (Buck Spring and Hi Mountain) and are corrected in `MOVED` in the freeze script. Two more are left out in `NOT_CAMPS`: TV tower road, which has no campground, and an unnamed dot. The owner has checked the rest at 8%, most in person. Balm of Gilead, Pine Springs and Buckeye may no longer exist, but they still count as misses.

## Background map and token
Both the map (Outdoors, muted) and satellite are Mapbox pictures, through the public `pk.` token in `js/config.js`, which only works on the addresses allowed for it: `http://localhost:8765` and the live address. Free up to 200,000 tiles a month. The map is kept to the county (`lock()` in `js/main.js`) so the count stays low, and Mapbox's logo and its links must stay on the map. Without a token it falls back to OpenTopoMap and Esri.

## Going live (owner)
1. Push `demo`; in Cloudflare create the Worker from this repo with root directory `demo`, branch `demo`, deploy command `npx wrangler deploy`, no build.
2. Add `https://dispersed-demo.nick.burgnon.com` to the token's allowed addresses.
3. Add the hub entry in the `burgnon` repo, then `node sync.mjs` and `npm test`.
4. Check the live address loads and `_headers` applies.
