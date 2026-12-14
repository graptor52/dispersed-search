import json
import xml.etree.ElementTree as ET

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import Point, box, shape

from dispersed import cli, export, osmfetch, region


def _result(n=12):
    """A tiny synthetic run: n patches, every 4th one in wilderness."""
    rows, geoms, pts = [], [], []
    for i in range(1, n + 1):
        x, y = -120.3 + i * 0.001, 35.3
        wild = int(i % 4 == 0)
        rows.append({"id": i, "rank": i, "score": 90 - 5 * i, "score_best": 95 - 5 * i, "terrain_score": 80 - 3 * i, "access_score": 70, "area_m2": 1000.0 * i,
                     "mean_slope_pct": 3.0, "elev_m": 500.0, "dist_road_m": 20.0 * i, "dist_trail_m": np.nan, "road_class": "track", "road_status": "Not on the MVUM",
                     "land_owner": "USFS", "land_designation": "Wilderness" if wild else "", "canopy_pct": 5.0, "wild": wild})
        geoms.append(box(x, y, x + 0.0005, y + 0.0005)); pts.append(Point(x + 0.00025, y + 0.00025))
    patches = gpd.GeoDataFrame(rows, geometry=geoms, crs=4326)
    spots = gpd.GeoDataFrame(rows, geometry=pts, crs=4326)
    return {"patches": patches, "spots": spots, "cells": patches.copy()}


def test_select_takes_top_ordinary_and_a_third_as_many_wilderness():
    r = _result(40)
    sel, pts = export.select(r["patches"], r["spots"], top=9)
    assert (sel["wild"] == 0).sum() == 9 and (sel["wild"] == 1).sum() == 3
    assert len(pts) == len(sel) and list(pts["id"]) == list(sel["id"])
    assert set(sel["klass"]) <= {c[1] for c in export.CLASSES} | {"Wilderness (on foot)"}


def test_write_all_makes_valid_files(tmp_path):
    files = export.write_all(tmp_path / "camp.v2", _result(), top=6)
    assert {f.name for f in files} == {"camp.v2.gpkg", "camp.v2.kml", "camp.v2.geojson", "camp.v2.gpx"}  # a dot in the name is kept
    k = ET.parse(tmp_path / "camp.v2.kml").getroot()
    assert len(list(k.iter("{http://www.opengis.net/kml/2.2}Polygon"))) >= 6
    gpx = ET.parse(tmp_path / "camp.v2.gpx").getroot()
    wpts = list(gpx.iter("{http://www.topografix.com/GPX/1/1}wpt"))
    assert wpts and all(-90 < float(w.get("lat")) < 90 for w in wpts)
    gj = json.loads((tmp_path / "camp.v2.geojson").read_text())
    assert all("title" in f["properties"] and shape(f["geometry"]).is_valid for f in gj["features"])
    assert set(gpd.list_layers(tmp_path / "camp.v2.gpkg")["name"]) - {"layer_styles"} == {"candidates", "candidate_points", "cell_detail"}


def test_gpkg_without_cells_and_format_subset(tmp_path):
    files = export.write_all(tmp_path / "a", _result(), formats=["gpkg", "gpx"], cells=False)
    assert {f.suffix for f in files} == {".gpkg", ".gpx"}
    assert set(gpd.list_layers(tmp_path / "a.gpkg")["name"]) - {"layer_styles"} == {"candidates", "candidate_points"}


def test_special_characters_are_escaped(tmp_path):
    r = _result(3)
    r["patches"]["road_status"] = "Roads <open> & \"closed\""
    r["spots"]["road_status"] = "Roads <open> & \"closed\""
    export.write_all(tmp_path / "e", r, formats=["kml", "gpx"])
    ET.parse(tmp_path / "e.kml"); ET.parse(tmp_path / "e.gpx")  # would raise on bad XML


def test_load_boundary_reads_polygons_and_rejects_lines(tmp_path):
    p = tmp_path / "a.geojson"
    gpd.GeoDataFrame(geometry=[box(-120.3, 35.3, -120.2, 35.4), box(-120.1, 35.3, -120.0, 35.4)], crs=4326).to_file(p, driver="GeoJSON")
    b = region.load_boundary(p)
    assert b.geom_type == "MultiPolygon" and abs(b.bounds[0] + 120.3) < 1e-9
    q = tmp_path / "l.geojson"
    gpd.GeoDataFrame(geometry=[shape({"type": "LineString", "coordinates": [[0, 0], [1, 1]]})], crs=4326).to_file(q, driver="GeoJSON")
    with pytest.raises(SystemExit, match="no polygons"):
        region.load_boundary(q)
    with pytest.raises(SystemExit, match="not found"):
        region.load_boundary(tmp_path / "missing.gpkg")


def test_county_name_forms_and_errors():
    assert region._norm("San Luis Obispo County") == "san luis obispo" == region._norm(" San Luis Obispo ")
    with pytest.raises(SystemExit, match="should look like"):
        region.county("San Luis Obispo", "/nonexistent")


def test_osm_extract_choice_is_the_smallest_that_contains_the_area():
    feat = lambda id_, g: {"properties": {"id": id_, "name": id_, "urls": {"pbf": f"https://x/{id_}.pbf"}}, "geometry": g.__geo_interface__}
    feats = [feat("world", box(-180, -90, 180, 90)), feat("state", box(-125, 32, -114, 42)), feat("socal", box(-121.5, 32, -114, 36)),
             {"properties": {"id": "nourl", "name": "n", "urls": {}}, "geometry": box(-120.3, 35.3, -120.2, 35.4).__geo_interface__}]
    assert osmfetch.pick(feats, box(-120.4, 35.2, -120.2, 35.4))["id"] == "socal"
    assert osmfetch.pick(feats, box(-120.4, 35.2, -120.2, 38.0))["id"] == "state"
    with pytest.raises(SystemExit, match="osm-pbf"):
        osmfetch.pick(feats[1:3], box(-100, 30, -99, 31))


def test_outside_us_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="outside the United States"):
        cli.main(["--bbox", "10", "45", "11", "46", "--out", str(tmp_path / "x"), "--data-dir", str(tmp_path)])


def test_gpkg_carries_descriptions_and_a_default_qgis_style_per_layer(tmp_path):
    import sqlite3
    export.write_all(tmp_path / "s", _result(), formats=["gpkg"])
    con = sqlite3.connect(tmp_path / "s.gpkg")
    styles = {r[0]: r for r in con.execute("SELECT f_table_name, f_geometry_column, useAsDefault, styleQML, update_time FROM layer_styles")}
    assert set(styles) == {"candidates", "candidate_points", "cell_detail"}
    for name, (_, geom, default, qml, ts) in styles.items():
        assert default == 1 and qml.lstrip().startswith("<!DOCTYPE qgis") and "<qgis" in qml and "T" in ts and ts.endswith("Z")
        assert geom == con.execute("SELECT column_name FROM gpkg_geometry_columns WHERE table_name=?", (name,)).fetchone()[0]
    desc = dict(con.execute("SELECT table_name, description FROM gpkg_contents"))
    assert "ranked" in desc["candidates"] and "25 m" in desc["cell_detail"]
    cols = [c[1] for c in con.execute("PRAGMA table_info(cell_detail)")]
    assert "candidate_id" in cols and "id" not in cols and "heat_weight" not in cols   # cells say whose cells they are


def test_style_files_ship_with_the_package():
    assert {p.name for p in export.STYLES.glob("*.qml")} == {"candidates.qml", "candidate_points.qml", "cell_detail.qml"}
