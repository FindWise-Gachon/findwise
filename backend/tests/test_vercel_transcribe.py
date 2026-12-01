import importlib.util
import json
import os
import threading
import unittest
import urllib.error
import urllib.request
from http.server import HTTPServer
from pathlib import Path
from unittest import mock

FUNCTION = Path(__file__).resolve().parents[2] / "frontend" / "api" / "transcribe.py"
AUDIO = b"\x1a\x45\xdf\xa3" + b"fake-webm-audio" * 20


def load_function():
    spec = importlib.util.spec_from_file_location("vercel_transcribe_function", FUNCTION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(FUNCTION.is_file(), "frontend/api/transcribe.py가 없습니다")
class VercelTranscribeFunctionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_function()
        cls.server = HTTPServer(("127.0.0.1", 0), cls.module.handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/api/transcribe"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.seen = []
        self._env = mock.patch.dict(os.environ, {"SONIOX_API_KEY": "test-key"})
        self._env.start()

    def tearDown(self):
        self._env.stop()

    def fake(self, result=None, error=None):
        def run(audio, content_type):
            self.seen.append((audio, content_type))
            if error:
                raise error
            return result or {"text": "수색 완료", "audio_sha256": "x", "audio_bytes": len(audio), "model": "m",
                              "warnings": []}
        return mock.patch.object(self.module, "transcribe", run)

    def call(self, data=AUDIO, *, method="POST", content_type="audio/webm;codecs=opus", headers=None):
        merged = {"Content-Type": content_type, **(headers or {})} if content_type else dict(headers or {})
        request = urllib.request.Request(self.url, data=data, method=method, headers=merged)
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_raw_audio_is_passed_through_and_text_returned(self):
        with self.fake():
            status, out = self.call()
        self.assertEqual(status, 200)
        self.assertEqual(out["text"], "수색 완료")
        self.assertEqual(self.seen, [(AUDIO, "audio/webm;codecs=opus")])

    def test_non_audio_type_is_415_and_nothing_is_transcribed(self):
        with self.fake():
            self.assertEqual(self.call(content_type="application/json")[0], 415)
            self.assertEqual(self.call(content_type=None)[0], 415)
        self.assertEqual(self.seen, [])

    def test_missing_key_is_503_without_naming_the_value(self):
        with mock.patch.dict(os.environ, {"SONIOX_API_KEY": ""}), self.fake():
            status, out = self.call()
        self.assertEqual(status, 503)
        self.assertIn("SONIOX_API_KEY", out["error"])
        self.assertEqual(self.seen, [])

    def test_empty_and_oversized_bodies(self):
        with self.fake():
            self.assertEqual(self.call(data=b"")[0], 400)
            big = b"x" * (self.module.MAX_BODY + 1)
            self.assertEqual(self.call(data=big)[0], 413)
        self.assertEqual(self.seen, [])

    def test_wrong_method_and_other_origin_are_refused(self):
        with self.fake():
            self.assertEqual(self.call(data=None, method="GET")[0], 405)
            self.assertEqual(self.call(headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.seen, [])

    def test_same_origin_is_accepted(self):
        host = f"127.0.0.1:{self.server.server_port}"
        with self.fake():
            self.assertEqual(self.call(headers={"Origin": f"http://{host}"})[0], 200)

    def test_bad_audio_content_is_422(self):
        with self.fake(error=self.module.TranscribeInputError("녹음이 비어 있습니다")):
            status, out = self.call()
        self.assertEqual(status, 422)
        self.assertIn("error", out)

    def test_service_error_is_502_and_hides_the_detail(self):
        with self.fake(error=self.module.ProbeError("HTTP 401 secret-detail-from-soniox")):
            status, out = self.call()
        self.assertEqual(status, 502)
        self.assertNotIn("secret-detail", json.dumps(out, ensure_ascii=False))
        self.assertNotIn("test-key", json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
