"""`dispersed wizard`: answer a few plain questions, see what the job would cost, save the settings and run."""
import re
import sys
from pathlib import Path

from . import cli, region, settings

FLATNESS = [("Strictly flat (6% slope at most)", 6.0), ("Normal (8%)", 8.0), ("Forgiving (12%): more candidates, some sloping", 12.0)]
PRIORITY = [("Easy to reach matters most (roads and trails)", (0.40, 0.60)), ("Balanced", (0.55, 0.45)),
            ("Good flat ground matters most, even if remote", (0.75, 0.25))]
FILES = [("All of them (GeoPackage, KML, GeoJSON, GPX)", ["gpkg", "kml", "geojson", "gpx"]), ("Just the CalTopo / phone files (KML, GPX)", ["kml", "gpx"]),
         ("GeoPackage only (for QGIS)", ["gpkg"])]


class Wizard:
    def __init__(self, ask=input, say=print):
        self.ask, self.say = ask, say

    def text(self, prompt, default=None, check=None):
        while True:
            raw = self.ask(f"{prompt}" + (f" [{default}]" if default not in (None, "") else "") + ": ").strip()
            val = raw or (default if default is not None else "")
            if val == "" and default is None:
                self.say("  Please enter something.")
                continue
            if check:
                try:
                    return check(val)
                except SystemExit as e:  # the loaders raise SystemExit with a readable message
                    self.say(f"  {e}")
                    continue
            return val

    def choose(self, prompt, options, default=2):
        self.say(f"\n{prompt}")
        for i, (label, _) in enumerate(options, 1):
            self.say(f"  {i}) {label}" + ("   (default)" if i == default else ""))
        while True:
            raw = self.ask(f"Choose 1-{len(options)} [{default}]: ").strip() or str(default)
            if raw.isdigit() and 1 <= int(raw) <= len(options):
                return options[int(raw) - 1][1]
            self.say("  Enter one of the numbers above.")

    def yes(self, prompt, default=True):
        while True:
            raw = self.ask(f"{prompt} [{'Y/n' if default else 'y/N'}]: ").strip().lower()
            if not raw:
                return default
            if raw in ("y", "yes"):
                return True
            if raw in ("n", "no"):
                return False

    def area(self, v):
        kind = self.choose("Where do you want to look?", [("A US county", "county"), ("Near a trail or route (GPX or line file)", "route"),
                                                          ("Inside a boundary file (polygon)", "boundary"), ("A longitude/latitude box", "bbox")], default=1)
        if kind == "county":
            def chk(x):
                region.county(x, cli.data_dir() / "cache")
                return x
            v["area.county"] = self.text('County, like "San Luis Obispo, CA"', check=chk)
            return re.sub(r"[^a-z0-9]+", "-", v["area.county"].lower()).strip("-")
        if kind == "route":
            def chk(x):
                region.route_buffer(Path(x).expanduser(), 1)
                return str(Path(x).expanduser().resolve())
            v["area.route"] = self.text("Route file (GPX, GeoJSON, KML...)", check=chk)
            v["area.within"] = self.text("How far from the route? (for example 500m, 2km, 1mi)", "2km", lambda x: (region.parse_distance(x), x)[1])
            return Path(v["area.route"]).stem
        if kind == "boundary":
            def chk(x):
                region.load_boundary(x)
                return str(Path(x).expanduser().resolve())
            v["area.boundary"] = self.text("Boundary file (GeoPackage, GeoJSON, Shapefile, KML)", check=chk)
            return Path(v["area.boundary"]).stem
        def box_(x):
            nums = [float(t) for t in re.split(r"[ ,]+", x.strip())]
            if len(nums) != 4 or not (nums[0] < nums[2] and nums[1] < nums[3]):
                raise SystemExit("Give four numbers: west south east north (west < east, south < north).")
            return tuple(nums)
        v["area.bbox"] = self.text("Box as: west south east north (e.g. -120.40 35.28 -120.20 35.46)", check=box_)
        return "area"

    def run(self):
        self.say("dispersed: find flat, legal-by-default dispersed camping on US public land.\nPress Enter to accept the answer in [brackets].")
        v = {}
        slug = self.area(v)
        v["terrain.max_slope_pct"] = self.choose("How flat must the ground be?", FLATNESS, 2)
        v["score.terrain"], v["score.access"] = self.choose("What matters more?", PRIORITY, 2)
        v["land.wilderness"] = self.yes("\nInclude designated wilderness? (on foot only; scored on terrain alone)", True)
        excl = []
        while self.yes("Any area to rule out (a polygon file: closure, private land, no-go zone)?", False):
            excl.append(self.text("  Polygon file", check=lambda x: (region.load_boundary(x), str(Path(x).expanduser().resolve()))[1]))
        if excl:
            v["land.exclude"] = excl
        v["output.formats"] = self.choose("Which files do you want?", FILES, 1)
        v["output.name"] = str(Path(self.text("\nName for the output files (a path without an extension; a bare name goes in the current folder)", slug or "camping")).expanduser().resolve())
        full = {s.name: s.default for s in settings.SCHEMA}
        full.update(v)
        self.say("\nChecking the size of the job...")
        cli.execute({**full, "estimate": True})
        out = Path(v["output.name"]).expanduser()
        if self.yes(f"\nSave these settings to {out}.settings.toml so you can rerun or edit them?", True):
            p = Path(f"{out}.settings.toml")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(settings.dumps(v))
            self.say(f"  Saved. Rerun later with: dispersed run --settings {p}")
        if self.yes("Run it now?", True):
            return cli.execute({**full, "estimate": False})
        self.say("Not running. Start it any time with the command above.")


def main(ask=input, say=print):
    if ask is input and not sys.stdin.isatty():
        raise SystemExit("The wizard asks questions, so it needs a terminal. For scripts use `dispersed run`.")
    try:
        Wizard(ask, say).run()
    except (KeyboardInterrupt, EOFError):
        say("\nStopped.")
        return 1
    return 0
