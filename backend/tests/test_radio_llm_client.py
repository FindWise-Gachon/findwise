import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from app.radio.llm_assist import RESPONSE_SCHEMA, SYSTEM_PROMPT, make_fallback
from app.radio.llm_client import DEFAULT_MODEL, OpenAIClient, LlmServiceError, from_env
from app.radio.schema import EventType
from app.radio_preview import radio_preview, run

GRID = {"grid_id": "sample", "origin_north_west": [0, 200], "cell_size_m": 100, "rows": 2, "columns": 2}
UNREADABLE = "동쪽 계곡 쪽은 이제 정리됐습니다"  # 규칙이 유형을 판단하지 못하는 문장
KEY = "sk-test-secret"


def text_reply(text):
    return {"choices": [{"index": 0, "message": {"role": "assistant", "content": text}}]}


class FakeService:
    """OpenAI API를 흉내 내는 로컬 서버. 받은 요청을 저장한다."""

    def __init__(self, status=200, payload=None, raw=None):
        outer = self
        self.status, self.payload, self.raw, self.requests = status, payload, raw, []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                outer.requests.append((self.path, {k.lower(): v for k, v in self.headers.items()},
                                       json.loads(self.rfile.read(length))))
                body = outer.raw if outer.raw is not None else json.dumps(outer.payload, ensure_ascii=False).encode("utf-8")
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1/chat/completions"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


class ServiceCase(unittest.TestCase):
    def serve(self, **kwargs):
        service = FakeService(**kwargs)
        self.addCleanup(service.close)
        return service


class FromEnvTest(unittest.TestCase):
    def test_off_by_default(self):
        self.assertIsNone(from_env({}))
        self.assertIsNone(from_env({"OPENAI_API_KEY": ""}))
        self.assertIsNone(from_env({"OPENAI_API_KEY": "   "}))

    def test_kill_switch(self):
        for value in ("off", "OFF", "0", "false"):
            self.assertIsNone(from_env({"OPENAI_API_KEY": KEY, "FINDWISE_LLM": value}), value)

    def test_key_enables_with_default_or_chosen_model(self):
        self.assertEqual(from_env({"OPENAI_API_KEY": KEY}).model, DEFAULT_MODEL)
        self.assertEqual(from_env({"OPENAI_API_KEY": KEY, "FINDWISE_LLM_MODEL": "my-model"}).model, "my-model")

    def test_key_is_not_printed(self):
        self.assertNotIn(KEY, repr(from_env({"OPENAI_API_KEY": KEY})))

    def test_plain_http_to_other_hosts_is_refused(self):
        with self.assertRaises(ValueError):
            OpenAIClient(KEY, url="http://example.com/v1/chat/completions")
        with self.assertRaises(ValueError):
            OpenAIClient("")


class ClientTest(ServiceCase):
    def client(self, service, **kwargs):
        return OpenAIClient(KEY, url=service.url, timeout=3, **kwargs)

    def test_sends_expected_request_and_returns_text(self):
        service = self.serve(payload=text_reply('{"type": "수색 완료"}'))
        reply = self.client(service).complete(SYSTEM_PROMPT, UNREADABLE, RESPONSE_SCHEMA)
        self.assertEqual(reply, '{"type": "수색 완료"}')
        path, headers, body = service.requests[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(headers["authorization"], f"Bearer {KEY}")
        self.assertEqual(body["model"], DEFAULT_MODEL)
        self.assertEqual(body["messages"], [{"role": "system", "content": SYSTEM_PROMPT},
                                            {"role": "user", "content": UNREADABLE}])
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertIsInstance(body["max_completion_tokens"], int)

    def test_code_fence_is_removed(self):
        service = self.serve(payload=text_reply('```json\n{"type": "진입 불가"}\n```'))
        self.assertEqual(self.client(service).complete("s", "u", {}), '{"type": "진입 불가"}')

    def test_failures_raise_without_leaking_the_key(self):
        cases = [dict(status=401, payload={"error": "bad key"}), dict(status=500, payload={}),
                 dict(raw=b"not json"), dict(payload={"choices": []}), dict(payload={"choices": [{"message": {"content": None}}]}),
                 dict(payload={"choices": [{"message": {"refusal": "no"}}]}), dict(payload=[1, 2])]
        for case in cases:
            with self.subTest(case=case):
                service = self.serve(**case)
                with self.assertRaises(LlmServiceError) as caught:
                    self.client(service).complete("s", "u", {})
                self.assertNotIn(KEY, str(caught.exception))

    def test_connection_failure_is_an_error_not_a_hang(self):
        service = self.serve(payload=text_reply("x"))
        url = service.url
        service.close()
        with self.assertRaises(LlmServiceError):
            OpenAIClient(KEY, url=url, timeout=1).complete("s", "u", {})


class WiredIntoExtractTest(ServiceCase):
    def extract(self, llm_client):
        return radio_preview(GRID, {"action": "extract", "text": UNREADABLE, "report_id": "r1"}, llm_client=llm_client)

    def test_without_a_client_the_sentence_stays_a_warning(self):
        out = self.extract(None)
        self.assertEqual(out["pending"], [])
        self.assertTrue(any("유형을 판단하지 못한 문장" in w for w in out["warnings"]))

    def test_llm_type_becomes_a_pending_ai_event(self):
        service = self.serve(payload=text_reply('{"type": "수색 완료"}'))
        out = self.extract(OpenAIClient(KEY, url=service.url, timeout=3))
        event = out["report"]["events"][0]
        self.assertEqual((event["type"], event["status"]), ("수색 완료", "승인 대기"))
        self.assertTrue(event["note"].startswith("[AI 해석]"))
        self.assertEqual(out["pending"], ["r1-0"])

    def test_service_outage_does_not_break_extraction(self):
        service = self.serve(status=500, payload={})
        out = self.extract(OpenAIClient(KEY, url=service.url, timeout=3))
        self.assertEqual(out["pending"], [])
        self.assertTrue(any("유형을 판단하지 못한 문장" in w for w in out["warnings"]))

    def test_rule_readable_sentences_never_call_the_service(self):
        service = self.serve(payload=text_reply('{"type": "진입 불가"}'))
        out = radio_preview(GRID, {"action": "extract", "text": "북쪽 능선 수색 완료", "report_id": "r2"},
                            llm_client=OpenAIClient(KEY, url=service.url, timeout=3))
        self.assertEqual(out["report"]["events"][0]["type"], "수색 완료")
        self.assertEqual(service.requests, [])

    def test_calls_per_report_are_limited(self):
        service = self.serve(payload=text_reply('{"type": null}'))
        fallback = make_fallback(OpenAIClient(KEY, url=service.url, timeout=3), max_calls=2)
        for _ in range(5):
            self.assertIsNone(fallback(UNREADABLE))
        self.assertEqual(len(service.requests), 2)

    def test_run_uses_env_switch(self):
        body = json.dumps({"action": "extract", "text": UNREADABLE, "report_id": "r3"})
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            out = run(json.dumps(GRID), body)
        self.assertEqual(out["pending"], [])


if __name__ == "__main__":
    unittest.main()
