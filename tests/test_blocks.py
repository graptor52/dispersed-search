import geopandas as gpd
import numpy as np
import pytest
from rasterio.transform import from_origin
from shapely.geometry import LineString, box

from dispersed import access
from dispersed.blocks import Context, process_block
from dispersed.config import Config, for_res
from dispersed.terrain import open_mask, smoothed_slope

CRS = "EPSG:32610"


def make_ctx(legal_box, road=None, lake=None):
    legal = gpd.GeoDataFrame({"owner": ["USFS"]}, geometry=[legal_box], crs=CRS)
    roads = gpd.GeoDataFrame({"code": [access.DIRT], "name": ["Test Rd"], "ref": [None]},
                             geometry=[road if road is not None else LineString([(0, 0), (0, 1)])], crs=CRS)
    if road is None:
        roads = roads.iloc[:0]
    lakes = gpd.GeoDataFrame({"name": [None]}, geometry=[lake], crs=CRS) if lake is not None \
        else gpd.GeoDataFrame({"name": []}, geometry=[], crs=CRS)
    streams = gpd.GeoDataFrame({"name": []}, geometry=[], crs=CRS)
    return Context(legal, roads, lakes, streams, [])


def hillside_with_plateau():
    """100x100 cells at 1 m: 30% slope everywhere except a 30x30 plateau (rows/cols 30-60)."""
    cols = np.arange(100, dtype="float32")
    dem = np.tile(cols * 0.3, (100, 1))
    dem[30:60, 30:60] = dem[45, 45]
    return dem


CFG = for_res(1, crs=CRS, block_cells=100, min_patch_m2=100.0)
TF = from_origin(0, 100, 1, 1)


def test_finds_plateau_and_reports_exact_road_distance():
    ctx = make_ctx(box(0, 0, 100, 100), road=LineString([(0, 70), (100, 70)]))  # 10 m below plateau
    out, _, _ = process_block(CFG, ctx, hillside_with_plateau(), TF, (0, 100, 0, 100))
    assert len(out) == 1
    p = out[0]
    assert 300 < p["area_m2"] <= 900  # edges lose a few metres to smoothing + width test and p["mean_slope_pct"] < 8
    assert p["dist_road_m"] < 25 and p["road_class"] == "dirt road/track"


def test_lake_and_illegal_land_are_excluded():
    lake = box(25, 25, 65, 65)  # covers the plateau
    out, _, _ = process_block(CFG, make_ctx(box(0, 0, 100, 100), lake=lake), hillside_with_plateau(), TF, (0, 100, 0, 100))
    assert out == []
    out, _, _ = process_block(CFG, make_ctx(box(70, 0, 100, 100)), hillside_with_plateau(), TF, (0, 100, 0, 100))
    assert out == []  # plateau is outside legal land


def test_patch_is_owned_by_exactly_one_block():
    ctx = make_ctx(box(0, 0, 100, 100))
    dem = hillside_with_plateau()
    # Same window, two "cores" that split the plateau down the middle: only the core holding
    # the patch's first cell reports it.
    left, _, _ = process_block(CFG, ctx, dem, TF, (0, 100, 0, 45))
    right, _, _ = process_block(CFG, ctx, dem, TF, (0, 100, 45, 100))
    assert len(left) + len(right) == 1


def test_opening_drops_slivers_and_nan_holes_do_not_poison_slope():
    m = np.zeros((40, 40), bool)
    m[5:25, 5:25] = True   # 20x20 block survives radius-3 opening
    m[30, 5:35] = True     # 1-cell-wide strip does not
    o = open_mask(m, 3.0, 1.0)
    assert o[15, 15] and not o[30, 20]
    dem = np.tile(np.arange(40, dtype="float32") * 0.1, (40, 1)); dem[10:12, 10:12] = np.nan
    s = smoothed_slope(dem, 1.0, 2.0)
    assert np.isnan(s[10, 10]) and np.isfinite(s[20, 20]) and s[20, 20] == pytest.approx(10.0, abs=1.0)


def test_mvum_status_labels():
    import pandas as pd
    row = pd.Series({"route": "29S02.1 NAVAJO", "label": "Roads open to highway legal vehicles only, Yearlong"}).rename("r")
    row = type("R", (), {"route": row.route, "label": row.label})()
    assert access.mvum_status("USFS", 12.0, row).startswith("MVUM 29S02.1 NAVAJO: Roads open")
    assert access.mvum_status("USFS", 200.0, row).startswith("Not on the MVUM")
    assert access.mvum_status("USFS", float("inf"), None).startswith("Not on the MVUM")
    assert access.mvum_status("BLM", 5.0, row).startswith("n/a")


def test_sample_raster_cells_bounds_and_fill():
    from dispersed.canopy import sample_raster
    arr = np.array([[0, 40], [80, 255]], dtype="uint8")
    tf = from_origin(-120.0, 36.0, 0.5, 0.5)  # 2x2 cells covering lon -120..-119, lat 35..36
    v = sample_raster(arr, tf, np.array([-119.8, -119.2, -119.8, -119.2, -125.0]), np.array([35.8, 35.8, 35.2, 35.2, 35.8]))
    assert v[0] == 0 and v[1] == 40 and v[2] == 80
    assert np.isnan(v[3]) and np.isnan(v[4])  # fill value 255 and outside the raster


def test_developed_land_and_highway_buffer_exclude_cells():
    from shapely.geometry import box as _box
    ctx = make_ctx(box(0, 0, 100, 100))
    dem = hillside_with_plateau()
    base, _, _ = process_block(CFG, ctx, dem, TF, (0, 100, 0, 100))
    assert len(base) == 1
    # a park polygon over the plateau removes it
    ctx.developed = gpd.GeoDataFrame({"kind": ["leisure=park"]}, geometry=[_box(25, 25, 65, 65)], crs=CRS)
    out, _, _ = process_block(CFG, ctx, dem, TF, (0, 100, 0, 100))
    assert out == []
    # a primary highway 20 m from the plateau (cfg buffer 150 m) removes it; a track would not
    for hw, expect in (("primary", 0), ("track", 1)):
        c = make_ctx(box(0, 0, 100, 100), road=LineString([(0, 80), (100, 80)]))
        c.roads["highway"] = hw
        out, _, _ = process_block(CFG, c, dem, TF, (0, 100, 0, 100))
        assert len(out) == expect, hw


def test_big_patch_gets_per_cell_access_gradient():
    import numpy as _np
    cfg = for_res(1, crs=CRS, block_cells=200, min_patch_m2=100.0, smooth_sigma_m=0.0, open_radius_m=0.0,
                  access_cell_m=25.0)
    dem = _np.zeros((200, 200), dtype="float32")  # one big flat meadow, 200 m wide
    ctx = make_ctx(box(0, 0, 200, 200), road=LineString([(0, 190), (200, 190)]))  # road along the top edge
    out, _, cells = process_block(cfg, ctx, dem, from_origin(0, 200, 1, 1), (0, 200, 0, 200))
    big = max(range(len(out)), key=lambda k: out[k]["area_m2"])  # the road also cuts off a thin strip
    mine = [c for c in cells if c["k"] == big]
    assert len(mine) > 30
    d = _np.array([c["dist_road_m"] for c in mine])
    assert d.min() < 15 and d.max() > 150           # near the road vs the far end of the same patch
    # the patch-level distance is the best (nearest) one, so it alone would hide the far end
    assert out[big]["dist_road_m"] <= d.min() + 1
    assert all(c["mean_slope_pct"] == 0 for c in mine)  # per-cell slope is carried for per-cell scoring


def test_small_patches_are_kept_only_beside_a_road():
    """A small flat spot is a turnout when a road is within 30 m and noise when not; a big one is kept either way."""
    cols = np.arange(100, dtype="float32")
    dem = np.tile(cols * 0.3, (100, 1))
    dem[58:74, 10:30] = dem[66, 20]   # ~300 m2 plateau just above the road (road at row 80)
    dem[5:21, 10:30] = dem[12, 20]    # same size, far from the road
    dem[28:56, 52:97] = dem[40, 75]   # a large one, far from the road
    ctx = make_ctx(box(0, 0, 100, 100), road=LineString([(0, 20), (100, 20)]))
    kw = dict(crs=CRS, block_cells=100, min_patch_m2=450.0)
    off = process_block(for_res(1, roadside_min_patch_m2=0.0, **kw), ctx, dem, TF, (0, 100, 0, 100))[0]
    on = process_block(for_res(1, roadside_min_patch_m2=40.0, roadside_m=30.0, **kw), ctx, dem, TF, (0, 100, 0, 100))[0]
    assert len(off) == 1 and off[0]["area_m2"] >= 450             # only the large plateau at one minimum
    assert len(on) == 2                                            # plus the one beside the road, not the far one
    small = [p for p in on if p["area_m2"] < 450][0]
    assert small["dist_road_m"] <= 30


def test_a_gently_steeper_pad_counts_as_flat_only_beside_a_road():
    """A 10% pad is over the 8% limit, but a graded campsite beside a road is often like that; far from a road it is not flat."""
    cols = np.arange(100, dtype="float32")
    dem = np.tile(cols * 0.3, (100, 1))
    pad = (np.arange(20, dtype="float32") * 0.1)[None, :] + 5.0
    dem[58:74, 10:30] = pad + dem[66, 10] - 5.0   # beside the road at row 80 (cells are 1 m)
    dem[5:21, 10:30] = pad + dem[12, 10] - 5.0    # the same pad, far from the road
    ctx = make_ctx(box(0, 0, 100, 100), road=LineString([(0, 20), (100, 20)]))
    kw = dict(crs=CRS, block_cells=100, min_patch_m2=450.0, roadside_min_patch_m2=40.0, roadside_m=30.0)
    off = process_block(for_res(1, roadside_slope_pct=0.0, **kw), ctx, dem, TF, (0, 100, 0, 100))[0]
    on = process_block(for_res(1, roadside_slope_pct=12.0, **kw), ctx, dem, TF, (0, 100, 0, 100))[0]
    assert len(off) == 0 and len(on) == 1 and on[0]["dist_road_m"] <= 30


def shapely_point(p):
    from shapely.geometry import Point
    return Point(p["x"], p["y"])


def test_access_can_be_measured_to_the_users_route_instead_of_roads():
    """A backpacker's route replaces the road as the thing access is measured from; the road is still reported for information."""
    dem = hillside_with_plateau()
    road = LineString([(0, 5), (100, 5)])        # a road along one edge
    route = LineString([(0, 95), (100, 95)])     # the user's route along the opposite edge
    plain = make_ctx(box(0, 0, 100, 100), road=road)
    routed = make_ctx(box(0, 0, 100, 100), road=road)
    routed.route = gpd.GeoDataFrame(geometry=[route], crs=CRS)
    routed.__post_init__()
    cfg = for_res(1, crs=CRS, block_cells=100)
    a = process_block(cfg, plain, dem, TF, (0, 100, 0, 100))[0][0]
    b = process_block(cfg, routed, dem, TF, (0, 100, 0, 100))[0][0]
    assert a["dist_road_m"] == pytest.approx(b["nearest_road_m"], abs=1.0)           # the road distance is still known
    assert b["dist_road_m"] == pytest.approx(route.distance(shapely_point(b)), abs=1.0)  # but access is the route distance
    assert b["dist_trail_m"] == float("inf")
