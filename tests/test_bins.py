import geopandas as gpd
import numpy as np
from shapely.geometry import box

from dispersed.bins import THRESHOLDS, make_bins


def test_bins_sum_ground_above_each_threshold():
    crs = "EPSG:32610"
    x0, y0 = 700000.0, 3900000.0
    # bin_m = 600: two cells in one bin (area 625 m2 each, scores 95 and 55), one cell in the next bin over
    cells = gpd.GeoDataFrame({
        "cell_m2": [625.0, 625.0, 625.0],
        "cell_score": [95.0, 55.0, 30.0], "cell_terrain": [90.0, 50.0, 30.0], "cell_access": [100.0, 60.0, 5.0]},
        geometry=[box(x0 + 10, y0 + 10, x0 + 35, y0 + 35), box(x0 + 100, y0 + 100, x0 + 125, y0 + 125),
                  box(x0 + 700, y0 + 10, x0 + 725, y0 + 35)], crs=crs).to_crs(4326)
    b = make_bins(cells, crs, 600.0)
    assert len(b) == 2 and b.crs.to_epsg() == 4326
    first = b.sort_values("c0", ascending=False).iloc[0]
    assert np.isclose(first["c0"], 0.125, atol=2e-3) and np.isclose(first["c90"], 0.0625, atol=2e-3) and np.isclose(first["c50"], 0.125, atol=2e-3)
    assert np.isclose(first["c60"], 0.0625, atol=2e-3) and np.isclose(first["a90"], 0.0625, atol=2e-3) and np.isclose(first["t60"], 0.0625, atol=2e-3)
    assert all(f"c{t}" in b.columns for t in THRESHOLDS)
    other = b.sort_values("c0").iloc[0]
    assert np.isclose(other["c0"], 0.0625, atol=2e-3) and other["c40"] == 0


def test_wilderness_cells_count_only_in_their_own_terrain_bins():
    crs = "EPSG:32610"
    x0, y0 = 700000.0, 3900000.0
    cells = gpd.GeoDataFrame({
        "cell_m2": [625.0, 625.0], "wild": [0, 1],
        "cell_score": [95.0, 95.0], "cell_terrain": [90.0, 90.0], "cell_access": [100.0, 100.0]},
        geometry=[box(x0 + 10, y0 + 10, x0 + 35, y0 + 35), box(x0 + 100, y0 + 100, x0 + 125, y0 + 125)], crs=crs).to_crs(4326)
    b = make_bins(cells, crs, 600.0).iloc[0]
    assert np.isclose(b["c90"], 0.0625, atol=2e-3) and np.isclose(b["t90"], 0.0625, atol=2e-3)   # the ordinary cell only
    assert np.isclose(b["w90"], 0.0625, atol=2e-3) and np.isclose(b["w0"], 0.0625, atol=2e-3)    # the wilderness cell only
