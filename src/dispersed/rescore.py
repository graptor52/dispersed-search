"""Scores for every cell and candidate from the numbers stored per cell. One implementation, used by the pipeline when it
makes a result and by the app when you move the score sliders, so the two always agree."""
import numpy as np
import pandas as pd

from .score import access_score, combine, terrain_scores


def score_all(cfg, area, mean_slope, d_r, d_t, pid, c_slope, c_d_r, c_d_t, c_m2) -> dict:
    """area/mean_slope/d_r/d_t: one value per candidate. pid/c_*: one value per cell; pid is the candidate's 1-based position."""
    n = len(area)
    c_terrain = terrain_scores(c_slope, area[pid - 1], cfg)["terrain_score"]
    c_access = access_score(c_d_r, c_d_t, cfg)
    c_score = combine(c_terrain, c_access, cfg)
    # Roll cells up to candidates without hiding falloff: a typical score (area-weighted mean over its cells), a best
    # score, and how much of it has near / middling / far access.
    tot = np.bincount(pid, weights=c_m2, minlength=n + 1)
    mean = lambda v: np.bincount(pid, weights=c_m2 * v, minlength=n + 1) / np.maximum(tot, 1)  # noqa: E731
    typical = mean(c_score)
    best = np.full(n + 1, -1.0)
    np.maximum.at(best, pid, c_score)
    share = lambda m: np.round(100 * np.bincount(pid, weights=c_m2 * m, minlength=n + 1) / np.maximum(tot, 1))  # noqa: E731
    near, far = c_access >= 70, c_access < 40  # ~within 140 m of a road / farther than ~370 m
    far_m = np.zeros(n + 1)
    np.maximum.at(far_m, pid, np.where(np.isfinite(c_d_r), c_d_r, 0))
    eff_area = np.bincount(pid, weights=c_m2 * c_score / 100, minlength=n + 1)  # quality-weighted area
    return {"c_terrain": c_terrain, "c_access": c_access, "c_score": c_score, "typical": typical[1:], "best": best[1:],
            "near": share(near)[1:], "far": share(far)[1:], "far_m": far_m[1:], "eff_area": eff_area[1:],
            "tsc": terrain_scores(mean_slope, area, cfg),
            # the two grades of a whole candidate, averaged like its score, so that weights x grades = score
            "terrain": mean(c_terrain)[1:], "access": mean(c_access)[1:]}


def ranks(score):
    """1 = best, on the combined score. Candidates inside wilderness rank with all the others."""
    return pd.Series(np.asarray(score, dtype=float)).rank(ascending=False, method="first").astype(int).to_numpy()


def from_tables(cfg, cand: pd.DataFrame, cells: pd.DataFrame) -> dict:
    """Rescore stored results. cand: id, area_m2, mean_slope_pct, dist_road_m, dist_trail_m, wild.
    cells: candidate_id, cell_m2, cell_slope_pct, cell_dist_road_m, cell_dist_trail_m. Missing distances count as far."""
    inf = lambda s: np.nan_to_num(s.to_numpy(dtype=float), nan=np.inf)  # noqa: E731
    pos = pd.Index(cand["id"]).get_indexer(cells["candidate_id"]) + 1
    keep = pos > 0
    r = score_all(cfg, cand["area_m2"].to_numpy(float), cand["mean_slope_pct"].to_numpy(float), inf(cand["dist_road_m"]), inf(cand["dist_trail_m"]),
                  pos[keep], cells["cell_slope_pct"].to_numpy(float)[keep], inf(cells["cell_dist_road_m"])[keep],
                  inf(cells["cell_dist_trail_m"])[keep], cells["cell_m2"].to_numpy(float)[keep])
    r["keep"] = keep
    r["rank"] = ranks(np.round(r["typical"], 1))
    return r
