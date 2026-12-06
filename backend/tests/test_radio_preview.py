import json
import subprocess
import sys
import unittest
from pathlib import Path

from app.radio_preview import radio_preview, run

BACKEND = Path(__file__).resolve().parents[1]
GRID = {"grid_id": "sample", "origin_north_west": [0, 200], "cell_size_m": 100, "rows": 2, "columns": 2}
CELLS = [[0, 0.5], [1, 0.5]]
GAZETTEER = {"places": [{"name": "두 번째 갈림길", "x": 150, "y": 50, "radius_m": 50}]}


def searched(**location):
    return {"event_id": "r1-0", "type": "수색 완료", "confidence": "보통", "note": "", "status": "승인 대기",
            "location": {"kind": "좌표", "value": "x", "x": 50, "y": 150, "radius_m": 50, **location}}


def review(event=None, **extra):
    return {"action": "review", "event": event or searched(), "decision": "승인", "reviewer": "김지휘",
            "cells": CELLS, "applied_ids": [], **extra}


class ExtractActionTest(unittest.TestCase):
    def test_extracts_pending_event_and_attaches_note(self):
        out = radio_preview(GRID, {"action": "extract", "text": "동쪽 계곡 수색 완료. 아무것도 없습니다.", "report_id": "r1"})
        self.assertEqual(out["pending"], ["r1-0"])
        event = out["report"]["events"][0]
        self.assertEqual((event["type"], event["status"], event["note"]), ("수색 완료", "승인 대기", "흔적 없음"))

    def test_resolves_place_anchored_relative_location(self):
        out = radio_preview(GRID, {"action": "extract", "text": "두 번째 갈림길에서 북쪽 100m 수색 완료",
                                   "report_id": "r2", "gazetteer": GAZETTEER})
        location = out["report"]["events"][0]["location"]
        self.assertEqual((location["x"], location["y"]), (150, 150))

    def test_unknown_sentence_becomes_warning_not_event(self):
        out = radio_preview(GRID, {"action": "extract", "text": "점심 먹었습니다", "report_id": "r3"})
        self.assertEqual(out["pending"], [])
        self.assertEqual(out["report"]["status"], "기록만")
        self.assertTrue(out["warnings"])

    def test_rejects_empty_text_and_missing_id(self):
        with self.assertRaisesRegex(ValueError, "비어"):
            radio_preview(GRID, {"action": "extract", "text": "  ", "report_id": "r"})
        with self.assertRaisesRegex(ValueError, "report_id"):
            radio_preview(GRID, {"action": "extract", "text": "수색 완료"})


class ReviewActionTest(unittest.TestCase):
    def test_approve_updates_cells_like_report_preview(self):
        out = radio_preview(GRID, review())
        self.assertTrue(out["applied"] and out["changed"])
        self.assertEqual(out["event"]["status"], "승인")
        self.assertAlmostEqual(out["cells"][0][1], 1 / 3)
        self.assertAlmostEqual(out["cells"][1][1], 2 / 3)
        self.assertEqual(out["record"]["status_after"], "승인")

    def test_reject_leaves_cells_unchanged(self):
        out = radio_preview(GRID, review(decision="거절"))
        self.assertFalse(out["applied"] or out["changed"])
        self.assertEqual(out["event"]["status"], "거절")
        self.assertEqual(out["cells"], CELLS)

    def test_edit_can_supply_missing_radius(self):
        event = searched()
        del event["location"]["radius_m"]
        skipped = radio_preview(GRID, review(event))
        self.assertFalse(skipped["applied"])
        self.assertIn("위치 불명", skipped["reason"])
        edited = radio_preview(GRID, review(event, decision="수정", edits={"location": {"radius_m": 50}}))
        self.assertTrue(edited["applied"])
        self.assertEqual(edited["event"]["status"], "수정 후 승인")

    def test_blocked_adds_marker_without_changing_probability(self):
        event = {**searched(), "type": "진입 불가"}
        out = radio_preview(GRID, review(event))
        self.assertTrue(out["applied"])
        self.assertFalse(out["changed"])
        self.assertEqual(len(out["markers"]), 1)
        self.assertEqual(out["cells"], CELLS)

    def test_cells_are_optional_when_probability_does_not_change(self):
        blocked = radio_preview(GRID, review({**searched(), "type": "진입 불가"}, cells=None))
        self.assertTrue(blocked["applied"])
        self.assertEqual((blocked["cells"], blocked["changed"], len(blocked["markers"])), ([], False, 1))
        rejected = radio_preview(GRID, review(decision="거절", cells=None))
        self.assertEqual((rejected["applied"], rejected["cells"], rejected["event"]["status"]), (False, [], "거절"))
        hazard = radio_preview(GRID, review({**searched(), "type": "위험 요소"}, cells=None))
        self.assertTrue(hazard["applied"])

    def test_cells_are_required_when_probability_would_change(self):
        for event in (searched(), {**searched(), "type": "흔적 발견"}):
            with self.assertRaisesRegex(ValueError, "셀 값"):
                radio_preview(GRID, review(event, cells=None))

    def test_clue_only_reweights_cells_in_the_list(self):
        result = radio_preview(GRID, review({**searched(), "type": "흔적 발견"}))
        self.assertTrue(result["applied"])
        self.assertTrue(result["changed"])
        self.assertEqual([index for index, _ in result["cells"]], [0, 1])  # 목록 밖 셀은 늘지 않는다
        self.assertAlmostEqual(sum(mass for _, mass in result["cells"]), 1.0, places=9)
        self.assertGreater(result["cells"][0][1], result["cells"][1][1])  # 발견 지점에 가까운 셀이 더 커진다

    def test_duplicate_blank_reviewer_and_processed_event_are_refused(self):
        with self.assertRaisesRegex(ValueError, "이미 반영"):
            radio_preview(GRID, review(applied_ids=["r1-0"]))
        with self.assertRaisesRegex(ValueError, "처리자"):
            radio_preview(GRID, review(reviewer=" "))
        with self.assertRaisesRegex(ValueError, "처리할 수 없습니다"):
            radio_preview(GRID, review({**searched(), "status": "승인"}))

    def test_bad_cells_are_refused(self):
        with self.assertRaisesRegex(ValueError, "셀 값"):
            radio_preview(GRID, review(cells=[[0, 0.4], [1, 0.4]]))
        with self.assertRaisesRegex(ValueError, "셀 값"):
            radio_preview(GRID, review(cells=[[0, 0.5], [0, 0.5]]))

    def test_input_is_not_mutated(self):
        request = review()
        snapshot = json.dumps(request, sort_keys=True)
        radio_preview(GRID, request)
        self.assertEqual(json.dumps(request, sort_keys=True), snapshot)


class RunTest(unittest.TestCase):
    def test_run_turns_errors_into_error_json(self):
        self.assertIn("error", run(json.dumps(GRID), "not json"))
        self.assertIn("error", run(json.dumps(GRID), json.dumps({"action": "nope"})))
        self.assertIn("error", run(json.dumps(GRID), json.dumps({"action": "review", "event": {}})))

    def test_command_line_round_trip(self):
        body = json.dumps({"action": "extract", "text": "북쪽 능선 수색 완료", "report_id": "cli"})
        done = subprocess.run([sys.executable, "-B", "-m", "app.radio_preview", json.dumps(GRID)], input=body,
                              capture_output=True, text=True, cwd=BACKEND, check=True)
        self.assertEqual(json.loads(done.stdout)["pending"], ["cli-0"])


if __name__ == "__main__":
    unittest.main()
