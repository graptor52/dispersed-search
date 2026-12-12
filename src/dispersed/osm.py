"""Overpass queries over big areas: a grid of small boxes, each cached on its own, adaptively split on failure.

One Overpass query over a whole county times out or gets rate-limited (the public mirrors are flaky). Instead:
  * the bbox is cut into boxes of at most `max_deg` degrees (~22 km at 0.2), skipping boxes far from `region`
    (the legal land), since roads, water and buildings matter only near where someone could camp;
  * each box is cached as its own file, so an interrupted run resumes where it stopped;
  * a box that still fails is split into four and retried, down to `min_deg`.
"""
import json
import time

from shapely.geometry import box as sbox

from . import cache
from .access import _post


def grid_boxes(bbox, max_deg):
    """Cut (w, s, e, n) into boxes no bigger than max_deg per side, row by row."""
    w, s, e, n = bbox
    nx, ny = max(1, -(-(e - w) // max_deg)), max(1, -(-(n - s) // max_deg))
    nx, ny = int(nx), int(ny)
    dx, dy = (e - w) / nx, (n - s) / ny
    return [(round(w + i * dx, 5), round(s + j * dy, 5), round(w + (i + 1) * dx, 5), round(s + (j + 1) * dy, 5))
            for j in range(ny) for i in range(nx)]


def _box_elements(cfg, name, build_query, b, min_deg, throttle):
    p = cache.path(cfg.cache_dir, f"osmbox_{name}", *b, ext="json")
    if p.exists():
        return json.loads(p.read_text())
    last = None
    for attempt in range(2):  # a rate limit or timeout is often transient: retry before splitting
        try:
            els = _post(build_query(*b)).get("elements", [])
            p.write_text(json.dumps(els))
            time.sleep(throttle)
            return els
        except RuntimeError as ex:
            last = ex
            time.sleep(20 * (attempt + 1))
    w, s, e, n = b
    if max(e - w, n - s) / 2 < min_deg:
        raise last
    xm, ym = (w + e) / 2, (s + n) / 2
    els = []
    for sub in [(w, s, xm, ym), (xm, s, e, ym), (w, ym, xm, n), (xm, ym, e, n)]:
        els += _box_elements(cfg, name, build_query, sub, min_deg, throttle)
    p.write_text(json.dumps(els))
    return els


def fetch_tiled(cfg, name, build_query, region=None, max_deg=0.2, min_deg=0.02, near_deg=0.03, throttle=1.0):
    """Elements {(type, id): element} from build_query(w, s, e, n) over cfg.bbox.

    region: optional shapely geometry in EPSG:4326; boxes farther than near_deg from it are skipped."""
    boxes = grid_boxes(cfg.bbox, max_deg)
    if region is not None:
        zone = region.buffer(near_deg)
        boxes = [b for b in boxes if zone.intersects(sbox(*b))]
    els = {}
    for k, b in enumerate(boxes, 1):
        if len(boxes) > 1:
            print(f"    {name} box {k}/{len(boxes)}", flush=True)
        for el in _box_elements(cfg, name, build_query, b, min_deg, throttle):
            els[(el["type"], el["id"])] = el
    return els


def region_key(region):
    return "all" if region is None else f"{region.area:.6f}_{round(region.bounds[0], 3)}"
