"""Freeze a finished pipeline run into the static demo: demo/public/snapshot/.

    python tools/freeze_demo.py [out_dir]        # default: out

The demo never runs the pipeline. It reads this folder only: vector tiles (copied as is), small GeoJSON
overlays (coordinates rounded to 5 dp, unused properties dropped) and meta.json (with a snapshot stamp).
"""
import datetime
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "out")
DST = ROOT / "demo" / "public" / "snapshot"

BIN_KEYS = [f"{t}{th}" for t in "cta" for th in (0, 40, 50, 60, 70, 80, 90)]
KEEP = {  # GeoJSON overlay -> properties the demo reads
    "spots": ["id", "rank", "score", "score_best", "terrain_score", "access_score", "area_m2", "canopy_pct",
              "heat_weight", "elev_m", "acc_near_pct", "acc_far_pct", "max_dist_road_m", "mean_slope_pct",
              "dist_road_m", "road_class"],
    "roads": ["code", "name"],
    "land": ["owner"],
    "inholdings": [],
    "developed": [],
    "mvum": ["label", "kind"],
    "bins": BIN_KEYS,
}


def rnd(c):
    return round(c, 5) if isinstance(c, float) else [rnd(x) for x in c]


def slim(name, keep):
    d = json.loads((SRC / f"{name}.geojson").read_text())
    out = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {k: f["properties"].get(k) for k in keep},
         "geometry": {**f["geometry"], "coordinates": rnd(f["geometry"]["coordinates"])}} for f in d["features"]]}
    (DST / f"{name}.geojson").write_text(json.dumps(out, separators=(",", ":")))
    return len(out["features"])


def main():
    if DST.exists():
        shutil.rmtree(DST)
    DST.mkdir(parents=True)
    shutil.copytree(SRC / "tiles", DST / "tiles")
    counts = {n: slim(n, k) for n, k in KEEP.items()}
    meta = json.loads((SRC / "meta.json").read_text())
    meta = {k: meta[k] for k in ("bbox", "n_spots", "n_cells", "score_min", "score_max", "score_p60", "terrain_p60")}
    meta["snapshot"] = datetime.date.today().isoformat()
    meta["dem"] = "USGS 3DEP 1 m lidar-derived DEM"
    (DST / "meta.json").write_text(json.dumps(meta, indent=1))
    size = sum(p.stat().st_size for p in DST.rglob("*") if p.is_file())
    print(f"froze {SRC.name} -> {DST.relative_to(ROOT)}: {counts}, {size/1e6:.1f} MB")


if __name__ == "__main__":
    main()
