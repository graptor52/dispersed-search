"""The list of searches you have run or opened, kept in the data folder so the start page can offer them again."""
import json
import time
from pathlib import Path

from ..config import data_dir

LIMIT = 30


def _file() -> Path:
    return data_dir() / "recent.json"


def load() -> list:
    try:
        items = json.loads(_file().read_text())
    except (OSError, ValueError):
        return []
    return [i for i in items if Path(i.get("path", "")).exists()]


def add(path, **meta) -> None:
    p = str(Path(path).resolve())
    items = [i for i in load() if i["path"] != p]
    items.insert(0, {"path": p, "name": Path(p).stem, "when": int(time.time()), **meta})
    try:
        _file().parent.mkdir(parents=True, exist_ok=True)
        _file().write_text(json.dumps(items[:LIMIT], indent=1))
    except OSError:
        pass  # a read-only data folder should not break the app
