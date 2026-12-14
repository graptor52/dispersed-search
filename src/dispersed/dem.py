"""1 m elevation read straight from USGS 3DEP's public Cloud Optimized GeoTIFFs (prd-tnm S3 bucket).

The 3DEP ImageServer resamples and mosaics on the server and takes ~20 s per 2 km tile (and 502s now and then).
The same lidar-derived 1 m DEM is published as 10 km COG tiles in each project's own UTM zone; reading just the
window we need takes ~2 s, scales across threads, and needs no raw-DEM cache.

Pieces:
  * `fetch_products` asks The National Map for the 1 m products over a bbox (the API is flaky: retried, cached).
  * `CogSource.window` assembles any grid window by reading the intersecting products newest-first and filling
    gaps from older projects (1 m DEMs are seamless inside a project, not across projects).
  * Products in the grid's own UTM zone are read directly; others (a bbox over a zone boundary) go through a
    WarpedVRT with nearest-neighbour resampling.
"""
import json
import os
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import rasterio
import requests
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window

from . import cache

TNM = "https://tnmaccess.nationalmap.gov/api/v1/products"
DATASET = "Digital Elevation Model (DEM) 1 meter"
GDAL_ENV = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif", GDAL_HTTP_MULTIPLEX="YES",
                GDAL_HTTP_MAX_RETRY="8", GDAL_HTTP_RETRY_DELAY="1", VSI_CACHE="TRUE", GDAL_CACHEMAX=256 * 1024 * 1024)
NODATA_BELOW = -500.0  # 3DEP nodata is -999999; anything this low is "no data"


def parse_products(payload: dict) -> list:
    """TNM response -> [{url, project, year, bounds (w, s, e, n in lon/lat)}], newest project first."""
    out = []
    for it in payload.get("items", []):
        url = it["downloadURL"]
        if "/Projects/" not in url or not url.endswith(".tif"):
            continue
        project = url.split("/Projects/")[1].split("/")[0]
        years = [int(y) for y in re.findall(r"(?:19|20)\d{2}", project)]
        year = max(years) if years else int((it.get("publicationDate") or "0000")[:4])
        b = it["boundingBox"]
        out.append({"url": url, "project": project, "year": year,
                    "pub": it.get("publicationDate") or "", "bounds": (b["minX"], b["minY"], b["maxX"], b["maxY"])})
    return sorted(out, key=lambda p: (p["year"], p["pub"]), reverse=True)


def _tnm_box(cfg, bbox) -> list:
    """Raw TNM items for one small box (cached; the API fails often, so retried with growing pauses)."""
    p = cache.path(cfg.cache_dir, "tnm1m_box", *bbox, ext="json")
    if p.exists():
        return json.loads(p.read_text())
    items, offset, total = [], 0, None
    while total is None or offset < total:
        for attempt in range(10):
            try:
                r = requests.get(TNM, params={"datasets": DATASET, "bbox": ",".join(map(str, bbox)), "max": 100,
                                              "offset": offset}, timeout=90)
                d = r.json()
                if "items" in d and d.get("total") is not None:
                    break
            except (requests.RequestException, ValueError):
                pass
            time.sleep(min(30, 3 * (attempt + 1)))
        else:
            raise RuntimeError("The National Map product API kept failing; try again later")
        total = d["total"]
        items += d["items"]
        offset += len(d["items"]) or total
    p.write_text(json.dumps(items))
    return items


def fetch_products(cfg, pad=0.02, step=0.5) -> list:
    """All 1 m products touching cfg.bbox, gathered in boxes of `step` degrees (each cached) and deduplicated."""
    w, s, e, n = cfg.bbox
    w, s, e, n = w - pad, s - pad, e + pad, n + pad
    nx, ny = max(1, int(-(-(e - w) // step))), max(1, int(-(-(n - s) // step)))
    items = {}
    for j in range(ny):
        for i in range(nx):
            box = tuple(round(v, 3) for v in (w + i * (e - w) / nx, s + j * (n - s) / ny,
                                              w + (i + 1) * (e - w) / nx, s + (j + 1) * (n - s) / ny))
            for it in _tnm_box(cfg, box):
                items[it["downloadURL"]] = it
    return parse_products({"items": list(items.values())})


class CogSource:
    """Assembles DEM windows (in grid cell coordinates) from 1 m COG products. Thread-safe."""

    def __init__(self, cfg, grid, products=None):
        self.cfg, self.grid = cfg, grid
        self.products = products if products is not None else fetch_products(cfg)
        if not self.products:
            raise RuntimeError("no 1 m 3DEP products cover this bbox (try --res 10)")
        self.epsg = int(cfg.crs.split(":")[1])
        self._to_ll = Transformer.from_crs(cfg.crs, 4326, always_xy=True)
        self._local = threading.local()

    # -- datasets: one open handle per thread and product, a few at a time
    def _open(self, url):
        cache_ = getattr(self._local, "ds", None)
        if cache_ is None:
            cache_ = self._local.ds = OrderedDict()
        if url in cache_:
            cache_.move_to_end(url)
            return cache_[url]
        ds = rasterio.open(url)
        cache_[url] = ds
        while len(cache_) > 24:
            cache_.popitem(last=False)[1].close()
        return ds

    def _candidates(self, xmin, ymin, xmax, ymax):
        xs, ys = self._to_ll.transform([xmin, xmax, xmin, xmax], [ymin, ymin, ymax, ymax])
        w, e, s, n = min(xs), max(xs), min(ys), max(ys)
        return [p for p in self.products
                if p["bounds"][0] < e and p["bounds"][2] > w and p["bounds"][1] < n and p["bounds"][3] > s]

    def _same_zone(self, ds):
        code = ds.crs.to_epsg() if ds.crs else None
        return code in (self.epsg, 26900 + (self.epsg - 32600))  # NAD83 and WGS84 UTM zones agree to ~1 m here

    def _read_direct(self, ds, xmin, ymax, nrows, ncols, cell):
        """Window of a same-zone 1 m product aligned to the grid, or None if it is not pixel-aligned."""
        t = ds.transform
        if abs(t.a - cell) > 1e-9 or abs(-t.e - cell) > 1e-9:
            return None
        col, row = (xmin - t.c) / cell, (t.f - ymax) / cell
        if abs(col - round(col)) > 1e-3 or abs(row - round(row)) > 1e-3:
            return None
        col, row = int(round(col)), int(round(row))
        c0, r0 = max(0, col), max(0, row)
        c1, r1 = min(ds.width, col + ncols), min(ds.height, row + nrows)
        if c1 <= c0 or r1 <= r0:
            return np.full((nrows, ncols), np.nan, "float32")
        a = ds.read(1, window=Window(c0, r0, c1 - c0, r1 - r0)).astype("float32")
        a[a < NODATA_BELOW] = np.nan
        out = np.full((nrows, ncols), np.nan, "float32")
        out[r0 - row:r1 - row, c0 - col:c1 - col] = a
        return out

    def _read_warped(self, ds, xmin, ymax, nrows, ncols, cell):
        tf = from_origin(xmin, ymax, cell, cell)
        with WarpedVRT(ds, crs=self.cfg.crs, transform=tf, width=ncols, height=nrows, resampling=Resampling.nearest,
                       nodata=ds.nodata if ds.nodata is not None else -999999.0) as v:
            a = v.read(1).astype("float32")
        a[a < NODATA_BELOW] = np.nan
        return a

    def close(self):
        """Close this thread's open datasets (called when a worker process exits, before interpreter teardown)."""
        for ds in getattr(self._local, "ds", {}).values():
            ds.close()
        self._local.ds = OrderedDict()

    def _cache_file(self, row0, col0, nrows, ncols):
        g = self.grid
        return cache.path(self.cfg.cache_dir, "dem1m", self.cfg.crs, g.cell, round(g.x0 + col0 * g.cell),
                          round(g.ytop - row0 * g.cell), nrows, ncols, ext="tif")

    def window(self, row0, col0, nrows, ncols) -> np.ndarray:
        """DEM window, from the disk cache when present (keyed by absolute position, so any run can reuse it)."""
        if not self.cfg.dem_cache:
            return self._assemble(row0, col0, nrows, ncols)
        f = self._cache_file(row0, col0, nrows, ncols)
        if f.exists():
            try:
                with rasterio.open(f) as ds:
                    a = ds.read(1)
                a[a < NODATA_BELOW] = np.nan
                return a
            except Exception:  # a torn or corrupt file: fall through and rebuild it
                f.unlink(missing_ok=True)
        a = self._assemble(row0, col0, nrows, ncols)
        tmp = f.with_name(f.name + f".{os.getpid()}.part")
        g = self.grid
        with rasterio.open(tmp, "w", driver="GTiff", width=ncols, height=nrows, count=1, dtype="float32", nodata=-999999.0,
                           transform=from_origin(g.x0 + col0 * g.cell, g.ytop - row0 * g.cell, g.cell, g.cell),
                           crs=self.cfg.crs, compress="deflate", predictor=3, tiled=True, blockxsize=256, blockysize=256) as ds:
            ds.write(np.where(np.isnan(a), -999999.0, a).astype("float32"), 1)
        os.replace(tmp, f)
        return a

    def ensure(self, row0, col0, nrows, ncols, tries=3) -> int:
        """Make sure a window is in the disk cache, downloading it if not. Returns the bytes written (0 when it was already there).
        Transient failures (a busy server) are retried with a growing pause rather than failing the run."""
        f = self._cache_file(row0, col0, nrows, ncols)
        if f.exists():
            return 0
        for k in range(tries):
            try:
                self.window(row0, col0, nrows, ncols)
                return f.stat().st_size if f.exists() else 0
            except Exception:  # noqa: BLE001
                if k == tries - 1:
                    raise
                time.sleep(3 * (k + 1))
        return 0

    def _assemble(self, row0, col0, nrows, ncols) -> np.ndarray:
        g, cell = self.grid, self.grid.cell
        xmin, ymax = g.x0 + col0 * cell, g.ytop - row0 * cell
        xmax, ymin = xmin + ncols * cell, ymax - nrows * cell
        out = np.full((nrows, ncols), np.nan, "float32")
        with rasterio.Env(**GDAL_ENV):
            for p in self._candidates(xmin, ymin, xmax, ymax):
                ds = self._open(p["url"])
                a = self._read_direct(ds, xmin, ymax, nrows, ncols, cell) if self._same_zone(ds) else None
                if a is None:
                    a = self._read_warped(ds, xmin, ymax, nrows, ncols, cell)
                gap = np.isnan(out)
                out[gap] = a[gap]
                if not np.isnan(out).any():
                    break
        return out

    def stream(self, windows, workers=8, ahead=10):
        """Yield DEM windows for [(row0, col0, nrows, ncols), ...] in order, reading `ahead` of them concurrently."""
        with ThreadPoolExecutor(workers) as ex:
            pending = []
            it = iter(windows)
            for w in it:
                pending.append(ex.submit(self.window, *w))
                if len(pending) >= ahead:
                    break
            for w in it:
                yield pending.pop(0).result()
                pending.append(ex.submit(self.window, *w))
            while pending:
                yield pending.pop(0).result()
