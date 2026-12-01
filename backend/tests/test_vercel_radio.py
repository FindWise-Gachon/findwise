import importlib.util
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import HTTPServer
from pathlib import Path

FUNCTION = Path(__file__).resolve().parents[2] / "frontend" / "api" / "radio.py"
GRID = {"grid_id": "sample", "origin_north_west": [0, 200], "cell_size_m": 100, "rows": 2, "columns": 2}


def load_function():
    spec = importlib.util.spec_from_file_location("vercel_radio_function", FUNCTION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(FUNCTION.is_file(), "frontend/api/radio.py가 없습니다")
class VercelRadioFunctionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_function()
        cls.server = HTTPServer(("127.0.0.1", 0), cls.module.handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/api/radio"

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

    def test_extract_returns_pending_event(self):
        status, out = self.call({"grid": GRID, "action": "extract", "text": "북쪽 능선 수색 완료", "report_id": "v1"})
        self.assertEqual(status, 200)
        self.assertEqual(out["pending"], ["v1-0"])

    def test_review_updates_cells(self):
        event = {"event_id": "v1-0", "type": "수색 완료", "confidence": "보통", "note": "", "status": "승인 대기",
                 "location": {"kind": "좌표", "value": "x", "x": 50, "y": 150, "radius_m": 50}}
        status, out = self.call({"grid": GRID, "action": "review", "event": event, "decision": "승인",
                                 "reviewer": "김지휘", "cells": [[0, 0.5], [1, 0.5]], "applied_ids": []})
        self.assertEqual(status, 200)
        self.assertTrue(out["applied"])
        self.assertAlmostEqual(out["cells"][0][1], 1 / 3)

    def test_input_errors_are_422_and_shape_errors_are_400(self):
        status, out = self.call({"grid": GRID, "action": "extract", "text": " ", "report_id": "v2"})
        self.assertEqual(status, 422)
        self.assertIn("error", out)
        self.assertEqual(self.call({"action": "extract"})[0], 400)  # grid 없음
        self.assertEqual(self.call(raw=b"not json")[0], 400)
        self.assertEqual(self.call({"grid": GRID}, headers={"Content-Type": "text/plain"})[0], 400)

    def test_wrong_method_origin_and_size_are_refused(self):
        self.assertEqual(self.call(method="GET")[0], 405)
        self.assertEqual(self.call({"grid": GRID, "action": "extract", "text": "수색 완료", "report_id": "o"},
                                   headers={"Origin": "https://evil.example"})[0], 403)
        big = {"grid": GRID, "action": "extract", "text": "가" * (self.module.MAX_BODY + 1), "report_id": "b"}
        self.assertEqual(self.call(big)[0], 413)

    def test_same_origin_header_is_accepted(self):
        host = f"127.0.0.1:{self.server.server_port}"
        status, _ = self.call({"grid": GRID, "action": "extract", "text": "북쪽 능선 수색 완료", "report_id": "s"},
                              headers={"Origin": f"http://{host}"})
        self.assertEqual(status, 200)


if __name__ == "__main__":
    unittest.main()
