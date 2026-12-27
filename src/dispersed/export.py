"""Write a run's results for GIS and planning tools.

  <name>.gpkg     everything, styled for QGIS: layers `candidates` (ranked flat areas), `candidate_points`, `cell_detail` (25 m cells)
  <name>.kml      the best candidates, in folders by quality (CalTopo, Google Earth, Gaia)
  <name>.geojson  the same candidates as GeoJSON (CalTopo, QGIS, geojson.io)
  <name>.gpx      the same candidates as waypoints (phones, GPS units, CalTopo)

The planning-tool files hold only the top candidates (`top` per group), because a county has tens of thousands of
patches and those tools are slow with that many shapes. The GeoPackage always keeps everything.
"""
import json
from pathlib import Path

import shapely.geometry
from xml.sax.saxutils import escape

FORMATS = ("gpkg", "kml", "geojson", "gpx")

# Quality classes by score, with a color each (KML wants AABBGGRR; GeoJSON takes #RRGGBB).
# One scale for everything that shows a score: spots, squares, the app (app.js RAMP) and QGIS (tools/make_styles.py).
CLASSES = [(75, "75+", "#14602f"), (60, "60 to 75", "#4f9a45"), (45, "45 to 60", "#a9c455"), (30, "30 to 45", "#e3c84f"), (0, "Under 30", "#f1e6b0")]


def _ext(out: Path, ext: str) -> Path:
    return out.parent / f"{out.name}.{ext}"  # not with_suffix: a name like "camping.v2" must keep its dot


def _name(r) -> str:
    return f"#{int(r['rank'])} score {r['score']:.0f}"


UNITS = ("imperial", "metric")


def _units(units):
    if units not in UNITS:
        raise SystemExit(f"units must be one of {', '.join(UNITS)}, not {units!r}.")
    return units


def _len(m, units) -> str:
    return f"{m * 3.28084:,.0f} ft" if units == "imperial" else f"{m:,.0f} m"


def _area(m2, units) -> str:
    return f"{m2 * 10.7639:,.0f} sq ft" if units == "imperial" else f"{m2:,.0f} m2"


def _desc(r, units: str = "imperial") -> str:
    units = _units(units)
    bits = [f"Score {r['score']:.0f} (best cell {r['score_best']:.0f}); terrain {r['terrain_score']:.0f}, access {r['access_score']:.0f}"]
    if r["wild"] == 1:
        bits += ["Inside designated wilderness: on foot only"]
    if r.get("special_area"):
        bits += [f"Special area: {r['special_area']}. Check local rules"]
    bits += [f"{_area(r['area_m2'], units)} flat, mean slope {r['mean_slope_pct']:.1f}%, elevation {_len(r['elev_m'], units)}"]
    if r.get("access_from") == "route":
        bits += [f"{_len(r['dist_road_m'], units)} from your route" + (f"; nearest road {_len(r['nearest_road_m'], units)} ({r['road_class']}); {r['road_status']}" if r.get("nearest_road_m") == r.get("nearest_road_m") else "")]
    elif r["dist_road_m"] == r["dist_road_m"]:
        bits += [f"nearest road {_len(r['dist_road_m'], units)} ({r['road_class']}); {r['road_status']}"]
    owner = r["land_owner"] + (f" {r['land_designation']}" if r["land_designation"] else "")
    bits += [f"Land: {owner}" + (f"; canopy {r['canopy_pct']:.0f}%" if r["canopy_pct"] == r["canopy_pct"] else "")]
    bits += ["Candidate only: check current orders, closures and the ground."]
    return "\n".join(bits)


def _klass(r):
    for lo, label, color in CLASSES:
        if r["score"] >= lo:
            return label, color


def select(patches, spots, top: int, units: str = "imperial"):
    """The best `top` patches overall (wilderness included), with names, descriptions and classes."""
    sel = patches.sort_values("rank").head(top).copy()
    sel["name"] = sel.apply(_name, axis=1)
    sel["description"] = sel.apply(_desc, axis=1, units=units)
    sel["klass"], sel["color"] = zip(*sel.apply(_klass, axis=1)) if len(sel) else ([], [])
    pts = spots.set_index("id").loc[sel["id"]].reset_index()
    pts["name"], pts["description"], pts["klass"], pts["color"] = sel["name"].values, sel["description"].values, sel["klass"].values, sel["color"].values
    return sel, pts


def _simp(g):
    return g.simplify(0.00002, preserve_topology=True)  # about 2 m


def _ring(coords) -> str:
    return " ".join(f"{x:.6f},{y:.6f},0" for x, y in coords)


def _poly_kml(g) -> str:
    polys = [g] if g.geom_type == "Polygon" else list(g.geoms)
    out = []
    for p in polys:
        inner = "".join(f"<innerBoundaryIs><LinearRing><coordinates>{_ring(i.coords)}</coordinates></LinearRing></innerBoundaryIs>" for i in p.interiors)
        out.append(f"<Polygon><outerBoundaryIs><LinearRing><coordinates>{_ring(p.exterior.coords)}</coordinates></LinearRing></outerBoundaryIs>{inner}</Polygon>")
    return out[0] if len(out) == 1 else f"<MultiGeometry>{''.join(out)}</MultiGeometry>"


def _kml_color(hex_, alpha) -> str:
    r, g, b = hex_[1:3], hex_[3:5], hex_[5:7]
    return f"{alpha:02x}{b}{g}{r}"


def write_kml(path: Path, sel, pts, title: str):
    colors = {k: c for k, c in zip(sel["klass"], sel["color"])}
    styles = "".join(
        f'<Style id="{i}"><PolyStyle><color>{_kml_color(c, 0x99)}</color></PolyStyle><LineStyle><color>{_kml_color(c, 0xff)}</color><width>2</width></LineStyle>'
        f'<IconStyle><color>{_kml_color(c, 0xff)}</color></IconStyle></Style>' for i, c in enumerate(colors.values()))
    sid = {k: f"s{i}" for i, k in enumerate(colors)}
    body = []
    for k in colors:
        items = "".join(f"<Placemark><name>{escape(r['name'])}</name><description>{escape(r['description'])}</description>"
                        f"<styleUrl>#{sid[k]}</styleUrl>{_poly_kml(_simp(r.geometry))}</Placemark>" for _, r in sel[sel["klass"] == k].iterrows())
        body.append(f"<Folder><name>{escape(k)}</name>{items}</Folder>")
    wpts = "".join(f"<Placemark><name>{escape(r['name'])}</name><description>{escape(r['description'])}</description>"
                   f"<styleUrl>#{sid[r['klass']]}</styleUrl><Point><coordinates>{r.geometry.x:.6f},{r.geometry.y:.6f},0</coordinates></Point></Placemark>"
                   for _, r in pts.iterrows())
    body.append(f"<Folder><name>Waypoints</name>{wpts}</Folder>")
    path.write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>{escape(title)}</name>'
                    f"{styles}{''.join(body)}</Document></kml>\n", encoding="utf-8")


def write_geojson(path: Path, sel, pts):
    """`title`/`description` are what CalTopo reads for labels; `stroke`/`fill`/`marker-color` are the common simplestyle keys."""
    feats = []
    for _, r in sel.iterrows():
        feats.append({"type": "Feature", "properties": {"title": r["name"], "description": r["description"], "group": r["klass"], "stroke": r["color"],
                      "stroke-width": 2, "fill": r["color"], "fill-opacity": 0.4, "rank": int(r["rank"]), "score": float(r["score"]), "wild": int(r["wild"])},
                      "geometry": json.loads(json.dumps(_simp(r.geometry).__geo_interface__))})
    for _, r in pts.iterrows():
        feats.append({"type": "Feature", "properties": {"title": r["name"], "description": r["description"], "group": r["klass"], "marker-color": r["color"],
                      "rank": int(r["rank"]), "score": float(r["score"]), "wild": int(r["wild"])},
                      "geometry": {"type": "Point", "coordinates": [round(r.geometry.x, 6), round(r.geometry.y, 6)]}})
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")))


def write_gpx(path: Path, pts, title: str):
    wpts = "".join(f'<wpt lat="{r.geometry.y:.6f}" lon="{r.geometry.x:.6f}"><ele>{r["elev_m"]:.0f}</ele><name>{escape(r["name"])}</name>'
                   f'<desc>{escape(r["description"])}</desc><sym>Campground</sym><type>{escape(r["klass"])}</type></wpt>' for _, r in pts.iterrows())
    path.write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="dispersed" xmlns="http://www.topografix.com/GPX/1/1">'
                    f"<metadata><name>{escape(title)}</name></metadata>{wpts}</gpx>\n", encoding="utf-8")


def write_shortlist(out: Path, patches, spots, items: list, formats=("kml", "geojson", "gpx"), units: str = "imperial") -> list:
    """The candidates the user starred, with their own labels, as one small set for a planning tool.
    items: [{"id": 5, "label": "Camp 1", "note": "near the creek"}, ...] in the order to keep."""
    import geopandas as gpd  # noqa: F401  (patches/spots are GeoDataFrames)
    order = {int(i["id"]): k for k, i in enumerate(items)}
    info = {int(i["id"]): i for i in items}
    sel = patches[patches["id"].isin(order)].copy()
    sel["_o"] = sel["id"].map(order)
    sel = sel.sort_values("_o")

    def label(r):
        it = info[int(r["id"])]
        return f"{it['label'].strip()} ({_name(r)})" if (it.get("label") or "").strip() else _name(r)

    def text(r):
        note = (info[int(r["id"])].get("note") or "").strip()
        return (note + "\n" if note else "") + _desc(r, units)
    sel["name"] = sel.apply(label, axis=1)
    sel["description"] = sel.apply(text, axis=1)
    sel["klass"], sel["color"] = "Shortlist", "#B5452B"
    pts = spots.set_index("id").loc[sel["id"]].reset_index()
    for c in ("name", "description", "klass", "color"):
        pts[c] = sel[c].values
    out = Path(out)
    made = []
    if "kml" in formats:
        write_kml(_ext(out, "kml"), sel, pts, out.name)
        made.append(_ext(out, "kml"))
    if "geojson" in formats:
        write_geojson(_ext(out, "geojson"), sel, pts)
        made.append(_ext(out, "geojson"))
    if "gpx" in formats:
        write_gpx(_ext(out, "gpx"), pts, out.name)
        made.append(_ext(out, "gpx"))
    return made


# GeoPackage layers: table name -> (what it is, in plain words). Styles for each ship in dispersed/styles/<name>.qml.
LAYERS = {
    "candidates": "Flat areas on legal land, one polygon each, ranked best first. `score` is the candidate's typical combined "
                  "(terrain + access) score and `score_best` its best cell. `wild` = 1 marks candidates inside designated wilderness (on foot only); they are scored like the rest. `special_area` names a national monument, conservation area or similar, which may have its own camping rules.",
    "candidate_points": "One point inside each candidate (same attributes), for labels and waypoints.",
    "cell_detail": "Each candidate cut into ~25 m squares, each scored on its own, to show where inside a candidate is best "
                   "(for example nearer a road). `candidate_id` links a cell to its candidate. Visible only when zoomed in.",
}
STYLES = Path(__file__).parent / "styles"


def _embed(path: Path, layers: list):
    """Describe each layer and store its QGIS style in the file, so QGIS loads it styled (Layer Properties > Style > Load from database)."""
    import sqlite3
    con = sqlite3.connect(path)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS layer_styles (id INTEGER PRIMARY KEY AUTOINCREMENT, f_table_catalog TEXT(256), f_table_schema TEXT(256), "
                    "f_table_name TEXT(256), f_geometry_column TEXT(256), styleName TEXT(30), styleQML TEXT, styleSLD TEXT, useAsDefault BOOLEAN, "
                    "description TEXT, owner TEXT(30), ui TEXT(30), update_time DATETIME DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))")
        for name in layers:
            con.execute("UPDATE gpkg_contents SET identifier=?, description=? WHERE table_name=?", (name, LAYERS[name], name))
            qml = STYLES / f"{name}.qml"
            if qml.exists():
                geom = con.execute("SELECT column_name FROM gpkg_geometry_columns WHERE table_name=?", (name,)).fetchone()[0]
                con.execute("INSERT INTO layer_styles (f_table_catalog, f_table_schema, f_table_name, f_geometry_column, styleName, styleQML, styleSLD, "
                            "useAsDefault, description, owner, ui) VALUES ('', '', ?, ?, 'dispersed', ?, '', 1, ?, '', '')", (name, geom, qml.read_text(), LAYERS[name]))
        con.commit()
    finally:
        con.close()


def write_gpkg(path: Path, patches, spots, cells):
    path.unlink(missing_ok=True)
    drop = ["heat_weight"]  # internal (the web viewer's heatmap)
    patches.drop(columns=drop, errors="ignore").to_file(path, layer="candidates", driver="GPKG")
    spots.drop(columns=drop, errors="ignore").to_file(path, layer="candidate_points", driver="GPKG", mode="a")
    names = ["candidates", "candidate_points"]
    if cells is not None:
        cells.rename(columns={"id": "candidate_id"}).to_file(path, layer="cell_detail", driver="GPKG", mode="a")
        names.append("cell_detail")
    _embed(path, names)


def search_geojson(area, excl=None, route=None) -> dict:
    """Where a search is: the area, anything ruled out and the route, each feature marked with its `kind`."""
    feats = [("area", area)] + ([("exclude", excl)] if excl is not None and not excl.is_empty else [])
    feats += [("route", g) for g in route] if route is not None else []
    return {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"kind": k}, "geometry": shapely.geometry.mapping(g)} for k, g in feats]}


def write_search_area(out: Path, area, excl=None, route=None):
    """Remember where this search was in `NAME.area.json`, so the app can show it again."""
    Path(f"{out}.area.json").write_text(json.dumps(search_geojson(area, excl, route), separators=(",", ":")))


def write_all(out: Path, result: dict, formats=FORMATS, top: int = 300, cells: bool = True, units: str = "imperial") -> list:
    """Write the chosen formats next to `out` (a path without extension); returns the files written."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    title = out.name
    written = []
    if "gpkg" in formats:
        write_gpkg(_ext(out, "gpkg"), result["patches"], result["spots"], result["cells"] if cells else None)
        written.append(_ext(out, "gpkg"))
    if {"kml", "geojson", "gpx"} & set(formats):
        sel, pts = select(result["patches"], result["spots"], top, units)
        if "kml" in formats:
            write_kml(_ext(out, "kml"), sel, pts, title); written.append(_ext(out, "kml"))
        if "geojson" in formats:
            write_geojson(_ext(out, "geojson"), sel, pts); written.append(_ext(out, "geojson"))
        if "gpx" in formats:
            write_gpx(_ext(out, "gpx"), pts, title); written.append(_ext(out, "gpx"))
    return written
