# Examples for testing

Real roads, trails and boundaries around San Luis Obispo County, California, so you can try every kind of input and rerun the
same tests after changing something. Everything here is derived from public data (OpenStreetMap, Forest Service and BLM
boundaries from PAD-US). Run commands from this folder (`cd examples`) so the relative paths work.

Sizes below are the **estimate** for the first run (`--estimate`): square kilometres of legal land, 2 km elevation tiles, and
roughly how much elevation is downloaded (about 13 MB a tile, then kept, so a rerun is quick). Traces use a 1.5 km search
distance unless noted.

## traces/ (GPX tracks, to search along)

| File | What it is | Public land | Tiles | Good for testing |
|---|---|---|---|---|
| `tv_tower_road.gpx` | 18.6 km dirt road on Cuesta Ridge, popular | 32 km² | 26 | busy road, big turnouts already found at the default size |
| `hi_mountain_road_30S11.gpx` | 13 km Forest Service road (30S11) | 31 km² | 19 | **turnouts**: most roadside spots are small (30 to 150 m²) |
| `old_sierra_madre_road.gpx` | 20 km remote road, Los Padres | 38 km² | 21 | turnouts, remote, little traffic |
| `soda_lake_road_carrizo.gpx` | 47 km road across the Carrizo Plain | 51 km² | 32 | BLM and mixed ownership, lots of private land |
| `blinn_trail.gpx` | 14 km trail, almost all private around it | under 1 km² | 2 | a trace with almost no public land |
| `horse_canyon_la_brea_trail.gpx` | 33 km trail, Sierra Madre | 91 km² | 49 | a long trace (bigger download) |
| `trout_creek_trail_garcia_wilderness.gpx` | 14 km trail inside Garcia Wilderness | 33 km² | 24 | **wilderness**, trail only, on foot |
| `garcia_ridge_trail_garcia_wilderness.gpx` | 15 km ridge trail, Garcia Wilderness | 40 km² | 26 | wilderness, ridge terrain |
| `american_canyon_machesna_wilderness.gpx` | 6 km trail, Machesna Mountain Wilderness | 18 km² | 11 | short wilderness trail (quick) |
| `hi_mountain_trail_santa_lucia_wilderness.gpx` | 9 km trail, Santa Lucia Wilderness | 19 km² | 13 | wilderness trail (quick) |
| `burrito_creek_road_santa_lucia_wilderness.gpx` | 19 km track in and near wilderness | 19 km² | 18 | a "road" that runs through wilderness |
| `road_then_trail_with_waypoints.gpx` | Hi Mountain Lookout Road then Hi Mountain Trail: two tracks, a route and a waypoint in one file | 43 km² | 27 | GPX with several parts; road to wilderness |
| `BAD_waypoints_only.gpx` | only waypoints, no line | none | none | should say "has no lines", not crash |

## boundaries/ (polygons, to search inside)

| File | What it is | Public land | Tiles | Good for testing |
|---|---|---|---|---|
| `small_box_hi_mountain_4km.geojson` | 4 km box on Hi Mountain Road | 15 km² | 9 | the quick general-purpose test |
| `mixed_machesna_wilderness_edge_6km.geojson` | 6 km box across a wilderness boundary | 33 km² | 15 | drive-in and wilderness results side by side |
| `blm_carrizo_soda_lake_8km.geojson` | 8 km box on the Carrizo Plain | 3 km² | 4 | mostly private; BLM edge case |
| `two_separate_areas.geojson` | two disjoint boxes in one file (a multipolygon) | 31 km² | 21 | multipart input |
| `machesna_mountain_wilderness.geojson` | Machesna Mountain Wilderness | 74 km² | 33 | a whole wilderness |
| `garcia_wilderness.geojson` | Garcia Wilderness | 56 km² | 35 | a whole wilderness |
| `santa_lucia_wilderness.geojson` | Santa Lucia Wilderness (Forest Service and BLM parts) | 83 km² | 47 | wilderness spanning two owners |
| `silver_peak_wilderness.geojson` | Silver Peak Wilderness, Big Sur | 125 km² | 56 | the largest one here |
| `caliente_mountain_wilderness_study_area.geojson` | BLM Wilderness Study Area | 71 km² | 40 | a study area (treated as wilderness) |
| `exclude_fire_closure_circle_2km_hi_mountain.geojson` | a pretend 2 km fire closure | | | ground to rule out (`--exclude`, or "Rule out areas" in the app) |
| `exclude_private_parcel_strip.geojson` | a pretend private parcel | | | ground to rule out |
| `BAD_no_public_land_montana_de_oro.geojson` | coast with no Forest Service or BLM land | none | none | should say there is no legal land |
| `BAD_outside_the_us_baja.geojson` | a box in Baja California | none | none | should say there is no legal land |
| `BAD_open_ocean.geojson` | open ocean off Big Sur | none | none | should say there is no legal land |
| `BAD_points_only.geojson` | one point, no area | none | none | should say it has no polygons |

Counties work too: `dispersed run --county "San Luis Obispo, CA" --estimate` (1,770 km², the big one) or any US county.

## settings/ (ready-made settings files)

| File | What it tests |
|---|---|
| `drive_up_small_box.toml` | car camping, quick, no wilderness |
| `turnout_hunting.toml` and `turnouts_off_for_comparison.toml` | the same corridor with the roadside rule on and off; open both with Compare |
| `strict_flatness.toml` | 5% instead of 8% slope on the small box |
| `with_exclusions.toml` | a fire closure and a private parcel; nothing in the results should touch them |
| `backpacking_trail.toml` | a trail in wilderness; access measured from the route, flat ground weighs more than access |
| `wilderness_only_terrain.toml` | a whole wilderness (scored and ranked like any other land) |
| `fast_10m_preview.toml` | 10 m elevation: small download, cannot see small flat spots |

Run one, from this folder:

```sh
dispersed run --settings settings/turnout_hunting.toml --out out/turnouts
dispersed open out/turnouts.gpkg
```

Or open the app with `dispersed` and upload any file from `traces/` or `boundaries/`.
`sh run_quick.sh` runs the eight quick ones in a row and prints candidate counts.

## Baseline results

What `sh run_quick.sh` gave on 15 December 2026 (roadside 12% slope rule on; wilderness scored like the rest; spots touching the boundary kept whole).
Counts will move a little when scoring or filtering changes on purpose; a big jump when you did not touch those is worth a look.

| Run | Candidates | In wilderness | Best score | Notes |
|---|---|---|---|---|
| `drive_up_small_box` | 112 | 0 | 81 | 81 before the roadside slope rule |
| `turnout_hunting` | 98 | 0 | 81 | roadside rules on |
| `turnouts_off_for_comparison` | 50 | 0 | 81 | min-size rule off (the 12% slope rule is still on) |
| `strict_flatness` | 47 | 0 | 77 | 5% slope limit, so 7.5% beside roads |
| `with_exclusions` | 177 | 0 | 72 | one candidate overlaps an excluded area by under 1 m² |
| `backpacking_trail` | 515 | 282 | 78 | Trout Creek Trail, 1.5 km each side |
| `wilderness_only_terrain` | 606 | 597 | 70 | Garcia Wilderness; the 9 outside it are inholdings |
| `fast_10m_preview` | 685 | 665 | 81 | Machesna Mountain Wilderness at 10 m (the roadside rules are off at 10 m) |

Real campgrounds to check against (San Luis Obispo County): Hi Mountain 35.26127, -120.41436; La Panza 35.35273, -120.26604;
Upper Lopez 35.30489, -120.56774; Sulphur Pots 35.29539, -120.55421; Queen Bee 35.35076, -120.24082 (mostly steep ground in the data).

## Things worth trying

- **Turnouts:** run `turnout_hunting` and `turnouts_off_for_comparison`, then Compare. The extras are the small roadside spots.
- **Wilderness on and off (it is scored like everything else, just marked):** run `mixed_machesna_wilderness_edge_6km` twice, with and without `--no-wilderness`.
- **Exclusions:** `with_exclusions.toml`; zoom to the closure and confirm nothing is inside it.
- **Sliders:** open any result and drag "Flat ground vs access", then check a few candidates in the List tab.
- **Backpacking vs driving on the same ground:** run `backpacking_trail.toml` with and without `--access-from roads` and Compare. Here the trail is mapped, so the two agree on 18 of the top 20; they differ more for a cross-country route.
- **Resolution:** `fast_10m_preview` against a 1 m run of the same area, and compare what is missing.
- **Errors:** every `BAD_` file should end with a one-line message. If one gives a traceback, that is a bug.
