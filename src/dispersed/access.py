"""Road/trail layer from OpenStreetMap (Overpass) and distance rasters."""
import json
import time

import geopandas as gpd
import shapely.geometry
import numpy as np
import requests
from rasterio.features import rasterize
from scipy import ndimage
from shapely.geometry import LineString

from . import cache

MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
VEHICLE = {"motorway", "trunk", "primary", "secondary", "tertiary", "residential",
           "unclassified", "service", "track", "living_street"}
TRAIL = {"path", "bridleway", "footway", "cycleway"}
PAVED_SURFACES = {"asphalt", "paved", "concrete", "chipseal"}
PAVED_BY_DEFAULT = {"motorway", "trunk", "primary", "secondary", "tertiary", "residential"}
# raster codes
PAVED, DIRT, TRAIL_CODE = 1, 2, 3
CLASS_NAME = {0: "none", PAVED: "paved road", DIRT: "dirt road/track", TRAIL_CODE: "trail"}


def _post(query: str) -> dict:
    """POST to Overpass, rotating through mirrors with backoff (they rate-limit often).

    Some mirrors answer 200 with an empty result (stale/partial data), so an empty
    answer is only accepted if no other mirror returns anything.
    """
    errs, empty = [], None
    for rnd in range(4):
        for url in MIRRORS:
            try:
                r = requests.post(url, data={"data": query}, timeout=(15, 200))
                r.raise_for_status()
                data = r.json()  # broken mirrors return HTML with 200 -> raises
                if data.get("elements"):
                    return data
                empty = data
                errs.append(f"{url}: empty result")
            except Exception as ex:
                errs.append(f"{url}: {type(ex).__name__} {str(ex)[:80]}")
        if empty is not None and rnd >= 1:
            return empty  # every reachable mirror agrees the area has none
        time.sleep(10 * (rnd + 1))
    if empty is not None:
        return empty
    raise RuntimeError("All Overpass mirrors failed:\n" + "\n".join(errs[-len(MIRRORS):]))


def fill_relation_geometry(elements: dict, batch: int = 40) -> int:
    """Give multipolygon relations their member geometry. Returns how many were filled.

    Some Overpass mirrors answer `out geom` for relations with only a bounding box (no members),
    which silently drops every park, lake and industrial-zone multipolygon. For those, re-query
    by id with full recursion and rebuild each member way's coordinates from its nodes.
    `elements` is {(type, id): element}, modified in place.
    """
    todo = [e for e in elements.values() if e["type"] == "relation"
            and not any(m.get("geometry") for m in e.get("members", []))]
    filled = 0
    for i in range(0, len(todo), batch):
        part = todo[i:i + batch]
        ids = ",".join(str(e["id"]) for e in part)
        data = _post(f"[out:json][timeout:180];relation(id:{ids});(._;>>;);out body;")
        nodes, ways, rels = {}, {}, {}
        for el in data.get("elements", []):
            if el["type"] == "node":
                nodes[el["id"]] = (el["lon"], el["lat"])
            elif el["type"] == "way":
                ways[el["id"]] = el.get("nodes", [])
            elif el["type"] == "relation":
                rels[el["id"]] = el
        for e in part:
            full = rels.get(e["id"])
            if not full:
                continue
            e["members"] = [
                {"type": "way", "role": m.get("role", ""), "geometry": [
                    {"lon": nodes[n][0], "lat": nodes[n][1]} for n in ways[m["ref"]] if n in nodes]}
                for m in full.get("members", []) if m["type"] == "way" and m["ref"] in ways]
            filled += 1
    return filled


def _query(cfg, region=None) -> dict:
    """Roads and trails over cfg.bbox (boxes near `region` only), cached per box and per run."""
    from . import osm
    p = cache.path(cfg.cache_dir, "osm_roads", *cfg.bbox, osm.region_key(region), ext="json")
    if p.exists():
        return json.loads(p.read_text())
    q = lambda w, s, e, n: (f'[out:json][timeout:180];way["highway"]["highway"!~"^(steps|corridor|elevator|'
                            f'proposed|construction|raceway)$"]({s},{w},{n},{e});out geom tags;')
    data = {"elements": list(osm.fetch_tiled(cfg, "roads", q, region).values())}
    p.write_text(json.dumps(data))
    return data


def classify(tags: dict):
    """Return (raster_code, is_private) for an OSM way's tags; code 0 = ignore."""
    hw = tags.get("highway", "")
    private = tags.get("access") in ("private", "no") or tags.get("motor_vehicle") in ("private", "no")
    if hw in VEHICLE:
        if private:
            return TRAIL_CODE, True  # not drivable; may still be walkable
        paved = tags.get("surface") in PAVED_SURFACES or (
            "surface" not in tags and hw in PAVED_BY_DEFAULT)
        return (PAVED if paved else DIRT), False
    if hw in TRAIL:
        return TRAIL_CODE, False
    return 0, False


def fetch_roads(cfg, region=None) -> gpd.GeoDataFrame:
    from . import osmlocal
    if (pbf := osmlocal.find_pbf(cfg)):
        d = osmlocal.extract(cfg, pbf)
        return d["roads"]
    rows = []
    for el in _query(cfg, region).get("elements", []):
        code, private = classify(el.get("tags", {}))
        geom = el.get("geometry")
        if not code or not geom or len(geom) < 2:
            continue
        rows.append({"code": code, "private": private, "name": el["tags"].get("name"), "ref": el["tags"].get("ref"),
                     "highway": el["tags"]["highway"],
                     "geometry": LineString([(g["lon"], g["lat"]) for g in geom])})
    return gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")


def rasterize_codes(roads_utm: gpd.GeoDataFrame, shape, transform) -> np.ndarray:
    """Rasterize with lowest code winning ties (paved > dirt > trail priority is irrelevant
    for distance, so just burn all)."""
    out = np.zeros(shape, dtype="uint8")
    for code in (TRAIL_CODE, DIRT, PAVED):  # later burns overwrite: paved wins
        sub = roads_utm[roads_utm.code == code]
        if len(sub):
            rasterize(((g, code) for g in sub.geometry), out=out, transform=transform,
                      all_touched=True)
    return out


def distance_to(code_raster: np.ndarray, codes, cell_m: float):
    """Distance (m) and nearest feature code to the nearest cell whose code is in `codes`."""
    feat = np.where(np.isin(code_raster, list(codes)), code_raster, 0)
    if not feat.any():
        return np.full(feat.shape, np.inf, dtype="float32"), np.zeros(feat.shape, dtype="uint8")
    d, idx = ndimage.distance_transform_edt(feat == 0, sampling=cell_m, return_indices=True)
    return d.astype("float32"), feat[idx[0], idx[1]]


MVUM_URL = "https://apps.fs.usda.gov/arcx/rest/services/EDW/EDW_MVUM_01/MapServer/{layer}/query"
MVUM_FIELDS = "id,name,mvum_symbol_name,seasonal,passengervehicle"


def fetch_mvum(cfg) -> gpd.GeoDataFrame:
    """USFS Motor Vehicle Use Map routes (roads + motorized trails) for the bbox, EPSG:4326.

    Columns: kind (road|trail), route (id + name), label (MVUM legend text, e.g. 'Roads open to
    highway legal vehicles only, Yearlong'), passenger ('open' if passenger cars may use it).
    National coverage; published per forest, so absence of data is not proof of closure.
    """
    p = cache.path(cfg.cache_dir, "mvum", *cfg.bbox, ext="json")
    if p.exists():
        feats = json.loads(p.read_text())
    else:
        w, s, e, n = cfg.bbox
        env = {"xmin": w, "ymin": s, "xmax": e, "ymax": n, "spatialReference": {"wkid": 4326}}
        feats = []
        for layer, kind in ((1, "road"), (2, "trail")):
            r = None
            for attempt in range(6):
                try:
                    r = requests.get(MVUM_URL.format(layer=layer), params={
                        "where": "1=1", "geometry": json.dumps(env), "geometryType": "esriGeometryEnvelope",
                        # (no spatialRel: intersects is the default, and the server now fails when it is sent explicitly)
                        "outFields": MVUM_FIELDS, "outSR": 4326,
                        "f": "geojson"}, timeout=120)
                    if r.ok and "features" in r.json():
                        break
                except (requests.RequestException, ValueError):
                    r = None
                time.sleep(5 * (attempt + 1))
            if r is None or not r.ok or "features" not in r.json():
                # Not skipped silently: without it every Forest Service road would read "not on the MVUM".
                raise SystemExit("The Forest Service motor-vehicle-use-map service (apps.fs.usda.gov) is not responding. "
                                 "Nothing is lost; run the same command again in a few minutes.")
            for f in r.json()["features"]:
                f["properties"]["kind"] = kind
                feats.append(f)
        p.write_text(json.dumps(feats))
    rows = []
    for f in feats:
        pr = f["properties"]
        rows.append({"kind": pr["kind"], "route": " ".join(x for x in (pr.get("id"), pr.get("name")) if x),
                     "label": pr.get("mvum_symbol_name"), "seasonal": pr.get("seasonal"),
                     "passenger": pr.get("passengervehicle"),
                     "geometry": shapely.geometry.shape(f["geometry"])})
    return gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326") if rows else \
        gpd.GeoDataFrame({"kind": [], "route": [], "label": [], "seasonal": [], "passenger": []},
                         geometry=[], crs="EPSG:4326")


def mvum_status(owner: str, dist_m: float, row) -> str:
    """Plain-language status of the road a spot sits on, from its nearest MVUM route."""
    if owner != "USFS":
        return "n/a (not Forest Service land; no MVUM)"
    if row is None or not np.isfinite(dist_m) or dist_m > MVUM_MATCH_M:
        return "Not on the MVUM (county, private or unmapped road; or not open to motor vehicles)"
    return f"MVUM {row.route}: {row.label}"


MVUM_MATCH_M = 30.0  # OSM and MVUM centerlines differ by a few to tens of metres
