# Dispersed camping finder

Finds flat ground you may be able to camp on, on Forest Service and Bureau of Land Management (BLM) land in the US.

Camping outside a campground, called dispersed camping, is generally allowed on this land, but much of it is too steep.
Pick an area or upload a route, and this tool finds the flat spots, scores each one on how flat it is and how easy it is
to reach, and exports them to CalTopo, Gaia GPS, Google Earth or QGIS.

**[Try the demo](https://dispersed-demo.nick.burgnon.com)**: San Luis Obispo County, California, in your browser. Nothing to install.

![The app showing 112 scored sites along a mountain road, with a ranked list beside the map](docs/images/app.jpg)

## Run it yourself

You need Python 3.10 or newer and [pipx](https://pipx.pypa.io). It has only been tested on macOS so far.

```sh
pipx install git+https://github.com/graptor52/dispersed-search
dispersed
```

This opens the app in your browser. Everything runs on your computer. Start with a small area. The first search
downloads map data for the region (about 700 MB for Southern California) plus elevation for your area, and shows you the
size before it starts. Both are kept, so later searches nearby are quick.

You can also run it from the command line:

```sh
dispersed run --county "San Luis Obispo, CA" --out slo --estimate    # check the download size first
dispersed run --route my_trip.gpx --within 1mi --out trip            # search along a drive or hike
```

The [reference](docs/reference.md) covers every option, and [`examples/`](examples) has routes and areas to try.

## How it works

1. **Land.** Keep Forest Service and BLM land that is open to the public. Take out private parcels, buildings, highways and water.
2. **Flat ground.** Keep ground with a slope of 8% or less and enough room for a tent. Beside roads and trails the limit is 12%, because turnouts and
   real campsites are often sloped.
3. **Score.** Grade each site from 0 to 100 on flatness and accessibility. Flatness counts for 55% by default, and you can change that.

## Data

| What | Source |
|---|---|
| Elevation, 1 meter detail | [USGS 3DEP](https://www.usgs.gov/3d-elevation-program) lidar |
| Public land | [USGS PAD-US](https://www.usgs.gov/programs/gap-analysis-project/science/pad-us-data-overview), with private parcels removed using BLM surface ownership |
| Roads, trails, buildings, water | [OpenStreetMap](https://www.openstreetmap.org/copyright), © OpenStreetMap contributors |
| Roads open to vehicles | Forest Service motor vehicle use maps (shown, not scored) |
| Tree cover | National Land Cover Database (shown, not scored) |

## Limits

- **A high score doesn't mean you're allowed to camp there.** The tool can't see closures, fire restrictions, locked gates or
  local rules. Check with the ranger district or BLM field office first.
- National monuments and similar areas often have their own camping rules. Sites inside them are labeled, not removed.
- Road and trail data can be wrong or out of date, and thick brush doesn't show up in the elevation data.

## Development

```sh
git clone https://github.com/graptor52/dispersed-search && cd dispersed-search
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

A source checkout keeps its downloads in `./data` (git-ignored). Code layout: `region.py` (area input),
`land.py`, `terrain.py` and `dem.py` (elevation), `access.py`, `osmlocal.py` and `osmfetch.py` (roads and OpenStreetMap),
`score.py`, `pipeline.py` (the run), `export.py` (output files), `settings.py` (settings file), `cli.py` (the command).

The demo site is on the [`demo`](https://github.com/graptor52/dispersed-search/tree/demo) branch.

## License

[MIT](LICENSE) for the code. The data belongs to the sources above and keeps their terms. The routes in `examples/` come from
OpenStreetMap and are under the [ODbL](https://opendatacommons.org/licenses/odbl/).
