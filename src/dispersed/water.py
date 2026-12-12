"""Water bodies and streams from OpenStreetMap.

Lake/reservoir surfaces are perfectly flat in a DEM, so they must be masked out
of the flat-patch search. No setback is applied: the viewer shows water and each
spot reports its distance to water, and the camper uses judgement.
"""
import json

import geopandas as gpd
import shapely
import numpy as np
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union

from . import cache
from .access import _post, fill_relation_geometry

AREA_FILTERS = ['["natural"="water"]', '["landuse"="reservoir"]', '["waterway"="riverbank"]']
STREAM_RE = "^(river|stream|canal)$"


def _query(cfg, region=None) -> dict:
    from . import osm
    p = cache.path(cfg.cache_dir, "osm_water_v2", *cfg.bbox, osm.region_key(region), ext="json")
    if p.exists():
        return json.loads(p.read_text())

    def q(w, s, e, n):
        bb = f"({s},{w},{n},{e})"
        parts = "".join(f"way{f}{bb};relation{f}{bb};" for f in AREA_FILTERS)
        return f'[out:json][timeout:180];({parts}way["waterway"~"{STREAM_RE}"]{bb};);out geom tags;'
    els = osm.fetch_tiled(cfg, "water", q, region)
    fill_relation_geometry(els)
    data = {"elements": list(els.values())}
    p.write_text(json.dumps(data))
    return data


def _ring(geom):
    return [(g["lon"], g["lat"]) for g in geom]


def _relation_polygon(el):
    outer, inner = [], []
    for m in el.get("members", []):
        if m.get("type") == "way" and m.get("geometry") and len(m["geometry"]) > 1:
            (inner if m.get("role") == "inner" else outer).append(LineString(_ring(m["geometry"])))
    if not outer:
        return None
    shell = unary_union(list(polygonize(unary_union(outer))))
    if inner:
        shell = shell.difference(unary_union(list(polygonize(unary_union(inner)))))
    return None if shell.is_empty else shell


def fetch_water(cfg, region=None):
    from . import osmlocal
    if (pbf := osmlocal.find_pbf(cfg)):
        d = osmlocal.extract(cfg, pbf)
        return (d["water"], d["streams"])
    """Return (water_polygons, streams) GeoDataFrames in EPSG:4326."""
    polys, lines = [], []
    for el in _query(cfg).get("elements", []):
        tags = el.get("tags", {})
        name = tags.get("name")
        if el["type"] == "way" and el.get("geometry"):
            pts = _ring(el["geometry"])
            if tags.get("waterway") in ("river", "stream", "canal"):
                if len(pts) > 1:
                    lines.append({"name": name, "kind": tags["waterway"], "geometry": LineString(pts)})
            elif len(pts) >= 4 and pts[0] == pts[-1]:
                polys.append({"name": name, "geometry": shapely.make_valid(Polygon(pts))})
        elif el["type"] == "relation":
            g = _relation_polygon(el)
            if g is not None:
                polys.append({"name": name, "geometry": g})
    return (gpd.GeoDataFrame(polys, geometry="geometry", crs="EPSG:4326"),
            gpd.GeoDataFrame(lines, geometry="geometry", crs="EPSG:4326"))


def water_raster(water_utm, streams_utm, shape, transform) -> tuple:
    """(water_body_mask, any_water_mask). Streams are only used for distance, not masking."""
    from rasterio.features import rasterize
    body = np.zeros(shape, dtype="uint8")
    if len(water_utm):
        rasterize(((g, 1) for g in water_utm.geometry), out=body, transform=transform, all_touched=True)
    anyw = body.copy()
    if len(streams_utm):
        rasterize(((g, 1) for g in streams_utm.geometry), out=anyw, transform=transform, all_touched=True)
    return body.astype(bool), anyw.astype(bool)
