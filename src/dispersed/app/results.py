"""A finished result (a GeoPackage written by `dispersed run`) opened for the app: candidates, cells, and live rescoring."""
import dataclasses
import io
import json
import tempfile
import threading
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pyogrio

from .. import export, rescore, settings
from ..config import for_res

# the sliders: request name -> settings name
PARAMS = {"tw": "score.terrain", "rd": "access.road_decay_m", "td": "access.trail_decay_m", "tf": "access.trail_factor"}
CAND_COLS = ["id", "area_m2", "mean_slope_pct", "elev_m", "dist_road_m", "dist_trail_m", "dist_water_m", "nearest_road_m", "access_from", "road_class", "road_status", "land_owner",
             "score", "score_best", "acc_near_pct", "acc_far_pct", "max_dist_road_m", "terrain_score", "flat_score", "size_score", "access_score",
             "land_designation", "special_area", "canopy_pct", "wild", "rank"]
CELL_COLS = ["candidate_id", "cell_m2", "cell_slope_pct", "cell_dist_road_m", "cell_dist_trail_m", "cell_terrain", "cell_access", "cell_score", "wild"]


def clean(x):
    """JSON-safe: NaN and infinity become null."""
    if isinstance(x, float):
        return x if np.isfinite(x) else None
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating,)):
        return clean(float(x))
    return x


def _geojson(gdf, cols) -> dict:
    feats = []
    for rec, g in zip(gdf[cols].to_dict("records"), gdf.geometry):
        feats.append({"type": "Feature", "properties": clean(rec), "geometry": g.__geo_interface__})
    return {"type": "FeatureCollection", "features": feats}


class Results:
    def __init__(self, path):
        self.path = Path(path).resolve()
        layers = {r[0] for r in pyogrio.list_layers(self.path)}
        if "candidates" not in layers:
            raise SystemExit(f"{self.path.name} is not a dispersed result (no `candidates` layer).")
        self.name, self.folder = self.path.stem, self.path.parent
        self.cand = pyogrio.read_dataframe(self.path, layer="candidates")
        if "special_area" not in self.cand:  # saved before special areas were marked
            self.cand["special_area"] = ""
        self.cand["special_area"] = self.cand["special_area"].fillna("")
        self.has_cells = "cell_detail" in layers
        self.cells = pyogrio.read_dataframe(self.path, layer="cell_detail", read_geometry=False, fid_as_index=True) if self.has_cells else None
        sf = self.folder / f"{self.name}.settings.toml"
        self.base_values = settings.load(sf) if sf.exists() else {}
        self.res = int(self.base_values.get("terrain.resolution_m", 1))
        self.base_cfg = self._cfg({})
        if not sf.exists() and self.has_cells:  # shared without its settings: the weights can still be read off the squares' own scores
            c = self.cells
            gap = (c["cell_terrain"] - c["cell_access"]).to_numpy(float)
            if (gap ** 2).sum() > 0:
                tw = round(float(np.clip((gap * (c["cell_score"] - c["cell_access"]).to_numpy(float)).sum() / (gap ** 2).sum(), 0, 1)), 2)
                self.base_cfg = dataclasses.replace(self.base_cfg, w_terrain=tw, w_access=1 - tw)
        self._lock = threading.Lock()
        self._memo = (None, None)
        self._dl_lock, self._dl = threading.RLock(), {}  # recent downloads, so a size shown is a file ready to send
        self._cand_json = None
        self._pts = None
        self.bounds = [float(v) for v in self.cand.total_bounds]

    def _cfg(self, over: dict):
        vals = {k: v for k, v in self.base_values.items() if k in settings.CONFIG_FIELD}
        vals.update(over)
        o = settings.config_overrides(vals)
        return for_res(float(self.res), **o)

    def base_params(self) -> dict:
        c = self.base_cfg
        tw = c.w_terrain / (c.w_terrain + c.w_access)
        return {"tw": round(tw, 3), "rd": c.road_decay_m, "td": c.trail_decay_m, "tf": c.trail_factor}

    def cfg_for(self, p: dict):
        base = self.base_params()
        q = {k: float(p.get(k, base[k])) for k in base}
        q["tw"] = min(max(q["tw"], 0.0), 1.0)
        return q, dataclasses.replace(self.base_cfg, w_terrain=q["tw"], w_access=1 - q["tw"], road_decay_m=max(q["rd"], 1.0),
                                      trail_decay_m=max(q["td"], 1.0), trail_factor=min(max(q["tf"], 0.0), 1.0))

    def scores(self, p: dict):
        """(params used, per-candidate arrays, per-cell arrays) for the slider values in `p`; the stored values at the run's own settings."""
        q, cfg = self.cfg_for(p)
        key = tuple(sorted(q.items()))
        with self._lock:
            if self._memo[0] == key:
                return self._memo[1]
            cand = self.cand
            if not self.has_cells:  # made with --no-cells: only the stored scores exist
                q = self.base_params()
                out = {k: cand[k].to_numpy() for k in ("score", "score_best", "terrain_score", "access_score", "rank")}
            elif q == self.base_params():
                out = {"score": cand["score"].to_numpy(), "score_best": cand["score_best"].to_numpy(), "terrain_score": self._cell_mean("cell_terrain"),
                       "access_score": self._cell_mean("cell_access"), "rank": cand["rank"].to_numpy(),
                       "cell_score": self.cells["cell_score"].to_numpy(), "cell_terrain": self.cells["cell_terrain"].to_numpy(),
                       "cell_access": self.cells["cell_access"].to_numpy()}
            else:
                r = rescore.from_tables(cfg, cand, self.cells)
                def spread(a):  # per kept cell -> per cell
                    v = np.full(len(r["keep"]), np.nan)
                    v[r["keep"]] = np.round(a, 1)
                    return v
                out = {"score": np.round(r["typical"], 1), "score_best": np.round(r["best"], 1), "terrain_score": np.round(r["terrain"], 1),
                       "access_score": np.round(r["access"], 1), "rank": r["rank"], "cell_score": spread(r["c_score"]),
                       "cell_terrain": spread(r["c_terrain"]), "cell_access": spread(r["c_access"])}
            self._memo = (key, (q, out))
            return q, out

    def _cell_mean(self, col):
        """A grade averaged over each candidate's squares, like its score. Taken from the squares because older files stored another number."""
        c = self.cells[["candidate_id", "cell_m2", col]]
        total = (c[col] * c["cell_m2"]).groupby(c["candidate_id"]).sum() / c["cell_m2"].groupby(c["candidate_id"]).sum()
        return np.round(total.reindex(self.cand["id"]).to_numpy(), 1)

    def candidates_geojson(self) -> bytes:
        if self._cand_json is None:
            g = self.cand[["id", "wild", "area_m2", "geometry"]].copy()
            g["i"] = range(len(g))  # position in the score arrays
            g["geometry"] = g.geometry.simplify(0.00001, preserve_topology=True)
            self._cand_json = json.dumps(_geojson(g, ["i", "id", "wild", "area_m2"]), separators=(",", ":")).encode()
        return self._cand_json

    def area_json(self) -> bytes:
        """The search area, anything ruled out and the route, as saved beside the result (empty if it was made before this was saved)."""
        f = self.folder / f"{self.name}.area.json"
        return f.read_bytes() if f.exists() else b'{"type":"FeatureCollection","features":[]}'

    def points_geojson(self) -> bytes:
        """One point per candidate: what you see when zoomed out too far to see the polygons."""
        g = self.cand[["id", "wild"]].copy()
        g["i"] = range(len(g))
        g["geometry"] = self.cand.geometry.representative_point()
        return json.dumps(_geojson(g.set_geometry("geometry"), ["i", "id", "wild"]), separators=(",", ":")).encode()

    def score_arrays(self, p: dict) -> dict:
        q, s = self.scores(p)
        return {"params": q, "base": q == self.base_params(), "id": self.cand["id"].tolist(), "wild": self.cand["wild"].tolist(),
                "score": clean(s["score"].tolist()), "best": clean(s["score_best"].tolist()), "terrain": clean(s["terrain_score"].tolist()),
                "access": clean(s["access_score"].tolist()), "rank": s["rank"].tolist()}

    def cells_geojson(self, bbox, p: dict, limit=20000) -> dict:
        q, s = self.scores(p)
        g = pyogrio.read_dataframe(self.path, layer="cell_detail", bbox=tuple(bbox), columns=["wild"], fid_as_index=True)
        if len(g) > limit:
            return {"type": "FeatureCollection", "features": [], "truncated": len(g)}
        pos = self.cells.index.get_indexer(g.index)
        g["cell_score"] = np.round(s["cell_score"][pos], 1)
        g["cell_terrain"] = np.round(s["cell_terrain"][pos], 1)
        g["cell_access"] = np.round(s["cell_access"][pos], 1)
        g["candidate_id"] = self.cells["candidate_id"].to_numpy()[pos]
        return _geojson(g, ["cell_score", "cell_terrain", "cell_access", "wild", "candidate_id"])

    def candidate(self, cid: int, p: dict, units: str = "imperial") -> dict:
        q, s = self.scores(p)
        i = int(np.flatnonzero(self.cand["id"].to_numpy() == cid)[0])
        row = self.cand.iloc[i].drop(labels="geometry").to_dict()
        row.update(score=float(s["score"][i]), score_best=float(s["score_best"][i]), terrain_score=float(s["terrain_score"][i]),
                   access_score=float(s["access_score"][i]), rank=int(s["rank"][i]))
        row = {k: (v.item() if hasattr(v, "item") else v) for k, v in row.items()}
        c = self.cand.geometry.iloc[i].representative_point()
        return {"props": clean(row), "name": export._name(row), "description": export._desc(row, units), "lat": c.y, "lng": c.x}

    # -- downloads: the spots and scores on screen, built when asked for (nothing is written next to the results) ------------
    DOWNLOADS = ("kml", "gpx", "geojson", "gpkg", "csv", "zip")  # zip: all the others together

    def download(self, fmt: str, p: dict, which: str = "all", top: int = 0, units: str = "imperial", scope: str = "all") -> tuple:
        """(file name, bytes) for one format. which: "all" (the best `top`, 0 = every one) or "short" (the shortlist).
        scope: "all", "outside" (no wilderness) or "wild" (wilderness only)."""
        if fmt not in self.DOWNLOADS:
            raise SystemExit(f"Unknown format {fmt!r}; use one of {', '.join(self.DOWNLOADS)}.")
        q, s = self.scores(p)
        items = self.shortlist() if which == "short" else None
        if which == "short" and not items:
            raise SystemExit("The shortlist is empty.")
        keep = self._in_scope(self.cand, scope)
        if items:
            ids = set(keep["id"].tolist())
            items = [i for i in items if i["id"] in ids]
        if not len(keep) or items == []:
            raise SystemExit("No sites match that choice.")
        stem = self.name + ("-shortlist" if items else "") + {"outside": "-no-wilderness", "wild": "-wilderness"}.get(scope, "")
        key = (fmt, tuple(sorted(q.items())), json.dumps(items), top, units, scope)
        with self._dl_lock:
            if key not in self._dl:
                while len(self._dl) >= 12:
                    self._dl.pop(next(iter(self._dl)))
                if fmt == "zip":
                    buf = io.BytesIO()
                    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                        for f in self.DOWNLOADS[:-1]:
                            z.writestr(*self.download(f, p, which, top, units, scope))
                    self._dl[key] = buf.getvalue()
                else:
                    self._dl[key] = self._build(fmt, stem, s, items, top, units, scope)
            return f"{stem}.{fmt}", self._dl[key]

    @staticmethod
    def _in_scope(df, scope):
        return df[df["wild"] == 0] if scope == "outside" else df[df["wild"] == 1] if scope == "wild" else df

    def _build(self, fmt, stem, s, items, top, units, scope) -> bytes:
        cand = self.cand.copy()
        for col in ("score", "score_best", "terrain_score", "access_score", "rank"):
            cand[col] = s[col]
        if items:
            info = {i["id"]: i for i in items}
            cand = cand.set_index("id", drop=False).loc[list(info)].reset_index(drop=True)
            cand["label"], cand["note"] = [info[i]["label"] for i in cand["id"]], [info[i]["note"] for i in cand["id"]]
        else:
            cand = self._in_scope(cand, scope).sort_values("rank")
            cand = cand.head(top) if top else cand
        spots = cand.copy()
        spots["geometry"] = cand.geometry.representative_point()
        if fmt == "csv":
            cols = [c for c in self.LIST_COLS if c not in ("lat", "lng")]
            t = pd.DataFrame(cand[(["label", "note"] if items else []) + cols])
            t["lat"], t["lng"] = spots.geometry.y.round(6).to_numpy(), spots.geometry.x.round(6).to_numpy()
            return t.to_csv(index=False).encode()
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / stem
            if fmt == "gpkg":
                cells = None
                if self.has_cells:
                    cells = pyogrio.read_dataframe(self.path, layer="cell_detail", fid_as_index=True)
                    pos = self.cells.index.get_indexer(cells.index)
                    for col in ("cell_score", "cell_terrain", "cell_access"):
                        cells[col] = s[col][pos]
                    cells = cells[cells["candidate_id"].isin(cand["id"])].reset_index(drop=True)
                export.write_gpkg(export._ext(out, fmt), cand, spots, cells)
            elif items:
                export.write_shortlist(out, cand, spots, items, (fmt,), units)
            else:
                export.write_all(out, {"patches": cand, "spots": spots}, (fmt,), top=len(cand), units=units)
            return export._ext(out, fmt).read_bytes()

    # -- shortlist: the candidates you starred, saved beside the results ----------------------------------------------------
    @property
    def shortlist_file(self) -> Path:
        return self.folder / f"{self.name}.shortlist.json"

    def shortlist(self) -> list:
        try:
            return json.loads(self.shortlist_file.read_text()).get("items", [])
        except (OSError, ValueError):
            return []

    def set_shortlist(self, items: list) -> list:
        ids = set(self.cand["id"].tolist())
        clean_items, seen = [], set()
        for it in items:
            i = int(it["id"])
            if i in ids and i not in seen:
                seen.add(i)
                clean_items.append({"id": i, "label": str(it.get("label", ""))[:80], "note": str(it.get("note", ""))[:400]})
        self.shortlist_file.write_text(json.dumps({"items": clean_items}, indent=1))
        return clean_items

    # -- the sortable list ---------------------------------------------------------------------------------------------
    SORTS = ("rank", "score", "score_best", "terrain_score", "access_score", "area_m2", "dist_road_m", "elev_m", "mean_slope_pct", "canopy_pct", "id")
    LIST_COLS = ["rank", "id", "wild", "score", "score_best", "terrain_score", "access_score", "area_m2", "dist_road_m", "dist_trail_m", "elev_m",
                 "mean_slope_pct", "canopy_pct", "land_owner", "special_area", "road_class", "lat", "lng"]

    def table(self, p: dict, sort="rank", desc=False, scope="all", limit=300) -> dict:
        q, s = self.scores(p)
        df = self.cand.drop(columns="geometry").copy()
        for col in ("score", "score_best", "terrain_score", "access_score", "rank"):
            df[col] = s[col]
        if self._pts is None:
            c = self.cand.geometry.representative_point()
            self._pts = (c.x.to_numpy(), c.y.to_numpy())
        df["lng"], df["lat"] = self._pts
        df = self._in_scope(df, scope)
        if sort not in self.SORTS:
            sort = "rank"
        if sort == "score":  # the same order, with ties in rank order
            sort, desc = "rank", not desc
        total = len(df)
        df = df.sort_values(sort, ascending=not desc, na_position="last").head(limit)
        rows = df[self.LIST_COLS].to_dict("records")
        return {"rows": clean(rows), "total": total}

    # -- comparing with another result --------------------------------------------------------------------------------
    def compare(self, other: "Results") -> dict:
        import geopandas as gpd
        a, b = self.cand[["id", "wild", "area_m2", "score", "geometry"]], other.cand[["id", "wild", "area_m2", "score", "geometry"]]
        ab = gpd.sjoin(a[["id", "geometry"]], b[["geometry"]], predicate="intersects")["id"].nunique()
        ba = gpd.sjoin(b[["id", "geometry"]], a[["geometry"]], predicate="intersects")["id"].nunique()

        def stats(df):
            return {"n": int(len(df)), "wild": int((df["wild"] == 1).sum()), "km2": float(df["area_m2"].sum() / 1e6), "best": float(df["score"].max()) if len(df) else None,
                    "typical": float(df["score"].median()) if len(df) else None, "excellent": int((df["score"] >= 75).sum())}
        return clean({"a": {"name": self.name, **stats(a)}, "b": {"name": other.name, **stats(b)}, "a_in_b": int(ab), "b_in_a": int(ba), "n_a": int(len(a)), "n_b": int(len(b))})

    def tuned_settings(self, p: dict) -> str:
        q, _ = self.cfg_for(p)
        vals = dict(self.base_values)
        vals.pop("output.formats", None)  # the app only keeps a GeoPackage; a rerun from this file should write the usual set
        vals.update({"score.terrain": round(q["tw"], 3), "score.access": round(1 - q["tw"], 3), "access.road_decay_m": q["rd"],
                     "access.trail_decay_m": q["td"], "access.trail_factor": q["tf"]})
        return settings.dumps(vals)

    def info(self) -> dict:
        c = self.cand
        return {"name": self.name, "path": str(self.path), "folder": str(self.folder), "bounds": self.bounds, "n": len(c), "n_wild": int((c["wild"] == 1).sum()),
                "access_from": str(self.cand["access_from"].iloc[0]) if "access_from" in self.cand and len(self.cand) else "roads",
                "has_cells": self.has_cells, "base": self.base_params(), "has_area": (self.folder / f"{self.name}.area.json").exists(),
                "km2": float(c["area_m2"].sum() / 1e6), "best": clean(float(c["score"].max())) if len(c) else None}
