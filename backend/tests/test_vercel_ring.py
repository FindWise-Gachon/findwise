import base64
import importlib.util
import json
import threading
import unittest
import urllib.error
import urllib.request
import zlib
from http.server import HTTPServer
from pathlib import Path

import numpy as np

from app.ring_preview import ring_preview

FUNCTION = Path(__file__).resolve().parents[2] / "api" / "ring.py"
GRID = {"schema_version": 1, "grid_id": "sample", "origin_north_west": [0, 4000], "cell_size_m": 100, "rows": 40, "columns": 50}


def load_function():
    spec = importlib.util.spec_from_file_location("vercel_ring_function", FUNCTION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(FUNCTION.is_file(), "api/ring.py가 없습니다")
class VercelRingFunctionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_function()
        cls.server = HTTPServer(("127.0.0.1", 0), cls.module.handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/api/ring"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def call(self, body=None, *, method="POST", headers=None, raw=None):
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode("utf-8"))
        merged = {"Content-Type": "application/json", **(headers or {})}
        request = urllib.request.Request(self.url, data=data, method=method, headers=merged)
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_compressed_result_matches_dev_preview(self):
        status, out = self.call({"grid": GRID, "point": [800, 3000]})
        self.assertEqual(status, 200)
        self.assertNotIn("cell_indices", out)
        expected = ring_preview(GRID, (800.0, 3000.0))
        self.assertEqual(zlib.decompress(base64.b64decode(out.pop("cell_indices_zlib"))),
                         base64.b64decode(expected.pop("cell_indices")))
        self.assertEqual(out, expected)

    def test_full_20km_grid_fits_vercel_response_limit(self):
        grid = {**GRID, "origin_north_west": [0, 20000], "cell_size_m": 10, "rows": 2000, "columns": 2000}
        status, out = self.call({"grid": grid, "point": [10000, 10000]})
        self.assertEqual(status, 200)
        self.assertLess(len(json.dumps(out)), 4_500_000)
        indices = np.frombuffer(zlib.decompress(base64.b64decode(out["cell_indices_zlib"])), dtype=np.uint8)
        self.assertEqual(indices.size, 4_000_000)

    def test_input_errors_are_422_and_shape_errors_are_400(self):
        self.assertEqual(self.call({"grid": GRID, "point": [-10, 3000]})[0], 422)  # 격자 밖
        self.assertEqual(self.call({"grid": GRID, "point": [800]})[0], 422)
        self.assertEqual(self.call({"grid": {**GRID, "rows": 3000, "columns": 3000}, "point": [800, 3000]})[0], 422)
        self.assertEqual(self.call({"point": [800, 3000]})[0], 422)
        self.assertEqual(self.call(raw=b"not json")[0], 400)
        self.assertEqual(self.call([800, 3000])[0], 400)
        self.assertEqual(self.call({"grid": GRID}, headers={"Content-Type": "text/plain"})[0], 400)

    def test_wrong_method_origin_and_size_are_refused(self):
        self.assertEqual(self.call(method="GET")[0], 405)
        self.assertEqual(self.call({"grid": GRID, "point": [800, 3000]}, headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.call({"grid": GRID, "point": [800, 3000], "pad": "x" * self.module.MAX_BODY})[0], 413)


if __name__ == "__main__":
    unittest.main()
