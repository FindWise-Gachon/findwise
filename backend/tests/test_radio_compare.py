"""규칙 vs AI 보조 비교(compare.py) 시험. 실제 AI 서비스는 부르지 않고 가짜 클라이언트를 쓴다."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.radio import compare
from app.radio.compare import CountingClient, compare as run_compare, load_flags
from app.radio.evaluate import load_test_set
from app.radio.extract import classify, is_deliberate_skip
from app.radio.locate import Gazetteer

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"
GAZ = Gazetteer.from_dict({"places": [{"name": "두 번째 갈림길", "x": 270000, "y": 4182000, "radius_m": 150}]})

HAZARD = '{"type": "위험 요소"}'
SEARCHED = '{"type": "수색 완료"}'
# extract_report는 문장 끝의 마침표를 떼고 AI에 보낸다
HELP = "서쪽 계곡에 바위가 무너질 것 같아요"
HURT = "점심은 먹었습니다"


class FakeClient:
    model = "fake-model"

    def __init__(self, replies):
        self.replies, self.seen = replies, []

    def complete(self, system, user, schema):
        self.seen.append(user)
        reply = self.replies.get(user, '{"type": null}')
        if isinstance(reply, Exception):
            raise reply
        return reply


def write_set(cases, role="dev"):
    handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump({"schema_version": 1, "set_role": role, "cases": cases}, handle, ensure_ascii=False)
    handle.close()
    return handle.name


CASES = [
    {"id": "a", "tags": ["paraphrase"], "text": "서쪽 계곡에 바위가 무너질 것 같아요.",
     "expected": [{"type": "위험 요소", "location": "서쪽 계곡"}]},                    # 규칙이 놓치고 AI가 맞힌다
    {"id": "b", "tags": ["unprocessable"], "text": "점심은 먹었습니다.", "expected": []},  # AI가 잘못 이벤트를 만든다
    {"id": "c", "tags": ["basic"], "text": "동쪽 계곡 수색 완료.",
     "expected": [{"type": "수색 완료", "location": "동쪽 계곡"}]},                      # 규칙이 맞힌다(AI 호출 없음)
    {"id": "d", "tags": ["ambiguous_location"], "text": "두 번째 갈림길 근처 북쪽 200m 수색 완료.",
     "expected": [{"type": "수색 완료", "location": "두 번째 갈림길"}], "no_coordinate": True},
]


class CountingClientTest(unittest.TestCase):
    def test_counts_calls_errors_invalid_and_latency(self):
        client = CountingClient(FakeClient({"ok": HAZARD, "null": '{"type": null}', "bad": "not json",
                                            "boom": RuntimeError("down")}))
        self.assertEqual(client.complete("s", "ok", {}), HAZARD)
        client.complete("s", "null", {})
        client.complete("s", "bad", {})
        with self.assertRaises(RuntimeError):
            client.complete("s", "boom", {})
        stats = client.stats()
        self.assertEqual((stats["calls"], stats["errors"], stats["invalid_replies"]), (4, 1, 1))
        self.assertEqual(len(client.latencies), 4)
        self.assertGreaterEqual(stats["latency_max_s"], stats["latency_p95_s"])
        self.assertGreaterEqual(stats["latency_p95_s"], 0)

    def test_empty_stats_are_none(self):
        stats = CountingClient(FakeClient({})).stats()
        self.assertEqual((stats["calls"], stats["latency_avg_s"], stats["latency_max_s"]), (0, None, None))


class CompareTest(unittest.TestCase):
    def setUp(self):
        self.path = write_set(CASES)
        self.addCleanup(os.unlink, self.path)
        self.cases, _ = load_test_set(self.path)
        self.flags, _ = load_flags(self.path)

    def test_rules_only_has_no_ai_part(self):
        result = run_compare(self.cases, self.flags, gazetteer=GAZ)
        self.assertNotIn("ai", result)
        self.assertEqual(result["rules"]["type_exact_cases"], 3)  # a만 틀림(규칙이 못 읽음)
        self.assertEqual(result["rules"]["wrong_coordinates"], {"cases": 1, "wrong": 0})
        self.assertEqual(result["rules"]["ai_events"], 0)

    def test_ai_helps_and_hurts_and_is_counted(self):
        client = FakeClient({HELP: HAZARD, HURT: SEARCHED})
        result = run_compare(self.cases, self.flags, gazetteer=GAZ, client=client)
        self.assertEqual(result["helped"], ["a"])
        self.assertEqual(result["hurt"], ["b"])
        self.assertEqual(result["ai"]["ai_events"], 2)
        self.assertEqual(result["ai"]["llm"]["calls"], 2)  # 규칙이 읽은 문장(c, d)과 일부러 건너뛴 문장은 보내지 않는다
        self.assertEqual(sorted(client.seen), sorted([HELP, HURT]))

    def test_ai_failure_changes_nothing(self):
        client = FakeClient({HELP: RuntimeError("down")})
        result = run_compare(self.cases, self.flags, gazetteer=GAZ, client=client)
        self.assertEqual((result["helped"], result["hurt"]), ([], []))
        self.assertEqual(result["ai"]["llm"]["errors"], 1)
        self.assertEqual(result["ai"]["type_exact_cases"], result["rules"]["type_exact_cases"])

    def test_wrong_coordinate_is_counted_when_a_center_is_returned(self):
        # 모호한 위치가 아닌 문장을 no_coordinate로 표시하면 좌표가 확정된 것으로 센다(지표가 실제로 작동하는지 확인)
        cases = [{"id": "x", "tags": [], "text": "두 번째 갈림길 수색 완료.",
                  "expected": [{"type": "수색 완료", "location": "두 번째 갈림길", "confidence": "보통"}]}]
        result = run_compare(cases, {"x"}, gazetteer=GAZ)
        self.assertEqual(result["rules"]["wrong_coordinates"], {"cases": 1, "wrong": 1})


class FlagsAndSamplesTest(unittest.TestCase):
    def test_flags_read_from_file(self):
        path = write_set(CASES, role="final")
        self.addCleanup(os.unlink, path)
        self.assertEqual(load_flags(path), ({"d"}, "final"))

    def test_shipped_sets_load_and_ids_are_unique_across_sets(self):
        seen = {}
        for name in ("radio-test-set.json", "radio-test-set-dev-ext.json", "radio-test-set-final.json"):
            cases, digest = load_test_set(SAMPLES / name)
            self.assertEqual(len(digest), 64)
            for case in cases:
                seen.setdefault(case["id"], name)
                self.assertEqual(seen[case["id"]], name, f"{case['id']}가 시험지 사이에서 겹칩니다")
        self.assertEqual(load_flags(SAMPLES / "radio-test-set-final.json")[1], "final")

    def test_final_set_covers_required_categories_and_texts_do_not_overlap_dev(self):
        final, _ = load_test_set(SAMPLES / "radio-test-set-final.json")
        tags = {tag for case in final for tag in case["tags"]}
        for needed in ("negation", "retraction", "correction", "duplicate_place", "relative", "time_omitted",
                       "number_noise", "multi_report", "unprocessable"):
            self.assertIn(needed, tags)
        dev_texts = {c["text"] for name in ("radio-test-set.json", "radio-test-set-dev-ext.json")
                     for c in load_test_set(SAMPLES / name)[0]}
        self.assertFalse(dev_texts & {c["text"] for c in final}, "최종용과 개발용에 같은 문장이 있습니다")

    def test_rules_never_confirm_a_coordinate_for_flagged_cases(self):
        gazetteer = Gazetteer.from_json_file(SAMPLES / "radio-gazetteer-example.json")
        for name in ("radio-test-set-dev-ext.json", "radio-test-set-final.json"):
            cases, _ = load_test_set(SAMPLES / name)
            flags, _ = load_flags(SAMPLES / name)
            result = run_compare(cases, flags, gazetteer=gazetteer)
            self.assertEqual(result["rules"]["wrong_coordinates"]["wrong"], 0, name)
            self.assertGreater(result["rules"]["wrong_coordinates"]["cases"], 0, name)


class DevExtensionAiHeadroomTest(unittest.TestCase):
    """개발용 확장 시험지에는 AI 보조가 일할 문항이 있어야 비교가 의미 있다(규칙이 못 읽는 문장이 하나도 없으면 호출이 0회다)."""

    def setUp(self):
        self.cases, _ = load_test_set(SAMPLES / "radio-test-set-dev-ext.json")
        self.flags, _ = load_flags(SAMPLES / "radio-test-set-dev-ext.json")
        self.gazetteer = Gazetteer.from_json_file(SAMPLES / "radio-gazetteer-example.json")

    @staticmethod
    def sentence(case):
        return case["text"].rstrip(".")

    def rule_misses(self):
        return [c for c in self.cases if classify(self.sentence(c)) is None and not is_deliberate_skip(self.sentence(c))]

    def test_there_are_sentences_only_the_ai_can_read_and_sentences_it_must_leave_alone(self):
        misses = self.rule_misses()
        self.assertGreaterEqual(sum(1 for c in misses if c["expected"]), 8)      # AI가 맞혀야 하는 문장
        self.assertGreaterEqual(sum(1 for c in misses if not c["expected"]), 4)  # AI가 이벤트로 만들면 안 되는 문장

    def test_a_perfect_ai_would_pass_every_case_so_the_labels_are_reachable(self):
        replies = {self.sentence(c): json.dumps({"type": c["expected"][0]["type"] if c["expected"] else None},
                                                ensure_ascii=False) for c in self.rule_misses()}
        result = run_compare(self.cases, self.flags, gazetteer=self.gazetteer, client=FakeClient(replies))
        self.assertEqual(result["ai"]["failures"], [])
        self.assertEqual(result["ai"]["llm"]["calls"], len(replies))
        self.assertEqual(result["hurt"], [])
        self.assertGreaterEqual(len(result["helped"]), 8)

    def test_an_ai_that_reads_everything_as_an_event_is_caught(self):
        replies = {self.sentence(c): SEARCHED for c in self.rule_misses()}
        result = run_compare(self.cases, self.flags, gazetteer=self.gazetteer, client=FakeClient(replies))
        self.assertGreaterEqual(len(result["hurt"]), 4)


class CommandLineTest(unittest.TestCase):
    def run_main(self, argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env or {}, clear=True), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = compare.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_without_key_runs_rules_only_and_says_so(self):
        path = write_set(CASES)
        self.addCleanup(os.unlink, path)
        code, out, err = self.run_main([path])
        self.assertEqual(code, 0)
        self.assertIn("규칙만", out)
        self.assertIn("SHA-256", out)
        self.assertIn("OPENAI_API_KEY", err)
        self.assertNotIn("규칙+AI", out)

    def test_json_output_records_hashes_and_refuses_overwrite(self):
        path = write_set(CASES)
        self.addCleanup(os.unlink, path)
        gaz = str(SAMPLES / "radio-gazetteer-example.json")
        code, out, _ = self.run_main([path, "--no-llm", "--json", "--gazetteer", gaz])
        self.assertEqual(code, 0)
        meta = json.loads(out)["meta"]
        self.assertEqual(len(meta["test_set"]["sha256"]), 64)
        self.assertEqual(len(meta["gazetteer"]["sha256"]), 64)
        self.assertNotIn("llm", meta)
        target = Path(tempfile.mkdtemp()) / "result.json"
        self.assertEqual(self.run_main([path, "--no-llm", "--out", str(target)])[0], 0)
        self.assertTrue(target.exists())
        code, _, err = self.run_main([path, "--no-llm", "--out", str(target)])
        self.assertEqual(code, 1)
        self.assertIn("덮어쓰지", err)

    def test_missing_file_is_an_error_not_a_traceback(self):
        code, _, err = self.run_main(["/no/such/file.json", "--no-llm"])
        self.assertEqual(code, 1)
        self.assertIn("오류", err)


if __name__ == "__main__":
    unittest.main()
