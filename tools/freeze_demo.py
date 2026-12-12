"""Freeze a finished pipeline run into the static demo: demo/public/snapshot/.

    python tools/freeze_demo.py [out_dir [dest_dir]]   # default: out -> demo/public/snapshot

The demo never runs the pipeline. It reads this folder only, kept as small as the demo allows:
  * patch tiles only for the zooms the demo draws them (9-13); finer zooms are overzoomed by the browser;
  * cell tiles re-cut with only the six fields the map and popup read, for zooms 13-14 (the overview and patches cover the rest);
  * roads and developed land as vector tiles (county-scale GeoJSON is tens of MB);
  * land, inholdings, MVUM and bins as slim GeoJSON; patch-level fields as one columnar spots.json for popups and counts.
"""
import datetime
import json
import shutil
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from dispersed import tiles as mvt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "out")
DST = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else ROOT / "demo" / "public" / "snapshot"

BIN_KEYS = [f"{t}{th}" for t in "ctaw" for th in (0, 40, 50, 60, 70, 80, 90)]
SPOT_COLS = ["id", "rank", "score", "score_best", "terrain_score", "access_score", "area_m2", "canopy_pct", "elev_m",
             "acc_near_pct", "acc_far_pct", "max_dist_road_m", "mean_slope_pct", "dist_road_m", "road_class",
             "land_owner", "land_designation", "wild", "road_status"]
CELL_COLS = ["id", "wild", "cell_score", "cell_terrain", "cell_access", "cell_slope_pct", "cell_dist_road_m"]
GEOJSON = {"land": ["owner"], "inholdings": [], "mvum": ["label", "kind"], "bins": BIN_KEYS}  # overlay -> properties kept
VECTOR = {"roads": (["code", "name"], 8, 13), "developed": ([], 9, 13)}  # overlay -> (properties, minzoom, maxzoom)
PATCH_ZOOMS, CELL_ZOOMS = (9, 13), (13, 14)


def rnd(c):
    return round(c, 5) if isinstance(c, float) else [rnd(x) for x in c]


def rnd_geom(g):
    if "geometries" in g:  # GeometryCollection (clipped land can produce one)
        return {**g, "geometries": [rnd_geom(x) for x in g["geometries"]]}
    return {**g, "coordinates": rnd(g["coordinates"])}


def slim_geojson(name, keep):
    d = json.loads((SRC / f"{name}.geojson").read_text())
    out = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {k: (round(f["properties"].get(k), 1) if isinstance(f["properties"].get(k), float)
                                               else f["properties"].get(k)) for k in keep},
         "geometry": rnd_geom(f["geometry"])} for f in d["features"]]}
    (DST / f"{name}.geojson").write_text(json.dumps(out, separators=(",", ":")))
    return len(out["features"])


def spots_columnar():
    """Patch-level fields without geometry: {"cols": [...], "rows": [[...], ...]} (JSON keys are the bulk of a GeoJSON)."""
    d = json.loads((SRC / "spots.geojson").read_text())
    rows = [[(round(v, 1) if isinstance(v, float) else v) for v in (f["properties"].get(c) for c in SPOT_COLS)]
            for f in d["features"]]
    (DST / "spots.json").write_text(json.dumps({"cols": SPOT_COLS, "rows": rows}, separators=(",", ":")))
    return len(rows)


def copy_zooms(layer, z0, z1):
    for z in range(z0, z1 + 1):
        if (SRC / "tiles" / layer / str(z)).exists():
            shutil.copytree(SRC / "tiles" / layer / str(z), DST / "tiles" / layer / str(z))


def recut_cells():
    """Read every cell at the finest source zoom, keep the demo's fields, and tile again for CELL_ZOOMS."""
    parts = [pyogrio.read_dataframe(f, layer="cells", columns=CELL_COLS) for f in sorted((SRC / "tiles/cells/14").glob("*/*.pbf"))]
    g = pd.concat(parts, ignore_index=True)
    g = gpd.GeoDataFrame(g, geometry="geometry", crs=parts[0].crs or 3857)
    for c in CELL_COLS[1:]:
        g[c] = g[c].round(1)
    mvt.write_mvt(g, DST / "tiles", "cells", *CELL_ZOOMS)
    return len(g)


def recut_vector(name, keep, z0, z1):
    g = gpd.read_file(SRC / f"{name}.geojson")
    mvt.write_mvt(g[[c for c in keep if c in g.columns] + ["geometry"]], DST / "tiles", name, z0, z1)
    return len(g)


def main():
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
    meta["snapshot"] = datetime.date.today().isoformat()
    meta["dem"] = "USGS 3DEP 1 m lidar-derived DEM"
    (DST / "meta.json").write_text(json.dumps(meta, indent=1))
    files = [p for p in DST.rglob("*") if p.is_file()]
    print(f"froze {SRC.name} -> {DST}: {counts}, {len(files)} files, {sum(p.stat().st_size for p in files)/1e6:.1f} MB")


if __name__ == "__main__":
    main()
