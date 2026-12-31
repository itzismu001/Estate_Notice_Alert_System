"""Loopback-only development server for a single pre-downloaded PMTiles archive.

No directory listing, arbitrary path lookup, production mode, or full-file GET.
The frontend reads only bounded HTTP byte ranges; the archive stays outside Git.
"""
import argparse
import os
import re
import stat
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROUTE = "/karnataka.pmtiles"
PORT = 8787
MAX_RANGE_BYTES = 32 * 1024 * 1024
ALLOWED_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}


def range_bounds(value, size):
    """Return an inclusive interval, or None for unsupported/oversized ranges."""
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"bytes=(\d{1,20})-(\d{0,20})", value)
    if not match:
        return None
    start = int(match.group(1))
    end = min(int(match.group(2)) if match.group(2) else size - 1, size - 1)
    if start >= size or end < start or end - start + 1 > MAX_RANGE_BYTES:
        return None
    return start, end


def make_handler(path, allowed_origins):
    path = Path(path).resolve(strict=True)
    initial = path.stat()
    with path.open("rb") as f:
        if not stat.S_ISREG(initial.st_mode) or initial.st_size < 127 or f.read(8) != b"PMTiles\x03":
            raise ValueError("A regular PMTiles v3 archive is required.")

    size = initial.st_size
    fingerprint = (initial.st_dev, initial.st_ino, size, initial.st_mtime_ns)
    etag = f'"{initial.st_ino:x}-{size:x}-{initial.st_mtime_ns:x}"'

    class Handler(BaseHTTPRequestHandler):
        def _origin(self):
            return self.headers.get("Origin")

        def _valid_request(self):
            port = self.server.server_port
            host = self.headers.get("Host")
            if host not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
                self.send_error(403)
                return False
            origin = self._origin()
            if origin is not None and origin not in allowed_origins:
                self.send_error(403)
                return False
            if self.path != ROUTE:
                self.send_error(404)
                return False
            return True

        def _headers(self, status, length, *, content_range=None, content_type="application/octet-stream"):
            self.send_response(status)
            origin = self._origin()
            if origin in allowed_origins:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Range, If-Match, If-None-Match, If-Range")
                self.send_header("Access-Control-Expose-Headers", "ETag, Content-Range, Content-Length, Accept-Ranges")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("ETag", etag)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if content_range is not None:
                self.send_header("Content-Range", content_range)
            self.end_headers()

        def do_OPTIONS(self):
            if self._valid_request():
                self._headers(204, 0)

        def _same_file(self, f):
            current = os.fstat(f.fileno())
            return (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns) == fingerprint

        def do_HEAD(self):
            if not self._valid_request():
                return
            try:
                with path.open("rb") as f:
                    if not self._same_file(f):
                        self._headers(409, 0)
                        return
                    self._headers(200, size)
            except OSError:
                self._headers(503, 0)

        def do_GET(self):
            if not self._valid_request():
                return
            requested_etag = self.headers.get("If-Match")
            if requested_etag and requested_etag not in {"*", etag}:
                self._headers(412, 0)
                return
            if_range = self.headers.get("If-Range")
            if if_range and if_range != etag:
                self._headers(412, 0)
                return
            interval = range_bounds(self.headers.get("Range"), size)
            if interval is None:
                self._headers(416, 0, content_range=f"bytes */{size}")
                return
            start, end = interval
            try:
                with path.open("rb") as f:
                    if not self._same_file(f):
                        self._headers(409, 0)
                        return
                    f.seek(start)
                    # Pre-read bounded data before writing response headers.
                    data = f.read(end - start + 1)
                    if len(data) != end - start + 1 or not self._same_file(f):
                        self._headers(409, 0)
                        return
            except OSError:
                self._headers(503, 0)
                return
            self._headers(206, len(data), content_range=f"bytes {start}-{end}/{size}")
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--frontend-port", type=int, default=5173)
    args = parser.parse_args()
    if not 1024 <= args.frontend_port <= 65535:
        parser.error("Frontend port must be between 1024 and 65535.")
    origins = {f"http://localhost:{args.frontend_port}", f"http://127.0.0.1:{args.frontend_port}"}
    handler = make_handler(args.file, origins)
    with ThreadingHTTPServer(("127.0.0.1", PORT), handler) as server:
        print(f"Local GIS range service: http://127.0.0.1:{PORT}{ROUTE}", flush=True)
        print(f"Allowed frontend origins: {', '.join(sorted(origins))}", flush=True)
        print("Local development only. Do not expose this service on a public interface.", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
