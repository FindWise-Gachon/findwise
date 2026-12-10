import unittest

from app.radio.review import MAX_RADIUS_M
from app.radio_preview import radio_preview

GRID = {"grid_id": "sample", "origin_north_west": [0, 200], "cell_size_m": 100, "rows": 2, "columns": 2}
CELLS = [[0, 0.5], [1, 0.5]]
WITH_RADIUS = {"places": [{"name": "동쪽 갈림길", "x": 150, "y": 50, "radius_m": 50}]}
NO_RADIUS = {"places": [{"name": "동쪽 갈림길", "x": 150, "y": 50}]}


def extract(text, gazetteer=None):
    body = {"action": "extract", "text": text, "report_id": "r1"}
    if gazetteer is not None:
        body["gazetteer"] = gazetteer
    return radio_preview(GRID, body)["report"]["events"][0]


def searched(confidence="보통", **location):
    return {"event_id": "r1-0", "type": "수색 완료", "confidence": confidence, "note": "", "status": "승인 대기",
            "location": {"kind": "좌표", "value": "x", "x": 50, "y": 150, "radius_m": 50, **location}}


def review(event, **extra):
    return {"action": "review", "event": event, "decision": "승인", "reviewer": "김지휘",
            "cells": CELLS, "applied_ids": [], **extra}


class MissingFieldsTest(unittest.TestCase):
    def test_searched_without_any_place_needs_location(self):
        self.assertEqual(extract("수색 완료했습니다")["missing"], ["location"])

    def test_searched_at_place_with_radius_needs_nothing(self):
        self.assertEqual(extract("동쪽 갈림길 수색 완료했습니다", WITH_RADIUS)["missing"], [])

    def test_searched_at_place_without_radius_needs_radius(self):
        self.assertEqual(extract("동쪽 갈림길 수색 완료했습니다", NO_RADIUS)["missing"], ["radius_m"])

    def test_clue_needs_only_a_point(self):
        self.assertEqual(extract("동쪽 갈림길에서 발자국을 발견했습니다", NO_RADIUS)["missing"], [])
        self.assertEqual(extract("발자국을 발견했습니다")["missing"], ["location"])

    def test_blocked_and_hazard_need_nothing(self):
        self.assertEqual(extract("진입 불가입니다")["missing"], [])

    def test_event_with_missing_key_can_be_sent_back_for_review(self):
        event = extract("동쪽 갈림길 수색 완료했습니다", WITH_RADIUS)
        self.assertIn("missing", event)
        out = radio_preview(GRID, review(event))  # 화면이 받은 이벤트를 그대로 보내도 된다
        self.assertTrue(out["applied"])


class RadiusLimitTest(unittest.TestCase):
    def test_edit_over_the_limit_is_refused(self):
        event = searched()
        with self.assertRaisesRegex(ValueError, "이하"):
            radio_preview(GRID, review(event, decision="수정", edits={"location": {"radius_m": 200000}}))
        with self.assertRaisesRegex(ValueError, "이하"):
            radio_preview(GRID, review(event, decision="수정", edits={"location": {"radius_m": MAX_RADIUS_M + 0.5}}))

    def test_event_over_the_limit_is_refused_even_without_edits(self):
        with self.assertRaisesRegex(ValueError, "이하"):
            radio_preview(GRID, review(searched(radius_m=200000)))

    def test_the_limit_itself_and_small_values_are_accepted(self):
        self.assertTrue(radio_preview(GRID, review(searched(radius_m=MAX_RADIUS_M)))["applied"])
        self.assertTrue(radio_preview(GRID, review(searched(radius_m=1)))["applied"])


class ConfidenceRemovesSearchedMassTest(unittest.TestCase):
    """확인 강도(꼼꼼히 80% / 보통 50% / 대충 30%)가 /api/radio 승인 경로에서 반영되는지 확인한다.
    셀 0만 수색 구역(반경 50 m)이고 셀 1은 밖이다. 반영 뒤 구역 안 확률 = (1-POD)/(2-POD)."""

    def inside_mass(self, confidence, **extra):
        out = radio_preview(GRID, review(searched(confidence), **extra))
        self.assertTrue(out["applied"])
        return dict((index, mass) for index, mass in out["cells"])[0]

    def test_pod_by_confidence(self):
        for confidence, pod in (("꼼꼼히", 0.8), ("보통", 0.5), ("대충", 0.3)):
            self.assertAlmostEqual(self.inside_mass(confidence), (1 - pod) / (2 - pod), places=9, msg=confidence)

    def test_confidence_edit_during_review_is_used(self):
        out = radio_preview(GRID, review(searched("대충"), decision="수정", edits={"confidence": "꼼꼼히"}))
        self.assertEqual(out["event"]["confidence"], "꼼꼼히")
        self.assertAlmostEqual(dict(out["cells"])[0], 0.2 / 1.2, places=9)


if __name__ == "__main__":
    unittest.main()
