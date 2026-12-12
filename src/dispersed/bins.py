"""Low-zoom overview: square bins of GOOD flat ground, in hectares.

A kernel-density heatmap of patch centroids blurs everything and ignores how much ground a patch really has.
Here each bin (default 600 m) sums the real area of the ~25 m cells whose score is at or above a threshold, for each
of the three scores (c = combined, t = terrain, a = access). The viewer picks the threshold from its score slider,
so the overview always shows the same ground the cells will show once you zoom in.
Wilderness cells (`wild` = 1) are on foot only, so access does not apply: they are left out of c/t/a and counted
on their own as w = hectares of wilderness with terrain score >= threshold (a separate, optional overview layer).
"""
import geopandas as gpd
import numpy as np
from shapely import box

THRESHOLDS = (0, 40, 50, 60, 70, 80, 90)
SCORES = {"c": "cell_score", "t": "cell_terrain", "a": "cell_access"}


def make_bins(cells: gpd.GeoDataFrame, crs: str, bin_m: float) -> gpd.GeoDataFrame:
    """cells: EPSG:4326 polygons with cell_m2 and the three cell scores. Returns EPSG:4326 bin squares with
    properties like c60 = hectares of cells scoring >= 60 on the combined score (only bins with any ground)."""
    pts = cells.geometry.representative_point().to_crs(crs)
    ix, iy = np.floor(pts.x / bin_m).astype(np.int64), np.floor(pts.y / bin_m).astype(np.int64)
    ha = cells["cell_m2"].to_numpy(dtype=float) / 1e4
    key = ix * 1_000_003 + iy
    uniq, inv = np.unique(key, return_inverse=True)
    wild = cells["wild"].to_numpy(dtype=bool) if "wild" in cells else np.zeros(len(cells), dtype=bool)
    props = {}
    for tag, col in SCORES.items():
        v = cells[col].to_numpy(dtype=float)
        for th in THRESHOLDS:
            props[f"{tag}{th}"] = np.round(np.bincount(inv, weights=ha * (v >= th) * ~wild, minlength=len(uniq)), 3)
    v = cells["cell_terrain"].to_numpy(dtype=float)
    for th in THRESHOLDS:
        props[f"w{th}"] = np.round(np.bincount(inv, weights=ha * (v >= th) * wild, minlength=len(uniq)), 3)
    first = np.zeros(len(uniq), dtype=np.int64)
    first[inv[::-1]] = np.arange(len(inv))[::-1]  # any member row of each bin, to recover its grid index
    bx, by = ix.to_numpy()[first], iy.to_numpy()[first]
    geoms = [box(x * bin_m, y * bin_m, (x + 1) * bin_m, (y + 1) * bin_m) for x, y in zip(bx, by)]
    return gpd.GeoDataFrame(props, geometry=geoms, crs=crs).to_crs(4326)
