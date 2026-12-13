"""Freeze a finished pipeline run into the static demo: demo/public/snapshot/.

    python tools/freeze_demo.py [out_dir [dest_dir]] [--full]   # default: out -> demo/public/snapshot

The demo is clipped to DEMO_BBOX (a small area around the tour stops) so the snapshot stays small and the explorable map
stays tight; --full keeps the whole run. The clip box is written to meta.json and the map is limited to it.

The demo never runs the pipeline. It reads this folder only, kept as small as the demo allows:
  * patch tiles only for the zooms the demo draws them (9-13); finer zooms are overzoomed by the browser;
  * cell tiles re-cut with only the six fields the map and popup read, for zooms 13-14 (the overview and patches cover the rest);
  * roads and developed land as vector tiles (county-scale GeoJSON is tens of MB);
  * land, inholdings, MVUM and bins as slim GeoJSON; patch-level fields as one columnar spots.json for popups and counts.
"""
import datetime
import json
import math
import shutil
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
from shapely.geometry import box, shape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from dispersed import tiles as mvt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
FULL = "--full" in sys.argv
SRC = ROOT / (ARGS[0] if ARGS else "out")
DST = Path(ARGS[1]).resolve() if len(ARGS) > 1 else ROOT / "demo" / "public" / "snapshot"
DEMO_BBOX = (-120.40, 35.23, -120.12, 35.44)  # w, s, e, n: Machesna Mountain Wilderness and the tour stops to its north
BOX = None  # set in main(): shapely box of the clip, or None for --full

BIN_KEYS = [f"{t}{th}" for t in "ctaw" for th in (0, 40, 50, 60, 70, 80, 90)]
SPOT_COLS = ["id", "rank", "score", "score_best", "terrain_score", "access_score", "area_m2", "canopy_pct", "elev_m",
             "acc_near_pct", "acc_far_pct", "max_dist_road_m", "mean_slope_pct", "dist_road_m", "road_class",
             "land_owner", "land_designation", "wild", "road_status"]
CELL_COLS = ["id", "wild", "cell_score", "cell_terrain", "cell_access", "cell_slope_pct", "cell_dist_road_m"]
GEOJSON = {"land": ["owner"], "inholdings": [], "mvum": ["label", "kind"], "bins": BIN_KEYS}  # overlay -> properties kept
VECTOR = {"roads": (["code", "name"], 8, 13), "developed": ([], 9, 13), "streams": ([], 8, 13), "water": ([], 8, 13)}  # overlay -> (properties, minzoom, maxzoom)
PATCH_ZOOMS, CELL_ZOOMS = (9, 13), (13, 14)


def rnd(c):
    return round(c, 5) if isinstance(c, float) else [rnd(x) for x in c]


def rnd_geom(g):
    if "geometries" in g:  # GeometryCollection (clipped land can produce one)
        return {**g, "geometries": [rnd_geom(x) for x in g["geometries"]]}
    return {**g, "coordinates": rnd(g["coordinates"])}


def tile_in_box(z, x, y):
    """Does web-mercator tile z/x/y overlap the clip box?"""
    if BOX is None:
        return True
    n = 2 ** z
    lon0, lon1 = x / n * 360 - 180, (x + 1) / n * 360 - 180
    lat = lambda yy: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))
    return box(lon0, lat(y + 1), lon1, lat(y)).intersects(BOX)


def inside(geom):
    return BOX is None or shape(geom).intersects(BOX)


def slim_geojson(name, keep):
    d = json.loads((SRC / f"{name}.geojson").read_text())
    d["features"] = [f for f in d["features"] if inside(f["geometry"])]
    out = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {k: (round(f["properties"].get(k), 1) if isinstance(f["properties"].get(k), float)
                                               else f["properties"].get(k)) for k in keep},
         "geometry": rnd_geom(f["geometry"])} for f in d["features"]]}
    (DST / f"{name}.geojson").write_text(json.dumps(out, separators=(",", ":")))
    return len(out["features"])


def spots_columnar():
    """Patch-level fields without geometry: {"cols": [...], "rows": [[...], ...]} (JSON keys are the bulk of a GeoJSON)."""
    d = json.loads((SRC / "spots.geojson").read_text())
    d["features"] = [f for f in d["features"] if BOX is None or shape(f["geometry"]).representative_point().within(BOX)]
    rows = [[(round(v, 1) if isinstance(v, float) else v) for v in (f["properties"].get(c) for c in SPOT_COLS)]
            for f in d["features"]]
    (DST / "spots.json").write_text(json.dumps({"cols": SPOT_COLS, "rows": rows}, separators=(",", ":")))
    return len(rows)


def copy_zooms(layer, z0, z1):
    for z in range(z0, z1 + 1):
        for f in (SRC / "tiles" / layer / str(z)).glob("*/*.pbf"):
            if tile_in_box(z, int(f.parent.name), int(f.stem)):
                (DST / "tiles" / layer / str(z) / f.parent.name).mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, DST / "tiles" / layer / str(z) / f.parent.name / f.name)


def recut_cells():
    """Read every cell at the finest source zoom, keep the demo's fields, and tile again for CELL_ZOOMS."""
    parts = [pyogrio.read_dataframe(f, layer="cells", columns=CELL_COLS) for f in sorted((SRC / "tiles/cells/14").glob("*/*.pbf")) if tile_in_box(14, int(f.parent.name), int(f.stem))]
    g = pd.concat(parts, ignore_index=True)
    g = gpd.GeoDataFrame(g, geometry="geometry", crs=parts[0].crs or 3857)
    for c in CELL_COLS[1:]:
        g[c] = g[c].round(1)
    mvt.write_mvt(g, DST / "tiles", "cells", *CELL_ZOOMS)
    return len(g)


def recut_vector(name, keep, z0, z1):
    g = gpd.read_file(SRC / f"{name}.geojson")
    if BOX is not None:
        g = g.clip(BOX)
    mvt.write_mvt(g[[c for c in keep if c in g.columns] + ["geometry"]], DST / "tiles", name, z0, z1)
    return len(g)


def main():
    global BOX
    BOX = None if FULL else box(*DEMO_BBOX)
    if DST.exists():
        shutil.rmtree(DST)
    DST.mkdir(parents=True)
    (DST / "tiles").mkdir()
    copy_zooms("patches", *PATCH_ZOOMS)
    counts = {"cells": recut_cells(), "spots": spots_columnar()}
    counts.update({n: slim_geojson(n, k) for n, k in GEOJSON.items()})
    counts.update({n: recut_vector(n, *v) for n, v in VECTOR.items()})
    meta = json.loads((SRC / "meta.json").read_text())
    meta = {k: meta[k] for k in ("bbox", "n_spots", "n_cells", "score_min", "score_max", "score_p60", "terrain_p60")}
    meta["bbox"] = list(DEMO_BBOX) if BOX is not None else meta["bbox"]
    meta["n_spots"], meta["n_cells"] = counts["spots"], counts["cells"]
    meta["snapshot"] = datetime.date.today().isoformat()
    meta["dem"] = "USGS 3DEP 1 m lidar-derived DEM"
    (DST / "meta.json").write_text(json.dumps(meta, indent=1))
    files = [p for p in DST.rglob("*") if p.is_file()]
    print(f"froze {SRC.name} -> {DST}: {counts}, {len(files)} files, {sum(p.stat().st_size for p in files)/1e6:.1f} MB")


if __name__ == "__main__":
    main()
