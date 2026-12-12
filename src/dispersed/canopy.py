"""Tree canopy cover (USFS/NLCD TCC, ~30 m, % canopy) from the MRLC WCS. CONUS only.

Informational: sampled at each patch's representative point (the source is far coarser than the
1 m patches). Whether shade is wanted is the camper's call, so it is not part of the score.
"""
import time

import numpy as np
import rasterio
import requests
from rasterio.io import MemoryFile

from . import cache

WCS = "https://www.mrlc.gov/geoserver/mrlc_download/wcs"
COVERAGE = "mrlc_download__nlcd_tcc_conus_2021_v2021-4"  # latest year served at time of writing


def _download(cfg, bbox) -> bytes:
    """One small box of the TCC raster (cached; the MRLC server errors on big requests, so retried with pauses)."""
    p = cache.path(cfg.cache_dir, "tcc", COVERAGE, *bbox, ext="tif")
    if not p.exists():
        w, s, e, n = bbox
        params = {"service": "WCS", "version": "2.0.1", "request": "GetCoverage", "coverageId": COVERAGE,
                  "format": "image/tiff", "subsettingcrs": "http://www.opengis.net/def/crs/EPSG/0/4326"}
        for attempt in range(8):
            try:
                r = requests.get(WCS, params=[*params.items(), ("subset", f"Long({w},{e})"),
                                              ("subset", f"Lat({s},{n})")], timeout=180)
                if r.ok and r.headers.get("content-type", "").startswith("image/tiff"):
                    break
                err = f"HTTP {r.status_code} {r.text[:80]}"
            except requests.RequestException as ex:
                err = str(ex)[:80]
            time.sleep(min(30, 4 * (attempt + 1)))
        else:
            raise RuntimeError(f"tree canopy download failed: {err}")
        p.write_bytes(r.content)
    return p.read_bytes()


def sample_raster(arr: np.ndarray, transform, lons, lats) -> np.ndarray:
    """Value of the cell containing each lon/lat; NaN outside the raster or where value > 100 (fill)."""
    rows, cols = rasterio.transform.rowcol(transform, lons, lats)
    rows, cols = np.asarray(rows), np.asarray(cols)
    ok = (rows >= 0) & (rows < arr.shape[0]) & (cols >= 0) & (cols < arr.shape[1])
    out = np.full(len(rows), np.nan)
    out[ok] = arr[rows[ok], cols[ok]]
    out[out > 100] = np.nan
    return out


def sample_canopy(cfg, points_4326, step=0.25) -> np.ndarray:
    """% tree canopy at each point (GeoSeries in EPSG:4326). NaN where unavailable (e.g. outside CONUS).

    The raster is fetched in `step`-degree boxes, only those that contain points; a box that keeps failing
    leaves its points NaN (and says so) instead of failing the run."""
    lon, lat = points_4326.x.to_numpy(), points_4326.y.to_numpy()
    out = np.full(len(lon), np.nan)
    w, s, e, n = cfg.bbox
    cx, cy = np.floor((lon - w) / step).astype(int), np.floor((lat - s) / step).astype(int)
    failed = 0
    for key in sorted(set(zip(cx.tolist(), cy.tolist()))):
        m = (cx == key[0]) & (cy == key[1])
        bbox = tuple(round(v, 4) for v in (w + key[0] * step - 0.002, s + key[1] * step - 0.002,
                                           w + (key[0] + 1) * step + 0.002, s + (key[1] + 1) * step + 0.002))
        try:
            with MemoryFile(_download(cfg, bbox)) as mf, mf.open() as ds:
                out[m] = sample_raster(ds.read(1), ds.transform, lon[m], lat[m])
        except Exception as ex:  # canopy is optional; never fail the whole run for it
            failed += 1
            print(f"  tree canopy unavailable for box {bbox}: {ex}", flush=True)
    if failed:
        print(f"  tree canopy missing for {failed} box(es); re-run to retry them", flush=True)
    return out
