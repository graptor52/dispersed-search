"""End-to-end run: land + terrain + access -> scored spots (GeoJSON)."""
import argparse
import dataclasses
import json
import multiprocessing.util
import time
from concurrent.futures import ProcessPoolExecutor

import geopandas as gpd
import numpy as np
from shapely.ops import unary_union
from shapely.geometry import Point, box

from . import access, bins, blocks, canopy, developed, land, rules, terrain, tiles, water
from .config import Config, for_res
from .score import access_score, combine, heat_weight, score_stats, terrain_scores


_W = {}


def _init_worker(cfg, ctx_args, grid, wanted, halo):
    """Per worker process: its own copy of the vector data (and nearest-feature indexes) and its own elevation source."""
    _W.update(cfg=cfg, ctx=blocks.Context(*ctx_args), grid=grid, halo=halo,
              source=terrain.make_source(cfg, grid, wanted, prefetch_tiles=False))
    # close remote files before the interpreter tears down (otherwise every worker prints "Error in sys.excepthook")
    multiprocessing.util.Finalize(None, _W["source"].close, exitpriority=10)


def _tile_task(ij):
    i, j = ij
    cfg, grid, halo = _W["cfg"], _W["grid"], _W["halo"]
    bc = grid.bc
    row0, col0, n = j * bc - halo, i * bc - halo, bc + 2 * halo
    dem = _W["source"].window(row0, col0, n, n)
    return blocks.process_block(cfg, _W["ctx"], dem, grid.window_transform(row0, col0), (halo, halo + bc, halo, halo + bc))


def _legal_land(cfg: Config, boundary=None, exclude=None):
    """Legal land and inholdings, cut to the boundary polygon (or to the bbox when there is none).
    `exclude` (a lon/lat polygon) is ground the user rules out: it is removed from the legal land."""
    legal, inholdings = land.fetch_legal_land(cfg)
    cut = boundary if boundary is not None else box(*cfg.bbox)
    legal = legal.clip(cut)  # trim giant polygons
    if legal.empty:
        raise SystemExit("No Forest Service or BLM land open to dispersed camping was found in this area. "
                         "Check that it is in the United States and includes some national forest or BLM land.")
    if exclude is not None and not exclude.is_empty:
        legal = legal.assign(geometry=legal.geometry.difference(exclude))
        legal = legal[~legal.geometry.is_empty]
        if legal.empty:
            raise SystemExit("Your excluded areas cover all of the Forest Service and BLM land in this area.")
    inholdings = inholdings.assign(geometry=inholdings.geometry.intersection(cut))
    return legal, inholdings[~inholdings.geometry.is_empty]


def estimate(cfg: Config, boundary=None, exclude=None) -> dict:
    """What a run would have to process, without downloading elevation: area, 2 km tiles and download size."""
    legal, _ = _legal_land(cfg, boundary, exclude)
    grid = terrain.Grid(cfg)
    wanted = terrain.wanted_tiles(grid, legal.to_crs(cfg.crs), cfg.halo_m)
    tiles_n = len(set(wanted))
    km2 = float(legal.to_crs(cfg.crs).area.sum()) / 1e6
    per_tile_mb = 15.0 * (cfg.block_cells * cfg.cell_m / 2000) ** 2 if cfg.cell_m <= 2 else 1.0
    return {"legal_km2": km2, "tiles": tiles_n, "tile_km": cfg.block_cells * cfg.cell_m / 1000, "download_mb": tiles_n * per_tile_mb}


def run(cfg: Config, boundary=None, viewer: bool = True, exclude=None) -> dict:
    """Analyse cfg.bbox (cut to `boundary`, a lon/lat shapely polygon, when given).
    viewer=True also writes the web viewer's files (tiles, overlays) to cfg.out_dir; the `run` command passes False."""
    t0 = time.time()
    if viewer:
        cfg.out_dir.mkdir(parents=True, exist_ok=True)

    print("Land (PAD-US + ownership)...", flush=True)
    legal, inholdings = _legal_land(cfg, boundary, exclude)

    print("Roads/trails (OSM)...", flush=True)
    region = unary_union(list(legal.geometry))  # OSM is fetched only near legal land
    roads = access.fetch_roads(cfg, region)
    print("Water (OSM)...", flush=True)
    lakes, streams = water.fetch_water(cfg, region)
    print("Developed land (OSM)...", flush=True)
    dev = developed.fetch_developed(cfg, region)
    print("Motor vehicle use map (USFS MVUM)...", flush=True)
    mvum = access.fetch_mvum(cfg)
    rule_list = rules.load_rules(cfg.rules_path)

    legal_utm = legal.to_crs(cfg.crs)
    grid = terrain.Grid(cfg)
    wanted = set(terrain.wanted_tiles(grid, legal_utm, cfg.halo_m))
    halo = int(np.ceil(cfg.halo_m / cfg.cell_m))
    bc = grid.bc
    print(f"DEM {cfg.cell_m:g} m: {len(wanted)} of {grid.nx * grid.ny} tiles touch legal land", flush=True)

    terrain.make_source(cfg, grid, wanted)  # in the parent: downloads tiles / looks up the 1 m products once, before the workers start
    order = sorted(wanted, key=lambda t: (t[1], t[0]))
    ctx_args = (legal_utm, roads.to_crs(cfg.crs), lakes.to_crs(cfg.crs), streams.to_crs(cfg.crs), rule_list,
                mvum.to_crs(cfg.crs), developed.to_mask_polygons(dev.to_crs(cfg.crs), cfg.developed_buffer_m))
    rows, cell_rows, applied = [], [], set()
    ts = time.time()
    # Tiles are independent (a tile owns the patches whose top-left cell is inside it), so they run in parallel;
    # results come back in tile order, which keeps patch ids identical to a serial run.
    with ProcessPoolExecutor(max(1, cfg.workers), initializer=_init_worker, initargs=(cfg, ctx_args, grid, wanted, halo)) as ex:
        for k, ((i, j), (out, app, cells)) in enumerate(zip(order, ex.map(_tile_task, order, chunksize=1)), 1):
            for c in cells:
                c["pid"] = len(rows) + c["k"] + 1  # global patch id (ids follow row order)
            cell_rows += cells
            rows += out
            applied.update(app)
            print(f"  tile {k}/{len(wanted)} ({i},{j}): {len(out)} patches, {time.time() - ts:.0f}s", flush=True)
            ts = time.time()
    print(f"  rules in effect: {sorted(applied) or 'none'}", flush=True)
    if cfg.purge_dem:
        print(f"  purged {terrain.purge_tiles(cfg, grid, wanted)} cached DEM tiles", flush=True)
    n = len(rows)
    if n == 0:
        raise SystemExit("No flat patches found on legal land in this bbox.")

    area = np.array([r["area_m2"] for r in rows])
    mean_slope = np.array([r["mean_slope_pct"] for r in rows])
    d_r = np.array([r["dist_road_m"] for r in rows])
    d_t = np.array([r["dist_trail_m"] for r in rows])
    d_w = np.array([r["dist_water_m"] for r in rows])
    finite = lambda a: np.where(np.isfinite(a), np.round(a), np.nan)  # noqa: E731  (NaN -> null)

    # Per-cell scores first: a patch is only as good as its best cell, not its average.
    pid = np.array([c["pid"] for c in cell_rows])
    cd_r = np.array([c["dist_road_m"] for c in cell_rows])
    cd_t = np.array([c["dist_trail_m"] for c in cell_rows])
    c_terrain = terrain_scores(np.array([c["mean_slope_pct"] for c in cell_rows]), area[pid - 1], cfg)["terrain_score"]
    c_access = access_score(cd_r, cd_t, cfg)
    c_score = combine(c_terrain, c_access, cfg)
    # Roll cells up to patches without hiding falloff: a patch has a typical score (area-weighted
    # mean over its cells), a best score, and a breakdown of how much of it has near / middling / far
    # access. Single numbers can't describe "great flat ground that gets remote toward one end".
    w = np.array([c["cell_m2"] for c in cell_rows])
    tot = np.bincount(pid, weights=w, minlength=n + 1)
    typical = np.bincount(pid, weights=w * c_score, minlength=n + 1) / np.maximum(tot, 1)
    best = np.full(n + 1, -1.0)
    np.maximum.at(best, pid, c_score)
    share = lambda m: np.round(100 * np.bincount(pid, weights=w * m, minlength=n + 1) / np.maximum(tot, 1))  # noqa: E731
    near, far = c_access >= 70, c_access < 40  # ~within 140 m of a road / farther than ~370 m
    far_m = np.zeros(n + 1)
    np.maximum.at(far_m, pid, np.where(np.isfinite(cd_r), cd_r, 0))
    eff_area = np.bincount(pid, weights=w * c_score / 100, minlength=n + 1)  # quality-weighted area
    tsc = terrain_scores(mean_slope, area, cfg)
    best_access = access_score(d_r, d_t, cfg)

    spots = gpd.GeoDataFrame({
        "id": np.arange(1, n + 1), "area_m2": np.round(area), "mean_slope_pct": np.round(mean_slope, 1),
        "elev_m": np.round([r["elev_m"] for r in rows]), "dist_road_m": finite(d_r),
        "dist_trail_m": finite(d_t), "dist_water_m": finite(d_w),
        "road_class": [r["road_class"] for r in rows], "road_status": [r["road_status"] for r in rows],
        "land_owner": [r["owner"] for r in rows],
        "score": np.round(typical[1:], 1), "score_best": np.round(best[1:], 1),
        "acc_near_pct": share(near)[1:], "acc_far_pct": share(far)[1:], "max_dist_road_m": np.round(far_m[1:]),
        "terrain_score": np.round(tsc["terrain_score"], 1),
        "flat_score": np.round(tsc["flat_score"], 1), "size_score": np.round(tsc["size_score"], 1),
        "access_score": np.round(best_access, 1), "heat_weight": np.round(heat_weight(eff_area[1:]), 3),
    }, geometry=[Point(r["x"], r["y"]) for r in rows], crs=cfg.crs).to_crs(4326)
    spots["land_designation"] = land.designation_at(legal, spots.geometry)
    print("Tree canopy (NLCD TCC)...", flush=True)
    spots["canopy_pct"] = np.round(canopy.sample_canopy(cfg, spots.geometry))
    # Wilderness is on foot only, so access does not apply: it is ranked on its own, by terrain alone.
    spots["wild"] = (spots["land_designation"] != "").astype(int)
    spots["rank"] = spots.assign(k=np.where(spots["wild"] == 1, spots["terrain_score"], spots["score"])) \
        .groupby("wild")["k"].rank(ascending=False, method="first").astype(int)
    spots = spots.sort_values(["wild", "rank"])
    patches = gpd.GeoDataFrame({"id": np.arange(1, n + 1)}, geometry=[r["polygon"] for r in rows],
                               crs=cfg.crs).to_crs(4326)
    patches = patches.merge(spots.drop(columns="geometry"), on="id")

    # Cells inherit patch fields (so the viewer's filters work on them) plus their own scores.
    cells = gpd.GeoDataFrame({
        "id": pid, "cell_m2": np.round([c["cell_m2"] for c in cell_rows]),
        "cell_slope_pct": np.round([c["mean_slope_pct"] for c in cell_rows], 1),
        "cell_dist_road_m": finite(cd_r), "cell_dist_trail_m": finite(cd_t),
        "cell_terrain": np.round(c_terrain, 1), "cell_access": np.round(c_access, 1),
        "cell_score": np.round(c_score, 1),
    }, geometry=[c["polygon"] for c in cell_rows], crs=cfg.crs).to_crs(4326)
    cells = cells.merge(spots[["id", "rank", "score", "score_best", "terrain_score", "access_score", "area_m2", "canopy_pct",
                               "land_owner", "land_designation", "wild", "road_status", "elev_m", "dist_water_m"]], on="id")

    if not viewer:
        print(f"Found {n} flat patches in {time.time() - t0:.0f}s", flush=True)
        return {"spots": spots, "patches": patches, "cells": cells, "legal": legal}
    out = cfg.out_dir
    spots.to_file(out / "spots.geojson", driver="GeoJSON")
    bins.make_bins(cells, cfg.crs, cfg.bin_m).to_file(out / "bins.geojson", driver="GeoJSON")
    (out / "patches.geojson").unlink(missing_ok=True)  # superseded by tiles; was tens of MB
    tiles.write_mvt(patches, out / "tiles", "patches", minzoom=9, maxzoom=15)
    tiles.write_mvt(cells, out / "tiles", "cells", minzoom=11, maxzoom=15)
    legal.to_file(out / "land.geojson", driver="GeoJSON")
    inholdings.to_file(out / "inholdings.geojson", driver="GeoJSON")
    lakes.to_file(out / "water.geojson", driver="GeoJSON")
    streams.to_file(out / "streams.geojson", driver="GeoJSON")
    mvum.to_file(out / "mvum.geojson", driver="GeoJSON")
    developed.to_mask_polygons(dev.to_crs(cfg.crs), cfg.developed_buffer_m).to_crs(4326).to_file(
        out / "developed.geojson", driver="GeoJSON")
    roads.assign(code=roads.code.astype(int)).to_file(out / "roads.geojson", driver="GeoJSON")
    (out / "meta.json").write_text(json.dumps({
        "bbox": cfg.bbox, "n_spots": int(n), "n_cells": int(len(cells)), "rules_applied": sorted(applied), **score_stats(c_score, c_terrain),
        "config": {k: v for k, v in dataclasses.asdict(cfg).items() if k not in ("cache_dir", "out_dir", "rules_path")},
    }, default=str, indent=1))
    print(f"Wrote {n} spots to {out} in {time.time() - t0:.0f}s")
    return {"spots": spots, "patches": patches}


def main():
    ap = argparse.ArgumentParser(prog="dispersed")
    ap.add_argument("--bbox", type=float, nargs=4, metavar=("W", "S", "E", "N"))
    ap.add_argument("--res", type=float, default=10.0, help="DEM resolution in metres: 10 (default) or 1")
    ap.add_argument("--max-slope", type=float)
    ap.add_argument("--min-patch", type=float, help="minimum patch area in m2")
    ap.add_argument("--purge-dem", action="store_true", help="delete raw DEM tiles after the run")
    ap.add_argument("--no-dem-cache", action="store_true", help="do not keep 1 m elevation windows on disk")
    ap.add_argument("--workers", type=int, help="tile-processing processes (default: cores minus 2)")
    ap.add_argument("--dem-source", choices=["cog", "service"], help="1 m elevation: COGs on S3 (default, fast) or the 3DEP image service")
    ap.add_argument("--out", help="output directory (default: out/)")
    a = ap.parse_args()
    over = {}
    if a.bbox:
        over["bbox"] = tuple(a.bbox)
    if a.max_slope:
        over["max_slope_pct"] = a.max_slope
    if a.min_patch:
        over["min_patch_m2"] = a.min_patch
    if a.no_dem_cache:
        over["dem_cache"] = False
    if a.workers:
        over["workers"] = a.workers
    if a.dem_source:
        over["dem_source"] = a.dem_source
    if a.purge_dem:
        over["purge_dem"] = True
    if a.out:
        from pathlib import Path
        over["out_dir"] = Path(a.out).resolve()
    run(for_res(a.res, **over))
