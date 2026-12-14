"""Elevation (USGS 3DEP) download, slope, and flat-patch detection."""
import time
from functools import lru_cache
from math import ceil, floor

import numpy as np
import rasterio
import requests
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from scipy import ndimage

from . import cache

DEP_URL = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage"


class Grid:
    """UTM grid of square DEM tiles. Row 0 is north; tile (i, j) = column i, row j."""

    def __init__(self, cfg):
        from pyproj import Transformer
        w, so, e, n = cfg.bbox
        t = Transformer.from_crs(4326, cfg.crs, always_xy=True)
        xs, ys = zip(*[t.transform(x, y) for x in (w, e) for y in (so, n)])
        self.cell = cfg.cell_m
        self.bc = cfg.block_cells
        self.size = self.bc * self.cell  # tile edge in metres
        self.x0 = floor(min(xs) / self.size) * self.size
        self.ytop = ceil(max(ys) / self.size) * self.size
        self.nx = ceil((max(xs) - self.x0) / self.size)
        self.ny = ceil((self.ytop - min(ys)) / self.size)

    def tile_bounds(self, i, j):
        """(xmin, ymin, xmax, ymax) in metres."""
        x, ytop = self.x0 + i * self.size, self.ytop - j * self.size
        return x, ytop - self.size, x + self.size, ytop

    def window_transform(self, row0, col0):
        """Affine transform of a window whose top-left cell is (row0, col0) in global cells."""
        return from_origin(self.x0 + col0 * self.cell, self.ytop - row0 * self.cell, self.cell, self.cell)


def _tile_path(cfg, grid, i, j):
    """Cache file of tile (i, j), keyed by the tile's ABSOLUTE position (not its index in this run's grid), so
    different bboxes share tiles. Files written under the old, run-relative key are renamed on first use."""
    xmin, _, _, ymax = grid.tile_bounds(i, j)
    p = cache.path(cfg.cache_dir, "dem", cfg.crs, grid.cell, grid.bc, xmin, ymax, ext="tif")
    if not p.exists():
        legacy = cache.path(cfg.cache_dir, "dem", cfg.crs, grid.cell, grid.bc, grid.x0, grid.ytop, i, j, ext="tif")
        if legacy.exists():
            legacy.rename(p)
    return p


def purge_tiles(cfg, grid, wanted) -> int:
    """Delete cached DEM tiles (they are ~17 MB per 2x2 km at 1 m); returns how many were removed."""
    _tile.cache_clear()
    n = 0
    for i, j in wanted:
        p = _tile_path(cfg, grid, i, j)
        if p.exists():
            p.unlink()
            n += 1
    return n


def _fetch_tile_bytes(cfg, grid, i, j) -> bytes:
    p = _tile_path(cfg, grid, i, j)
    if not p.exists():
        xmin, ymin, xmax, ymax = grid.tile_bounds(i, j)
        params = dict(
            bbox=f"{xmin},{ymin},{xmax},{ymax}", bboxSR=cfg.crs.split(":")[1], imageSR=cfg.crs.split(":")[1],
            size=f"{grid.bc},{grid.bc}", format="tiff", pixelType="F32", f="image",
            # native 1 m lidar must not be interpolated; coarser tiers are resampled from 10 m
            interpolation="RSP_NearestNeighbor" if grid.cell <= 2 else "RSP_BilinearInterpolation")
        for attempt in range(5):  # the service returns sporadic 502/503
            r = requests.get(DEP_URL, params=params, timeout=300)
            if r.status_code < 500:
                break
            time.sleep(2 ** attempt)
        r.raise_for_status()
        if not r.headers.get("content-type", "").startswith("image"):
            raise RuntimeError(f"3DEP error: {r.text[:300]}")
        p.write_bytes(r.content)
    return p.read_bytes()


@lru_cache(maxsize=12)
def _tile(cfg, grid_key, i, j, grid):
    with MemoryFile(_fetch_tile_bytes(cfg, grid, i, j)) as mf, mf.open() as ds:
        a = ds.read(1).astype("float32")
    a[a < -500] = np.nan
    return a


def wanted_tiles(grid, legal_utm, halo_m) -> list:
    """Tiles that touch legal land (+halo); only these are downloaded."""
    from shapely.geometry import box
    from shapely.ops import unary_union
    zone = unary_union(list(legal_utm.geometry.make_valid())).buffer(halo_m)  # reprojected or clipped shapes can come out self-touching
    return [(i, j) for j in range(grid.ny) for i in range(grid.nx)
            if zone.intersects(box(*grid.tile_bounds(i, j)))]


def prefetch(cfg, grid, wanted, workers=4):
    """Download all wanted tiles concurrently (cached on disk) before processing."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(lambda t: _fetch_tile_bytes(cfg, grid, *t), sorted(wanted)))


def read_window(cfg, grid, wanted, row0, col0, nrows, ncols) -> np.ndarray:
    """DEM window in global cell coordinates; NaN outside wanted tiles."""
    out = np.full((nrows, ncols), np.nan, dtype="float32")
    bc = grid.bc
    for j in range(floor(row0 / bc), floor((row0 + nrows - 1) / bc) + 1):
        for i in range(floor(col0 / bc), floor((col0 + ncols - 1) / bc) + 1):
            if (i, j) not in wanted:
                continue
            t = _tile(cfg, (grid.x0, grid.ytop), i, j, grid)
            r_lo, r_hi = max(row0, j * bc), min(row0 + nrows, (j + 1) * bc)
            c_lo, c_hi = max(col0, i * bc), min(col0 + ncols, (i + 1) * bc)
            out[r_lo - row0:r_hi - row0, c_lo - col0:c_hi - col0] = \
                t[r_lo - j * bc:r_hi - j * bc, c_lo - i * bc:c_hi - i * bc]
    return out


def slope_pct(dem: np.ndarray, cell_m: float) -> np.ndarray:
    """Slope as percent grade (rise/run * 100). NaN where DEM is NaN."""
    gy, gx = np.gradient(dem, cell_m)
    return np.hypot(gx, gy) * 100.0


def flat_patches(mask: np.ndarray, cell_m: float, min_area_m2: float):
    """Label 8-connected True regions and drop those smaller than min_area_m2.

    Returns (labels, n) with labels 0 = background and 1..n contiguous.
    """
    labels, n = ndimage.label(mask, structure=np.ones((3, 3), dtype=int))
    if n == 0:
        return labels, 0
    counts = np.bincount(labels.ravel(), minlength=n + 1)
    keep = counts * cell_m * cell_m >= min_area_m2
    keep[0] = False
    remap = np.zeros(n + 1, dtype=np.int64)
    remap[keep] = np.arange(1, keep.sum() + 1)
    return remap[labels], int(keep.sum())


def smoothed_slope(dem: np.ndarray, cell_m: float, sigma_m: float = 0.0) -> np.ndarray:
    """Slope % after optional gaussian smoothing. NaN holes are filled from the nearest valid
    cell first (so they don't poison the filter) and stay NaN in the output."""
    valid = ~np.isnan(dem)
    if not valid.any():
        return np.full(dem.shape, np.nan, dtype="float32")
    filled = dem
    if not valid.all():
        idx = ndimage.distance_transform_edt(~valid, return_distances=False, return_indices=True)
        filled = dem[idx[0], idx[1]]
    if sigma_m / cell_m >= 0.5:
        filled = ndimage.gaussian_filter(filled, sigma_m / cell_m, mode="nearest")
    s = slope_pct(filled, cell_m).astype("float32")
    s[~valid] = np.nan
    return s


def open_mask(mask: np.ndarray, radius_m: float, cell_m: float) -> np.ndarray:
    """Morphological opening with a disk (via distance transforms): keeps only areas that can
    contain a disk of the given radius, i.e. drops slivers narrower than 2*radius."""
    if radius_m <= cell_m / 2 or not mask.any():
        return mask
    centers = ndimage.distance_transform_edt(mask, sampling=cell_m) >= radius_m
    if not centers.any():
        return centers
    return (ndimage.distance_transform_edt(~centers, sampling=cell_m) <= radius_m) & mask


class TileSource:
    """DEM windows from the 3DEP ImageServer, via 2 km tiles cached on disk (used for coarser resolutions or as a fallback)."""

    def __init__(self, cfg, grid, wanted, prefetch_tiles=True):
        self.cfg, self.grid, self.wanted = cfg, grid, set(wanted)
        if prefetch_tiles:
            prefetch(cfg, grid, self.wanted)

    def window(self, row0, col0, nrows, ncols):
        return read_window(self.cfg, self.grid, self.wanted, row0, col0, nrows, ncols)

    def stream(self, windows, **_):
        for w in windows:
            yield self.window(*w)

    def close(self):
        pass


def make_source(cfg, grid, wanted, prefetch_tiles=True):
    """1 m runs read the COGs directly (~10x faster than the image service); other resolutions use the service.
    prefetch_tiles=False is for worker processes, which find the tiles the parent already downloaded."""
    if cfg.dem_source == "cog" and cfg.cell_m == 1.0:
        from .dem import CogSource
        return CogSource(cfg, grid)
    return TileSource(cfg, grid, wanted, prefetch_tiles)
