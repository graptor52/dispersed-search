import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from dispersed import export, rescore
from dispersed.app import server
from dispersed.app.results import Results
from dispersed.config import for_res
from test_cli_export import _result


def _cells(patches):
    """Two 25 m cells per candidate with stored distances, scored the way the pipeline scores them."""
    rows, geoms = [], []
    for _, p in patches.iterrows():
        for k in range(2):
            x0, y0 = p.geometry.bounds[0] + k * 0.00025, p.geometry.bounds[1]
            rows.append({"id": int(p["id"]), "cell_m2": 500.0, "cell_slope_pct": 2.0 + k, "cell_dist_road_m": float(p["dist_road_m"] + 30 * k),
                         "cell_dist_trail_m": np.nan, "wild": int(p["wild"])})
            geoms.append(box(x0, y0, x0 + 0.00025, y0 + 0.0005))
    c = gpd.GeoDataFrame(rows, geometry=geoms, crs=4326)
    cfg = for_res(1)
    from dispersed.score import access_score, combine, terrain_scores
    c["cell_terrain"] = terrain_scores(c["cell_slope_pct"], patches.set_index("id").loc[c["id"], "area_m2"].to_numpy(), cfg)["terrain_score"].round(1)
    c["cell_access"] = access_score(c["cell_dist_road_m"], np.full(len(c), np.inf), cfg).round(1)
    c["cell_score"] = combine(c["cell_terrain"], c["cell_access"], cfg).round(1)
    return c


@pytest.fixture
def served(tmp_path):
    r = _result(12)
    r["cells"] = _cells(r["patches"])
    export.write_gpkg(tmp_path / "t.gpkg", r["patches"], r["spots"], r["cells"])
    app = server.App(0)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    app.results["r1"] = Results(tmp_path / "t.gpkg")
    yield f"http://127.0.0.1:{srv.server_address[1]}", app
    srv.shutdown()


def get(base, app, path, token=True):
    req = urllib.request.Request(base + path, headers={"X-Token": app.token} if token else {})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_rescoring_at_the_run_values_reproduces_the_stored_scores():
    r = _result(12)
    cells = _cells(r["patches"])
    got = rescore.from_tables(for_res(1), r["patches"], cells.rename(columns={"id": "candidate_id"}))
    assert np.allclose(np.round(got["c_score"], 1), cells["cell_score"], atol=0.11)
    assert got["keep"].all()


def test_app_needs_the_token_and_serves_the_page_only_with_it(served):
    base, app = served
    assert get(base, app, "/api/results/r1/info", token=False)[0] == 403
    assert get(base, app, "/")[0] == 403
    assert get(base, app, f"/?t={app.token}")[0] == 200
    assert get(base, app, "/static/../server.py")[0] == 404
    req = urllib.request.Request(base + f"/?t={app.token}", headers={"Host": "evil.example"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 403


def test_results_api_scores_move_with_the_sliders(served):
    base, app = served
    info = json.loads(get(base, app, "/api/results/r1/info")[1])
    assert info["n"] == 12 and info["has_cells"] and info["n_wild"] == 3
    s0 = json.loads(get(base, app, "/api/results/r1/scores")[1])
    assert s0["base"] is True and len(s0["score"]) == 12
    s1 = json.loads(get(base, app, "/api/results/r1/scores?tw=1&rd=50")[1])
    assert s1["base"] is False and s1["params"]["tw"] == 1.0 and s1["score"] != s0["score"]
    feats = json.loads(get(base, app, "/api/results/r1/candidates")[1])["features"]
    assert len(feats) == 12 and {"i", "id", "wild"} <= set(feats[0]["properties"])
    cells = json.loads(get(base, app, "/api/results/r1/cells?bbox=-121,35,-120,36&tw=1")[1])
    assert len(cells["features"]) == 24 and "cell_score" in cells["features"][0]["properties"]
    d = json.loads(get(base, app, "/api/results/r1/candidate/2?tw=0.2")[1])
    assert d["name"].startswith("#") and "Open" not in d["description"] and abs(d["lat"] - 35.3) < 0.01
    assert get(base, app, "/api/results/r1/settings?tw=0.8")[1].decode().count("terrain = 0.8") == 1
    assert get(base, app, "/api/results/nope/info")[0] == 404


def test_downloads_carry_the_scores_on_screen_and_write_nothing(served, tmp_path):
    base, app = served
    before = {f.name: f.read_bytes() for f in tmp_path.iterdir()}
    t = json.loads(get(base, app, "/api/results/r1/table?tw=0.9")[1])["rows"]
    csv_ = get(base, app, "/api/results/r1/download/csv?tw=0.9&top=5")[1].decode().splitlines()
    assert csv_[0].startswith("rank,id,wild,score") and len(csv_) == 6
    assert [int(r.split(",")[1]) for r in csv_[1:]] == [r["id"] for r in t[:5]]
    kml = get(base, app, "/api/results/r1/download/kml?tw=0.9")[1].decode()
    assert kml.count("<Placemark>") == 24 and f"#1 score {t[0]['score']:.0f}" in kml  # every spot: a shape and a waypoint each
    (tmp_path / "dl").mkdir()
    (tmp_path / "dl" / "x.gpkg").write_bytes(get(base, app, "/api/results/r1/download/gpkg?tw=0.9&top=5")[1])
    new = Results(tmp_path / "dl" / "x.gpkg")
    want = app.results["r1"].scores({"tw": 0.9})[1]
    assert dict(zip(new.cand["id"], new.cand["score"])) == {r["id"]: r["score"] for r in t[:5]}
    assert len(new.cells) == 10 and set(new.cells["cell_score"]) <= set(want["cell_score"])
    sizes = json.loads(get(base, app, "/api/results/r1/sizes?tw=0.9&top=5&formats=csv,gpx")[1])
    assert sizes["csv"] == len(get(base, app, "/api/results/r1/download/csv?tw=0.9&top=5")[1]) and sizes["gpx"] > 0
    assert get(base, app, "/api/results/r1/download/exe")[0] == 400
    assert {f.name: f.read_bytes() for f in tmp_path.iterdir() if f.is_file()} == before


def test_a_result_without_cells_still_opens_and_downloads(tmp_path):
    r = _result(12)
    export.write_gpkg(tmp_path / "n.gpkg", r["patches"], r["spots"], None)
    res = Results(tmp_path / "n.gpkg")
    assert len(res.score_arrays({"tw": 0.9})["score"]) == 12
    assert res.download("gpx", {})[0] == "n.gpx" and res.download("gpkg", {})[1][:6] == b"SQLite"


def test_sniff_tells_a_trail_from_an_area(tmp_path):
    from shapely.geometry import LineString
    from dispersed import region
    gpd.GeoDataFrame(geometry=[LineString([(-120.3, 35.3), (-120.29, 35.31)])], crs=4326).to_file(tmp_path / "t.geojson", driver="GeoJSON")
    gpd.GeoDataFrame(geometry=[box(-120.3, 35.3, -120.29, 35.31)], crs=4326).to_file(tmp_path / "a.geojson", driver="GeoJSON")
    gpd.GeoDataFrame(geometry=[box(-120.3, 35.3, -120.29, 35.31).centroid], crs=4326).to_file(tmp_path / "p.geojson", driver="GeoJSON")
    assert region.sniff(tmp_path / "t.geojson") == "route" and region.sniff(tmp_path / "a.geojson") == "boundary"
    with pytest.raises(SystemExit, match="no lines or areas"):
        region.sniff(tmp_path / "p.geojson")


def test_points_endpoint_has_one_dot_per_candidate(served):
    base, app = served
    pts = json.loads(get(base, app, "/api/results/r1/points")[1])["features"]
    assert len(pts) == 12 and pts[0]["geometry"]["type"] == "Point"


def post(base, app, path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"X-Token": app.token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def test_shortlist_is_saved_beside_the_results_and_exported_with_labels(served, tmp_path):
    base, app = served
    assert json.loads(get(base, app, "/api/results/r1/shortlist")[1])["items"] == []
    items = [{"id": 3, "label": "Camp 1", "note": "near the creek"}, {"id": 999, "label": "nope"}, {"id": 5, "label": ""}, {"id": 3, "label": "dup"}]
    saved = post(base, app, "/api/results/r1/shortlist", {"items": items})["items"]
    assert [i["id"] for i in saved] == [3, 5]  # unknown ids and duplicates dropped, order kept
    assert (tmp_path / "t.shortlist.json").exists()
    assert [i["id"] for i in json.loads(get(base, app, "/api/results/r1/shortlist")[1])["items"]] == [3, 5]
    dl = lambda f: get(base, app, f"/api/results/r1/download/{f}?set=short&tw=0.9")[1].decode()
    kml = dl("kml")
    assert "Camp 1 (" in kml and "near the creek" in kml and kml.count("<Placemark>") == 4  # two polygons + two waypoints
    gj = json.loads(dl("geojson"))
    assert len(gj["features"]) == 4
    assert dl("csv").splitlines()[1].startswith("Camp 1,near the creek,")
    post(base, app, "/api/results/r1/shortlist", {"items": []})
    assert get(base, app, "/api/results/r1/download/kml?set=short")[0] == 400


def test_table_sorts_and_filters(served):
    base, app = served
    t = json.loads(get(base, app, "/api/results/r1/table?sort=area_m2&dir=desc&scope=outside&limit=4")[1])
    assert t["total"] == 9 and len(t["rows"]) == 4
    areas = [r["area_m2"] for r in t["rows"]]
    assert areas == sorted(areas, reverse=True) and all(r["wild"] == 0 for r in t["rows"])
    w = json.loads(get(base, app, "/api/results/r1/table?scope=wild")[1])
    assert w["total"] == 3
    assert json.loads(get(base, app, "/api/results/r1/table?sort=evil;drop")[1])["total"] == 12  # unknown sort keys fall back, never reach pandas


def test_compare_counts_candidates_that_overlap(served, tmp_path):
    base, app = served
    app.results["r2"] = Results(tmp_path / "t.gpkg")
    c = json.loads(get(base, app, "/api/results/r1/compare?other=r2")[1])
    assert c["a_in_b"] == 12 and c["b_in_a"] == 12 and c["a"]["n"] == 12
    assert get(base, app, "/api/results/r1/compare?other=zzz")[0] == 404


def test_recent_searches_remember_what_you_opened(tmp_path, monkeypatch):
    from dispersed.app import recent
    monkeypatch.setenv("DISPERSED_DATA", str(tmp_path / "data"))
    f = tmp_path / "a.gpkg"
    f.write_text("x")
    recent.add(f, n=5)
    recent.add(f, n=6)  # again: moved to the front, not duplicated
    assert [(i["name"], i["n"]) for i in recent.load()] == [("a", 6)]
    f.unlink()
    assert recent.load() == []  # files that are gone drop out


def test_download_all_is_a_zip_of_every_type(served):
    import io
    import zipfile
    base, app = served
    z = zipfile.ZipFile(io.BytesIO(get(base, app, "/api/results/r1/download/zip?tw=0.9&top=5")[1]))
    assert sorted(z.namelist()) == ["t.csv", "t.geojson", "t.gpkg", "t.gpx", "t.kml"]
    assert z.read("t.csv") == get(base, app, "/api/results/r1/download/csv?tw=0.9&top=5")[1]


def test_the_chosen_route_and_exclusions_come_back_with_the_area(served, tmp_path):
    from shapely.geometry import LineString
    base, app = served
    gpd.GeoDataFrame(geometry=[LineString([(-120.3, 35.3), (-120.29, 35.31)])], crs=4326).to_file(tmp_path / "r.geojson", driver="GeoJSON")
    gpd.GeoDataFrame(geometry=[box(-120.3, 35.3, -120.29, 35.31)], crs=4326).to_file(tmp_path / "x.geojson", driver="GeoJSON")
    a = post(base, app, "/api/area", {"kind": "route", "path": str(tmp_path / "r.geojson"), "within": "1mi", "exclude": [str(tmp_path / "x.geojson")]})
    assert [f["properties"]["kind"] for f in a["geojson"]["features"]] == ["area", "exclude", "route"]
    b = post(base, app, "/api/area", {"kind": "boundary", "path": str(tmp_path / "x.geojson")})
    assert [f["properties"]["kind"] for f in b["geojson"]["features"]] == ["area"]


def test_every_output_uses_the_same_score_colors():
    import re
    from pathlib import Path
    want = {c.lower() for _, _, c in export.CLASSES}
    js = (server.STATIC / "app.js").read_text()
    assert set(re.findall(r"#[0-9a-f]{6}", js[js.index("const RAMP"):].splitlines()[0])) == want
    rgb = {",".join(str(int(c[i:i + 2], 16)) for i in (1, 3, 5)) for c in want}
    for qml in Path(export.STYLES).glob("*.qml"):
        assert all(f"{v},255" in qml.read_text() or f"{v},230" in qml.read_text() for v in rgb), qml.name


def test_the_two_grades_combine_to_the_score(served):
    base, app = served
    r = app.results["r1"]
    for p in ({"tw": 0.9}, {"tw": 0.2, "rd": 900}):
        q, s = r.scores({k: str(v) for k, v in p.items()})
        both = q["tw"] * np.asarray(s["terrain_score"]) + (1 - q["tw"]) * np.asarray(s["access_score"])
        assert np.allclose(both, s["score"], atol=0.25), p


def test_list_by_score_counts_up_through_ties(served):
    base, app = served
    r = app.results["r1"]
    p = {"tw": "1", "rd": "1"}
    assert [x["rank"] for x in r.table(p, sort="score", desc=True)["rows"]] == list(range(1, r.table(p)["total"] + 1))


def test_downloads_can_leave_out_or_keep_only_wilderness(served):
    import io
    base, app = served
    cand = app.results["r1"].cand
    n = {"all": len(cand), "wild": int((cand["wild"] == 1).sum()), "outside": int((cand["wild"] == 0).sum())}
    assert n["wild"] and n["outside"]
    for scope, want in n.items():
        t = pd.read_csv(io.BytesIO(get(base, app, f"/api/results/r1/download/csv?scope={scope}")[1]))
        assert len(t) == want and (scope == "all" or set(t["wild"]) == {int(scope == "wild")})
