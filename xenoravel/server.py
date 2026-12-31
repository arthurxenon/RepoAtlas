"""Loopback-only HTTP server. No external services or frontend dependencies."""

import threading
import errno
import json
import socket
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as _HTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__
from .symbol_api import Snapshot, SourceChanged
from .analyzer import BUILTINS, run_analysis


def reject_constant(value):
    raise ValueError("Invalid JSON number")


class ThreadingHTTPServer(_HTTPServer):
    # On Windows SO_REUSEADDR can bind a second listener to a live server.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")
    allow_reuse_port = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            super().server_bind()
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE and getattr(exc, "winerror", None) not in (10048, 10013):
                raise
            raise OSError(
                f"Port {self.server_address[1]} is busy or unavailable. "
                "Stop the previous server with Ctrl+C or use --port 0 for a free port."
            ) from exc


def serve_local(path, port=8765, max_files=3000, open_browser=True):
    root = Path(path).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose a directory")
    if not 1 <= max_files <= 20000:
        raise ValueError("max_files must be between 1 and 20000")
    if not 0 <= port <= 65535:
        raise ValueError("port must be between 0 and 65535")
    token = secrets.token_urlsafe(32)
    lock = threading.Lock()
    current = {}
    assets = {
        "/": ("index.html", "text/html; charset=utf-8"),
        "/style.css": ("style.css", "text/css; charset=utf-8"),
        **{"/" + name: (name, "text/javascript; charset=utf-8")
           for name in ("app.js", "views.js", "explorer.js", "symbols.js", "impact.js")},
    }

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            if hasattr(self.connection, "settimeout"):
                self.connection.settimeout(30)

        def _allowed(self):
            host = self.headers.get("Host", "")
            return host in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

        def _send(self, status, content, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(content)

        def _json(self, status, value):
            self._send(status, json.dumps(value, ensure_ascii=True).encode(), "application/json; charset=utf-8")

        def do_GET(self):
            if not self._allowed():
                return self._json(403, {"error": "Invalid Host"})
            try:
                route = urlsplit(self.path).path
            except ValueError:
                return self._json(400, {"error": "Invalid request target"})
            if route == "/api/config":
                return self._json(200, {"root": str(root), "token": token, "max_files": max_files})
            if route in assets:
                name, content_type = assets[route]
                self._send(200, files("xenoravel").joinpath("web", name).read_bytes(), content_type)
            else:
                self._json(404, {"error": "Not found"})

        def do_POST(self):
            session_token = self.headers.get("X-Xenoravel-Token")
            if session_token is None:
                session_token = self.headers.get("X-RepoTrellis-Token")  # pre-release compatibility
            if session_token is None:
                session_token = self.headers.get("X-RepoAtlas-Token")
            if not self._allowed() or session_token != token:
                return self._json(403, {"error": "Invalid local session"})
            origin = self.headers.get("Origin")
            if origin and origin not in {f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"}:
                return self._json(403, {"error": "Invalid origin"})
            try:
                route = urlsplit(self.path).path
            except ValueError:
                return self._json(400, {"error": "Invalid request target"})
            if route not in ("/api/scan", "/api/symbols", "/api/neighborhood", "/api/source", "/api/impact", "/api/path", "/api/architecture", "/api/calls"):
                return self._json(404, {"error": "Not found"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 65536 or self.headers.get_content_type() != "application/json":
                    raise ValueError("Invalid request body")
                request = json.loads(self.rfile.read(size), parse_constant=reject_constant)
                if not isinstance(request, dict):
                    raise ValueError("Expected JSON object")
                if route != "/api/scan":
                    with lock:
                        if not current or request.get("scan") != current["scan"]:
                            raise ValueError("Stale scan. Analyze again.")
                        if "snapshot" not in current:
                            built = Snapshot(current["root"], max_files)
                            if built.hashes != current["hashes"]:
                                current.clear()
                                raise ValueError("Sources changed. Analyze again.")
                            current["snapshot"] = built
                        snapshot = current["snapshot"]
                        if snapshot.changed():
                            current.clear()
                            raise ValueError("Sources changed. Analyze again.")
                    try:
                        result = snapshot.query(route, request)
                    except (SourceChanged, OSError):
                        with lock:
                            if snapshot is current.get("snapshot"):
                                current.clear()
                        raise
                    with lock:
                        if snapshot is not current.get("snapshot"):
                            raise ValueError("Stale scan. Analyze again.")
                    return self._json(200, result)
                if not isinstance(request.get("path"), str) or not request["path"].strip():
                    raise ValueError("A repository directory is required")
                hashes = {}
                report = run_analysis(request["path"], max_files, BUILTINS, fingerprints=hashes)
                report["scan"] = secrets.token_hex(16)
                with lock:
                    current.clear()
                    current.update(hashes=hashes, scan=report["scan"], root=Path(report["root"]))
                self._json(200, report)
            except (OSError, ValueError, SyntaxError, RecursionError) as exc:
                self._json(400, {"error": str(exc)})
            except Exception as exc:
                self.log_error("Analysis failed: %s", exc)
                self._json(500, {"error": "Analysis failed. See the terminal for details."})

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        print(f"Xenoravel {__version__} is running at {url}\nRepository: {root}\nPress Ctrl+C to stop.", flush=True)
        if open_browser:
            webbrowser.open(url)
        server.serve_forever()
