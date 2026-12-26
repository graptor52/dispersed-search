"""`dispersed run`: find dispersed-camping candidates inside an area and write files for GIS and planning tools."""
import argparse
import dataclasses
import os
import shutil
import sys
from pathlib import Path

from . import export, osmfetch, region, settings
from .config import data_dir, for_res

DESCRIPTION = """\
Find flat, legal-by-default dispersed camping land (USFS and BLM) inside an area, scored on terrain (1 m lidar)
and road/trail access, and write the result as a GeoPackage plus KML / GeoJSON / GPX for CalTopo and similar tools.
United States only. The first run over new ground downloads elevation and OpenStreetMap data; reruns reuse it.

Every option can also live in a settings file (see `dispersed settings`); command-line options override the file."""


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="dispersed run", description=DESCRIPTION, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--settings", metavar="FILE", help="a settings file (TOML)")
    where = ap.add_argument_group("area (choose one)")
    where.add_argument("--county", metavar='"NAME, ST"', help='a US county, e.g. "San Luis Obispo, CA"')
    where.add_argument("--boundary", metavar="FILE", help="polygon file: GeoPackage, GeoJSON, Shapefile, KML...")
    where.add_argument("--bbox", type=float, nargs=4, metavar=("W", "S", "E", "N"), help="longitude/latitude box")
    where.add_argument("--route", metavar="FILE", help="a trail or route (GPX or any line file): search near it")
    where.add_argument("--within", metavar="DIST", help="with --route, how far from it to look: 500m, 2km, 1mi (default 2km)")
    ap.add_argument("--out", metavar="NAME", help="output path without extension, e.g. camping or ~/maps/slo")
    out = ap.add_argument_group("output")
    out.add_argument("--formats", help="comma list of gpkg,kml,geojson,gpx (default: all)")
    out.add_argument("--top", type=int, help="candidates per group in the KML/GeoJSON/GPX files (default 300); the GeoPackage keeps all")
    out.add_argument("--no-cells", dest="cells", action="store_const", const=False, help="leave the 25 m cell layer out of the GeoPackage (much smaller file)")
    rules = ap.add_argument_group("rules")
    rules.add_argument("--max-slope", type=float, help="steepest ground that counts as flat, in percent (default 8)")
    rules.add_argument("--min-patch", type=float, help="smallest flat patch to keep, in square metres (default 150 at 1 m)")
    rules.add_argument("--exclude", action="append", metavar="FILE", help="polygon file of ground to rule out (repeatable)")
    rules.add_argument("--wilderness", action=argparse.BooleanOptionalAction, default=None, help="include designated wilderness (on foot only; scored like the rest; default: include)")
    rules.add_argument("--units", choices=("imperial", "metric"), help="units in the KML, GeoJSON and GPX text (default imperial)")
    rules.add_argument("--access-from", choices=("auto", "route", "roads"), help="what access is measured to: your route (default when you search along one) or roads and trails")
    run = ap.add_argument_group("running")
    run.add_argument("--estimate", action="store_true", help="only report how much would be downloaded and how long it might take")
    run.add_argument("--workers", type=int, help="processes to use (default: your cores minus 2)")
    run.add_argument("--downloads", type=int, help="elevation tiles to download at once (default 12)")
    run.add_argument("--res", type=int, choices=[1, 10], help="elevation resolution in metres (default 1)")
    run.add_argument("--osm-pbf", metavar="FILE", help="use this OpenStreetMap extract instead of downloading one")
    run.add_argument("--data-dir", metavar="DIR", help="where downloads are kept (default ~/.dispersed, or $DISPERSED_DATA)")
    run.add_argument("--no-dem-cache", dest="dem_cache", action="store_const", const=False, help="do not keep elevation on disk (saves space, reruns re-download)")
    return ap


# command-line option -> settings name
FLAGS = {"county": "area.county", "boundary": "area.boundary", "bbox": "area.bbox", "route": "area.route", "within": "area.within",
         "out": "output.name", "top": "output.top", "cells": "output.cells", "max_slope": "terrain.max_slope_pct",
         "min_patch": "terrain.min_patch_m2", "res": "terrain.resolution_m", "wilderness": "land.wilderness", "access_from": "access.measure", "units": "output.units", "workers": "run.workers", "downloads": "run.downloads",
         "osm_pbf": "run.osm_pbf", "data_dir": "run.data_dir", "dem_cache": "run.dem_cache"}
AREA = ("area.county", "area.boundary", "area.bbox", "area.route")


def resolve(a) -> dict:
    """Settings file first, then command-line options on top; returns { 'section.key': value } with defaults filled in."""
    v = settings.load(a.settings) if a.settings else {}
    cli = {FLAGS[k]: getattr(a, k) for k in FLAGS if getattr(a, k, None) is not None}
    if a.formats:
        cli["output.formats"] = [f.strip() for f in a.formats.split(",") if f.strip()]
    if a.exclude:
        cli["land.exclude"] = list(a.exclude)
    if any(k in cli for k in AREA):  # an area given on the command line replaces the file's area
        v = {k: x for k, x in v.items() if k not in AREA}
    for k, x in cli.items():
        v[k] = settings.check(settings.BY_NAME[k], x, "command line")
    chosen = [k for k in AREA if v.get(k) is not None]
    if len(chosen) != 1:
        raise SystemExit("Choose exactly one area: --county, --boundary, --bbox or --route" + (f" (got {len(chosen)}: {', '.join(chosen)})." if chosen else "."))
    if not v.get("output.name"):
        raise SystemExit("Say where to write: --out NAME (for example --out ~/maps/slo).")
    return {s.name: v.get(s.name, s.default) for s in settings.SCHEMA}


def resolve_values(v: dict) -> dict:
    """Validated { 'section.key': value } (as the app builds them) with defaults filled in; no output name needed."""
    chosen = [k for k in AREA if v.get(k) is not None]
    if len(chosen) != 1:
        raise SystemExit("Choose an area first.")
    return {s.name: v.get(s.name, s.default) for s in settings.SCHEMA}


def area_polygon(v: dict, cache_dir: Path):
    if v["area.county"]:
        return region.county(v["area.county"], cache_dir)
    if v["area.boundary"]:
        return region.load_boundary(v["area.boundary"])
    if v["area.route"]:
        return region.route_buffer(v["area.route"], region.parse_distance(v["area.within"]))
    return region.bbox_polygon(*v["area.bbox"])


def _fmt_time(minutes: float) -> str:
    return f"{minutes:.0f} min" if minutes < 90 else f"{minutes / 60:.1f} h"


def plan(v: dict):
    """(config, area polygon, exclusion polygon or None, formats) for resolved settings."""
    if v["run.data_dir"]:
        os.environ["DISPERSED_DATA"] = str(Path(v["run.data_dir"]).expanduser())
    data = data_dir()
    bad = set(v["output.formats"]) - set(export.FORMATS)
    if bad:
        raise SystemExit(f"Unknown format {sorted(bad)}; choose from {', '.join(export.FORMATS)}.")
    area = area_polygon(v, data / "cache")
    w, s, e, n = area.bounds
    if not (-180 <= w and e <= -60 and 17 <= s and n <= 72):
        raise SystemExit("This area is outside the United States; the land and elevation data used here are US-only.")
    over = settings.config_overrides(v)
    if v["terrain.roadside_slope_pct"] is None and float(v["terrain.resolution_m"]) <= 2:
        over["roadside_slope_pct"] = round(over.get("max_slope_pct", 8.0) * 1.5, 1)  # follows the slope limit you chose
    over["bbox"] = (round(w - 0.007, 4), round(s - 0.007, 4), round(e + 0.007, 4), round(n + 0.007, 4))
    if not v["land.wilderness"]:
        over["wilderness_designations"] = {}
    cfg = for_res(float(v["terrain.resolution_m"]), **over)
    if v["run.osm_pbf"]:
        cfg = dataclasses.replace(cfg, osm_pbf=Path(v["run.osm_pbf"]).expanduser())
    excl = None
    if v["land.exclude"]:
        from shapely.ops import unary_union
        excl = unary_union([region.load_boundary(f) for f in v["land.exclude"]])
    return cfg, area, excl, v["output.formats"]


def estimate_info(cfg, area, excl, data, have_pbf: bool) -> dict:
    """The size of a job as numbers: area, tiles, download size and time range, free disk, and the OpenStreetMap extract."""
    from . import pipeline
    est = pipeline.estimate(cfg, area, excl)
    info = {**est, "minutes_lo": est["tiles"] * 1.0 / 60, "minutes_hi": est["tiles"] * 3.5 / 60, "cache": str(data / "cache"),
            "free_gb": shutil.disk_usage(data if data.exists() else Path.home()).free / 1e9, "osm": None}
    if not have_pbf:
        ext = osmfetch.pick(osmfetch._index(data), area)
        have = (data / "osm" / f"{ext['id']}.osm.pbf").exists()
        info["osm"] = {"name": ext["name"], "have": have, "mb": None if have else osmfetch.size_mb(ext["url"])}
    return info


def report_estimate(cfg, area, excl, data, have_pbf: bool):
    i = estimate_info(cfg, area, excl, data, have_pbf)
    print(f"\nArea: {i['legal_km2']:,.0f} km2 of USFS/BLM land, in {i['tiles']} elevation tiles ({i['tile_km']:g} km square).")
    mb = i["download_mb"]
    size = f"{mb * 1000:.0f} KB" if mb < 1 else f"{mb:.0f} MB" if mb < 1000 else f"{mb / 1000:.1f} GB"
    print(f"First run: about {size} of elevation to download and keep in {i['cache']} ({i['free_gb']:.0f} GB free).")
    print(f"           roughly {_fmt_time(i['minutes_lo'])} to {_fmt_time(i['minutes_hi'])} on a fast connection; ground already cached is skipped.")
    if i["osm"]:
        o = i["osm"]
        print(f"OpenStreetMap: {o['name']} extract, " + ("already downloaded." if o["have"] else f"~{o['mb']:.0f} MB to download once."))
    return i


def access_route(v: dict):
    """The route to measure access from (lon/lat lines), or None to measure it from roads and trails."""
    mode = v.get("access.measure") or "auto"
    if mode == "route" and not v["area.route"]:
        raise SystemExit("access.measure = route needs a route: give --route (or use access.measure = roads).")
    return region.route_lines(v["area.route"]) if v["area.route"] and mode in ("auto", "route") else None


def execute(v: dict):
    """Run (or estimate) resolved settings. Used by `dispersed run`."""
    cfg, area, excl, formats = plan(v)
    data = data_dir()
    if v.get("estimate"):
        report_estimate(cfg, area, excl, data, bool(v["run.osm_pbf"]))
        return None
    from . import pipeline
    if not v["run.osm_pbf"]:
        cfg = dataclasses.replace(cfg, osm_pbf=osmfetch.ensure(area, data))
    result = pipeline.run(cfg, boundary=area, viewer=False, exclude=excl, route=access_route(v))
    out = Path(v["output.name"]).expanduser()
    files = export.write_all(out, result, formats, top=v["output.top"], cells=v["output.cells"], units=v["output.units"])
    export.write_search_area(out, area, excl, region.route_lines(v["area.route"]) if v["area.route"] else None)
    sp = result["spots"]
    print(f"\n{len(sp)} candidate patches ({int((sp['wild'] == 1).sum())} in wilderness). Best ones:")
    for _, r in sp.sort_values("rank").head(5).iterrows():
        print(f"  #{int(r['rank'])}  score {r['score']:.0f}  {r['area_m2']:,.0f} m2  {r.geometry.y:.5f}, {r.geometry.x:.5f}")
    print("\nWrote:")
    for f in files:
        print(f"  {f}  ({f.stat().st_size / 1e6:.1f} MB)")
    print("\nCandidates only: check current USFS/BLM orders, fire restrictions and the ground before you go.")
    return files


def main(argv=None):
    a = build_parser().parse_args(argv)
    v = resolve(a)
    v["estimate"] = a.estimate
    execute(v)


def app_main(args) -> int:
    """`dispersed` / `dispersed app` start the local app; `dispersed open RESULT.gpkg` starts it on a finished result."""
    ap = argparse.ArgumentParser(prog="dispersed app" if not args[:1] == ["open"] else "dispersed open",
                                 description="Open the dispersed app in your browser (everything runs on this computer).")
    if args[:1] == ["open"]:
        ap.add_argument("result", help="a .gpkg written by dispersed run")
    ap.add_argument("--port", type=int, default=8421)
    ap.add_argument("--no-browser", action="store_true", help="print the address instead of opening it")
    a = ap.parse_args(args[1:])
    from .app import server
    return server.main(getattr(a, "result", None), a.port, not a.no_browser)


def main_entry():
    """Console script `dispersed`."""
    args = sys.argv[1:]
    if not args or args[0] in ("app", "open") or (args[0].startswith("--") and args[0] not in ("--help",)):
        return app_main(args if not args or args[0] in ("app", "open") else ["app"] + args)
    if args[:1] == ["run"]:
        return main(args[1:])
    if args[:1] == ["settings"]:
        sys.stdout.write(settings.template())
        return 0
    if args[:1] == ["viewer"]:
        from .pipeline import main as viewer_main
        sys.argv = ["dispersed viewer"] + args[1:]
        return viewer_main()
    print("usage: dispersed                  open the app in your browser (pick an area, run, explore the result)\n"
          "       dispersed open RESULT.gpkg  explore a finished result in the app\n"
          "       dispersed run (--county \"NAME, ST\" | --boundary FILE | --route FILE | --bbox W S E N) --out NAME [options]\n"
          "       dispersed settings        print a settings file template (use: dispersed run --settings FILE)\n"
          "       dispersed run --help      all options\n"
          "       dispersed viewer --help   data for the web viewer (advanced)")
    return 0 if not args or args[0] in ("-h", "--help") else 2


if __name__ == "__main__":
    main()
