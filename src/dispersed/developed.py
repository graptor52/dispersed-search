"""Developed / non-campable land from OpenStreetMap.

Ownership data says who owns land, not what is built on it: county parks, power plants, airports,
parking lots, town lots and ski areas can all sit on public land. OSM maps most of them nationally,
so this layer is subtracted from the flat-land search. Points and lines are buffered (cfg).
"""
import json

import geopandas as gpd
from shapely.geometry import LineString, Point, Polygon
import shapely

from . import cache
from .access import _post, fill_relation_geometry
from .water import _relation_polygon

# key -> values that mean "not a place to camp". Keep conservative: only clearly developed uses.
TAGS = {
    "leisure": "park|pitch|golf_course|sports_centre|stadium|playground|garden|marina|resort|swimming_pool",
    "landuse": "industrial|commercial|retail|residential|quarry|landfill|military|railway|construction|"
               "education|institutional|garages|cemetery|winter_sports|religious",
    "power": "plant|substation|generator",
    "man_made": "works|wastewater_plant|water_works|storage_tank",
    "aeroway": "aerodrome|apron|runway|taxiway|helipad",
    "tourism": "zoo|theme_park|resort|hotel|motel|guest_house|chalet|apartment",
    "amenity": "parking|school|hospital|fuel|place_of_worship|townhall|fire_station",
}


def _query(cfg) -> dict:
    p = cache.path(cfg.cache_dir, "osm_developed_v1", *cfg.bbox, ext="json")
    if p.exists():
        return json.loads(p.read_text())
    w, s, e, n = cfg.bbox
    xm, ym = (w + e) / 2, (s + n) / 2
    els = {}
    for (x0, y0, x1, y1) in [(w, s, xm, ym), (xm, s, e, ym), (w, ym, xm, n), (xm, ym, e, n)]:
        bb = f"({y0},{x0},{y1},{x1})"
        parts = "".join(f'nwr["{k}"~"^({v})$"]{bb};' for k, v in TAGS.items())
        for el in _post(f"[out:json][timeout:180];({parts});out geom tags;").get("elements", []):
            els[(el["type"], el["id"])] = el
    fill_relation_geometry(els)
    data = {"elements": list(els.values())}
    p.write_text(json.dumps(data))
    return data


def _kind(tags):
    return next((f"{k}={tags[k]}" for k in TAGS if k in tags), "other")


def fetch_developed(cfg) -> gpd.GeoDataFrame:
    """Developed-land features in EPSG:4326 (polygons, lines or points; buffer points/lines later)."""
    rows = []
    for el in _query(cfg).get("elements", []):
        tags = el.get("tags", {})
        geom = None
        if el["type"] == "node" and "lat" in el:
            geom = Point(el["lon"], el["lat"])
        elif el["type"] == "way" and len(el.get("geometry", [])) >= 2:
            pts = [(g["lon"], g["lat"]) for g in el["geometry"]]
            closed = len(pts) >= 4 and pts[0] == pts[-1]
            # runways/taxiways are mapped as centrelines even when they loop
            geom = shapely.make_valid(Polygon(pts)) if closed and tags.get("aeroway") not in ("runway", "taxiway") \
                else LineString(pts)
        elif el["type"] == "relation":
            geom = _relation_polygon(el)
        if geom is not None and not geom.is_empty:
            rows.append({"kind": _kind(tags), "name": tags.get("name"), "geometry": geom})
    return gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326") if rows else \
        gpd.GeoDataFrame({"kind": [], "name": []}, geometry=[], crs="EPSG:4326")


def to_mask_polygons(dev_utm: gpd.GeoDataFrame, point_line_buffer_m: float) -> gpd.GeoDataFrame:
    """Polygons stay as they are; points and lines get a buffer (they have no area in OSM)."""
    g = dev_utm.copy()
    small = ~g.geometry.geom_type.isin(["Polygon", "MultiPolygon"])
    g.loc[small, "geometry"] = g.geometry[small].buffer(point_line_buffer_m)
    return g
