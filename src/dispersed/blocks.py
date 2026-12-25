"""Per-block analysis: everything that turns one DEM window into candidate patches.

A block is processed with a halo of surrounding cells (so slope, smoothing and the width test are
correct at block seams). A patch belongs to the block that contains its top-left-most cell, so
patches are not duplicated. Patches larger than the halo that cross a seam may be split in two.
"""
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import shapely
from rasterio.features import rasterize, shapes
from rasterio.transform import array_bounds, xy
from scipy import ndimage
from shapely.geometry import box, shape

from . import access, rules, terrain, water


MAJOR = {"motorway", "trunk", "primary"}
SECONDARY = {"secondary"}


@dataclass
class Context:
    """Vector data in the working CRS, plus nearest-feature indexes for exact distances."""
    legal: gpd.GeoDataFrame
    roads: gpd.GeoDataFrame
    lakes: gpd.GeoDataFrame
    streams: gpd.GeoDataFrame
    rule_list: list
    mvum: gpd.GeoDataFrame = None
    developed: gpd.GeoDataFrame = None  # polygons (already buffered), working CRS
    route: gpd.GeoDataFrame = None  # the user's route, working CRS: when given, access is the distance to it instead of to roads

    def __post_init__(self):
        veh = self.roads[self.roads.code.isin([access.PAVED, access.DIRT])]
        trl = self.roads[self.roads.code == access.TRAIL_CODE]
        wat = list(self.lakes.geometry) + list(self.streams.geometry)
        self.veh_codes = veh.code.to_numpy()
        self.t_veh = shapely.STRtree(list(veh.geometry)) if len(veh) else None
        self.t_trl = shapely.STRtree(list(trl.geometry)) if len(trl) else None
        self.t_wat = shapely.STRtree(wat) if wat else None
        self.by_route = self.route is not None and len(self.route) > 0
        self.t_route = shapely.STRtree(list(self.route.geometry)) if self.by_route else None
        if self.mvum is None:
            self.mvum = gpd.GeoDataFrame({"kind": [], "route": [], "label": []}, geometry=[], crs=self.roads.crs)
        if self.developed is None:
            self.developed = gpd.GeoDataFrame({"kind": []}, geometry=[], crs=self.roads.crs)
        self.t_mvum = shapely.STRtree(list(self.mvum.geometry)) if len(self.mvum) else None


def _near(gdf, bounds):
    return gdf.iloc[gdf.sindex.query(box(*bounds), predicate="intersects")] if len(gdf) else gdf


def nearest(tree, pts):
    """Exact distance (m) from each point to the nearest feature in an STRtree; inf if no tree."""
    if tree is None or len(pts) == 0:
        return np.full(len(pts), np.inf), np.zeros(len(pts), dtype=int)
    idx, dist = tree.query_nearest(pts, return_distance=True, all_matches=False)
    d, ix = np.full(len(pts), np.inf), np.zeros(len(pts), dtype=int)
    d[idx[0]], ix[idx[0]] = dist, idx[1]
    return d, ix


def process_block(cfg, ctx: Context, dem, tf, core):
    """Return a list of patch dicts (with 'polygon' and rep-point 'xy' in the working CRS).

    dem/tf: DEM window incl. halo and its affine transform; core = (r0, r1, c0, c1) slices.
    """
    r0, r1, c0, c1 = core
    shape_ = dem.shape
    bounds = array_bounds(shape_[0], shape_[1], tf)  # west, south, east, north

    land = np.zeros(shape_, dtype="uint8")
    for owner, code in (("USFS", 1), ("BLM", 2)):
        sub = _near(ctx.legal[ctx.legal.owner == owner], bounds)
        if len(sub):
            rasterize(((g, code) for g in sub.geometry), out=land, transform=tf)
    if not land[r0:r1, c0:c1].any() or np.isnan(dem[r0:r1, c0:c1]).all():
        return [], [], []

    slope = terrain.smoothed_slope(dem, cfg.cell_m, cfg.smooth_sigma_m)
    roads = _near(ctx.roads, bounds)
    codes = access.rasterize_codes(roads, shape_, tf)
    if codes.any():
        d_any = ndimage.distance_transform_edt(codes == 0, sampling=cfg.cell_m).astype("float32")
    else:
        d_any = np.full(shape_, np.inf, dtype="float32")
    lake_ras, _ = water.water_raster(_near(ctx.lakes, bounds), _near(ctx.streams, bounds)[:0], shape_, tf)
    # Developed land (parks, plants, airports, parking, towns) and the strip along busy highways.
    dev = _near(ctx.developed, bounds)
    excl = np.zeros(shape_, dtype=bool)
    if len(dev):
        excl |= rasterize(((g, 1) for g in dev.geometry), out_shape=shape_, transform=tf,
                          all_touched=True).astype(bool)
    hw = roads["highway"].fillna("") if len(roads) and "highway" in roads else None
    for names, dist in ((MAJOR, cfg.major_road_buffer_m), (SECONDARY, cfg.secondary_road_buffer_m)):
        sub = roads[hw.isin(names)] if hw is not None and dist > 0 else roads.iloc[:0]
        if len(sub):
            ras = rasterize(((g, 1) for g in sub.geometry), out_shape=shape_, transform=tf, all_touched=True)
            excl |= ndimage.distance_transform_edt(ras == 0, sampling=cfg.cell_m) <= dist
    blocked, applied = rules.blocked_mask(ctx.rule_list, roads, shape_, tf, cfg, roads_all=ctx.roads)

    steep_ok = slope <= cfg.max_slope_pct
    if cfg.roadside_slope_pct > cfg.max_slope_pct:  # a graded pad or turnout beside a road may be a little steeper
        steep_ok = steep_ok | ((slope <= cfg.roadside_slope_pct) & (d_any <= cfg.roadside_m))
    flat = (steep_ok & (land > 0) & (d_any > cfg.road_half_width_m)
            & ~lake_ras & ~blocked & ~excl)
    flat = terrain.open_mask(flat, cfg.open_radius_m, cfg.cell_m)
    side = cfg.roadside_min_patch_m2 if 0 < cfg.roadside_min_patch_m2 < cfg.min_patch_m2 else 0
    labels, n = terrain.flat_patches(flat, cfg.cell_m, side or cfg.min_patch_m2)
    if n and side:
        # patches between the two minimums survive only when they are beside a road or trail
        idx = np.arange(1, n + 1)
        big = ndimage.sum(np.ones_like(labels), labels, idx) * cfg.cell_m ** 2 >= cfg.min_patch_m2
        near = ndimage.minimum(d_any, labels, idx) <= cfg.roadside_m
        keepmask = np.concatenate([[False], big | near])
        remap = np.zeros(n + 1, dtype=np.int64)
        remap[keepmask] = np.arange(1, int(keepmask.sum()) + 1)
        labels, n = remap[labels], int(keepmask.sum())
    if n == 0:
        return [], applied, []

    # A patch belongs to the block holding its first (row-major) cell.
    ids, first = np.unique(labels.ravel(), return_index=True)
    fr, fc = np.divmod(first, shape_[1])
    own = ids[(ids > 0) & (fr >= r0) & (fr < r1) & (fc >= c0) & (fc < c1)]
    if len(own) == 0:
        return [], applied, []
    keep = np.isin(labels, own)

    area = ndimage.sum(np.ones_like(labels), labels, own) * cfg.cell_m ** 2
    mean_slope = ndimage.mean(slope, labels, own)
    mean_elev = ndimage.mean(dem, labels, own)
    owner_code = ndimage.maximum(land, labels, own)

    # Representative point: the patch cell closest to a road/trail (first lexsort entry per label).
    rr, cc = np.nonzero(keep)
    lab = labels[rr, cc]
    order = np.lexsort((d_any[rr, cc], lab))
    uniq, pos = np.unique(lab[order], return_index=True)
    pick = order[pos]
    px, py = xy(tf, rr[pick], cc[pick])
    pts = shapely.points(px, py)
    sel = {int(l): k for k, l in enumerate(uniq)}  # label -> index into pts

    d_veh, vi = nearest(ctx.t_veh, pts)
    d_trl, _ = nearest(ctx.t_trl, pts)
    d_wat, _ = nearest(ctx.t_wat, pts)
    d_mv, mi = nearest(ctx.t_mvum, pts)
    d_real = d_veh  # the nearest drivable road, whatever access is measured to (shown for information)
    if ctx.by_route:  # access is the way in along the route: the route stands in for the road, trails drop out
        d_veh, d_trl = nearest(ctx.t_route, pts)[0], np.full(len(pts), np.inf)

    polys = {}
    for geom, v in shapes(labels.astype("int32"), mask=keep, transform=tf, connectivity=8):
        polys[int(v)] = shape(geom).simplify(cfg.cell_m * 0.75, preserve_topology=True)

    out = []
    for k, lbl in enumerate(own):
        m = sel[int(lbl)]
        out.append({
            "area_m2": float(area[k]), "mean_slope_pct": float(mean_slope[k]), "elev_m": float(mean_elev[k]),
            "owner": "USFS" if owner_code[k] == 1 else "BLM",
            "dist_road_m": float(d_veh[m]), "dist_trail_m": float(d_trl[m]), "dist_water_m": float(d_wat[m]), "nearest_road_m": float(d_real[m]),
            "road_class": access.CLASS_NAME[int(ctx.veh_codes[vi[m]])] if np.isfinite(d_real[m]) else "none",
            "road_status": access.mvum_status(
                "USFS" if owner_code[k] == 1 else "BLM", d_mv[m],
                ctx.mvum.iloc[mi[m]] if np.isfinite(d_mv[m]) else None),
            "x": float(px[m]), "y": float(py[m]), "polygon": polys[int(lbl)],
        })

    # Access cells: split each patch into ~access_cell_m squares so a big meadow can have good access
    # at one end and poor access at the other. Distance is exact, from the cell to the nearest road.
    g = max(1, int(round(cfg.access_cell_m / cfg.cell_m)))
    key = lab.astype(np.int64) * 10 ** 12 + (rr // g).astype(np.int64) * 1_000_003 + (cc // g)
    uk, inv = np.unique(key, return_inverse=True)
    sub = np.zeros(shape_, dtype="int32")
    sub[rr, cc] = inv + 1
    parts = {}
    for geom, v in shapes(sub, mask=sub > 0, transform=tf, connectivity=8):
        parts.setdefault(int(v), []).append(shape(geom))
    cell_polys = np.array([shapely.unary_union(parts[i + 1]).simplify(cfg.cell_m * 0.75, preserve_topology=True)
                           for i in range(len(uk))], dtype=object)
    if ctx.by_route:
        c_road, c_trail = nearest(ctx.t_route, cell_polys)[0], np.full(len(cell_polys), np.inf)
    else:
        c_road, _ = nearest(ctx.t_veh, cell_polys)
        c_trail, _ = nearest(ctx.t_trl, cell_polys)
    c_area = np.bincount(inv, minlength=len(uk)) * cfg.cell_m ** 2
    c_slope = ndimage.mean(slope, sub, np.arange(1, len(uk) + 1))
    kmap = {int(l): k for k, l in enumerate(own)}
    cells = [{"k": kmap[int(uk[i] // 10 ** 12)], "cell_m2": float(c_area[i]), "mean_slope_pct": float(c_slope[i]), "dist_road_m": float(c_road[i]),
              "dist_trail_m": float(c_trail[i]), "polygon": cell_polys[i]} for i in range(len(uk))]
    return out, applied, cells
