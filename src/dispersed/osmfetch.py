"""Pick and download the OpenStreetMap extract that covers a run (Geofabrik regional .osm.pbf), once.

Public Overpass servers time out on big areas; a regional extract is one resumable download that then reads locally.
Geofabrik publishes an index of its extracts with their outlines; we choose the smallest one that contains the area.
"""
import json
import time
from pathlib import Path

import requests
from shapely.geometry import shape

INDEX = "https://download.geofabrik.de/index-v1.json"


def pick(features: list, area) -> dict:
    """The smallest Geofabrik extract whose outline contains `area` (a lon/lat shapely geometry)."""
    best = None
    for f in features:
        url = (f["properties"].get("urls") or {}).get("pbf")
        if not url or f.get("geometry") is None:
            continue
        g = shape(f["geometry"]).buffer(0)
        if g.contains(area) and (best is None or g.area < best[0]):
            best = (g.area, {"id": f["properties"]["id"], "name": f["properties"]["name"], "url": url})
    if best is None:
        raise SystemExit("No single OpenStreetMap extract covers this area. Pass --osm-pbf with your own .osm.pbf.")
    return best[1]


def _index(data: Path) -> list:
    p = data / "osm" / "geofabrik-index.json"
    if not p.exists() or time.time() - p.stat().st_mtime > 7 * 86400:
        p.parent.mkdir(parents=True, exist_ok=True)
        try:
            r = requests.get(INDEX, timeout=60)
            r.raise_for_status()
            p.write_bytes(r.content)
        except requests.RequestException as e:
            if not p.exists():
                raise SystemExit("Could not reach download.geofabrik.de to find the OpenStreetMap extract for this area "
                                 f"({type(e).__name__}). Check your internet connection and run the same command again.")
            print("  (could not refresh the OpenStreetMap extract list; using the saved one)", flush=True)
    return json.loads(p.read_text())["features"]


def size_mb(url: str) -> float:
    try:
        return int(requests.head(url, timeout=30, allow_redirects=True).headers["content-length"]) / 1e6
    except Exception:
        return float("nan")


def ensure(area, data: Path) -> Path:
    """Local path of the extract covering `area`, downloading it (resumable) if it is not there yet."""
    ext = pick(_index(data), area)
    dest = data / "osm" / f"{ext['id']}.osm.pbf"
    if dest.exists():
        return dest
    part = dest.with_suffix(".part")
    have = part.stat().st_size if part.exists() else 0
    print(f"Downloading OpenStreetMap extract: {ext['name']} (~{size_mb(ext['url']):.0f} MB, once)...", flush=True)
    for attempt in range(5):
        try:
            have = part.stat().st_size if part.exists() else 0
            with requests.get(ext["url"], stream=True, timeout=60, headers={"Range": f"bytes={have}-"} if have else {}) as r:
                if r.status_code == 416:  # already complete
                    break
                r.raise_for_status()
                if r.status_code == 200:
                    have = 0  # server ignored the range: start over
                total = have + int(r.headers.get("content-length", 0))
                last = 0
                with open(part, "ab" if have else "wb") as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
                        have += len(chunk)
                        if total and have - last > total / 20:
                            last = have
                            print(f"  {100 * have / total:.0f}%", flush=True)
            break
        except requests.RequestException as e:
            print(f"  download interrupted ({e}); retrying", flush=True)
            time.sleep(3 * (attempt + 1))
    else:
        raise SystemExit(f"Could not download {ext['url']}. Re-run to resume, or pass --osm-pbf.")
    part.replace(dest)
    return dest
