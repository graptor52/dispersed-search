"""Everything the demo is measured from, written to out_slo/ (git-ignored).

    python tools/demo_run.py            # the county at the tool's normal settings (about 13 GB of elevation the first time)
    python tools/demo_run.py slope 6    # the same county with another slope limit, for the demo's slider (4, 6, 10, 12)
    python tools/demo_run.py camps      # campgrounds mapped in OpenStreetMap, to check the results against
Then: python tools/freeze_demo.py
"""
import json
import os
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from dispersed import land, osmlocal, pipeline, region  # noqa: E402
from dispersed.config import data_dir, for_res  # noqa: E402

COUNTY, OUT = "San Luis Obispo, CA", ROOT / "out_slo"
PBF = data_dir() / "osm" / "socal.osm.pbf"


def county():
    return region.county(COUNTY, data_dir() / "cache")


def config(**over):
    return for_res(1.0, bbox=tuple(round(v, 4) for v in county().bounds), out_dir=OUT, osm_pbf=PBF, **over)


def monument():
    """National monument land. Camping there follows each monument's own plan, so the demo reports it separately. On the Carrizo
    Plain, BLM allows dispersed car camping only in designated foothill areas, not on the valley floor (BLM recreation map and guide)."""
    pad = gpd.GeoDataFrame.from_features(land._download(config())["features"], crs=4326)
    parts = pad[(pad.Des_Tp == "NM") & pad.Mang_Name.isin(["BLM", "USFS"])].geometry.make_valid().explode()
    parts = parts[(parts.geom_type == "Polygon") & (parts.area > 1e-7)]  # the source has thousands of slivers (about 1,000 m2 and less)
    return parts.union_all()


def base():
    pipeline.tiles.write_mvt = lambda g, out, layer, **k: g.to_pickle(OUT / f"{layer}.pkl")  # freeze_demo.py cuts its own tiles
    pipeline.run(config(), boundary=county(), viewer=True)


def slope(limit: float):
    r = pipeline.run(config(max_slope_pct=limit), boundary=county(), viewer=False)
    d = OUT / f"s{limit:g}"
    d.mkdir(exist_ok=True)
    r["patches"].to_pickle(d / "patches.pkl")
    r["cells"].to_pickle(d / "cells.pkl")
    r["spots"].to_file(d / "spots.geojson", driver="GeoJSON")


def camps():
    os.environ["OSM_MAX_TMPFILE_SIZE"] = "2000"
    c, parts = county(), []
    for layer, where in (("points", "other_tags LIKE '%camp_site%'"), ("multipolygons", "tourism = 'camp_site'")):
        d = pyogrio.read_dataframe(str(PBF), layer=layer, bbox=c.bounds, where=where, use_arrow=False)
        kind = [r.get("tourism") or osmlocal.parse_tags(r.get("other_tags")).get("tourism") for r in d.to_dict("records")]
        parts.append(d[[k == "camp_site" for k in kind]][["name", "geometry"]])
    g = gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), crs=4326)
    g["geometry"] = g.geometry.representative_point()
    g[g.within(c)].to_file(OUT / "camps.geojson", driver="GeoJSON")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    a = sys.argv[1:]
    slope(float(a[1])) if a[:1] == ["slope"] else camps() if a == ["camps"] else base()
