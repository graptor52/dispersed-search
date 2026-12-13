"""`dispersed run`: find dispersed-camping candidates inside an area and write files for GIS and planning tools."""
import argparse
import dataclasses
import os
import shutil
import sys
from pathlib import Path

from . import export, osmfetch, region
from .config import data_dir, for_res

DESCRIPTION = """\
Find flat, legal-by-default dispersed camping land (USFS and BLM) inside an area, scored on terrain (1 m lidar)
and road/trail access, and write the result as a GeoPackage plus KML / GeoJSON / GPX for CalTopo and similar tools.
United States only. The first run over new ground downloads elevation and OpenStreetMap data; reruns reuse it."""


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="dispersed run", description=DESCRIPTION, formatter_class=argparse.RawDescriptionHelpFormatter)
    where = ap.add_argument_group("area (choose one)")
    g = where.add_mutually_exclusive_group(required=True)
    g.add_argument("--boundary", metavar="FILE", help="polygon file: GeoPackage, GeoJSON, Shapefile, KML...")
    g.add_argument("--county", metavar='"NAME, ST"', help='a US county, e.g. "San Luis Obispo, CA"')
    g.add_argument("--bbox", type=float, nargs=4, metavar=("W", "S", "E", "N"), help="longitude/latitude box")
    ap.add_argument("--out", required=True, metavar="NAME", help="output path without extension, e.g. camping or ~/maps/slo")
    out = ap.add_argument_group("output")
    out.add_argument("--formats", default=",".join(export.FORMATS), help="comma list of gpkg,kml,geojson,gpx (default: all)")
    out.add_argument("--top", type=int, default=300, help="candidates per group in the KML/GeoJSON/GPX files (default 300); the GeoPackage keeps all")
    out.add_argument("--no-cells", action="store_true", help="leave the 25 m cell layer out of the GeoPackage (much smaller file)")
    rules = ap.add_argument_group("rules")
    rules.add_argument("--max-slope", type=float, help="steepest ground that counts as flat, in percent (default 8)")
    rules.add_argument("--min-patch", type=float, help="smallest flat patch to keep, in square metres (default 150 at 1 m)")
    run = ap.add_argument_group("running")
    run.add_argument("--estimate", action="store_true", help="only report how much would be downloaded and how long it might take")
    run.add_argument("--workers", type=int, help="processes to use (default: your cores minus 2)")
    run.add_argument("--res", type=float, default=1.0, choices=[1.0, 10.0], help="elevation resolution in metres (default 1)")
    run.add_argument("--osm-pbf", metavar="FILE", help="use this OpenStreetMap extract instead of downloading one")
    run.add_argument("--data-dir", metavar="DIR", help="where downloads are kept (default ~/.dispersed, or $DISPERSED_DATA)")
    run.add_argument("--no-dem-cache", action="store_true", help="do not keep elevation on disk (saves space, reruns re-download)")
    return ap


def _area(a, cache_dir):
    if a.boundary:
        return region.load_boundary(a.boundary)
    if a.county:
        return region.county(a.county, cache_dir)
    w, s, e, n = a.bbox
    if not (w < e and s < n):
        raise SystemExit("--bbox is W S E N with west < east and south < north.")
    return region.bbox_polygon(w, s, e, n)


def _fmt_time(minutes: float) -> str:
    return f"{minutes:.0f} min" if minutes < 90 else f"{minutes / 60:.1f} h"


def main(argv=None):
    a = build_parser().parse_args(argv)
    if a.data_dir:
        os.environ["DISPERSED_DATA"] = str(Path(a.data_dir).expanduser())
    data = data_dir()
    formats = [f.strip() for f in a.formats.split(",") if f.strip()]
    bad = set(formats) - set(export.FORMATS)
    if bad:
        raise SystemExit(f"Unknown format {sorted(bad)}; choose from {', '.join(export.FORMATS)}.")

    area = _area(a, data / "cache")
    w, s, e, n = area.bounds
    if not (-180 <= w and e <= -60 and 17 <= s and n <= 72):
        raise SystemExit("This area is outside the United States; the land and elevation data used here are US-only.")
    bbox = (round(w - 0.0005, 4), round(s - 0.0005, 4), round(e + 0.0005, 4), round(n + 0.0005, 4))
    over = {"bbox": bbox}
    if a.max_slope:
        over["max_slope_pct"] = a.max_slope
    if a.min_patch:
        over["min_patch_m2"] = a.min_patch
    if a.workers:
        over["workers"] = a.workers
    if a.no_dem_cache:
        over["dem_cache"] = False
    cfg = for_res(a.res, **over)
    if a.osm_pbf:
        cfg = dataclasses.replace(cfg, osm_pbf=Path(a.osm_pbf).expanduser())

    from . import pipeline  # imported late: it pulls in the heavy dependencies
    if a.estimate:
        est = pipeline.estimate(cfg, area)
        ext = None if a.osm_pbf else osmfetch.pick(osmfetch._index(data), area)
        have = ext and (data / "osm" / f"{ext['id']}.osm.pbf").exists()
        mb = est["download_mb"]
        free = shutil.disk_usage(data if data.exists() else Path.home()).free / 1e9
        print(f"\nArea: {est['legal_km2']:,.0f} km2 of USFS/BLM land, in {est['tiles']} elevation tiles ({est['tile_km']:g} km square).")
        print(f"First run: about {mb / 1000:.1f} GB of elevation to download and keep in {data / 'cache'} ({free:.0f} GB free).")
        print(f"           roughly {_fmt_time(est['tiles'] * 1.0 / 60)} to {_fmt_time(est['tiles'] * 3.5 / 60)} on a fast connection; ground already cached is skipped.")
        if ext:
            print(f"OpenStreetMap: {ext['name']} extract, " + ("already downloaded." if have else f"~{osmfetch.size_mb(ext['url']):.0f} MB to download once."))
        return

    if not a.osm_pbf:
        cfg = dataclasses.replace(cfg, osm_pbf=osmfetch.ensure(area, data))
    result = pipeline.run(cfg, boundary=area, viewer=False)
    out = Path(a.out).expanduser()
    files = export.write_all(out, result, formats, top=a.top, cells=not a.no_cells)
    sp = result["spots"]
    ordinary = sp[sp["wild"] == 0].sort_values("rank")
    print(f"\n{len(sp)} candidate patches ({int((sp['wild'] == 1).sum())} in wilderness). Best ordinary ones:")
    for _, r in ordinary.head(5).iterrows():
        print(f"  #{int(r['rank'])}  score {r['score']:.0f}  {r['area_m2']:,.0f} m2  {r.geometry.y:.5f}, {r.geometry.x:.5f}")
    print("\nWrote:")
    for f in files:
        print(f"  {f}  ({f.stat().st_size / 1e6:.1f} MB)")
    print("\nCandidates only: check current USFS/BLM orders, fire restrictions and the ground before you go.")


if __name__ == "__main__":
    main()


def main_entry():
    """Console script `dispersed`: `dispersed run ...` for the tool, `dispersed viewer ...` for the web viewer's data."""
    args = sys.argv[1:]
    if args[:1] == ["run"]:
        return main(args[1:])
    if args[:1] == ["viewer"]:
        from .pipeline import main as viewer_main
        sys.argv = ["dispersed viewer"] + args[1:]
        return viewer_main()
    print("usage: dispersed run (--boundary FILE | --county \"NAME, ST\" | --bbox W S E N) --out NAME [options]\n"
          "       dispersed run --help      all options\n"
          "       dispersed viewer --help   data for the web viewer (advanced)")
    return 0 if not args or args[0] in ("-h", "--help") else 2
