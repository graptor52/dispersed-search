import geopandas as gpd
import numpy as np
import pytest
from rasterio.transform import from_origin
from shapely.geometry import LineString

from dispersed.config import Config
from dispersed.rules import blocked_mask, load_rules
from dispersed.water import _relation_polygon

CFG = Config(bbox=(-120.4, 35.3, -120.2, 35.4), crs="EPSG:32610", cell_m=10.0)
SHAPE = (100, 100)
TF = from_origin(700000, 3900000, 10, 10)  # 1 km x 1 km grid


def roads(name="Test Road"):
    # vertical road through column ~50 (x = 700500)
    return gpd.GeoDataFrame({"name": [name], "ref": [None], "code": [2]},
                            geometry=[LineString([(700500, 3899000), (700500, 3900000)])], crs="EPSG:32610")


def rule(**kw):
    base = {"id": "r", "type": "no_camp_buffer", "road": {"name_contains": "test road"}, "distance_m": 100}
    return {**base, **kw}


def test_no_camp_buffer_blocks_near_road_only():
    m, applied = blocked_mask([rule()], roads(), SHAPE, TF, CFG)
    assert applied == ["r"] and m[50, 50] and m[50, 45] and not m[50, 10]


def test_roadside_only_blocks_far_cells_and_skips_unmatched_roads():
    m, _ = blocked_mask([rule(type="roadside_only")], roads(), SHAPE, TF, CFG)
    assert not m[50, 50] and m[50, 5]
    # no matching road in this grid -> rule is skipped, nothing blocked
    m2, applied = blocked_mask([rule(type="roadside_only")], roads("Other Rd"), SHAPE, TF, CFG)
    assert not m2.any() and applied == []


def test_rule_outside_run_bbox_is_skipped():
    m, applied = blocked_mask([rule(area_bbox=[-121.5, 35.75, -121.2, 36.0])], roads(), SHAPE, TF, CFG)
    assert not m.any() and applied == []


def test_load_rules_validates(tmp_path):
    bad = tmp_path / "r.json"
    bad.write_text('{"rules":[{"id":"x","type":"nope"}]}')
    with pytest.raises(ValueError):
        load_rules(bad)
    assert load_rules(tmp_path / "missing.json") == []


def test_relation_polygon_with_island():
    sq = lambda a, b: [{"lon": a, "lat": a}, {"lon": b, "lat": a}, {"lon": b, "lat": b}, {"lon": a, "lat": b}, {"lon": a, "lat": a}]  # noqa: E731
    el = {"members": [{"type": "way", "role": "outer", "geometry": sq(0, 10)},
                      {"type": "way", "role": "inner", "geometry": sq(4, 6)}]}
    g = _relation_polygon(el)
    assert g.area == pytest.approx(100 - 4)


def test_inholdings_are_carved_out_of_legal_land():
    from shapely.geometry import box
    from dispersed.land import build_legal
    pad = gpd.GeoDataFrame({"Mang_Name": ["USFS"], "Pub_Access": ["OA"], "Des_Tp": ["NF"]},
                           geometry=[box(0, 0, 10, 10)], crs=4326)       # whole forest boundary
    sma = gpd.GeoDataFrame({"ADMIN_AGENCY_CODE": ["USFS", "UND"]},
                           geometry=[box(0, 0, 10, 10).difference(box(4, 4, 6, 6)), box(4, 4, 6, 6)], crs=4326)
    legal, inh = build_legal(pad, sma, Config())
    assert legal.geometry.iloc[0].area == pytest.approx(96)           # 100 minus the 2x2 ranch
    assert not legal.geometry.iloc[0].intersects(box(4.5, 4.5, 5.5, 5.5))
    assert inh.geometry.union_all().area == pytest.approx(4)


def test_wilderness_is_legal_despite_restricted_access_and_labelled():
    from shapely.geometry import box, Point
    from dispersed.land import build_legal, designation_at
    pad = gpd.GeoDataFrame({"Mang_Name": ["USFS", "USFS", "USFS", "USFS"], "Pub_Access": ["OA", "RA", "RA", "RA"],
                            "Des_Tp": ["NF", "WA", "RNA", "NCA_X"]},
                           geometry=[box(0, 0, 10, 10), box(0, 0, 4, 4), box(6, 6, 8, 8), box(8, 0, 10, 2)], crs=4326)
    sma = gpd.GeoDataFrame({"ADMIN_AGENCY_CODE": ["USFS"]}, geometry=[box(0, 0, 10, 10)], crs=4326)
    legal, _ = build_legal(pad, sma, Config())
    wild = legal[legal.designation == "Wilderness"].geometry.union_all()
    assert wild.area == pytest.approx(16)                                  # the wilderness is kept, as its own row
    assert legal.geometry.union_all().area == pytest.approx(100 - 4)       # only the NCA_X corner (2x2) is cut
    assert designation_at(legal, gpd.GeoSeries([Point(2, 2), Point(5, 5)], crs=4326)) == ["Wilderness", ""]


def test_special_areas_are_named_and_nothing_else_is():
    from shapely.geometry import box, mapping, Point
    from dispersed.land import special_at
    f = lambda kind, name, g, who="BLM": {"properties": {"Des_Tp": kind, "Mang_Name": who, "Unit_Nm": name}, "geometry": mapping(g)}  # noqa: E731
    feats = [f("ACEC", "Dunes ACEC", box(3, 0, 6, 4)), f("NM", "Plain National Monument", box(0, 0, 4, 4)), f("WA", "A Wilderness", box(6, 6, 9, 9)),
             f("NM", "Someone else's", box(6, 0, 9, 4), "NPS")]
    pts = gpd.GeoSeries([Point(1, 1), Point(3.5, 1), Point(5, 1), Point(7, 7), Point(7, 1)], crs=4326)
    assert special_at(feats, pts) == ["Plain National Monument", "Plain National Monument", "Dunes ACEC", "", ""]
