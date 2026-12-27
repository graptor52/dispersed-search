"""Legal-land layer from PAD-US (USGS Protected Areas Database)."""
import json
import os
import threading
import time

import geopandas as gpd
import numpy as np
import requests
import shapely
from shapely.geometry import shape
from shapely.ops import unary_union

from . import cache

PADUS_URL = ("https://services.arcgis.com/v01gqwM5QqNysAAi/arcgis/rest/services/"
             "Manager_Name/FeatureServer/0/query")
SMA_URL = ("https://gis.blm.gov/arcgis/rest/services/lands/BLM_Natl_SMA_LimitedScale/"
           "MapServer/1/query")
FIELDS = "Mang_Name,Des_Tp,Unit_Nm,Loc_Nm,Pub_Access,GAP_Sts,FeatClass,Own_Type"
# PAD-US designations that usually come with their own camping rules: national monuments, conservation and recreation areas, areas
# of critical environmental concern, research natural areas, other special areas. For a label only, never scoring or filtering.
SPECIAL = ("NM", "NCA", "NRA", "ACEC", "RNA", "SDA", "NSBV")
OWNER_CODE = {"USFS": 1, "BLM": 2}


def _download(cfg) -> dict:
    p = cache.path(cfg.cache_dir, "padus", *cfg.bbox, ext="geojson")
    if p.exists():
        return json.loads(p.read_text())
    w, s, e, n = cfg.bbox
    env = {"xmin": w, "ymin": s, "xmax": e, "ymax": n, "spatialReference": {"wkid": 4326}}
    feats, offset = [], 0
    while True:
        r = requests.get(PADUS_URL, params={
            "where": "1=1", "geometry": json.dumps(env), "geometryType": "esriGeometryEnvelope",
            "spatialRel": "esriSpatialRelIntersects", "outFields": FIELDS, "outSR": 4326,
            "maxAllowableOffset": 0.00003, "resultOffset": offset, "f": "geojson"}, timeout=120)
        r.raise_for_status()
        page = r.json()
        if "error" in page:
            raise RuntimeError(f"PAD-US error: {page['error']}")
        feats += page["features"]
        if not page.get("exceededTransferLimit") and not page.get("properties", {}).get("exceededTransferLimit"):
            break
        offset += len(page["features"])
        if not page["features"]:
            break
    out = {"type": "FeatureCollection", "features": feats}
    p.write_text(json.dumps(out))
    return out


def _download_sma(cfg) -> dict:
    """BLM Surface Management Agency: who owns the surface (USFS, BLM, ..., UND = non-federal).

    PAD-US's USFS/BLM "fee" polygons are administrative boundaries that include private
    inholdings, so SMA is used to carve those out. Geometry is simplified (~5 m) because
    unsimplified responses are huge and the service errors out.
    """
    p = cache.path(cfg.cache_dir, "sma", *cfg.bbox, ext="geojson")
    if p.exists():
        return json.loads(p.read_text())
    w, s, e, n = cfg.bbox
    env = {"xmin": w, "ymin": s, "xmax": e, "ymax": n, "spatialReference": {"wkid": 4326}}
    last = None
    for attempt in range(4):
        r = requests.get(SMA_URL, params={
            "where": "1=1", "geometry": json.dumps(env), "geometryType": "esriGeometryEnvelope",
            "spatialRel": "esriSpatialRelIntersects", "outFields": "ADMIN_AGENCY_CODE,ADMIN_UNIT_NAME",
            "outSR": 4326, "maxAllowableOffset": 0.00005, "f": "geojson"}, timeout=180)
        last = r
        if r.ok and r.headers.get("content-type", "").startswith(("application/json", "application/geo+json")):
            data = r.json()
            if "features" in data:
                if data["features"]:  # an empty answer is not cached: it is more often a service hiccup than a truly empty area
                    p.write_text(json.dumps(data))
                return data
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"SMA download failed: HTTP {last.status_code} {last.text[:200]}")


def build_legal(pad: gpd.GeoDataFrame, sma: gpd.GeoDataFrame, cfg):
    """Pure combine step. Returns (legal, inholdings), both EPSG:4326.

    legal: PAD-US open USFS/BLM land plus designated wilderness (labelled in `designation`), restricted to
    surface actually owned by that same agency per SMA (drops private/other inholdings).
    inholdings: SMA polygons that are not USFS/BLM (private, state, etc.), for display.
    """
    pad = pad.copy()
    # make_valid, not buffer(0): buffer(0) silently drops invalid parts (it erased the
    # statewide non-federal polygon, which has degenerate components).
    pad["geometry"] = shapely.make_valid(pad.geometry.to_numpy())
    sma = sma.assign(geometry=shapely.make_valid(sma.geometry.to_numpy()))
    wild_types = dict(cfg.wilderness_designations)
    excluded = pad[pad["Des_Tp"].isin(cfg.excluded_designations)]
    cut = unary_union(excluded.geometry) if len(excluded) else None
    cand = pad[pad["Mang_Name"].isin(cfg.legal_managers)
               & (pad["Pub_Access"].isin(cfg.legal_pub_access) | pad["Des_Tp"].isin(wild_types))
               & ~pad["Des_Tp"].isin(cfg.excluded_designations)]
    rows = []
    for owner, grp in cand.groupby("Mang_Name"):
        geom = unary_union(grp.geometry)
        agency = sma[sma["ADMIN_AGENCY_CODE"] == owner]
        geom = geom.intersection(unary_union(agency.geometry)) if len(agency) else geom.difference(geom)
        if cut is not None:
            geom = geom.difference(cut)
        # split into disjoint rows: designated wilderness (labelled) and everything else
        for des, label in wild_types.items():
            w = grp[grp["Des_Tp"] == des]
            if len(w):
                wg = geom.intersection(unary_union(w.geometry))
                if not wg.is_empty:
                    rows.append({"owner": owner, "designation": label, "geometry": wg})
                    geom = geom.difference(wg)
        if not geom.is_empty:
            rows.append({"owner": owner, "designation": "", "geometry": geom})
    legal = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326") if rows else \
        gpd.GeoDataFrame({"owner": [], "designation": []}, geometry=[], crs="EPSG:4326")
    other = sma[~sma["ADMIN_AGENCY_CODE"].isin(cfg.legal_managers)]
    inh = gpd.GeoDataFrame({"agency": other["ADMIN_AGENCY_CODE"].to_numpy()},
                           geometry=other.geometry.to_numpy(), crs="EPSG:4326")
    return legal, inh


def fetch_legal_land(cfg):
    """Download PAD-US + SMA and combine. Returns (legal, inholdings)."""
    fc, sma_fc = _download(cfg), _download_sma(cfg)
    if not fc["features"]:
        empty = gpd.GeoDataFrame({"owner": [], "geometry": []}, geometry="geometry", crs="EPSG:4326")
        return empty, gpd.GeoDataFrame({"agency": [], "geometry": []}, geometry="geometry", crs="EPSG:4326")
    if not sma_fc["features"]:
        if not any(f["properties"].get("Mang_Name") in ("USFS", "BLM") for f in fc["features"]):
            # nothing here is Forest Service or BLM land (open water, a protected marine area...): an honest empty answer
            return (gpd.GeoDataFrame({"owner": [], "designation": [], "geometry": []}, geometry="geometry", crs="EPSG:4326"),
                    gpd.GeoDataFrame({"agency": [], "geometry": []}, geometry="geometry", crs="EPSG:4326"))
        raise SystemExit("The BLM land-ownership service returned nothing for this area (it does this when it is overloaded). "
                         "Run the same command again in a few minutes.")
    # Repairing national-forest outlines takes about 10 s, so the answer is kept until the downloads or the land rules change.
    src = [cache.path(cfg.cache_dir, n, *cfg.bbox, ext="geojson") for n in ("padus", "sma")]
    rules = [sorted(cfg.legal_managers), sorted(cfg.legal_pub_access), sorted(cfg.excluded_designations), sorted(dict(cfg.wilderness_designations).items())]
    kept = cache.path(cfg.cache_dir, "legal", *cfg.bbox, *map(str, rules), *(f.stat().st_mtime_ns for f in src if f.exists()), ext="json")
    if kept.exists():
        try:
            return tuple(gpd.GeoDataFrame(d["cols"], geometry=shapely.from_wkb(d["wkb"]), crs="EPSG:4326") for d in json.loads(kept.read_text()))
        except (ValueError, KeyError, shapely.errors.GEOSException):  # cut short by a crash: build it again
            pass
    pad = _trim(gpd.GeoDataFrame.from_features(fc["features"], crs="EPSG:4326"), cfg.bbox)
    sma = _trim(gpd.GeoDataFrame.from_features(sma_fc["features"], crs="EPSG:4326"), cfg.bbox)
    out = build_legal(pad, sma, cfg)
    tmp = kept.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps([{"cols": {c: g[c].tolist() for c in g.columns if c != "geometry"}, "wkb": shapely.to_wkb(g.geometry.to_numpy(), hex=True).tolist()} for g in out]))
    tmp.replace(kept)
    return out


def _trim(gdf, bbox, pad=0.001):
    """Cut statewide shapes to the area. Invalid ones are repaired whole first: cutting them as they are could misplace land."""
    g = gdf.geometry.to_numpy().copy()
    bad = ~shapely.is_valid(g)
    g[bad] = shapely.make_valid(g[bad])
    return gdf.assign(geometry=shapely.clip_by_rect(g, bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad))


def designation_at(legal: gpd.GeoDataFrame, points) -> list:
    """Designation label ('Wilderness', ...; '' for ordinary land) of the legal-land polygon under each point (EPSG:4326)."""
    out = [""] * len(points)
    for label, grp in legal[legal["designation"] != ""].groupby("designation"):
        hit = points.within(unary_union(grp.geometry))
        out = [label if h else o for h, o in zip(hit.to_numpy(), out)]
    return out


def special_at(features: list, points) -> list:
    """Name of the special area (see SPECIAL) under each point, '' for none. features: PAD-US GeoJSON features; points: EPSG:4326.
    Where areas overlap, the first kind in SPECIAL wins."""
    out = np.full(len(points), "", dtype=object)
    x, y = points.x.to_numpy(), points.y.to_numpy()
    mine = [f for f in features if f["properties"].get("Des_Tp") in SPECIAL and f["properties"].get("Mang_Name") in OWNER_CODE and f.get("geometry")]
    for f in sorted(mine, key=lambda f: SPECIAL.index(f["properties"]["Des_Tp"])):
        name = f["properties"].get("Unit_Nm") or f["properties"].get("Loc_Nm") or "Special area"
        g = shape(f["geometry"])
        w, s, e, n = g.bounds
        near = np.flatnonzero((out == "") & (x >= w) & (x <= e) & (y >= s) & (y <= n))
        if len(near):
            shapely.prepare(g := g if g.is_valid else unary_union([p for p in shapely.get_parts(shapely.make_valid(g)) if p.geom_type.endswith("Polygon")]))
            out[near[shapely.contains_xy(g, x[near], y[near])]] = name
    return out.tolist()
