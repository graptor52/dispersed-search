"""Trace the demo's example drive along real roads, with its search distances, into demo/public/route.json.
Usage: python tools/demo_route.py   (needs out_slo/roads.geojson from tools/demo_run.py)"""
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

ROOT = Path(__file__).resolve().parents[1]
# Highway 58 by Fernandez, Red Hill, McGinnis Creek and Black Mountain roads to Parkhill Road (lat, lon).
STOPS = [(35.4551827, -120.3914204), (35.4350641, -120.3696619), (35.410567, -120.313415), (35.405115, -120.3070907),
         (35.3860268, -120.2898029), (35.3757968, -120.2889834), (35.3676299, -120.3269336), (35.3443561, -120.3548335)]
BUFFERS = [0.25, 0.5, 1, 2, 3]   # miles
BOX = (-120.45, 35.29, -120.22, 35.49)
MILE = 1609.344


def main():
    r = gpd.read_file(ROOT / "out_slo" / "roads.geojson", bbox=BOX).to_crs(32610)
    r = r[~r.highway.isin(["path", "footway", "cycleway", "bridleway", "steps"])]   # a drive
    lines = shapely.get_parts(shapely.node(shapely.multilinestrings(shapely.get_parts(r.geometry.to_numpy()))))
    # Every point along every road is a node, at most 20 m apart, so a stop can fall anywhere on a road.
    c, i = shapely.get_coordinates(shapely.segmentize(lines, 20), return_index=True)
    nodes, k = np.unique(c.round(1), axis=0, return_inverse=True)
    k = k.ravel()
    a, b = k[:-1][i[1:] == i[:-1]], k[1:][i[1:] == i[:-1]]
    cost = np.hypot(*(nodes[a] - nodes[b]).T) + 0.01
    g = coo_matrix((np.r_[cost, cost], (np.r_[a, b], np.r_[b, a])), shape=(len(nodes),) * 2).tocsr()
    stops = np.array([(p.x, p.y) for p in gpd.GeoSeries.from_xy([s[1] for s in STOPS], [s[0] for s in STOPS], crs=4326).to_crs(32610)])
    gap = [np.hypot(*(nodes - s).T) for s in stops]
    at = [int(d.argmin()) for d in gap]
    path = [at[0]]
    for p, q in zip(at, at[1:]):
        _, prev = dijkstra(g, indices=p, return_predecessors=True)
        leg = [q]
        while leg[-1] != p:
            assert prev[leg[-1]] >= 0, "the roads do not connect"
            leg.append(int(prev[leg[-1]]))
        path += leg[::-1][1:]
    line = shapely.LineString(nodes[path]).simplify(8)
    out = gpd.GeoSeries([line] + [line.buffer(m * MILE).simplify(25) for m in BUFFERS], crs=32610).to_crs(4326)
    shapes = shapely.set_precision(out.to_numpy(), 1e-5)
    rows = [("line", round(line.length / MILE, 1), shapes[0])] + [("edge", m, s) for m, s in zip(BUFFERS, shapes[1:])]
    rows += [("outside", m, shapely.box(-130, 25, -110, 45).difference(s)) for m, s in zip(BUFFERS, shapes[1:])]
    d = gpd.GeoDataFrame(rows, columns=["kind", "mi", "geometry"], crs=4326)
    (ROOT / "demo" / "public" / "route.json").write_text(d.to_json(drop_id=True).replace(", ", ",").replace(": ", ":"))
    print(rows[0][1], "miles; stops off the road by (m):", [round(float(x.min())) for x in gap])
    u = r.assign(on=[x.intersection(line.buffer(12)).length / MILE for x in r.geometry])
    print(u[u.on > 0.1][["name", "highway", "private", "on"]].round(1).to_string())


if __name__ == "__main__":
    main()
