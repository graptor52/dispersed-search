"""Trace the demo's example drive along real roads, with its search corridors, into demo/public/route.json.
Usage: python tools/demo_route.py   (needs out_slo/roads.geojson from tools/demo_run.py)"""
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
import shapely.ops
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

ROOT = Path(__file__).resolve().parents[1]
# Highway 58 at Fernandez Road, then Red Hill Road, McGinnis Creek and Black Mountain Road to Parkhill Road.
NAMED = r"Fernandez Road|Red Hill Road|Mc Ginnis Creek Road|Black Mountain Road"
LEGS = [("CA 58", "Fernandez Road"), ("Fernandez Road", "Red Hill Road"), ("Red Hill Road", "Mc Ginnis Creek Road"), ("Mc Ginnis Creek Road", "Black Mountain Road"), ("Black Mountain Road", "Parkhill Road")]
BUFFERS = [0.25, 0.5, 1, 2, 3]   # miles
BOX = (-120.45, 35.29, -120.22, 35.49)


def main():
    r = gpd.read_file(ROOT / "out_slo" / "roads.geojson", bbox=BOX).to_crs(32610)
    r = r[~r.highway.isin(["path", "footway", "cycleway", "bridleway", "steps"])]   # a drive
    r["label"] = r.name.fillna("").where(r.name.notna(), "")
    r.loc[r.ref.fillna("").str.contains(r"\b58\b"), "label"] = "CA 58"
    pick = lambda n: r[r.label.str.contains(n, regex=False)].geometry.union_all()  # noqa: E731
    # Where two roads meet, or the closest they come to each other.
    stops = [shapely.ops.nearest_points(pick(a), pick(b))[0] for a, b in LEGS]
    named = r[r.label.str.contains(NAMED) | (r.label == "CA 58")].geometry.union_all().buffer(3)
    lines = shapely.get_parts(shapely.node(shapely.multilinestrings(shapely.get_parts(r.geometry.explode().to_numpy()))))
    xy = np.array([[*l.coords[0], *l.coords[-1]] for l in lines]).round(1)
    nodes, idx = np.unique(xy.reshape(-1, 2), axis=0, return_inverse=True)
    idx = idx.reshape(-1, 2)
    cost = shapely.length(lines) * np.where(shapely.within(lines, named), 1, 4)  # prefer the named roads over anything else
    g = coo_matrix((np.r_[cost, cost], (np.r_[idx[:, 0], idx[:, 1]], np.r_[idx[:, 1], idx[:, 0]])), shape=(len(nodes),) * 2).tocsr()
    at = [int(np.hypot(*(nodes - [p.x, p.y]).T).argmin()) for p in stops]
    edge = {(a, b): i for i, (a, b) in enumerate(idx)} | {(b, a): i for i, (a, b) in enumerate(idx)}
    path = []
    for a, b in zip(at, at[1:]):
        _, prev = dijkstra(g, indices=a, return_predecessors=True)
        leg, n = [], b
        while n != a:
            p = prev[n]
            assert p >= 0, "the roads do not connect"
            c = list(lines[edge[(p, n)]].coords)
            leg.append(c if tuple(np.round(c[0], 1)) == tuple(nodes[p]) else c[::-1])
            n = p
        path += [q for c in reversed(leg) for q in c]
    line = shapely.simplify(shapely.LineString(path), 8)
    off = [n for n in r[r.geometry.distance(line) < 1].label.unique() if n]
    out = gpd.GeoSeries([line] + [line.buffer(m * 1609.344).simplify(25) for m in BUFFERS], crs=32610).to_crs(4326)
    outside = [shapely.box(-130, 25, -110, 45).difference(shapely.set_precision(b, 1e-5)) for b in out[1:]]
    fc = [{"kind": "line", "mi": round(line.length / 1609.344, 1), "geometry": out[0]}]
    fc += [{"kind": "edge", "mi": m, "geometry": b} for m, b in zip(BUFFERS, out[1:])] + [{"kind": "outside", "mi": m, "geometry": o} for m, o in zip(BUFFERS, outside)]
    d = gpd.GeoDataFrame(fc, crs=4326)
    d["geometry"] = shapely.set_precision(d.geometry.to_numpy(), 1e-5)
    (ROOT / "demo" / "public" / "route.json").write_text(d.to_json(drop_id=True).replace(", ", ",").replace(": ", ":"))
    print("miles", fc[0]["mi"], "points", len(line.coords), "stops", [tuple(round(v, 4) for v in p.coords[0]) for p in gpd.GeoSeries(stops, crs=32610).to_crs(4326)])
    print("roads along it:", off)


if __name__ == "__main__":
    main()
