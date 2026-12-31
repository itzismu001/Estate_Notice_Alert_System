"""HTTP contract checks with a synthetic file header, not real land data."""
import http.client
import importlib.util
import tempfile
import threading
import unittest
from pathlib import Path

script = Path(__file__).resolve().parents[1] / "scripts" / "serve_cadastral_tiles.py"
spec = importlib.util.spec_from_file_location("serve_cadastral_tiles", script)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class TileServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "fixture.pmtiles"
        self.data = b"PMTiles\x03" + bytes(range(256)) * 2
        self.path.write_bytes(self.data)
        self.server = module.ThreadingHTTPServer(
            ("127.0.0.1", 0), module.make_handler(self.path, module.ALLOWED_ORIGINS)
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self, method="GET", path=module.ROUTE, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            conn.request(method, path, headers=headers or {})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def test_range_returns_exact_bytes_and_cors(self):
        status, headers, body = self.request(headers={"Range": "bytes=0-126", "Origin": "http://localhost:5173"})
        self.assertEqual(status, 206)
        self.assertEqual(body, self.data[:127])
        self.assertEqual(headers["Content-Range"], f"bytes 0-126/{len(self.data)}")
        self.assertEqual(headers["Access-Control-Allow-Origin"], "http://localhost:5173")
        self.assertIn("ETag", headers)

    def test_end_is_clamped(self):
        status, _, body = self.request(headers={"Range": "bytes=510-99999"})
        self.assertEqual(status, 206)
        self.assertEqual(body, self.data[510:])

    def test_full_file_and_multiple_ranges_rejected(self):
        for headers in ({}, {"Range": "bytes=0-1,10-12"}, {"Range": "bytes=1000-1001"}):
            self.assertEqual(self.request(headers=headers)[0], 416)
        self.assertIsNone(module.range_bounds("bytes=0-40000000", 50_000_000))

    def test_origin_host_and_path_restrictions(self):
        self.assertEqual(self.request(headers={"Range": "bytes=0-1", "Origin": "https://other.example"})[0], 403)
        self.assertEqual(self.request(headers={"Range": "bytes=0-1", "Host": "evil.example"})[0], 403)
        self.assertEqual(self.request(path="/etc/passwd", headers={"Range": "bytes=0-10"})[0], 404)

    def test_head_and_preflight(self):
        status, headers, body = self.request("HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Length"], str(len(self.data)))
        self.assertEqual(body, b"")
        status, headers, _ = self.request("OPTIONS", headers={"Origin": "http://127.0.0.1:5173"})
        self.assertEqual(status, 204)
        self.assertIn("Range", headers["Access-Control-Allow-Headers"])

    def test_changed_archive_and_mismatched_etag_fail_closed(self):
        self.assertEqual(self.request(headers={"Range": "bytes=0-1", "If-Match": '"old"'})[0], 412)
        self.path.write_bytes(self.data + b"changed")
        self.assertEqual(self.request(headers={"Range": "bytes=0-1"})[0], 409)


if __name__ == "__main__":
    unittest.main()
