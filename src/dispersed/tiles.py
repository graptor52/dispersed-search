"""Vector tiles (z/x/y.pbf directory) via GDAL's MVT driver: no extra tools needed.

A directory of tiles can be served by any static host, and the browser only loads what is in view,
which is what makes region-sized patch layers (tens of MB as GeoJSON) usable.
"""
import shutil
from pathlib import Path

import geopandas as gpd


def write_mvt(gdf: gpd.GeoDataFrame, out_dir: Path, layer: str, minzoom: int, maxzoom: int) -> Path:
    """Write gdf (any CRS) as MVT tiles into out_dir/<layer>/{z}/{x}/{y}.pbf."""
    target = Path(out_dir) / layer
    if target.exists():
        shutil.rmtree(target)  # the MVT driver refuses to write into an existing directory
    target.parent.mkdir(parents=True, exist_ok=True)
    # MAX_SIZE/MAX_FEATURES are raised so dense tiles are not silently thinned. COMPRESS=NO because plain
    # static hosts do not send Content-Encoding: gzip for .pbf, and the browser then cannot read them.
    gdf.to_crs(4326).to_file(target, driver="MVT", layer=layer, MINZOOM=minzoom, MAXZOOM=maxzoom,
                             NAME=layer, MAX_SIZE=2_000_000, MAX_FEATURES=500_000, COMPRESS="NO")
    return target
