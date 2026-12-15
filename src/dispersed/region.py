"""Where to run: a boundary file, a US county, or a bounding box -> one lon/lat polygon."""
import re
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import requests
from shapely.geometry import box
from shapely.ops import unary_union
from shapely.validation import make_valid

# 1:500,000 Census cartographic boundaries (accurate to a few hundred metres); the 1:20m file is too coarse for this.
COUNTY_URL = "https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_us_county_500k.zip"


def load_boundary(path) -> object:
    """Read any polygon file GDAL can open (GeoPackage, GeoJSON, Shapefile, KML...) as one lon/lat polygon."""
    p = Path(path).expanduser()
    if not p.exists():
        raise SystemExit(f"Boundary file not found: {p}")
    gdf = pyogrio.read_dataframe(p)
    if gdf.crs is None:
        gdf = gdf.set_crs(4326)  # GeoJSON and KML are lon/lat by definition
    polys = gdf.to_crs(4326).geometry
    polys = polys[polys.geom_type.isin(["Polygon", "MultiPolygon"])]
    if polys.empty:
        raise SystemExit(f"{p.name} has no polygons. Provide an area, not lines or points.")
    return unary_union(list(polys.make_valid()))


def sniff(path) -> str:
    """'boundary' if the file holds areas, 'route' if it holds lines (a GPX track, a trail), else a plain-language error."""
    p = Path(path)
    kinds = set()
    for name, gtype in pyogrio.list_layers(p):
        g = str(gtype or "")
        n = pyogrio.read_info(p, layer=name)["features"]
        if n == 0 or (n < 0 and ("Polygon" in g or "LineString" in g) and pyogrio.read_dataframe(p, layer=name, columns=[]).geometry.isna().all()):
            continue  # a GPX always carries (empty) routes and tracks layers, and does not say how many features they hold
        if "Polygon" in g:
            kinds.add("boundary")
        elif "LineString" in g:
            kinds.add("route")
        elif g in ("Unknown", "None", ""):  # mixed or untyped layer: look at the features
            types = set(pyogrio.read_dataframe(p, layer=name, read_geometry=True).geom_type.dropna())
            kinds |= {"boundary" for t in types if "Polygon" in t} | {"route" for t in types if "LineString" in t}
    if "boundary" in kinds:
        return "boundary"
    if "route" in kinds:
        return "route"
    raise SystemExit(f"{p.name} has no lines or areas in it (points alone are not enough). Use a GPX track, a trail line or a boundary polygon.")


def parse_distance(text: str) -> float:
    """'500m', '2km', '1.5 mi' -> metres."""
    m = re.match(r"^\s*([0-9]*\.?[0-9]+)\s*(m|km|mi|ft)?\s*$", str(text).lower())
    if not m:
        raise SystemExit(f'Distance should look like "500m", "2km" or "1mi", got {text!r}.')
    return float(m.group(1)) * {"m": 1, "km": 1000, "mi": 1609.344, "ft": 0.3048, None: 1000}[m.group(2)]


def route_lines(path):
    """The lines of a GPX track/route or any line file, as a lon/lat GeoSeries."""
    p = Path(path).expanduser()
    if not p.exists():
        raise SystemExit(f"Route file not found: {p}")
    lines = []
    for name, gtype in pyogrio.list_layers(p):
        if gtype and "LineString" in str(gtype):
            df = pyogrio.read_dataframe(p, layer=name)
            df = df[df.geometry.notna() & ~df.geometry.is_empty]
            if df.empty:  # a GPX always has (empty) routes and tracks layers
                continue
            lines.append((df if df.crs is not None else df.set_crs(4326)).to_crs(4326).geometry)  # GPX/GeoJSON/KML are lon/lat
    if not lines:
        raise SystemExit(f"{p.name} has no lines. Give a GPX track or route, or a line layer.")
    return gpd.GeoSeries(pd.concat(lines, ignore_index=True), crs=4326)


def route_buffer(path, within_m: float):
    """A trail or route (GPX track/route, or any line file) widened by `within_m` each side -> one lon/lat polygon."""
    g = route_lines(path)
    utm = g.estimate_utm_crs()
    area = unary_union(list(g.to_crs(utm).buffer(within_m).to_crs(4326))).simplify(0.0001)
    return make_valid(area) if not area.is_valid else area  # simplifying a winding trail buffer can pinch it into a self-touching shape


def bbox_polygon(w, s, e, n):
    return box(w, s, e, n)


def _norm(name: str) -> str:
    return re.sub(r"\s+(county|parish|borough|census area)$", "", name.strip().lower())


def county(query: str, cache_dir: Path):
    """'San Luis Obispo, CA' (or 'San Luis Obispo County, CA') -> the county polygon from Census data."""
    m = re.match(r"^\s*(.+?)\s*,\s*([A-Za-z]{2})\s*$", query)
    if not m:
        raise SystemExit(f'County should look like "San Luis Obispo, CA", got {query!r}.')
    name, st = _norm(m.group(1)), m.group(2).upper()
    z = Path(cache_dir) / "census" / Path(COUNTY_URL).name
    if not z.exists():
        z.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading US county boundaries (12 MB, once)...", flush=True)
        r = requests.get(COUNTY_URL, timeout=120)
        r.raise_for_status()
        z.write_bytes(r.content)
    shp = next(n for n in zipfile.ZipFile(z).namelist() if n.endswith(".shp"))
    gdf = gpd.read_file(f"zip://{z}!{shp}")
    hit = gdf[(gdf["STUSPS"] == st) & (gdf["NAME"].map(_norm) == name)]
    if hit.empty:
        near = sorted(gdf[gdf["STUSPS"] == st]["NAME"])
        raise SystemExit(f"No county {query!r}. Counties in {st}: {', '.join(near[:60])}" if near else f"Unknown state {st!r}.")
    return unary_union(list(hit.to_crs(4326).geometry))
