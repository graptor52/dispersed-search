"""Area-specific camping rules, loaded from a JSON file.

Dispersed-camping rules differ per forest, district and road ("turnouts only on
X Road", "300 ft no-camping zone along Y Road"), so they are data, not code.
Each rule is one JSON object (see rules/dispersed_rules.json):

  type: "no_camp_buffer"  cells within distance_m of matching roads are excluded
        "roadside_only"   cells farther than distance_m from matching roads are excluded
                          (only inside `area`; a rule that matches no roads is skipped)
        "closure"         cells inside `area` are excluded
  road: {"name_contains": "...", "ref": "22S01"}   matches OSM name/ref (any one)
  area_bbox: [w, s, e, n] lon/lat  (optional scope; rule skipped if it misses the run bbox)
  distance_m, source (URL), note
"""
import json
from pathlib import Path

import numpy as np
from rasterio.features import rasterize
from scipy import ndimage
from shapely.geometry import box

TYPES = {"no_camp_buffer", "roadside_only", "closure"}


def load_rules(path) -> list:
    p = Path(path)
    if not p.exists():
        return []
    rules = json.loads(p.read_text()).get("rules", [])
    for r in rules:
        if r.get("type") not in TYPES:
            raise ValueError(f"rule {r.get('id')}: unknown type {r.get('type')!r}")
        if r["type"] != "closure" and ("road" not in r or "distance_m" not in r):
            raise ValueError(f"rule {r.get('id')}: needs 'road' and 'distance_m'")
        if r["type"] == "closure" and "area_bbox" not in r:
            raise ValueError(f"rule {r.get('id')}: closure needs 'area_bbox'")
    return rules


def _match(roads, spec):
    if roads.empty:
        return np.zeros(0, dtype=bool)
    name = roads["name"].fillna("").str.lower()
    ref = roads["ref"].fillna("").str.lower() if "ref" in roads else name.map(lambda _: "")
    m = np.zeros(len(roads), dtype=bool)
    if spec.get("name_contains"):
        m |= name.str.contains(spec["name_contains"].lower(), regex=False).to_numpy()
    if spec.get("ref"):
        m |= (ref == spec["ref"].lower()).to_numpy()
    return m


def blocked_mask(rules, roads_utm, shape, transform, cfg, roads_all=None):
    """Return (blocked bool raster, list of ids of rules that took effect).

    roads_utm may be just the roads near a processing window; roads_all (default: the same)
    is the full network, used only to decide whether a rule matches any road at all.
    """
    import geopandas as gpd
    blocked = np.zeros(shape, dtype=bool)
    applied = []
    for r in rules:
        scope = np.ones(shape, dtype=bool)
        if "area_bbox" in r:
            area = box(*r["area_bbox"])
            if not area.intersects(box(*cfg.bbox)):
                continue
            a = gpd.GeoSeries([area], crs="EPSG:4326").to_crs(cfg.crs)
            scope = rasterize(((g, 1) for g in a), out_shape=shape, transform=transform).astype(bool)
        if r["type"] == "closure":
            blocked |= scope
            applied.append(r["id"])
            continue
        full = roads_utm if roads_all is None else roads_all
        if not _match(full, r["road"]).any():
            continue  # nothing to measure from; don't block the whole area by accident
        sel = roads_utm[_match(roads_utm, r["road"])] if len(roads_utm) else roads_utm
        if sel.empty:  # rule's road exists, just not in this window: everything here is far from it
            d = np.full(shape, np.inf)
        else:
            ras = rasterize(((g, 1) for g in sel.geometry), out_shape=shape, transform=transform,
                            all_touched=True).astype(bool)
            d = ndimage.distance_transform_edt(~ras, sampling=cfg.cell_m)
        hit = d <= r["distance_m"] if r["type"] == "no_camp_buffer" else d > r["distance_m"]
        blocked |= hit & scope
        applied.append(r["id"])
    return blocked, applied
