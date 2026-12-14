"""Builds examples/ (traces, boundaries, settings) from local data: the Geofabrik extract in data/osm and the cached PAD-US
download for San Luis Obispo County. A developer tool: the committed files are the examples, this shows where they came from.

    python tools/make_examples.py
"""
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape

import geopandas as gpd
import pyogrio
from shapely.geometry import LineString, MultiLineString, Point, box, mapping
from shapely.ops import linemerge, unary_union

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples"
PBF = ROOT / "data/osm/socal.osm.pbf"
BBOX = (-121.0, 34.9, -119.9, 35.7)


def gpx(path: Path, name: str, lines, extra=""):
    segs = "".join("<trkseg>" + "".join(f'<trkpt lat="{y:.6f}" lon="{x:.6f}"/>' for x, y in l.coords) + "</trkseg>" for l in lines)
    path.write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="dispersed examples" xmlns="http://www.topografix.com/GPX/1/1">'
                    f"<metadata><name>{escape(name)}</name></metadata>{extra}<trk><name>{escape(name)}</name>{segs}</trk></gpx>\n")


def geojson(path: Path, name: str, geom, **props):
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": name, **props}, "geometry": mapping(geom)}]}))


def lines_named(df, name, exact=True):
    d = df[df["name"].str.lower() == name.lower()] if exact else df[df["name"].str.contains(name, case=False, na=False)]
    g = linemerge(list(d.geometry))
    return list(g.geoms) if isinstance(g, MultiLineString) else [g]


def main():
    df = pyogrio.read_dataframe(PBF, layer="lines", bbox=BBOX, where="name IS NOT NULL AND highway IN ('path','footway','bridleway','track','unclassified','residential','tertiary','service')")
    df = df.set_crs(4326) if df.crs is None else df
    ex = lambda p: p.relative_to(OUT)  # noqa: E731

    # ---- traces: roads, trails, in and out of wilderness ------------------------------------------------------------
    traces = {
        "tv_tower_road": ("TV Tower Road", "TV Tower Road"), "old_sierra_madre_road": ("Old Sierra Madre Road", "Old Sierra Madre Road"),
        "soda_lake_road_carrizo": ("Soda Lake Road", "Soda Lake Road"), "trout_creek_trail_garcia_wilderness": ("Trout Creek Trail", "Trout Creek Trail"),
        "garcia_ridge_trail_garcia_wilderness": ("Garcia Ridge Trail", "Garcia Ridge Trail"), "american_canyon_machesna_wilderness": ("American Canyon", "American Canyon"),
        "hi_mountain_trail_santa_lucia_wilderness": ("Hi Mountain Trail", "Hi Mountain Trail"), "burrito_creek_road_santa_lucia_wilderness": ("Burrito Creek Road", "Burrito Creek Road"),
        "horse_canyon_la_brea_trail": ("Horse Canyon - La Brea Trail", "Horse Canyon - La Brea Trail"), "blinn_trail": ("Blinn Trail", "Blinn Trail"),
    }
    made = {}
    for key, (osm, title) in traces.items():
        ls = lines_named(df, osm)
        gpx(OUT / "traces" / f"{key}.gpx", title, ls)
        made[key] = unary_union(ls)
        print(key, round(gpd.GeoSeries([made[key]], crs=4326).to_crs(32610).length.iloc[0] / 1000, 1), "km")
    # Hi Mountain Road (Forest Service 30S11) from the MVUM download, since OSM names that road differently
    for f in (ROOT / "data/cache").glob("mvum_*.json"):
        for ft in json.loads(f.read_text()):
            if ft["properties"].get("id") == "30S11":
                from shapely.geometry import shape
                g = shape(ft["geometry"])
                gpx(OUT / "traces/hi_mountain_road_30S11.gpx", "Hi Mountain Road (30S11)", list(g.geoms) if g.geom_type == "MultiLineString" else [g])
                made["hi_mountain_road_30S11"] = g
                break
        if "hi_mountain_road_30S11" in made:
            break
    # a road that turns into a trail, with a waypoint and a planned route element too (GPX variety)
    combo = lines_named(df, "Hi Mountain Lookout Road") + lines_named(df, "Hi Mountain Trail")
    x0, y0 = combo[0].coords[0]
    gpx(OUT / "traces/road_then_trail_with_waypoints.gpx", "Road then trail (two tracks, waypoints and a route)", combo,
        extra=f'<wpt lat="{y0:.6f}" lon="{x0:.6f}"><name>Start</name></wpt>'
              f'<rte><name>planned route</name>' + "".join(f'<rtept lat="{y:.6f}" lon="{x:.6f}"/>' for x, y in combo[0].coords[::10]) + "</rte>")
    # inputs that should fail with a plain message
    (OUT / "traces/BAD_waypoints_only.gpx").write_text('<?xml version="1.0"?><gpx version="1.1" creator="x" xmlns="http://www.topografix.com/GPX/1/1">'
                                                       '<wpt lat="35.30" lon="-120.40"><name>trailhead</name></wpt><wpt lat="35.31" lon="-120.41"><name>camp</name></wpt></gpx>\n')

    # ---- boundaries: wilderness, other public land, edge cases ---------------------------------------------------------
    pad = gpd.read_file(next((ROOT / "data/cache").glob("padus_3028c2eb031690c6.geojson")))
    wild = {"machesna_mountain_wilderness": "Machesna", "santa_lucia_wilderness": "Santa Lucia Wilderness", "garcia_wilderness": "Garcia Wilderness",
            "silver_peak_wilderness": "Silver Peak", "caliente_mountain_wilderness_study_area": "Caliente Mountain"}
    polys = {}
    for key, prefix in wild.items():
        g = unary_union(list(pad[pad.Des_Tp.isin(["WA", "WSA"]) & pad.Unit_Nm.str.startswith(prefix)].geometry)).simplify(0.0002)
        polys[key] = g
        geojson(OUT / "boundaries" / f"{key}.geojson", key.replace("_", " ").title(), g, kind="wilderness")
        print(key, round(gpd.GeoSeries([g], crs=4326).to_crs(32610).area.iloc[0] / 1e6), "km2")

    def around(pt, km):
        d = km / 111.0
        return box(pt[0] - d / 0.82, pt[1] - d, pt[0] + d / 0.82, pt[1] + d)  # ~ square at 35 N
    road = made["hi_mountain_road_30S11"]
    mid = road.interpolate(0.5, normalized=True)
    boxes = {
        "small_box_hi_mountain_4km": around((mid.x, mid.y), 2.0),
        "mixed_machesna_wilderness_edge_6km": around(tuple(polys["machesna_mountain_wilderness"].exterior.coords[0]) if polys["machesna_mountain_wilderness"].geom_type == "Polygon" else tuple(list(polys["machesna_mountain_wilderness"].geoms)[0].exterior.coords[0]), 3.0),
        "blm_carrizo_soda_lake_8km": around(tuple(made["soda_lake_road_carrizo"].interpolate(0.5, normalized=True).coords[0]), 4.0),
    }
    for key, g in boxes.items():
        geojson(OUT / "boundaries" / f"{key}.geojson", key.replace("_", " "), g, kind="area")
    geojson(OUT / "boundaries/two_separate_areas.geojson", "Two separate areas (a multipolygon)", unary_union([boxes["small_box_hi_mountain_4km"], around(polys["garcia_wilderness"].representative_point().coords[0], 2.0)]))
    # edge cases that should give a plain message, not a crash
    geojson(OUT / "boundaries/BAD_no_public_land_montana_de_oro.geojson", "Coast with no Forest Service or BLM land", box(-120.90, 35.22, -120.85, 35.27))
    geojson(OUT / "boundaries/BAD_outside_the_us_baja.geojson", "Outside the United States", box(-115.60, 30.40, -115.50, 30.50))
    geojson(OUT / "boundaries/BAD_open_ocean.geojson", "Open ocean", box(-121.60, 35.00, -121.40, 35.20))
    (OUT / "boundaries/BAD_points_only.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": mapping(Point(-120.4, 35.3))}]}))

    # ---- areas to rule out (fire closures, private land) ----------------------------------------------------------------
    centre = (mid.x, mid.y)
    geojson(OUT / "boundaries/exclude_fire_closure_circle_2km_hi_mountain.geojson", "Pretend fire closure", Point(centre).buffer(0.018))
    geojson(OUT / "boundaries/exclude_private_parcel_strip.geojson", "Pretend private parcel", box(centre[0] - 0.03, centre[1] - 0.004, centre[0] + 0.03, centre[1] + 0.004))
    print("done")


if __name__ == "__main__":
    main()
