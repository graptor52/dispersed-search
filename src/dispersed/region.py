"""Where to run: a boundary file, a US county, or a bounding box -> one lon/lat polygon."""
import re
import zipfile
from pathlib import Path

import geopandas as gpd
import pyogrio
import requests
from shapely.geometry import box
from shapely.ops import unary_union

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
