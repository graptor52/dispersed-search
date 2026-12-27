# dispersed

Find flat, legal-by-default places to camp on US public land, anywhere you point it.

Give it an area (a county, a boundary file or a box). It finds ground on Forest Service and BLM land that is flat
enough to pitch a tent, scores each spot on terrain (from 1 m lidar) and on how easy it is to reach by road or trail,
and writes files you can open in **CalTopo**, **QGIS**, Google Earth, Gaia or on a GPS.

<!-- screenshot of a result in CalTopo goes here -->

## Quick start

You need Python 3.10 or newer. Then:

```sh
pipx install git+https://github.com/graptor52/dispersed-search      # or: pip install ...
dispersed
```

`dispersed` opens a map in your browser (everything runs on your computer; keep the terminal open while you use it).

1. **Where.** Upload a GPX track or any line file and set how far from it to search, or upload a boundary polygon, type a
   county, or draw a box on the map. The area is drawn on the map as you set it.
2. **Rules.** Which sites count (slope, wilderness, areas to leave out) and how they are scored (flatness versus accessibility).
3. **Search.** The time and download size, then a progress bar and a Cancel button. Your settings are saved next to the results.
4. **Results.** The candidates appear on the map. Drag the score sliders and the colors change live. Click a candidate for
   its details; zoom in for the 25 m cells. **Download results** downloads the sites, with the scores you see, as
   KML, GPX, GeoJSON, GeoPackage, CSV or all of them in a zip. "Adjust search" goes back to step 2 (slope, patch size and excluded areas change *which*
   ground qualifies, so they need a new run; the sliders only change how it is scored).

On the results page, besides the score sliders:

- **List** sorts every candidate by score, size, distance to a road or elevation, and can show only sites inside or outside wilderness. Click a row to fly to it.
- **Shortlist** (star candidates in the list or on the map) is saved with your results. Name them ("Camp 1") and pick
  the shortlist in Download results to download just those.
- **Compare** lays another search over this one (blue outlines) with side-by-side counts, for example the same trail at 1 km
  and 3 km, or with and without wilderness.

Map tiles come from OpenTopoMap and the USGS National Map, so those servers see which area you are looking at.

The start page lists your recent searches. Reopen one later with `dispersed open slo.gpkg`.

**Speed.** The slow part of a first run is downloading elevation. It is fetched 12 tiles at a time while earlier tiles are
already being analysed (`--downloads N`, or `run.downloads` in the settings file; 12 was the sweet spot on one connection:
a 49-tile test took 138 s against about twice that when the download and analysis competed for time). The progress bar shows
tiles downloaded, tiles analysed and a time left.

### From the command line

Everything the app does is also available without a browser, for scripts and servers:

```sh
dispersed run --county "San Luis Obispo, CA" --out slo
```

That writes `slo.gpkg`, `slo.kml`, `slo.geojson` and `slo.gpx` in the current folder.
Check the size of a job first, without downloading anything:

```sh
dispersed run --county "San Luis Obispo, CA" --out slo --estimate
```

```
Area: 1,770 km2 of USFS/BLM land, in 846 elevation tiles (2 km square).
First run: about 12.7 GB of elevation to download and keep in ~/.dispersed/cache (396 GB free).
           roughly 14 min to 49 min on a fast connection; ground already cached is skipped.
OpenStreetMap: Southern California extract, ~700 MB to download once.
```

Start small if you are trying it out: a national forest district or a 20 km box takes a few minutes.

```sh
dispersed run --bbox -120.40 35.28 -120.20 35.46 --out test
dispersed run --boundary my_area.geojson --out my_area
dispersed run --route my_trek.gpx --within 2km --out trek        # camps within 2 km of a planned route
```

> Tested on macOS. Linux and Windows should work (the dependencies ship their own GDAL, so there is nothing else to
> install), but have not been tried yet.

## What you get

| File | Contents | Open it in |
|---|---|---|
| `NAME.gpkg` | Everything, already styled for QGIS. Layers `candidates`, `candidate_points` and `cell_detail` (explained below) | QGIS, ArcGIS, anything GIS |
| `NAME.kml` | The best candidates as colored shapes in folders by quality, plus a waypoints folder | CalTopo, Google Earth, Gaia GPS |
| `NAME.geojson` | The same candidates as GeoJSON | CalTopo, QGIS, geojson.io |
| `NAME.gpx` | The same candidates as waypoints | Phones, GPS units, CalTopo |

The KML, GeoJSON and GPX hold only the best `--top` candidates (300 by default),
because a county has tens of thousands of patches and planning tools get slow with that many shapes.
The GeoPackage always keeps all of them. (In the app, Download results offers every site, or the best 1,000 first when there are more.)

**CalTopo:** use CalTopo's Import function and pick the `.kml` or `.gpx` file
([how import works](https://training.caltopo.com/all_users/import-export/import)). KML is the one to try first: it keeps the
folders and colors. The GeoJSON carries titles and colors too, but CalTopo's documentation does not spell out which
styling keys it reads from GeoJSON, so treat its styling as untested.

**QGIS:** Layer, Add Layer, Add Vector Layer, choose `NAME.gpkg` and add the layers. They load already styled (the style is stored
in the file), with readable field names. Each layer's description is in its Properties, Information tab.

### Candidates and cell detail

- **`candidates`** is the layer to use. Each polygon is one flat area you could camp on, ranked best first
  (`rank`), with its `score` and the details behind it. Colors run from pale yellow (under 30) to dark green (75 and up), the same for spots and squares.
  `wild` = 1 marks candidates inside designated wilderness (on foot only); they are scored and ranked like the rest.
- **`candidate_points`** is one point inside each candidate, for labels, waypoints and quick clicking.
- **`cell_detail`** cuts each candidate into roughly 25 m squares, each scored on its own. It shows where *within* a
  candidate is best, for example the end nearer the road. It only draws when you zoom in (closer than 1:30,000); at
  that zoom the candidate polygons turn to outlines so the cells show through. `candidate_id` links a cell to its candidate.
  Leave it out with `--no-cells` for a much smaller file.

Each candidate has a name like `#12 score 84` and a description with its terrain and access scores, area, slope,
elevation, the nearest road and Forest Service motor-vehicle status, who manages the land and the tree canopy.

## Options

```
dispersed run  (--county "NAME, ST" | --boundary FILE | --bbox W S E N)  --out NAME  [options]
```

| Option | Default | What it does |
|---|---|---|
| `--county "San Luis Obispo, CA"` | | Use a US county (Census boundary) |
| `--boundary FILE` | | Use any polygon file GDAL reads: GeoPackage, GeoJSON, Shapefile, KML |
| `--bbox W S E N` | | Use a longitude/latitude box |
| `--route FILE` | | Search near a trail or route (a GPX track or route, or any line file) |
| `--within DIST` | 2km | With `--route`: how far from it to look, e.g. `500m`, `2km`, `1mi` |
| `--out NAME` | required | Output path without an extension, e.g. `~/maps/slo` |
| `--formats` | `gpkg,kml,geojson,gpx` | Which files to write |
| `--top N` | 300 | Candidates per group in the KML, GeoJSON and GPX |
| `--units imperial\|metric` | imperial | Units in the descriptions inside the KML, GeoJSON and GPX (feet and square feet, or metres). The GeoPackage and CSV always hold metres |
| `--no-cells` | off | Leave the cell layer out of the GeoPackage (much smaller) |
| `--max-slope PCT` | 8 | Steepest ground that counts as flat |
| `--min-patch M2` | 150 | Smallest flat patch to keep |
| `terrain.roadside_min_patch_m2` (settings file or app) | 30 | Smaller patches are kept only within `terrain.roadside_distance_m` (30 m) of a road or trail, to catch turnouts and pullouts without listing every tent-sized bench on a hillside. 0 turns it off |
| `terrain.roadside_slope_pct` (settings file) | 12 (1.5 x the slope limit) | Within `terrain.roadside_distance_m` of a road or trail, ground up to this slope still counts as flat, because campsites are often graded pads with sloped edges. Flatter ground still scores higher. 0 turns it off |
| `--access-from auto\|route\|roads` | auto | What access is measured to. `auto`: your route when you search along one with `--route`, otherwise roads and trails. Use `roads` to score a route search by how easy spots are to reach by vehicle |
| `--exclude FILE` | | Polygon file of ground to rule out (closure, private land); repeat for several |
| `--wilderness` / `--no-wilderness` | include | Include designated wilderness (on foot only; marked, but scored like the rest) |
| `--settings FILE` | | Read options from a settings file (below) |
| `--estimate` | off | Only report download size and time |
| `--workers N` | cores minus 2 | Processes to use |
| `--res 1\|10` | 1 | Elevation resolution in metres; 10 m is faster but cannot resolve small flat spots |
| `--osm-pbf FILE` | auto | Use your own OpenStreetMap extract instead of downloading one |
| `--data-dir DIR` | `~/.dispersed` | Where downloads are kept (or set `DISPERSED_DATA`) |
| `--no-dem-cache` | off | Do not keep elevation on disk (saves space; reruns download again) |

## Settings file

Everything above, plus the scoring knobs that have no flag (how fast access falls off, the terrain/access weights,
road and developed-land buffers), can live in a TOML file you keep, edit and share:

```sh
dispersed settings > my.toml           # every setting with its default, commented out
dispersed run --settings my.toml       # options on the command line override the file
```

```toml
[area]
route = "my_trek.gpx"      # paths are relative to this file
within = "1.5km"

[output]
name = "trek"

[terrain]
max_slope_pct = 6

[score]
terrain = 3                # only the ratio matters: 3 and 7 means 30% terrain, 70% access
access = 7

[land]
wilderness = false
exclude = ["fire_closure.geojson"]
```

A mistyped name is an error with a suggestion, and out-of-range values say what the range is.

The first run over new ground is limited by your connection: 1 m elevation is about 15 MB per 2 km tile.
It is kept in the data folder, so rerunning, or running an overlapping area, skips what you already have. A run uses
all cores except two; lower `--workers` if you need the machine for other things.

## How candidates are found

1. **Land.** USFS and BLM land open to the public (PAD-US), with private inholdings carved out using BLM's surface
   ownership layer, and developed land, highway strips and water removed. Dispersed camping is *generally* allowed on
   this land; rules vary by district and area. Designated wilderness is included but flagged (`wild`): it is on foot only, but its candidates are scored and ranked like the rest.
   Candidates in a national monument, conservation area or similar are labelled (`special_area`), because those often have their own
   camping rules. The label does not change the score.
2. **Flat ground.** The 1 m elevation model (USGS 3DEP) is smoothed and anything steeper than the slope limit is
   dropped. What is left are connected flat patches of at least the minimum size and a few metres wide.
3. **Terrain score** (0 to 100): how flat the ground is, and how big the patch is.
4. **Access score** (0 to 100) for every 25 m cell: falls smoothly with distance to the nearest road (about 37 at 400 m)
   or trail (counted at 60%). When you search along a route, access is instead the distance to that route (a backpacker
   cares how far a site is from the trail, not from the nearest road); `--access-from roads` switches this off. Poor
   access lowers a score but never removes a candidate.
5. **Combined score:** 55% terrain and 45% access per cell. A patch's score is the area-weighted average of its cells;
   `score_best` is its best cell. Candidates are ranked on the combined score.

## Examples

`examples/` has real GPX traces (roads and trails, in and out of wilderness), boundaries, ready-made settings files and a few
deliberately bad inputs, with what each one tests and baseline results to compare against. `sh examples/run_quick.sh` runs the quick ones.

## Limits

- **Candidates, not permission.** Fire restrictions, closures, washed-out roads, brush too thick to pitch in and
  posted signs are out of reach. Check current USFS/BLM orders, then look at the imagery.
- **United States only** (the land, elevation and road data are US sources).
- Roads and trails come from OpenStreetMap and can be closed, private or unmapped. The Forest Service motor-vehicle
  status shown for a road is informational and does not change the score.
- A flat patch that crosses the edge of your area (or an excluded polygon) is cut there, so it is reported smaller than the whole meadow.
- Roadside-corridor rules ("within 300 ft of a designated road") are not applied.
- Water gets no setback; the nearest-water distance is in the GeoPackage for you to apply your own.

## Web viewer and demo

A static map viewer for exploring a run lives in `viewer/`. Build its data and serve it:

```sh
dispersed viewer --bbox -120.40 35.28 -120.20 35.46 --res 1 --out out
python3 -m http.server 8000      # then open http://localhost:8000/viewer/?data=out
```

A guided walkthrough built from a frozen run lives on the `demo` branch.

## Development

```sh
git clone https://github.com/graptor52/dispersed-search && cd dispersed-search
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

A source checkout keeps its downloads in `./data` (git-ignored). Code layout: `region.py` (area input),
`land.py`, `terrain.py` and `dem.py` (elevation), `access.py`, `osmlocal.py` and `osmfetch.py` (roads and OpenStreetMap),
`score.py`, `pipeline.py` (the run), `export.py` (output files), `settings.py` (settings file), `cli.py` (the command).
