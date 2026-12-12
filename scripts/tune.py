"""Sensitivity sweep for the 1 m terrain settings (one knob at a time around the baseline).

There is no ground truth for dispersed spots, so this reports:
  - how much flat area / how many patches each setting yields,
  - stability: share of the baseline's flat area still flagged (IoU),
  - recall: share of OSM-mapped camp sites with a patch within 150 m (weak proxy: developed sites).
Usage: .venv/bin/python scripts/tune.py   (downloads are cached; ~1 min per setting)
"""
import contextlib
import io
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from dispersed.access import _post
from dispersed.config import ROOT, for_res
from dispersed.pipeline import run

BASE = dict(smooth_sigma_m=2.0, open_radius_m=3.0, min_patch_m2=150.0)
SWEEP = ([("smooth_sigma_m", v) for v in (0.0, 1.0, 3.0, 4.0)]
         + [("open_radius_m", v) for v in (0.0, 2.0, 4.0, 5.0)]
         + [("max_slope_pct", v) for v in (5.0, 6.0, 10.0)])


def camp_points(cfg):
    w, s, e, n = cfg.bbox
    q = (f'[out:json][timeout:90];nwr["tourism"="camp_site"]({s},{w},{n},{e});out center tags;')
    pts = [(x.get("lon") or x["center"]["lon"], x.get("lat") or x["center"]["lat"]) for x in _post(q)["elements"]]
    return gpd.GeoSeries(gpd.points_from_xy(*zip(*pts)), crs=4326).to_crs(cfg.crs)


def measure(cfg, patches, camps, base_union=None):
    p = patches.to_crs(cfg.crs)
    u = p.union_all()
    near = [u.distance(c) <= 150 for c in camps]
    return {
        "patches": len(p), "flat_km2": round(u.area / 1e6, 3), "median_m2": int(p.area_m2.median()),
        "pct_under_300m2": round(100 * (p.area_m2 < 300).mean()),
        "retained_vs_base_%": round(100 * u.intersection(base_union).area / base_union.area) if base_union is not None else 100,
        "new_vs_base_%": round(100 * u.difference(base_union).area / u.area) if base_union is not None else 0,
        "camp_recall_%": round(100 * np.mean(near)),
    }, u


def main():
    out = ROOT / "out_tune"
    rows, base_u = [], None
    camps = None
    for name, val in [("baseline", None)] + SWEEP:
        over = dict(BASE, out_dir=out / (name if val is None else f"{name}_{val:g}"))
        if val is not None:
            over[name] = val
        cfg = for_res(1, **over)
        camps = camps if camps is not None else camp_points(cfg)
        with contextlib.redirect_stdout(io.StringIO()):
            res = run(cfg)
        m, u = measure(cfg, res["patches"], camps, base_u)
        base_u = base_u or u
        rows.append({"setting": "baseline" if val is None else f"{name}={val:g}", **m})
        print(pd.DataFrame(rows).tail(1).to_string(header=len(rows) == 1, index=False), flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(out / "tune.csv", index=False)
    print("\n" + df.to_string(index=False))


if __name__ == "__main__":
    sys.exit(main())
