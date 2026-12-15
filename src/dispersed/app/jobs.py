"""Runs `dispersed run` as a child process for the app and turns its printed progress into a fraction and a stage."""
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from .. import settings

TILE = re.compile(r"^\s+tile (\d+)/(\d+)")
PCT = re.compile(r"^\s+(\d+)%$")
DL = re.compile(r"^\s+download (\d+)/(\d+) \((\d+) MB\)")
# (line prefix, progress when it appears, what to tell the user)
STAGES = [("Downloading OpenStreetMap", 0.02, "Downloading the OpenStreetMap extract (once)"), ("Land (", 0.03, "Finding public land"),
          ("Roads/trails", 0.06, "Reading roads and trails"), ("Water", 0.10, "Reading water"), ("Developed", 0.12, "Reading developed land"),
          ("Motor vehicle", 0.14, "Checking Forest Service road status"), ("DEM", 0.16, "Preparing elevation tiles"),
          ("Tree canopy", 0.92, "Measuring tree canopy"), ("Found", 0.95, "Writing files"), ("Wrote", 1.0, "Done")]


def _copy_in(src: str, outdir: Path) -> str:
    """Copy an input file next to the results (so the settings file is portable); returns its path relative to the folder."""
    d = outdir / "inputs"
    d.mkdir(parents=True, exist_ok=True)
    dest = d / Path(src).name
    if Path(src).resolve() != dest.resolve():
        shutil.copy2(src, dest)
    return f"inputs/{dest.name}"


def values_from_request(spec: dict, vals: dict, outdir: Path = None, name: str = None) -> dict:
    """Settings values ('section.key') for a request from the page: the area, the rules, and (when running) where to write."""
    v = {}
    for k, x in vals.items():
        if k in settings.BY_NAME and x is not None:
            v[k] = settings.check(settings.BY_NAME[k], x, "the form")
    kind = spec.get("kind")
    cp = (lambda p: _copy_in(p, outdir)) if outdir else (lambda p: p)
    if kind in ("route", "boundary"):
        if not spec.get("path"):
            raise SystemExit("Upload a file first.")
        v[f"area.{kind}"] = cp(spec["path"])
        if kind == "route":
            v["area.within"] = spec.get("within", "2km")
    elif kind == "county":
        v["area.county"] = spec.get("value", "")
    elif kind == "bbox":
        v["area.bbox"] = settings.check(settings.BY_NAME["area.bbox"], spec.get("bbox"), "the form")
    else:
        raise SystemExit("Choose an area first.")
    if v.get("land.exclude"):
        v["land.exclude"] = [cp(p) for p in v["land.exclude"]]
    if outdir:
        v["output.name"] = str(outdir / name)
        v["output.cells"] = True
        v["output.formats"] = sorted(set(v.get("output.formats", [])) | {"gpkg"}, key=["gpkg", "kml", "geojson", "gpx"].index)
    return v



def _size(mb: float) -> str:
    """Megabytes as KB, MB (under 1000) or GB."""
    return f"{mb * 1000:.0f} KB" if mb < 1 else f"{mb:.0f} MB" if mb < 1000 else f"{mb / 1000:.1f} GB"


class Job:
    def __init__(self, outdir: Path, name: str, values: dict):
        self.id = uuid.uuid4().hex[:10]
        self.outdir, self.name = outdir, name
        self.state, self.frac, self.stage, self.lines = "starting", 0.0, "Starting", []
        self.error, self.started, self.proc = None, time.time(), None
        self.dl = self.comp = None  # (done, total[, MB]) for the elevation download and for the tile analysis
        self.dl_started = None
        self.last_activity = time.time()
        outdir.mkdir(parents=True, exist_ok=True)
        self.settings_file = outdir / f"{name}.settings.toml"
        # inputs are referenced relative to the settings file, results by absolute path
        self.settings_file.write_text(settings.dumps(values))
        self.gpkg = outdir / f"{name}.gpkg"
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        try:
            self.proc = subprocess.Popen([sys.executable, "-u", "-m", "dispersed.cli", "--settings", str(self.settings_file)], cwd=self.outdir,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, start_new_session=(os.name != "nt"))
            self.state = "running"
            for line in self.proc.stdout:
                self._line(line.rstrip("\n"))
            code = self.proc.wait()
        except Exception as e:  # noqa: BLE001
            self.state, self.error = "failed", str(e)
            return
        if self.state == "cancelled":
            return
        if code == 0 and self.gpkg.exists():
            self.state, self.frac, self.stage = "done", 1.0, "Done"
        else:
            self.state = "failed"
            tail = [l for l in self.lines if l.strip() and not l.lstrip().startswith(("tile ", "Traceback", "File ", "~", "^"))]
            self.error = tail[-1] if tail else "The run stopped without a result."

    def _tiles(self):  # noqa: D401
        """Progress through the elevation work: downloading runs ahead of analysing, so show both and estimate the time left."""
        dl, comp = self.dl, self.comp
        n = (dl or comp)[1]
        dlf = dl[0] / max(dl[1], 1) if dl else 1.0
        cf = comp[0] / max(n, 1) if comp else 0.0
        self.frac = 0.18 + 0.74 * (0.65 * dlf + 0.35 * cf) if dl else 0.18 + 0.74 * cf
        parts = []
        if dl and dl[0] < dl[1]:
            parts.append(f"Downloading elevation: {dl[0]} of {dl[1]} tiles ({_size(dl[2])} so far)")
        elif dl:
            parts.append(f"Elevation downloaded ({dl[1]} tiles)")
        if comp:
            parts.append(f"Analysed {comp[0]} of {comp[1]} tiles")
        done = 0.65 * dlf + 0.35 * cf if dl else cf
        if self.dl_started and 0.03 < done < 1:
            left = (time.time() - self.dl_started) * (1 - done) / done
            parts.append(f"about {left / 60:.0f} min left" if left >= 90 else "under 2 min left")
        self.stage = ". ".join(parts) if parts else "Preparing elevation tiles"

    def _line(self, line: str):
        self.lines.append(line)
        self.last_activity = time.time()
        m = DL.match(line)
        if m:
            self.dl_started = self.dl_started or self.started
            self.dl = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
            self._tiles()
            return
        m = TILE.match(line)
        if m:
            self.dl_started = self.dl_started or time.time()
            self.comp = (int(m.group(1)), int(m.group(2)))
            self._tiles()
            return
        m = PCT.match(line)
        if m and self.stage.startswith("Downloading"):
            self.stage = f"Downloading the OpenStreetMap extract (once): {m.group(1)}%"
            return
        for prefix, frac, text in STAGES:
            if line.startswith(prefix):
                self.frac, self.stage = max(self.frac, frac), text
                return

    def cancel(self):
        if self.proc and self.proc.poll() is None:
            self.state = "cancelled"
            try:
                os.killpg(self.proc.pid, signal.SIGTERM) if os.name != "nt" else self.proc.terminate()
            except ProcessLookupError:
                pass

    def status(self) -> dict:
        return {"id": self.id, "state": self.state, "frac": round(self.frac, 3), "stage": self.stage, "error": self.error,
                "log": self.lines[-12:], "quiet_s": round(time.time() - self.last_activity), "seconds": round(time.time() - self.started), "gpkg": str(self.gpkg) if self.state == "done" else None}
