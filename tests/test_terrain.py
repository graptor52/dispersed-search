import numpy as np

from dispersed.score import access_score, combine, heat_weight, score_stats, terrain_scores
from dispersed.config import Config
from dispersed.terrain import flat_patches, slope_pct


def test_slope_of_plane():
    # 10% grade rising east: 1 m per 10 m cell
    dem = np.tile(np.arange(20, dtype="float32"), (20, 1))
    s = slope_pct(dem, 10.0)
    assert np.allclose(s, 10.0)


def test_flat_patches_filters_small_and_keeps_diagonals():
    m = np.zeros((20, 20), bool)
    m[2:6, 2:6] = True          # 16 cells -> kept
    m[10, 10] = True            # 1 cell   -> dropped
    m[15, 15] = m[16, 16] = m[17, 17] = True  # diagonal chain, 3 cells -> kept (8-conn)
    labels, n = flat_patches(m, 10.0, min_area_m2=300)
    assert n == 2
    assert labels[10, 10] == 0
    assert labels[15, 15] == labels[17, 17] > 0
    assert set(np.unique(labels)) == {0, 1, 2}


def test_combined_score_blends_terrain_and_access_without_excluding():
    cfg = Config()
    t = terrain_scores(np.array([2.0, 2.0]), np.array([1000.0, 1000.0]), cfg)["terrain_score"]
    a = access_score(np.array([50.0, 20000.0]), np.array([np.inf, np.inf]), cfg)
    c = combine(t, a, cfg)
    assert t[0] == t[1] > 0                 # same terrain
    assert a[0] > a[1] >= 0                 # access decays smoothly with distance
    assert c[0] > c[1] > 0                  # same terrain, worse access: lower but still scored
    # a flatter cell with worse access can beat a steeper cell with better access
    flat_far = combine(terrain_scores(np.array([0.0]), np.array([2000.0]), cfg)["terrain_score"],
                       access_score(np.array([600.0]), np.array([np.inf]), cfg), cfg)
    steep_near = combine(terrain_scores(np.array([7.5]), np.array([300.0]), cfg)["terrain_score"],
                         access_score(np.array([10.0]), np.array([np.inf]), cfg), cfg)
    assert flat_far[0] > steep_near[0]


def test_heat_weight_and_score_stats_in_range():
    w = heat_weight(np.array([300.0, 2000.0, 99900.0]))
    assert (w >= 0.1).all() and (w <= 1.0).all() and w[0] < w[1] <= w[2]
    st = score_stats(np.arange(0, 101), terrain=np.arange(0, 201))
    assert st["score_min"] == 0 and st["score_max"] == 100 and st["score_p60"] == 60 and st["terrain_p60"] == 120
