"""The local app: `dispersed` starts this, opens your browser, and everything runs on your machine.

The page is a settings editor, a launcher for `dispersed run`, and a viewer for its results. It listens on 127.0.0.1 only and
every API call needs the random token in the URL it opens, so nothing else on your machine or network can start jobs or read files."""
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .. import cli, region, settings
from ..config import data_dir
from . import jobs, recent
from .results import Results, clean

STATIC = Path(__file__).parent / "static"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
MAX_UPLOAD = 300 * 1024 * 1024


class ApiError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


class App:
    def __init__(self, port: int):
        self.token = secrets.token_urlsafe(18)
        self.port = port
        self.jobs, self.results = {}, {}
        self.uploads = data_dir() / "uploads"
        self.estimates = {}

    def area(self, spec: dict):
        kind = spec.get("kind")
        if kind in ("route", "boundary"):
            if not spec.get("path"):
                raise SystemExit("Upload a file first.")
            if kind == "route":
                return region.route_buffer(spec["path"], region.parse_distance(spec.get("within", "2km")))
            return region.load_boundary(spec["path"])
        if kind == "county":
            return region.county(spec.get("value", ""), data_dir() / "cache")
        if kind == "bbox":
            w, s, e, n = [float(x) for x in spec["bbox"]]
            return region.bbox_polygon(w, s, e, n)
        raise SystemExit("Choose an area first.")

    def result(self, rid: str) -> Results:
        if rid not in self.results:
            j = self.jobs.get(rid)
            if not j or not j.gpkg.exists():
                raise ApiError("Unknown result.", 404)
            self.results[rid] = Results(j.gpkg)
            self.remember(self.results[rid])
        return self.results[rid]

    def remember(self, r: Results):
        recent.add(r.path, n=int(len(r.cand)), folder=str(r.folder))


def make_handler(app: App):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "dispersed"

        def log_message(self, *a):  # quiet
            pass

        # -- plumbing ------------------------------------------------------------------------------------------
        def _send(self, code, body: bytes, ctype="application/json", extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(clean(obj), separators=(",", ":")).encode())

        def _body(self) -> bytes:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_UPLOAD:
                raise ApiError("That file is too large.", 413)
            return self.rfile.read(n) if n else b""

        def _guard(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0]
            if host not in ("127.0.0.1", "localhost"):
                self._send(403, b"forbidden", "text/plain")
                return False
            return True

        def _route(self, method):
            if not self._guard():
                return
            u = urlparse(self.path)
            q = {k: v[-1] for k, v in parse_qs(u.query).items()}
            path = unquote(u.path)
            try:
                if method == "GET" and path == "/":
                    if q.get("t") != app.token:
                        return self._send(403, b"Open the link printed by `dispersed` (it contains a one-time key).", "text/plain")
                    return self._send(200, (STATIC / "index.html").read_bytes(), TYPES[".html"])
                if method == "GET" and path.startswith("/static/"):
                    f = (STATIC / path[len("/static/"):]).resolve()
                    if STATIC.resolve() not in f.parents or not f.is_file():
                        return self._send(404, b"not found", "text/plain")
                    return self._send(200, f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream"), {"Cache-Control": "max-age=3600"})
                if not path.startswith("/api/"):
                    return self._send(404, b"not found", "text/plain")
                if self.headers.get("X-Token") != app.token and q.get("t") != app.token:
                    return self._send(403, b'{"error":"bad token"}')
                self.dispatch(method, path, q)
            except ApiError as e:
                self._json({"error": str(e)}, e.status)
            except SystemExit as e:  # the library reports readable problems this way
                self._json({"error": str(e.code)}, 400)
            except (BrokenPipeError, ConnectionResetError):  # the page moved on before we answered
                return
            except Exception as e:  # noqa: BLE001
                sys.stderr.write(f"error in {method} {path}: {e!r}\n")
                self._json({"error": f"{type(e).__name__}: {e}"}, 500)

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def jbody(self):
            raw = self._body()
            return json.loads(raw) if raw else {}

        # -- API -----------------------------------------------------------------------------------------------
        def dispatch(self, method, path, q):
            m = None
            if method == "POST" and path == "/api/upload":
                name = re.sub(r"[^A-Za-z0-9._ -]", "_", q.get("name", "upload"))[:120] or "upload"
                d = app.uploads / uuid.uuid4().hex[:10]
                d.mkdir(parents=True, exist_ok=True)
                (d / name).write_bytes(self._body())
                if q.get("sniff"):  # "is this a trail or an area?"
                    return self._json({"path": str(d / name), "name": name, "kind": region.sniff(d / name)})
                return self._json({"path": str(d / name), "name": name})
            if method == "POST" and path == "/api/area":
                spec = self.jbody()
                poly = app.area(spec)
                simp = poly.simplify(max(poly.length * 1e-5, 1e-5), preserve_topology=True)
                return self._json({"geojson": {"type": "Feature", "properties": {}, "geometry": simp.__geo_interface__}, "bounds": list(poly.bounds)})
            if method == "POST" and path == "/api/estimate":
                b = self.jbody()
                v = cli.resolve_values(jobs.values_from_request(b.get("spec", {}), b.get("settings", {})))
                cfg, area, excl, _ = cli.plan(v)
                return self._json(cli.estimate_info(cfg, area, excl, data_dir(), bool(v["run.osm_pbf"])))
            if method == "POST" and path == "/api/run":
                b = self.jbody()
                name = re.sub(r"[^A-Za-z0-9._-]+", "-", b.get("name") or "camping").strip("-") or "camping"
                outdir = Path(b.get("folder") or (Path.home() / "dispersed" / name)).expanduser().resolve()
                v = jobs.values_from_request(b.get("spec", {}), b.get("settings", {}), outdir, name)
                cli.plan(cli.resolve_values(jobs.values_from_request(b.get("spec", {}), b.get("settings", {}))))  # fail now, with a readable message, rather than in the child process
                job = jobs.Job(outdir, name, v)
                app.jobs[job.id] = job
                return self._json({"job": job.id})
            if method == "GET" and (m := re.fullmatch(r"/api/job/(\w+)", path)):
                j = app.jobs.get(m.group(1))
                if not j:
                    raise ApiError("Unknown job.", 404)
                return self._json(j.status())
            if method == "POST" and (m := re.fullmatch(r"/api/job/(\w+)/cancel", path)):
                j = app.jobs.get(m.group(1))
                if j:
                    j.cancel()
                return self._json({"ok": True})
            if method == "POST" and path == "/api/open":
                p = Path(self.jbody().get("path", "")).expanduser()
                if not p.exists() or p.suffix != ".gpkg":
                    raise ApiError("Give the path of a .gpkg written by dispersed.")
                rid = uuid.uuid4().hex[:10]
                r = Results(p)
                app.results[rid] = r
                app.remember(r)
                return self._json({"rid": rid, "info": r.info()})
            if method == "GET" and path == "/api/recent":
                return self._json({"items": recent.load()})
            if method == "POST" and path == "/api/reveal":
                p = Path(self.jbody().get("path", "")).expanduser()
                if p.exists():
                    (os.startfile(p) if os.name == "nt" else subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(p)]))
                return self._json({"ok": True})
            if (m := re.fullmatch(r"/api/results/(\w+)/(\w+)(?:/(.+))?", path)):
                rid, what, arg = m.groups()
                r = app.result(rid)
                if method == "GET" and what == "info":
                    return self._json(r.info())
                if method == "GET" and what == "candidates":
                    return self._send(200, r.candidates_geojson())
                if method == "GET" and what == "area":
                    return self._send(200, r.area_json())
                if what == "shortlist":
                    if method == "POST":
                        return self._json({"items": r.set_shortlist(self.jbody().get("items", []))})
                    return self._json({"items": r.shortlist()})
                if method == "POST" and what == "shortlistfiles":
                    b = self.jbody()
                    files = r.shortlist_files(b.get("params", {}), b.get("formats") or ["kml", "geojson", "gpx"], b.get("units") or "imperial")
                    return self._json({"files": [f.name for f in files], "folder": str(r.folder)})
                if method == "GET" and what == "table":
                    return self._json(r.table(q, q.get("sort", "rank"), q.get("dir") == "desc", q.get("scope", "all"), min(int(q.get("limit", 300)), 5000)))
                if method == "GET" and what == "csv":
                    return self._send(200, r.csv(q, q.get("scope", "all")), "text/csv; charset=utf-8",
                                      {"Content-Disposition": f'attachment; filename="{r.name}.candidates.csv"'})
                if method == "GET" and what == "compare":
                    other = app.results.get(q.get("other", ""))
                    if not other:
                        raise ApiError("Open the other result first.", 404)
                    return self._json(r.compare(other))
                if method == "GET" and what == "points":
                    return self._send(200, r.points_geojson())
                if method == "GET" and what == "scores":
                    return self._json(r.score_arrays(q))
                if method == "GET" and what == "cells":
                    bbox = [float(x) for x in q["bbox"].split(",")]
                    return self._send(200, json.dumps(r.cells_geojson(bbox, q), separators=(",", ":")).encode())
                if method == "GET" and what == "candidate":
                    return self._json(r.candidate(int(arg), q, q.get("units") or "imperial"))
                if method == "POST" and what == "export":
                    b = self.jbody()
                    files = r.tuned_files(b.get("params", {}), b.get("formats") or ["kml", "geojson", "gpx"], int(b.get("top", 300)), b.get("units") or "imperial")
                    return self._json({"files": [f.name for f in files], "folder": str(r.folder)})
                if method == "GET" and what == "settings":
                    return self._send(200, r.tuned_settings(q).encode(), "text/plain; charset=utf-8",
                                      {"Content-Disposition": f'attachment; filename="{r.name}.tuned.settings.toml"'})
                if method == "GET" and what == "file":
                    f = (r.folder / Path(arg).name)
                    if not f.is_file():
                        raise ApiError("No such file.", 404)
                    return self._send(200, f.read_bytes(), "application/octet-stream", {"Content-Disposition": f'attachment; filename="{f.name}"'})
            raise ApiError("Not found.", 404)

    return H


def free_port(preferred: int) -> int:
    for p in [preferred] + list(range(preferred + 1, preferred + 30)) + [0]:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return s.getsockname()[1]
            except OSError:
                continue


def main(path=None, port=8421, browser=True):
    p = free_port(port)
    app = App(p)
    srv = ThreadingHTTPServer(("127.0.0.1", p), make_handler(app))
    url = f"http://127.0.0.1:{p}/?t={app.token}"
    if path:
        r = Results(path)
        rid = uuid.uuid4().hex[:10]
        app.results[rid] = r
        url += f"&open={rid}"
    print(f"dispersed is running at {url}\nPress Ctrl+C here to stop it.", flush=True)
    if browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        for j in app.jobs.values():
            j.cancel()
    return 0
