# dispersed-search

Find likely dispersed-camping spots: legal public land (USFS/BLM, minus wilderness), flat terrain
(USGS 3DEP slope), and distance to roads/trails (OpenStreetMap). Proof of concept for the SLO backcountry.

## Run

```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m dispersed                 # default bbox; downloads are cached in data/cache
.venv/bin/python -m dispersed --bbox -120.5 35.2 -120.3 35.4 --max-slope 6
.venv/bin/pytest
python3 -m http.server 8000                   # then open http://localhost:8000/viewer/
```

Outputs go to `out/`: `spots.geojson` (one ranked point per flat patch), `patches.geojson`,
`land.geojson`, `roads.geojson`. The viewer is static, so these files can feed a hosted web app later.

## How it works
- `land.py` PAD-US open-access USFS/BLM polygons plus wilderness/WSA (labelled, on foot only).
- `terrain.py` 3DEP 10 m DEM, slope %, connected flat patches over a minimum area.
- `access.py` OSM roads/trails, distance rasters. Access only lowers the score; it never removes a spot.
- `score.py` weights in `config.py`.

## Caveats
Candidates only. Check current USFS/BLM orders, fire restrictions and posted signs. OSM roads can be closed or
private. A 10 m DEM can't resolve patches much under ~300 m², and one large flat area becomes a single spot.
Roadside-corridor camping rules (e.g. "within X ft of a designated road") are not encoded yet.

## Demo
The `demo` branch holds a frozen, guided walkthrough of the San Luis Obispo run (`demo/`, hosted separately). See `demo/NOTES.md`. The tool on `main` is the run-it-yourself version.

## Adjustable parameters
Everything the demo hides is adjustable in the tool. In the viewer (`viewer/index.html`): color by combined, terrain or access score; minimum score, minimum patch area and maximum tree canopy; layer toggles for public land, roads and trails, Forest Service MVUM routes, water and streams, developed land and private inholdings; satellite basemap. In the pipeline (`src/dispersed/config.py`): slope limit (`max_slope_pct`, default 8%), smoothing and opening radii, minimum patch size, terrain vs access weights (`w_terrain`, `w_access`), access decay distances for roads and trails, highway and developed-land buffers, and the legal-land managers and excluded designations. The demo ships one frozen configuration of these.
