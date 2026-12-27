import geopandas as gpd
import pytest
from shapely.geometry import LineString, Point, box

from dispersed import cli, region, settings


def resolve(*argv):
    return cli.resolve(cli.build_parser().parse_args(list(argv)))


def test_template_lists_every_setting_and_dumps_round_trips(tmp_path):
    t = settings.template()
    assert all(f"# {s.key} =" in t for s in settings.SCHEMA)
    vals = {"area.county": "San Luis Obispo, CA", "output.name": "slo", "output.formats": ["kml", "gpx"], "terrain.max_slope_pct": 6.0,
            "land.wilderness": False, "area.bbox": None}
    f = tmp_path / "s.toml"
    f.write_text(settings.dumps(vals))
    got = settings.load(f)
    assert got["terrain.max_slope_pct"] == 6.0 and got["land.wilderness"] is False and got["output.formats"] == ["kml", "gpx"]
    assert "area.bbox" not in got


def test_unknown_and_bad_values_get_clear_errors(tmp_path):
    f = tmp_path / "s.toml"
    f.write_text("[terrain]\nmax_slope = 8\n")
    with pytest.raises(SystemExit, match="max_slope_pct"):
        settings.load(f)
    f.write_text("[terrain]\nmax_slope_pct = 80\n")
    with pytest.raises(SystemExit, match="between 1 and 30"):
        settings.load(f)
    f.write_text("[output]\nformats = [\"kml\"]\ntop = 2.5\n")
    with pytest.raises(SystemExit, match="whole number"):
        settings.load(f)
    f.write_text("county = 'X'\n")
    with pytest.raises(SystemExit, match="under a \\[section\\]"):
        settings.load(f)
    f.write_text("[area\n")
    with pytest.raises(SystemExit, match="not valid TOML"):
        settings.load(f)


def test_relative_paths_in_a_file_resolve_against_that_file(tmp_path):
    (tmp_path / "sub").mkdir()
    f = tmp_path / "sub" / "s.toml"
    f.write_text('[area]\nboundary = "area.geojson"\n[land]\nexclude = ["a.gpkg", "/abs/b.gpkg"]\n')
    got = settings.load(f)
    assert got["area.boundary"] == str(tmp_path / "sub" / "area.geojson") and got["land.exclude"][1] == "/abs/b.gpkg"


def test_command_line_overrides_file_and_area_replaces(tmp_path):
    f = tmp_path / "s.toml"
    f.write_text('[area]\ncounty = "San Luis Obispo, CA"\n[output]\nname = "slo"\ntop = 50\n[terrain]\nmax_slope_pct = 6\n')
    v = resolve("--settings", str(f), "--top", "10")
    assert v["area.county"] and v["output.top"] == 10 and v["terrain.max_slope_pct"] == 6.0
    v = resolve("--settings", str(f), "--bbox", "-120.4", "35.2", "-120.2", "35.4")
    assert v["area.county"] is None and v["area.bbox"] == (-120.4, 35.2, -120.2, 35.4)  # the file's county is replaced, not combined
    with pytest.raises(SystemExit, match="exactly one area"):
        resolve("--out", "x")
    with pytest.raises(SystemExit, match="exactly one area"):
        f.write_text('[area]\ncounty = "X, CA"\nbbox = [-120.4, 35.2, -120.2, 35.4]\n[output]\nname="a"\n'); resolve("--settings", str(f))
    with pytest.raises(SystemExit, match="--out"):
        resolve("--county", "X, CA")


def test_score_weights_are_rescaled_and_flags_map_to_config():
    v = resolve("--bbox", "-120.4", "35.2", "-120.2", "35.4", "--out", "x", "--max-slope", "6", "--no-dem-cache", "--no-wilderness")
    over = settings.config_overrides({**v, "score.terrain": 3.0 / 4, "score.access": 3.0 / 4})
    assert over["w_terrain"] == pytest.approx(0.5) and over["w_access"] == pytest.approx(0.5)
    assert over["max_slope_pct"] == 6.0 and over["dem_cache"] is False and v["land.wilderness"] is False
    with pytest.raises(SystemExit, match="cannot both be 0"):
        settings.config_overrides({"score.terrain": 0.0, "score.access": 0.0})


def test_plan_builds_config_with_wilderness_off_and_weights(tmp_path):
    v = resolve("--bbox", "-120.4", "35.2", "-120.2", "35.4", "--out", "x", "--no-wilderness", "--data-dir", str(tmp_path))
    v["score.terrain"], v["score.access"] = 0.7, 0.3
    cfg, area, excl, fmts = cli.plan(v)
    assert cfg.wilderness_designations == {} and cfg.w_terrain == pytest.approx(0.7) and excl is None and cfg.crs == "EPSG:32610"
    assert cfg.bbox[0] < -120.4 and fmts == ["gpkg", "kml", "geojson", "gpx"]


def test_distance_parsing():
    assert region.parse_distance("500m") == 500 and region.parse_distance("2km") == 2000 and region.parse_distance("1 mi") == pytest.approx(1609.344)
    assert region.parse_distance("3") == 3000  # a bare number means km
    with pytest.raises(SystemExit):
        region.parse_distance("far")


def test_route_buffer_from_gpx_and_geojson(tmp_path):
    gpx = tmp_path / "t.gpx"
    gpx.write_text('<?xml version="1.0"?><gpx version="1.1" creator="t" xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>'
                   '<trkpt lat="35.30" lon="-120.30"/><trkpt lat="35.30" lon="-120.20"/></trkseg></trk></gpx>')
    b = region.route_buffer(gpx, 1000)
    w, s, e, n = b.bounds
    assert abs((n - s) * 111_000 - 2000) < 120 and w < -120.30 and e > -120.20   # about 1 km each side of an east-west line
    p = tmp_path / "t.geojson"
    gpd.GeoDataFrame(geometry=[LineString([(-120.3, 35.3), (-120.2, 35.31)])], crs=4326).to_file(p, driver="GeoJSON")
    assert region.route_buffer(p, 500).contains(Point(-120.25, 35.305))
    q = tmp_path / "poly.geojson"
    gpd.GeoDataFrame(geometry=[box(0, 0, 1, 1)], crs=4326).to_file(q, driver="GeoJSON")
    with pytest.raises(SystemExit, match="no lines"):
        region.route_buffer(q, 100)


def test_exclusion_polygons_are_cut_out_of_legal_land(monkeypatch):
    from dispersed import land, pipeline
    legal = gpd.GeoDataFrame({"owner": ["USFS"], "designation": [""]}, geometry=[box(-120.3, 35.3, -120.2, 35.4)], crs=4326)
    inh = gpd.GeoDataFrame({"owner": []}, geometry=[], crs=4326)
    monkeypatch.setattr(land, "fetch_legal_land", lambda cfg: (legal, inh))
    from dispersed.config import for_res
    cfg = for_res(1, bbox=(-120.4, 35.2, -120.1, 35.5))
    got, _ = pipeline._legal_land(cfg, None, box(-120.25, 35.3, -120.2, 35.4))
    assert got.geometry.area.sum() == pytest.approx(legal.geometry.area.sum() / 2)
    whole, _ = pipeline._legal_land(cfg, None, None)
    assert whole.geometry.area.sum() == pytest.approx(legal.geometry.area.sum())


def test_area_with_no_legal_land_gets_a_plain_message(monkeypatch):
    from dispersed import land, pipeline
    from dispersed.config import for_res
    pad = gpd.GeoDataFrame({"Mang_Name": ["SPR", "SFW"], "Des_Tp": ["SP", "MPA"], "Pub_Access": ["OA", "OA"]},
                           geometry=[box(-120.9, 35.2, -120.8, 35.3)] * 2, crs=4326)
    sma = gpd.GeoDataFrame({"ADMIN_AGENCY_CODE": ["ST", "UND"]}, geometry=[box(-120.9, 35.2, -120.8, 35.3)] * 2, crs=4326)
    cfg = for_res(1, bbox=(-120.95, 35.15, -120.75, 35.35))
    legal, inh = land.build_legal(pad, sma, cfg)       # used to raise "Unknown column geometry"
    assert legal.empty and list(legal.columns[:2]) == ["owner", "designation"]
    monkeypatch.setattr(land, "fetch_legal_land", lambda c: (legal, inh))
    with pytest.raises(SystemExit, match="No Forest Service or BLM land"):
        pipeline._legal_land(cfg, None, None)
    # everything excluded is its own message
    ok = gpd.GeoDataFrame({"owner": ["USFS"], "designation": [""]}, geometry=[box(-120.9, 35.2, -120.8, 35.3)], crs=4326)
    monkeypatch.setattr(land, "fetch_legal_land", lambda c: (ok, inh))
    with pytest.raises(SystemExit, match="excluded areas cover all"):
        pipeline._legal_land(cfg, None, box(-121, 35, -120, 36))


def test_repaired_land_is_kept_until_its_sources_change(tmp_path, monkeypatch):
    import dataclasses, json, os
    from dispersed import cache, land
    from dispersed.config import for_res
    sq = lambda x0, x1: {"type": "Polygon", "coordinates": [[[x0, 35], [x1, 35], [x1, 36], [x0, 36], [x0, 35]]]}
    cfg = dataclasses.replace(for_res(1, bbox=(-120.5, 35.2, -120.3, 35.4)), cache_dir=tmp_path)
    def put(name, feats):
        p = cache.path(tmp_path, name, *cfg.bbox, ext="geojson"); p.write_text(json.dumps({"features": feats})); return p
    put("padus", [{"type": "Feature", "properties": {"Mang_Name": "USFS", "Des_Tp": "NF", "Pub_Access": "OA"}, "geometry": sq(-121, -120)}])
    sma = put("sma", [{"type": "Feature", "properties": {"ADMIN_AGENCY_CODE": "USFS"}, "geometry": sq(-121, -120.4)},
                      {"type": "Feature", "properties": {"ADMIN_AGENCY_CODE": "PVT"}, "geometry": sq(-120.4, -120)}])
    monkeypatch.setattr(land, "_download", lambda c: json.loads(cache.path(tmp_path, "padus", *cfg.bbox, ext="geojson").read_text()))
    monkeypatch.setattr(land, "_download_sma", lambda c: json.loads(sma.read_text()))
    first, inh = land.fetch_legal_land(cfg)
    west = 0.1 * 0.2
    assert first.cx[-120.5:-120.3, 35.2:35.4].clip((-120.5, 35.2, -120.3, 35.4)).area.sum() == pytest.approx(west)  # only the federal half
    built = []
    real = land.build_legal
    monkeypatch.setattr(land, "build_legal", lambda *a: built.append(1) or real(*a))
    again, inh2 = land.fetch_legal_land(cfg)
    assert not built and again.geometry.equals(first.geometry) and list(again["owner"]) == list(first["owner"]) and list(inh2["agency"]) == list(inh["agency"])
    land.fetch_legal_land(dataclasses.replace(cfg, wilderness_designations={}))
    assert len(built) == 1  # other rules, other answer
    os.utime(sma, ns=(1, 1))
    land.fetch_legal_land(cfg)
    assert len(built) == 2
