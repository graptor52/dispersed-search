"""The files in examples/ stay usable: every settings file loads, traces are routes, boundaries are areas,
and the deliberately bad ones fail with a plain message rather than a crash."""
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import Polygon, box

from dispersed import land, region, settings, terrain
from dispersed.config import for_res

EX = Path(__file__).resolve().parents[1] / "examples"


def test_example_settings_files_load_and_point_at_real_files():
    files = sorted((EX / "settings").glob("*.toml"))
    assert len(files) >= 6
    for f in files:
        v = settings.load(f)
        for k in ("area.route", "area.boundary"):
            if k in v:
                assert Path(v[k]).exists(), f"{f.name}: {v[k]}"
        for x in v.get("land.exclude", []):
            assert Path(x).exists(), f"{f.name}: {x}"


@pytest.mark.parametrize("f", sorted((EX / "traces").glob("*.gpx")), ids=lambda p: p.name)
def test_traces(f):
    if f.name.startswith("BAD_"):
        with pytest.raises(SystemExit, match="no (lines|lines or areas)"):
            region.route_buffer(f, 1500)
        with pytest.raises(SystemExit, match="no lines or areas"):
            region.sniff(f)
    else:
        assert region.sniff(f) == "route"
        assert region.route_buffer(f, 1500).is_valid


@pytest.mark.parametrize("f", sorted((EX / "boundaries").glob("*.geojson")), ids=lambda p: p.name)
def test_boundaries(f):
    if f.name == "BAD_points_only.geojson":
        with pytest.raises(SystemExit, match="no polygons"):
            region.load_boundary(f)
    else:
        assert region.sniff(f) == "boundary"
        assert region.load_boundary(f).is_valid


def test_an_area_with_no_forest_service_or_blm_land_is_an_honest_empty_answer(monkeypatch):
    """Open ocean has PAD-US features (marine protected areas) but no BLM ownership layer: that is not a service failure."""
    pad = {"features": [{"type": "Feature", "properties": {"Mang_Name": "NOAA", "Des_Tp": "MPA"}, "geometry": box(-121.5, 35.0, -121.4, 35.1).__geo_interface__}]}
    monkeypatch.setattr(land, "_download", lambda cfg: pad)
    monkeypatch.setattr(land, "_download_sma", lambda cfg: {"features": []})
    legal, inh = land.fetch_legal_land(for_res(1))
    assert legal.empty and inh.empty
    pad["features"][0]["properties"]["Mang_Name"] = "BLM"  # but BLM land with an empty ownership answer is the overloaded service
    with pytest.raises(SystemExit, match="returned nothing"):
        land.fetch_legal_land(for_res(1))


def test_self_touching_land_shapes_do_not_break_tile_selection():
    bowtie = Polygon([(0, 0), (4000, 4000), (4000, 0), (0, 4000)])  # invalid: crosses itself
    g = gpd.GeoDataFrame({"owner": ["USFS"]}, geometry=[bowtie], crs="EPSG:32610")
    cfg = for_res(1, crs="EPSG:32610", bbox=(-120.4, 35.28, -120.2, 35.4))
    terrain.wanted_tiles(terrain.Grid(cfg), g, cfg.halo_m)


def test_a_config_can_be_a_cache_key():
    """The 10 m elevation tile cache is keyed by Config, which holds a dict; it once crashed every --res 10 run."""
    a, b = for_res(10), for_res(10)
    assert hash(a) == hash(b) and a == b and hash(for_res(10, max_slope_pct=5.0)) != hash(a)


def test_ranks_mix_wilderness_in_with_everything_else():
    from dispersed import rescore
    assert list(rescore.ranks([50.0, 90.0, 70.0, 90.0])) == [4, 1, 3, 2]


def test_search_area_is_saved_beside_the_result(tmp_path):
    import json
    from dispersed import export
    export.write_search_area(tmp_path / "r", box(0, 0, 1, 1), box(0, 0, .1, .1), gpd.GeoSeries([box(0, 0, 1, 1).exterior], crs=4326))
    kinds = [f["properties"]["kind"] for f in json.loads((tmp_path / "r.area.json").read_text())["features"]]
    assert kinds == ["area", "exclude", "route"]


def test_access_measure_needs_a_route_and_defaults_to_the_route_when_there_is_one():
    from dispersed import cli
    base = {"access.measure": "auto", "area.route": None}
    assert cli.access_route(base) is None                                   # an area search measures from roads
    with pytest.raises(SystemExit, match="needs a route"):
        cli.access_route({**base, "access.measure": "route"})
    route = str(EX / "traces" / "tv_tower_road.gpx")
    assert cli.access_route({**base, "area.route": route}) is not None       # auto: a route search measures from the route
    assert cli.access_route({**base, "area.route": route, "access.measure": "roads"}) is None


def test_descriptions_say_how_far_from_the_route():
    from dispersed import export
    r = {"rank": 1, "score": 70.0, "score_best": 75.0, "terrain_score": 60.0, "access_score": 80.0, "wild": 0, "area_m2": 500.0, "mean_slope_pct": 3.0,
         "elev_m": 800.0, "dist_road_m": 120.0, "nearest_road_m": 3000.0, "road_class": "dirt road", "road_status": "Not on the MVUM", "access_from": "route",
         "land_owner": "USFS", "land_designation": "", "canopy_pct": 10.0}
    assert "120 m from your route; nearest road 3,000 m" in export._desc(r, "metric")
    assert "nearest road 120 m" in export._desc({**r, "access_from": "roads"}, "metric")
    assert "394 ft from your route; nearest road 9,843 ft" in export._desc(r)  # imperial is the default
    assert "5,382 sq ft flat" in export._desc(r) and "elevation 2,625 ft" in export._desc(r)
    with pytest.raises(SystemExit):
        export._desc(r, "furlongs")


def test_a_failed_refresh_of_the_osm_extract_list_uses_the_saved_copy(tmp_path, monkeypatch):
    import json, os, requests
    from dispersed import osmfetch
    def offline(*a, **k):
        raise requests.ConnectionError("no network")
    monkeypatch.setattr(osmfetch.requests, "get", offline)
    with pytest.raises(SystemExit, match="Could not reach download.geofabrik.de"):
        osmfetch._index(tmp_path)                                  # nothing saved: a plain message, not a traceback
    p = tmp_path / "osm" / "geofabrik-index.json"
    p.write_text(json.dumps({"features": [{"id": "x"}]}))
    os.utime(p, (0, 0))                                            # a saved copy that is long out of date
    assert osmfetch._index(tmp_path) == [{"id": "x"}]
