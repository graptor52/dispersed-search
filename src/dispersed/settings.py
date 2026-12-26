"""Settings files: every option of `dispersed run` in one TOML file you can keep, edit and share.

    dispersed settings > my.toml        # a commented template with every setting and its default
    dispersed run --settings my.toml    # command-line options override the file

The table below is the single source for validation, the template and the README's option list.
"""
import difflib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib


@dataclass(frozen=True)
class S:
    section: str
    key: str
    kind: str          # float int bool str path list paths bbox choice
    default: object
    help: str
    lo: float = None
    hi: float = None
    choices: tuple = ()

    @property
    def name(self):
        return f"{self.section}.{self.key}"


SCHEMA = [
    S("area", "county", "str", None, 'A US county, e.g. "San Luis Obispo, CA".'),
    S("area", "boundary", "path", None, "A polygon file (GeoPackage, GeoJSON, Shapefile, KML)."),
    S("area", "bbox", "bbox", None, "A longitude/latitude box: [west, south, east, north]."),
    S("area", "route", "path", None, "A trail or route (GPX, GeoJSON, ...): search within `within` of it."),
    S("area", "within", "str", "2km", "How far from the route to look, e.g. 500m, 2km, 1mi."),
    S("output", "name", "str", None, "Output path without an extension, e.g. ~/maps/slo."),
    S("output", "formats", "list", ["gpkg", "kml", "geojson", "gpx"], "Files to write: gpkg, kml, geojson, gpx."),
    S("output", "top", "int", 300, "Candidates per group in the KML, GeoJSON and GPX files.", 1, 100000),
    S("output", "units", "choice", "imperial", "Units in the text of the KML, GeoJSON and GPX files: imperial (feet, square feet) or metric (metres).", choices=("imperial", "metric")),
    S("output", "cells", "bool", True, "Include the 25 m cell layer in the GeoPackage (large)."),
    S("terrain", "max_slope_pct", "float", 8.0, "Steepest ground that counts as flat, in percent.", 1, 30),
    S("terrain", "min_patch_m2", "float", None, "Smallest flat patch to keep, in m2 (default 150 at 1 m, 300 at 10 m).", 10, 100000),
    S("terrain", "roadside_min_patch_m2", "float", None, "Smallest flat patch to keep when it is beside a road or trail, in m2: catches turnouts and pullouts (default 30 at 1 m, off at 10 m; 0 turns it off).", 0, 100000),
    S("terrain", "roadside_slope_pct", "float", None, "Steepest slope that still counts as flat when it is beside a road or trail, in percent: campsites are often graded pads with sloped edges (default 12 at 1 m, off at 10 m; 0 = off, must exceed max_slope_pct).", 0, 40),
    S("terrain", "roadside_distance_m", "float", 30.0, "How close to a mapped road or trail counts as beside it, in metres. Mapped lines are often 10 to 20 m off the real road.", 1, 500),
    S("terrain", "resolution_m", "choice", 1, "Elevation resolution in metres. 10 is faster but cannot resolve small flat spots.", choices=(1, 10)),
    S("access", "measure", "choice", "auto", "What access means. auto: the distance to your route when you search along one, otherwise to roads and trails. route: always the distance to your route (backpacking). roads: always roads and trails.", choices=("auto", "route", "roads")),
    S("access", "road_decay_m", "float", 400.0, "Distance at which road access falls to 37%. Larger = remote ground still scores well. When access is measured to your route, this is the distance that applies to the route.", 10, 20000),
    S("access", "trail_decay_m", "float", 800.0, "Same for trails.", 10, 20000),
    S("access", "trail_factor", "float", 0.6, "How much trail-only access counts compared with a road (0 to 1).", 0, 1),
    S("score", "terrain", "float", 0.55, "Relative weight of the terrain score in the combined score (only the ratio to access matters).", 0, 100),
    S("score", "access", "float", 0.45, "Relative weight of the access score. Terrain and access are rescaled to add up to 1.", 0, 100),
    S("score", "flat", "float", 0.64, "Within the terrain score: relative weight of how flat the ground is.", 0, 100),
    S("score", "size", "float", 0.36, "Within the terrain score: relative weight of how big the patch is.", 0, 100),
    S("land", "wilderness", "bool", True, "Include designated wilderness (on foot only; marked, but scored like everything else)."),
    S("land", "exclude", "paths", [], "Polygon files of ground to rule out (fire closures, private land, a no-go zone)."),
    S("land", "highway_buffer_m", "float", 150.0, "No candidates this close to a motorway, trunk or primary road.", 0, 5000),
    S("land", "secondary_road_buffer_m", "float", 60.0, "No candidates this close to a secondary road.", 0, 5000),
    S("land", "developed_buffer_m", "float", 25.0, "Buffer around developed land mapped as points or lines.", 0, 1000),
    S("run", "workers", "int", None, "Processes to use (default: cores minus 2).", 1, 256),
    S("run", "downloads", "int", 12, "Elevation tiles to download at once, ahead of the processing. More is faster until the server or your connection pushes back.", 1, 64),
    S("run", "osm_pbf", "path", None, "Use this OpenStreetMap extract instead of downloading one."),
    S("run", "data_dir", "path", None, "Where downloads are kept (default ~/.dispersed)."),
    S("run", "dem_cache", "bool", True, "Keep elevation on disk so reruns skip the download."),
]
BY_NAME = {s.name: s for s in SCHEMA}

# settings key -> field of config.Config
CONFIG_FIELD = {
    "terrain.max_slope_pct": "max_slope_pct", "terrain.min_patch_m2": "min_patch_m2", "terrain.roadside_min_patch_m2": "roadside_min_patch_m2", "terrain.roadside_distance_m": "roadside_m", "terrain.roadside_slope_pct": "roadside_slope_pct",
    "access.road_decay_m": "road_decay_m", "access.trail_decay_m": "trail_decay_m", "access.trail_factor": "trail_factor",
    "score.terrain": "w_terrain", "score.access": "w_access", "score.flat": "w_flat", "score.size": "w_size",
    "land.highway_buffer_m": "major_road_buffer_m", "land.secondary_road_buffer_m": "secondary_road_buffer_m",
    "land.developed_buffer_m": "developed_buffer_m", "run.workers": "workers", "run.downloads": "downloads", "run.dem_cache": "dem_cache",
}


class SettingsError(SystemExit):
    pass


def check(s: S, v, where: str, base: Path = None):
    """Validate one value against its setting; returns it in its final form (paths resolved against `base`)."""
    def bad(msg):
        raise SettingsError(f"{where}: {s.name} {msg}")
    k = s.kind
    if k in ("float", "int"):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or (k == "int" and int(v) != v):
            bad(f"must be a {'whole ' if k == 'int' else ''}number, got {v!r}")
        if (s.lo is not None and v < s.lo) or (s.hi is not None and v > s.hi):
            bad(f"must be between {s.lo:g} and {s.hi:g}, got {v:g}")
        return int(v) if k == "int" else float(v)
    if k == "bool":
        if not isinstance(v, bool):
            bad(f"must be true or false, got {v!r}")
        return v
    if k == "str":
        if not isinstance(v, str) or not v.strip():
            bad(f"must be text, got {v!r}")
        return v
    if k == "choice":
        if v not in s.choices:
            bad(f"must be one of {', '.join(map(str, s.choices))}, got {v!r}")
        return v
    if k == "bbox":
        if not (isinstance(v, (list, tuple)) and len(v) == 4 and all(isinstance(x, (int, float)) for x in v) and v[0] < v[2] and v[1] < v[3]):
            bad("must be [west, south, east, north] with west < east and south < north")
        return tuple(float(x) for x in v)
    if k in ("path", "paths"):
        items = [v] if k == "path" else v
        if (k == "path" and not isinstance(v, str)) or (k == "paths" and not (isinstance(v, list) and all(isinstance(x, str) for x in v))):
            bad("must be " + ("a file path" if k == "path" else "a list of file paths") + f", got {v!r}")
        res = [str((base / Path(x).expanduser()) if base and not Path(x).expanduser().is_absolute() else Path(x).expanduser()) for x in items]
        return res[0] if k == "path" else res
    if k == "list":
        if not (isinstance(v, list) and v and all(isinstance(x, str) for x in v)):
            bad(f"must be a list of names, got {v!r}")
        return v
    raise AssertionError(k)


def load(path) -> dict:
    """{ 'section.key': value } for the settings present in the file (validated). Unknown names are an error with a hint."""
    p = Path(path).expanduser()
    if not p.exists():
        raise SettingsError(f"Settings file not found: {p}")
    try:
        raw = tomllib.loads(p.read_text())
    except tomllib.TOMLDecodeError as e:
        raise SettingsError(f"{p.name} is not valid TOML: {e}")
    out = {}
    for sec, tbl in raw.items():
        if not isinstance(tbl, dict):
            raise SettingsError(f"{p.name}: put {sec!r} under a [section]. Run `dispersed settings` to see the layout.")
        for key, v in tbl.items():
            name = f"{sec}.{key}"
            if name not in BY_NAME:
                near = difflib.get_close_matches(name, BY_NAME, n=1) or difflib.get_close_matches(key, [s.key for s in SCHEMA], n=1)
                hint = f" Did you mean {[n for n in BY_NAME if n == near[0] or n.endswith('.' + near[0])][0]!r}?" if near else ""
                raise SettingsError(f"{p.name}: unknown setting {name!r}.{hint}")
            out[name] = check(BY_NAME[name], v, p.name, p.parent)
    return out


def _toml(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml(x) for x in v) + "]"
    if isinstance(v, str):
        return json.dumps(v)
    return repr(v)


def template() -> str:
    """A commented file with every setting at its default, grouped by section. Nothing in it takes effect until uncommented."""
    lines = ["# dispersed settings. Uncomment and edit what you need; everything else keeps its default.",
             "# Use with: dispersed run --settings this-file.toml   (command-line options override this file)", ""]
    cur = None
    for s in SCHEMA:
        if s.section != cur:
            cur = s.section
            lines += ["", f"[{cur}]"]
        d = "(none)" if s.default in (None, []) else _toml(s.default)
        lines += [f"# {s.help}" + (f" Choose from {', '.join(map(str, s.choices))}." if s.choices else "") + (f" Default: {d}." if s.default not in (None, []) else ""),
                  f"# {s.key} = {_toml(s.default) if s.default not in (None, []) else _example(s)}"]
    return "\n".join(lines) + "\n"


def _example(s: S) -> str:
    return {"str": '"..."', "path": '"file.geojson"', "paths": '["closure.gpkg"]', "bbox": "[-120.4, 35.2, -120.2, 35.4]", "int": "4", "float": "1.0", "list": '["gpkg", "kml"]'}.get(s.kind, "...")


def dumps(values: dict) -> str:
    """Write the given { 'section.key': value } as a settings file (only what is set)."""
    lines = ["# written by dispersed. See `dispersed settings` for every setting."]
    cur = None
    for s in SCHEMA:
        if s.name in values and values[s.name] is not None:
            if s.section != cur:
                cur = s.section
                lines += ["", f"[{cur}]"]
            lines.append(f"{s.key} = {_toml(values[s.name])}")
    return "\n".join(lines) + "\n"


def config_overrides(values: dict) -> dict:
    """Config fields for the settings that map straight onto it, with the score weights rescaled to add to 1."""
    over = {CONFIG_FIELD[k]: v for k, v in values.items() if k in CONFIG_FIELD and v is not None}
    from .config import Config
    for a, b in (("w_terrain", "w_access"), ("w_flat", "w_size")):
        if a in over or b in over:
            wa, wb = over.get(a, getattr(Config, a)), over.get(b, getattr(Config, b))
            if wa + wb <= 0:
                raise SettingsError(f"score weights {a[2:]} and {b[2:]} cannot both be 0")
            over[a], over[b] = wa / (wa + wb), wb / (wa + wb)
    return over
