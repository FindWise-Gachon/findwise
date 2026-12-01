import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.radio.soniox_probe import ProbeError
from app.radio_transcribe import (MAX_AUDIO_BYTES, AudioClient, TranscribeInputError, audio_suffix, default_context,
                                  transcribe)

AUDIO = b"\x1a\x45\xdf\xa3" + b"fake-webm-audio" * 20


class FakeApi:
    """Soniox REST를 흉내 내는 가짜 전송 계층 (키·네트워크 없이 시험한다)."""

    def __init__(self, text="여기서 북쪽 200m 수색 완료", statuses=("processing", "completed"), fail_delete=False):
        self.text, self.statuses, self.fail_delete = text, list(statuses), fail_delete
        self.calls, self.deleted, self.uploads, self.created = [], [], [], []
        self._polls = 0

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url))
        path = url.split("/v1", 1)[1]
        if (method, path) == ("POST", "/files"):
            self.uploads.append(body)
            return 201, json.dumps({"id": "file-1"}).encode()
        if (method, path) == ("POST", "/transcriptions"):
            self.created.append(json.loads(body))
            return 200, json.dumps({"id": "tr-1", "status": "queued"}).encode()
        if method == "GET" and path == "/transcriptions/tr-1":
            status = self.statuses[min(self._polls, len(self.statuses) - 1)]
            self._polls += 1
            return 200, json.dumps({"id": "tr-1", "status": status, "error_message": "x"}).encode()
        if method == "GET" and path == "/transcriptions/tr-1/transcript":
            return 200, json.dumps({"text": self.text, "tokens": [{"text": self.text}]}).encode()
        if method == "DELETE":
            if self.fail_delete:
                return 500, b"{}"
            self.deleted.append(path)
            return 204, b""
        return 404, b"{}"


def client_for(api):
    return AudioClient("test-key", transport=api)


class TranscribeTest(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ, {}, clear=False)
        self._env.start()
        os.environ.pop("FINDWISE_GAZETTEER", None)

    def tearDown(self):
        self._env.stop()

    def run_ok(self, api=None, content_type="audio/webm;codecs=opus", **kwargs):
        api = api or FakeApi()
        result = transcribe(AUDIO, content_type, client=client_for(api), sleep=lambda s: None, **kwargs)
        return api, result

    def test_returns_text_and_records_audio_hash(self):
        api, result = self.run_ok()
        self.assertEqual(result["text"], "여기서 북쪽 200m 수색 완료")
        self.assertEqual(result["audio_sha256"], hashlib.sha256(AUDIO).hexdigest())
        self.assertEqual(result["audio_bytes"], len(AUDIO))
        self.assertEqual(result["warnings"], [])

    def test_uploaded_bytes_are_the_received_audio(self):
        api, _ = self.run_ok()
        self.assertIn(AUDIO, api.uploads[0])
        self.assertIn(b'filename="radio.webm"', api.uploads[0])
        self.assertIn(b"Content-Type: audio/webm", api.uploads[0])

    def test_request_asks_for_korean_and_sends_radio_terms(self):
        api, _ = self.run_ok()
        body = api.created[0]
        self.assertEqual(body["language_hints"], ["ko"])
        self.assertEqual(body["file_id"], "file-1")
        self.assertIn("수색 완료", body["context"]["terms"])

    def test_gazetteer_names_are_sent_as_terms(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "gazetteer.json"
            path.write_text(json.dumps({"places": [{"name": "두 번째 갈림길", "aliases": ["둘째 갈림길"], "x": 150,
                                                   "y": 50, "radius_m": 50}]}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"FINDWISE_GAZETTEER": str(path)}):
                api, _ = self.run_ok()
        terms = api.created[0]["context"]["terms"]
        self.assertIn("두 번째 갈림길", terms)
        self.assertIn("둘째 갈림길", terms)
        self.assertIn("수색 완료", terms)
        self.assertFalse([k for k in api.created[0]["context"] if k.startswith("_")])

    def test_missing_gazetteer_file_falls_back_to_default_terms(self):
        with mock.patch.dict(os.environ, {"FINDWISE_GAZETTEER": "/no/such/file.json"}):
            self.assertIn("수색 완료", default_context()["terms"])

    def test_audio_and_transcription_are_deleted_afterwards(self):
        api, _ = self.run_ok()
        self.assertEqual(sorted(api.deleted), ["/files/file-1", "/transcriptions/tr-1"])

    def test_failed_transcription_still_cleans_up(self):
        api = FakeApi(statuses=("error",))
        with self.assertRaises(ProbeError):
            transcribe(AUDIO, "audio/webm", client=client_for(api), sleep=lambda s: None)
        self.assertEqual(sorted(api.deleted), ["/files/file-1", "/transcriptions/tr-1"])

    def test_cleanup_failure_does_not_hide_the_result(self):
        api, result = self.run_ok(FakeApi(fail_delete=True))
        self.assertEqual(result["text"], "여기서 북쪽 200m 수색 완료")

    def test_empty_transcript_is_returned_with_a_warning(self):
        _, result = self.run_ok(FakeApi(text=""))
        self.assertEqual(result["text"], "")
        self.assertTrue(result["warnings"])

    def test_bad_audio_is_refused_before_any_request(self):
        api = FakeApi()
        client = client_for(api)
        with self.assertRaises(TranscribeInputError):
            transcribe(b"", "audio/webm", client=client)
        with self.assertRaises(TranscribeInputError):
            transcribe(b"x" * (MAX_AUDIO_BYTES + 1), "audio/webm", client=client)
        with self.assertRaises(TranscribeInputError):
            transcribe(AUDIO, "application/json", client=client)
        with self.assertRaises(TranscribeInputError):
            transcribe(AUDIO, "", client=client)
        self.assertEqual(api.calls, [])

    def test_content_types_from_browsers(self):
        self.assertEqual(audio_suffix("audio/webm;codecs=opus"), ".webm")
        self.assertEqual(audio_suffix("Audio/MP4"), ".m4a")
        self.assertEqual(audio_suffix("audio/ogg; codecs=opus"), ".ogg")
        self.assertEqual(audio_suffix("audio/x-wav"), ".wav")

    def test_missing_key_is_a_service_error_not_a_crash(self):
        with mock.patch.dict(os.environ, {"SONIOX_API_KEY": ""}):
            with self.assertRaises(ProbeError):
                transcribe(AUDIO, "audio/webm")

    def test_key_is_never_in_the_result(self):
        _, result = self.run_ok()
        self.assertNotIn("test-key", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
