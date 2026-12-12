"""Rank spots. Access is a soft score input only; it never removes a spot."""
import numpy as np


def access_score(d_road, d_trail, cfg):
    """0-100: how close a road (best) or trail (discounted) is. Decays smoothly, never reaches a filter."""
    veh = np.exp(-np.asarray(d_road, dtype=float) / cfg.road_decay_m)
    trl = cfg.trail_factor * np.exp(-np.asarray(d_trail, dtype=float) / cfg.trail_decay_m)
    return 100 * np.maximum(veh, trl)


def terrain_scores(mean_slope, patch_area_m2, cfg):
    """Terrain score 0-100 from flatness (this cell's or patch's slope) and size (of the whole patch)."""
    flat = np.clip(1 - np.asarray(mean_slope, dtype=float) / cfg.max_slope_pct, 0, 1)
    size = np.clip(np.asarray(patch_area_m2, dtype=float) / 2000.0, 0, 1) ** 0.5
    total = 100 * (cfg.w_flat * flat + cfg.w_size * size) / (cfg.w_flat + cfg.w_size)
    return {"terrain_score": total, "flat_score": 100 * flat, "size_score": 100 * size}


def combine(terrain, access, cfg):
    """Combined 0-100 score for a cell: terrain and access, weighted. Access lowers a score but
    never excludes anything."""
    return (cfg.w_terrain * np.asarray(terrain) + cfg.w_access * np.asarray(access)) / (cfg.w_terrain + cfg.w_access)


def heat_weight(area_m2):
    """0.1-1 weight for the low-zoom heatmap: bigger patches count more, but sub-linearly."""
    return np.clip(np.sqrt(np.asarray(area_m2) / 2000.0), 0.1, 1.0)


def score_stats(scores, terrain=None) -> dict:
    """Range and suggested default cutoff (60th percentile) for the viewer's score filter."""
    s = np.asarray(scores, dtype=float)
    out = {"score_min": round(float(s.min()), 1), "score_max": round(float(s.max()), 1),
           "score_p60": round(float(np.percentile(s, 60)), 1)}
    if terrain is not None:
        out["terrain_p60"] = round(float(np.percentile(np.asarray(terrain, dtype=float), 60)), 1)
    return out
