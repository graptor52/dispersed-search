"""Roads, water and developed land from a downloaded OpenStreetMap extract (.osm.pbf), read with GDAL's OSM driver.

Public Overpass servers rate-limit and time out on county-sized queries. A regional extract (Geofabrik, ~0.7 GB for
Southern California) is one download, then reading it is local and repeatable. The three layers are cut to the run's
bbox once and cached as a GeoPackage.
"""
import os
import re
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import shapely
import shapely.geometry
from shapely.geometry import LineString

from . import cache

_KV = re.compile(r'"((?:[^"\\]|\\.)*)"=>"((?:[^"\\]|\\.)*)"')


def parse_tags(other_tags) -> dict:
    """GDAL's hstore string '"k"=>"v","k2"=>"v2"' -> dict."""
    if not isinstance(other_tags, str):
        return {}
    return {k: v for k, v in _KV.findall(other_tags)}


def _tags(row, cols):
    t = parse_tags(row.get("other_tags"))
    for c in cols:
        v = row.get(c)
        if isinstance(v, str) and v:
            t[c] = v
    return t


def _read(pbf, layer, bbox, where, columns=None):
    os.environ.setdefault("OSM_MAX_TMPFILE_SIZE", "2000")  # keep the node index in memory
    df = pyogrio.read_dataframe(str(pbf), layer=layer, bbox=tuple(bbox), where=where, use_arrow=False)
    return df


def extract(cfg, pbf) -> dict:
    """{'roads', 'water', 'streams', 'developed'} GeoDataFrames (EPSG:4326) for cfg.bbox; cached per bbox."""
    from . import access, developed, water
    p = cache.path(cfg.cache_dir, "osmlocal_v2", Path(pbf).stat().st_size, *cfg.bbox, ext="gpkg")
    if p.exists():
        return {k: gpd.read_file(p, layer=k) for k in ("roads", "water", "streams", "developed")}

    # --- roads, trails and streams: the 'lines' layer
    ln = _read(pbf, "lines", cfg.bbox, "highway IS NOT NULL OR waterway IS NOT NULL OR man_made IS NOT NULL OR other_tags LIKE '%aeroway%' OR "
                          "other_tags LIKE '%leisure%' OR other_tags LIKE '%amenity%' OR other_tags LIKE '%landuse%' OR "
                          "other_tags LIKE '%power%' OR other_tags LIKE '%tourism%'")
    roads, streams, dev = [], [], []
    dev_re = {k: re.compile(f"^({v})$") for k, v in developed.TAGS.items()}
    skip = {"steps", "corridor", "elevator", "proposed", "construction", "raceway"}
    for r in ln.to_dict("records"):
        t = _tags(r, ("highway", "waterway", "man_made", "name"))
        t["ref"] = r.get("ref") or t.get("ref")
        g = r["geometry"]
        if g is None or g.is_empty:
            continue
        hw = t.get("highway")
        if hw and hw not in skip:
            code, private = access.classify(t)
            if code:
                roads.append({"code": code, "private": private, "name": t.get("name"), "ref": t.get("ref"),
                              "highway": hw, "geometry": g})
        if t.get("waterway") in ("river", "stream", "canal"):
            streams.append({"name": t.get("name"), "kind": t["waterway"], "geometry": g})
        if not hw and not t.get("waterway"):
            for k, rx in dev_re.items():
                if k in t and rx.match(t[k]):
                    # small closed ways (tanks, pools) are mapped without an area tag: GDAL files them as lines
                    closed = g.geom_type == "LineString" and g.is_closed and len(g.coords) >= 4 \
                        and t.get("aeroway") not in ("runway", "taxiway")
                    dev.append({"kind": f"{k}={t[k]}", "name": t.get("name"),
                                "geometry": shapely.geometry.Polygon(g) if closed else g})
                    break
    del ln

    # --- area features: 'multipolygons' (closed ways with area tags and multipolygon relations)
    wh = " OR ".join(f"{k} IS NOT NULL" for k in ("natural", "landuse", "leisure", "aeroway", "amenity", "tourism",
                                                  "man_made", "military"))
    wh += " OR other_tags LIKE '%waterway%' OR other_tags LIKE '%power%'"
    mp = _read(pbf, "multipolygons", cfg.bbox, wh)
    water_rows = []
    for r in mp.to_dict("records"):
        t = _tags(r, ("natural", "landuse", "leisure", "aeroway", "amenity", "tourism", "man_made", "name"))
        g = r["geometry"]
        if g is None or g.is_empty:
            continue
        if t.get("natural") == "water" or t.get("landuse") == "reservoir" or t.get("waterway") == "riverbank":
            water_rows.append({"name": t.get("name"), "geometry": g})
            continue
        for k, rx in dev_re.items():
            if k in t and rx.match(t[k]):
                dev.append({"kind": f"{k}={t[k]}", "name": t.get("name"), "geometry": g})
                break
    del mp

    # --- point features (fuel stations, parking nodes, power plants...)
    pt = _read(pbf, "points", cfg.bbox, "man_made IS NOT NULL OR other_tags LIKE '%amenity%' OR other_tags LIKE '%tourism%' OR "
                                       "other_tags LIKE '%aeroway%' OR other_tags LIKE '%leisure%' OR other_tags LIKE '%power%'")
    for r in pt.to_dict("records"):
        t = _tags(r, ("man_made", "name"))
        for k, rx in dev_re.items():
            if k in t and rx.match(t[k]):
                dev.append({"kind": f"{k}={t[k]}", "name": t.get("name"), "geometry": r["geometry"]})
                break
    del pt

    def frame(rows, cols):
        if not rows:
            return gpd.GeoDataFrame({c: [] for c in cols}, geometry=[], crs="EPSG:4326")
        g = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")
        g["geometry"] = shapely.make_valid(g.geometry.values)
        return g
    out = {"roads": frame(roads, ["code", "private", "name", "ref", "highway"]),
           "water": frame(water_rows, ["name"]), "streams": frame(streams, ["name", "kind"]),
           "developed": frame(dev, ["kind", "name"])}
    tmp = p.with_suffix(".part.gpkg")
    tmp.unlink(missing_ok=True)
    for k, g in out.items():
        g.to_file(tmp, layer=k, driver="GPKG")
    tmp.rename(p)
    return out


def find_pbf(cfg):
    """The configured extract if it exists, else None (then the Overpass fallback is used)."""
    p = Path(cfg.osm_pbf) if cfg.osm_pbf else None
    return p if p and p.exists() else None
