"""All tunable knobs in one place."""
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    """Where downloads live (elevation windows, OSM extracts, caches).
    $DISPERSED_DATA if set; a source checkout uses its own ./data; an installed copy uses ~/.dispersed."""
    if os.environ.get("DISPERSED_DATA"):
        return Path(os.environ["DISPERSED_DATA"]).expanduser()
    return ROOT / "data" if (ROOT / "pyproject.toml").exists() else Path.home() / ".dispersed"


@dataclass(frozen=True)
class Config:
    # (west, south, east, north) in lon/lat. Default: Santa Lucia Ranger District
    # backcountry east of SLO (Santa Margarita Lake / Pozo / La Panza area).
    bbox: tuple = (-120.40, 35.28, -120.20, 35.46)
    crs: str = "EPSG:32610"  # UTM 10N, metric CRS for the SLO area
    cell_m: float = 10.0  # working raster resolution (3DEP native is ~10 m)

    # Flat-spot detection
    max_slope_pct: float = 8.0  # see scripts/tune.py: 6% keeps 62% of the 8% area, 10% adds 32%
    min_patch_m2: float = 300.0  # ~3 cells; 10 m DEM can't resolve smaller
    # Turnouts and pullouts are often 30-100 m2. Smaller patches are kept only when they sit beside a road or trail, so tent-sized
    # benches out on hillsides do not flood the results. 0 = off (one minimum everywhere).
    roadside_min_patch_m2: float = 0.0
    roadside_slope_pct: float = 0.0  # 0 = off: beside a road or trail (within roadside_m), ground up to this slope counts as flat (campsites are often graded pads with sloped edges)
    roadside_m: float = 30.0  # "beside": distance from a mapped road/trail (mapped lines are often 10-20 m off after fires and regrading)

    # Land that counts as legal for dispersed camping (managers) and
    # designations that are excluded even when inside those lands.
    legal_managers: tuple = ("USFS", "BLM")
    legal_pub_access: tuple = ("OA",)  # PAD-US: OA open, RA restricted, XA closed
    excluded_designations: tuple = ("NCA_X",)  # never legal, whatever the access code
    # Designated wilderness and wilderness study areas are legal even though PAD-US labels them "restricted access"
    # (a blanket code for their motor-vehicle limits): dispersed camping is allowed there, on foot. Value = label shown.
    wilderness_designations: dict = field(default_factory=lambda: {"WA": "Wilderness", "WSA": "Wilderness Study Area"})

    # Resolution-dependent terrain handling (see for_res)
    smooth_sigma_m: float = 0.0  # gaussian smoothing of DEM before slope (lidar micro-relief)
    open_radius_m: float = 0.0  # drop flat areas narrower than 2*radius (morphological opening)
    major_road_buffer_m: float = 150.0  # no camping candidates this close to motorway/trunk/primary
    secondary_road_buffer_m: float = 60.0
    developed_buffer_m: float = 25.0  # buffer for OSM developed features mapped as points/lines
    road_half_width_m: float = 3.0  # cells this close to a road/trail centerline are the roadbed
    block_cells: int = 2000  # processing block / DEM tile size in cells
    dem_source: str = "cog"  # "cog": 1 m COGs on S3 (fast, no raw cache); "service": 3DEP ImageServer tiles (cached on disk)
    osm_pbf: Path = field(default_factory=lambda: data_dir() / "osm" / "socal.osm.pbf")  # local extract; the `run` command picks and downloads the right one
    dem_cache: bool = True  # keep each 1 m elevation window on disk (~10 MB per 2 km tile) so reruns skip the download
    downloads: int = 12  # elevation tiles fetched at once, ahead of the processing
    workers: int = field(default_factory=lambda: max(1, (os.cpu_count() or 2) - 2))  # tile-processing processes
    purge_dem: bool = False  # delete raw DEM tiles after the run (saves GBs; re-run re-downloads)
    halo_m: float = 300.0  # overlap read around each block so slope/opening are valid at seams

    # Terrain score weights (within terrain), then terrain vs access (per cell). Access never filters.
    w_flat: float = 0.64
    w_size: float = 0.36
    w_terrain: float = 0.55
    w_access: float = 0.45
    bin_m: float = 600.0  # low-zoom overview bins (hectares of good ground per bin)
    access_cell_m: float = 25.0  # patches are split into cells this big, each with its own road/trail distance
    road_decay_m: float = 400.0
    trail_decay_m: float = 800.0
    trail_factor: float = 0.6  # trail-only access counts less than a vehicle road

    rules_path: Path = field(default_factory=lambda: ROOT / "rules" / "dispersed_rules.json")
    cache_dir: Path = field(default_factory=lambda: data_dir() / "cache")
    out_dir: Path = field(default_factory=lambda: ROOT / "out")

    def __hash__(self):
        # dict fields (wilderness_designations) are unhashable, but a Config is used as a cache key for 10 m elevation tiles
        return hash(tuple((k, tuple(sorted(v.items())) if isinstance(v, dict) else v) for k, v in vars(self).items()))


def utm_crs(bbox) -> str:
    """EPSG code of the UTM zone (northern hemisphere) containing the bbox centre."""
    lon, lat = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    return f"EPSG:{(32600 if lat >= 0 else 32700) + int((lon + 180) // 6) + 1}"


def for_res(res: float, **over) -> Config:
    """Config tuned for a DEM resolution. 1 m lidar needs smoothing and a minimum-width test,
    otherwise micro-relief and slivers dominate."""
    base = {"cell_m": float(res)}
    if res <= 2:
        base.update(smooth_sigma_m=2.0, open_radius_m=3.0, min_patch_m2=150.0, roadside_min_patch_m2=30.0, roadside_slope_pct=12.0)
    base.update(over)
    # a bbox spanning a zone boundary is analysed in the zone of its centre (small distortion)
    base.setdefault("crs", utm_crs(base.get("bbox", Config.bbox)))
    return Config(**base)
