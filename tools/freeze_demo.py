"""Turn the county run (tools/demo_run.py) into the demo's data: demo/public/snapshot/. The demo reads only that folder.

stats.json holds every number the tour quotes, measured here, so the text cannot drift from the data.
"""
import datetime
import json
import shutil
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
from demo_run import OUT as SRC, county, monument  # noqa: E402
from dispersed import tiles as mvt  # noqa: E402

DST = ROOT / "demo" / "public" / "snapshot"
UTM, NEAR_M, CAMP_M, MI2 = 32610, 91, 46, 2589988.11  # 300 ft, 150 ft
MILE = 1609.344
LIMITS, DEFAULT = (4, 6, 8, 10, 12), 8  # slope limits on the demo's slider; 8% is the tool's own


def write_json(name, obj):
    (DST / name).write_text(json.dumps(obj, separators=(",", ":")))


def write_geo(name, g, digits=5):
    g = g.to_crs(4326).copy()
    g["geometry"] = shapely.set_precision(shapely.make_valid(g.geometry.to_numpy()), 10.0 ** -digits)
    g[~g.geometry.is_empty].to_file(DST / name, driver="GeoJSON", COORDINATE_PRECISION=digits, WRITE_BBOX="NO")


def squares(cells, size=MILE):
    """One square per square mile (split by wilderness and monument). It records how much of the square is flat ground, so the map can shade it."""
    p, m2 = cells.geometry.centroid, cells.cell_m2.to_numpy()
    d = pd.DataFrame({"gx": p.x // size, "gy": p.y // size, "near": m2 * (cells.r <= NEAR_M), "w": cells.w, "n": cells.n, "m2": m2, "t": cells.t * m2, "a": cells.a * m2})
    g = d.groupby(["gx", "gy", "w", "n"], as_index=False).sum()
    x, y, pad = g.gx * size, g.gy * size, size * 0.04   # a small gap, so neighbours read as separate squares
    return gpd.GeoDataFrame({"t": (g.t / g.m2).round(1), "a": (g.a / g.m2).round(1), "r": np.where(g.near / g.m2 >= 0.5, 0, 999), "w": g.w, "n": g.n, "f": (g.m2 / size**2).round(3)},
                            geometry=shapely.box(x + pad, y + pad, x + size - pad, y + size - pad), crs=UTM)


def trim(sq, edge):
    """Cut the squares along the monument's drawn outline, so its color stops at the line. A few slivers that miss it are dropped."""
    g = np.where(sq.n == 1, shapely.intersection(sq.geometry.to_numpy(), edge), shapely.difference(sq.geometry.to_numpy(), edge))
    return sq.set_geometry(gpd.GeoSeries(np.where(shapely.is_empty(g) & (sq.n == 0), sq.geometry.to_numpy(), g), index=sq.index, crs=sq.crs))


def overlap(sites):
    """How many of the default top 100 stay in the top 100 at every weight from 0 to 1."""
    def top(w):
        s = w * sites.t + (1 - w) * sites.a
        return set(sites.assign(s=s.round(6)).sort_values(["s", "id"], ascending=[False, True]).id.head(100))
    ref = top(0.55)
    return [[round(w, 2), len(ref & top(round(w, 2)))] for w in np.arange(0, 1.001, 0.05)]


# Dots that OpenStreetMap has in the wrong place, checked by the owner against a second source. This only changes what the
# results are checked against, never the results.
MOVED = {"Buck Spring Campground": (-120.117476, 35.134842),   # Campendium
         "Hi Mountain Campground": (-120.413897, 35.260898)}   # Forest Service

NOT_CAMPS = [(-120.6436, 35.34534), (-120.30765, 35.34604)]   # TV tower road (turnouts, no campground) and an unnamed dot nobody can place


def campgrounds(land):
    """Campgrounds mapped on the public land; features within 250 m of each other count once."""
    c = gpd.read_file(SRC / "camps.geojson")
    c = c[[(round(p.x, 5), round(p.y, 5)) not in NOT_CAMPS for p in c.geometry]].reset_index(drop=True)
    c["geometry"] = [shapely.Point(MOVED[n]) if n in MOVED else g for n, g in zip(c.name, c.geometry)]
    c = c.to_crs(UTM)
    c = c[c.within(land)]
    blob = gpd.GeoSeries([c.geometry.buffer(125).union_all()], crs=UTM).explode(ignore_index=True)
    return c.groupby(gpd.sjoin(c, gpd.GeoDataFrame(geometry=blob)).index_right).first().set_crs(UTM)[["name", "geometry"]]


def random_points(land):
    rng = np.random.default_rng(1)
    x0, y0, x1, y1 = land.bounds
    x, y = rng.uniform(x0, x1, 200_000), rng.uniform(y0, y1, 200_000)
    shapely.prepare(land)
    keep = shapely.contains_xy(land, x, y)
    return shapely.points(x[keep], y[keep])


def close_to(points, patches, m=CAMP_M):
    tree, hit = shapely.STRtree(patches.geometry.to_numpy()), np.zeros(len(points), bool)
    hit[tree.query_nearest(points, max_distance=m, all_matches=False)[0]] = True
    return hit


def one_limit(limit, src, cu, nm, lu, camps, pts):
    """Freeze one slope limit into snapshot/s<limit>/ and return its numbers."""
    out = DST / f"s{limit}"
    (out / "tiles").mkdir(parents=True)
    names = {"terrain_score": "t", "access_score": "a", "dist_road_m": "r", "cell_terrain": "t", "cell_access": "a", "cell_dist_road_m": "r", "wild": "w"}
    cells = pd.read_pickle(src / "cells.pkl")[["id", "wild", "cell_terrain", "cell_access", "cell_dist_road_m", "cell_m2", "geometry"]].rename(columns=names).to_crs(UTM)
    patches = pd.read_pickle(src / "patches.pkl")[["id", "wild", "terrain_score", "access_score", "dist_road_m", "geometry"]].rename(columns=names).to_crs(UTM)
    shapely.prepare(cu)
    shapely.prepare(nm)
    pt = cells.geometry.representative_point()
    cells = cells[shapely.contains_xy(cu, pt.x, pt.y)]
    patches = patches[patches.id.isin(cells.id)]
    pt = patches.geometry.representative_point()
    patches = patches.assign(r=patches.r.fillna(99999).astype(int), n=shapely.contains_xy(nm, pt.x, pt.y).astype(int))  # n = 1: in a national monument
    cells = cells.assign(r=cells.r.fillna(99999).astype(int), n=cells.id.map(patches.drop_duplicates("id").set_index("id").n))
    write_geo(f"s{limit}/bins.geojson", trim(squares(cells), nm.intersection(cu).simplify(30)))
    everything, hits, luck = cells.cell_m2.sum(), close_to(camps.geometry.to_numpy(), patches), close_to(pts, patches)

    # From here on only ground outside the monument, which is what the demo ranks and draws up close.
    cells, patches = cells[cells.n == 0], patches[patches.n == 0]
    keep = ["id", "t", "a", "r", "w", "geometry"]
    mvt.write_mvt(patches[keep].to_crs(4326), out / "tiles", "patches", 11, 13)
    mvt.write_mvt(cells[keep].to_crs(4326), out / "tiles", "cells", 13, 14)
    g = gpd.read_file(src / "spots.geojson")
    g = g[g.id.isin(patches.id)].sort_values("id")
    s = pd.DataFrame({"id": g.id, "t": g.terrain_score, "a": g.access_score, "area": g.area_m2.astype(int), "slope": g.mean_slope_pct,
                      "r": g.dist_road_m, "w": g.wild, "lon": g.geometry.x.round(5), "lat": g.geometry.y.round(5)})
    write_json(f"s{limit}/sites.json", {"cols": list(s.columns), "rows": json.loads(s.to_json(orient="values"))})
    flat, ov = cells.cell_m2.sum(), overlap(s)
    share = lambda m: round(100 * cells[m].cell_m2.sum() / flat)  # noqa: E731
    return {"limit": limit, "flat_mi2": round(everything / MI2), "flat_pct": round(100 * everything / lu.area, 1), "nm_pct": round(100 * (1 - flat / everything)),
            "left_mi2": round(flat / MI2, 1), "left_pct": round(100 * flat / lu.area, 1), "sites": len(s),
            "near_pct": share(cells.r <= NEAR_M), "wild_flat_pct": share(cells.w == 1),
            "by_road": [["Under 300 ft", share(cells.r <= NEAR_M)], ["300 ft to 1/4 mile", share((cells.r > NEAR_M) & (cells.r <= 402))],
                        ["1/4 to 1 mile", share((cells.r > 402) & (cells.r <= 1609))], ["Over a mile", share(cells.r > 1609)]],
            "overlap": ov, "top_30": dict(ov)[0.3], "top_80": dict(ov)[0.8], "camps_hit": int(hits.sum()), "random_pct": round(100 * luck.mean()),
            "_flat": flat, "_hits": hits.astype(int)}


def main():
    area = county()
    cu = gpd.GeoSeries([area], crs=4326).to_crs(UTM).iloc[0]
    nm = gpd.GeoSeries([monument()], crs=4326).to_crs(UTM).iloc[0]
    land = gpd.read_file(SRC / "land.geojson").to_crs(UTM)
    land["geometry"] = land.geometry.make_valid().intersection(cu)
    land = land[~land.geometry.is_empty]
    land["w"] = (land.designation.fillna("") != "").astype(int)
    lu = land.geometry.union_all()

    if DST.exists():
        shutil.rmtree(DST)
    (DST / "tiles").mkdir(parents=True)
    roads = gpd.read_file(SRC / "roads.geojson")
    mvt.write_mvt(roads[["code", "geometry"]].clip(gpd.GeoSeries([lu.buffer(1000)], crs=UTM).to_crs(4326).iloc[0]), DST / "tiles", "roads", 9, 13)
    write_geo("county.geojson", gpd.GeoDataFrame(geometry=[cu.boundary.simplify(50)], crs=UTM))
    write_geo("monument.geojson", gpd.GeoDataFrame(geometry=[nm.intersection(cu).simplify(30)], crs=UTM))
    write_geo("land.geojson", land.assign(geometry=land.geometry.simplify(20))[["w", "geometry"]])

    camps, pts = campgrounds(lu), random_points(lu)
    by = {n: one_limit(n, SRC if n == DEFAULT else SRC / f"s{n}", cu, nm, lu, camps, pts) for n in LIMITS}
    for n in LIMITS:
        camps[f"h{n}"] = by[n].pop("_hits")
    write_geo("camps.geojson", camps)
    flat = {n: by[n].pop("_flat") for n in LIMITS}
    st = {"land_mi2": round(lu.area / MI2), "camps": len(camps), "default": DEFAULT,
          "wild_land_pct": round(100 * land[land.w == 1].geometry.union_all().difference(nm).area / lu.difference(nm).area),
          "slope6_loss": round(100 * (1 - flat[6] / flat[DEFAULT])), "slope10_gain": round(100 * (flat[10] / flat[DEFAULT] - 1)), "by": by}
    write_json("stats.json", st)
    write_json("meta.json", {"bbox": [round(v, 4) for v in area.bounds], "snapshot": datetime.date.today().isoformat(),
                             "build": datetime.datetime.now().strftime("%Y%m%d%H%M")})  # new address for browsers that keep the old files
    files = [f for f in DST.rglob("*") if f.is_file()]
    for n in LIMITS:
        print({k: v for k, v in by[n].items() if k not in ("overlap", "by_road")})
    print({k: v for k, v in st.items() if k != "by"}, f"{len(files)} files, {sum(f.stat().st_size for f in files) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
