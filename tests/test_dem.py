import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.transform import from_origin

from dispersed import terrain
from dispersed.config import for_res
from dispersed.dem import CogSource, parse_products


def write_tif(path, arr, x, ytop, epsg, nodata=-999999.0):
    with rasterio.open(path, "w", driver="GTiff", width=arr.shape[1], height=arr.shape[0], count=1, dtype="float32",
                       crs=f"EPSG:{epsg}", transform=from_origin(x, ytop, 1.0, 1.0), nodata=nodata) as d:
        d.write(arr.astype("float32"), 1)


def product(path, name, year, bounds_ll):
    return {"url": str(path), "project": name, "year": year, "pub": "", "bounds": bounds_ll}


def make(cfg_bbox=(-120.40, 35.28, -120.38, 35.30)):
    cfg = for_res(1, bbox=cfg_bbox, block_cells=200)
    return cfg, terrain.Grid(cfg)


def test_grid_tiles_are_absolute_so_different_bboxes_share_cache_files():
    cfg1, g1 = make((-120.40, 35.28, -120.30, 35.34))
    cfg2, g2 = make((-120.36, 35.30, -120.25, 35.40))
    t1 = {g1.tile_bounds(i, j): (i, j) for j in range(g1.ny) for i in range(g1.nx)}
    shared = [b for b in (g2.tile_bounds(i, j) for j in range(g2.ny) for i in range(g2.nx)) if b in t1]
    assert shared, "overlapping bboxes must land on the same tile lattice"
    (i1, j1) = t1[shared[0]]
    i2, j2 = next((i, j) for j in range(g2.ny) for i in range(g2.nx) if g2.tile_bounds(i, j) == shared[0])
    assert terrain._tile_path(cfg1, g1, i1, j1) == terrain._tile_path(cfg2, g2, i2, j2)


def test_parse_products_orders_newest_project_first_and_skips_non_tifs():
    item = lambda name, pub, ext=".tif": {"downloadURL": f"https://x/Projects/{name}/TIFF/USGS_1M_10_x1y2_{name}{ext}",
                                          "publicationDate": pub, "boundingBox": {"minX": -121, "minY": 35, "maxX": -120.9, "maxY": 35.1}}
    ps = parse_products({"items": [item("CA_Old_2017_D18", "2021-01-01"), item("CA_New_2021_A21", "2022-01-01"),
                                   item("CA_Gaps_B23", "2024-05-01"), item("CA_X_2020", "2020-01-01", ".laz")]})
    assert [p["project"] for p in ps] == ["CA_Gaps_B23", "CA_New_2021_A21", "CA_Old_2017_D18"]  # year from pub date when the name has none


def test_window_prefers_newest_and_fills_gaps_from_older(tmp_path):
    cfg, grid = make()
    x0, ytop = grid.x0, grid.ytop
    old = np.full((400, 400), 10.0); new = np.full((400, 400), 20.0)
    new[100:200, 100:200] = -999999.0            # a hole in the newest project
    write_tif(tmp_path / "old.tif", old, x0, ytop, 26910)
    write_tif(tmp_path / "new.tif", new, x0 + 50, ytop - 50, 26910)  # offset, so edges only the old one covers
    bounds = (-121, 34, -119, 36)
    src = CogSource(cfg, grid, [product(tmp_path / "new.tif", "new", 2021, bounds), product(tmp_path / "old.tif", "old", 2017, bounds)])
    a = src.window(0, 0, 200, 200)
    assert a.shape == (200, 200)
    assert a[10, 10] == 10.0                      # only the old project covers the corner
    assert a[60, 60] == 20.0                      # both cover it: newest wins
    assert a[100 + 50, 100 + 50] == 10.0          # hole in the new one is filled from the old


def test_nodata_outside_all_products_is_nan(tmp_path):
    cfg, grid = make()
    write_tif(tmp_path / "p.tif", np.full((50, 50), 3.0), grid.x0, grid.ytop, 26910)
    src = CogSource(cfg, grid, [product(tmp_path / "p.tif", "p", 2020, (-121, 34, -119, 36))])
    a = src.window(0, 0, 100, 100)
    assert a[10, 10] == 3.0 and np.isnan(a[80, 80]) and np.isnan(a[10, 80])


def test_product_in_another_utm_zone_is_warped_onto_the_grid(tmp_path):
    cfg, grid = make()                            # zone 10
    xm, ym = grid.x0 + 100, grid.ytop - 100       # a point on the grid
    lon, lat = Transformer.from_crs(32610, 4326, always_xy=True).transform(xm, ym)
    x11, y11 = Transformer.from_crs(4326, 26911, always_xy=True).transform(lon, lat)
    write_tif(tmp_path / "z11.tif", np.full((600, 600), 7.0), x11 - 300, y11 + 300, 26911)
    src = CogSource(cfg, grid, [product(tmp_path / "z11.tif", "z11", 2020, (-121, 34, -119, 36))])
    a = src.window(50, 50, 100, 100)
    assert np.isclose(np.nanmean(a), 7.0) and np.isfinite(a).mean() > 0.9


def test_stream_yields_windows_in_order(tmp_path):
    cfg, grid = make()
    arr = np.arange(400 * 400, dtype="float32").reshape(400, 400)
    write_tif(tmp_path / "p.tif", arr, grid.x0, grid.ytop, 26910)
    src = CogSource(cfg, grid, [product(tmp_path / "p.tif", "p", 2020, (-121, 34, -119, 36))])
    wins = [(0, 0, 50, 50), (100, 100, 50, 50), (200, 10, 50, 50), (5, 300, 50, 50)]
    got = list(src.stream(wins, workers=3, ahead=2))
    for (r, c, h, w), a in zip(wins, got):
        assert a[0, 0] == arr[r, c]
    assert len(got) == len(wins)
