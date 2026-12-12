"""Tiny on-disk cache for downloads so re-runs are offline and fast."""
import hashlib
from pathlib import Path


def key(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:16]


def path(cache_dir: Path, name: str, *parts, ext: str) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / f"{name}_{key(*parts)}.{ext}"
