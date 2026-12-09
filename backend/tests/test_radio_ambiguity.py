"""모호한 위치와 철회·정정 문장 처리 (계획서 P0-04).

- 지명 옆에 기준 조사 없이 상대 위치가 붙은 문장("두 번째 갈림길 근처 북쪽 200m")은 지명 중심을 확정 위치로 돌려주지
  않는다. 중심 좌표를 쓰면 지휘관이 경고를 놓치고 승인했을 때 엉뚱한 곳이 수색 완료로 지도에 반영된다.
- "수색 완료했다가 취소합니다" 같은 철회·정정 문장은 이벤트를 만들지 않는다(어느 이벤트를 어떻게 고치는지 규칙이 모른다).
"""
import unittest

import numpy as np

from app.radio.extract import classify, extract_report, is_deliberate_skip
from app.radio.locate import Gazetteer
from app.radio.schema import EventType, Status
from app.radio.update_map import GridSpec, apply_event, new_state

GRID = GridSpec(x0=269000.0, y0=4183000.0, cell_m=30.0, rows=100, cols=100, crs="EPSG:32611")  # 3 km 격자
GAZ = Gazetteer.from_dict({"places": [
    {"name": "두 번째 갈림길", "aliases": ["2번 갈림길"], "x": 270000, "y": 4182000, "radius_m": 150},
    {"name": "동쪽 주차장", "x": 271800, "y": 4181000, "radius_m": 100}]})


def first_event(text, **kwargs):
    result = extract_report(text, "r", gazetteer=GAZ, grid=GRID, **kwargs)
    return result.report.events[0], result.warnings


class AmbiguousPlaceOffsetTest(unittest.TestCase):
    PHRASES = ("두 번째 갈림길 근처 북쪽 200m 수색 완료",
               "두 번째 갈림길 북쪽 200m 수색 완료",
               "두 번째 갈림길 쪽 동쪽 300미터 진입 불가",
               "2번 갈림길 근처 남쪽 150m 쪽 낙석 위험")

    def test_place_center_is_not_returned_as_location(self):
        for text in self.PHRASES:
            with self.subTest(text=text):
                event, warnings = first_event(text)
                self.assertFalse(event.location.resolved)
                self.assertIsNone(event.location.radius_m)
                self.assertTrue(any("기준 지점이 불분명" in w for w in warnings))

    def test_expression_is_kept_so_commander_can_read_it(self):
        event, _ = first_event("두 번째 갈림길 근처 북쪽 200m 수색 완료")
        self.assertEqual((event.location.kind, event.location.value), ("지명", "두 번째 갈림길"))
        self.assertEqual(event.status, Status.PENDING)  # 사라지지 않고 승인 대기로 남는다

    def test_approving_it_does_not_change_the_map(self):
        event, _ = first_event("두 번째 갈림길 근처 북쪽 200m 수색 완료")
        event.status = Status.APPROVED
        before = new_state(np.ones(GRID.shape))
        after = apply_event(before, event, GRID)
        self.assertEqual(after.version, before.version)
        self.assertTrue(np.array_equal(after.prob, before.prob))
        self.assertFalse(after.log[-1]["applied"])
        self.assertIn("위치 불명", after.log[-1]["reason"])

    def test_commander_can_still_fix_location_and_apply(self):
        event, _ = first_event("두 번째 갈림길 근처 북쪽 200m 수색 완료")
        event.location.x, event.location.y, event.location.radius_m = 270000.0, 4182200.0, 100.0
        event.status = Status.EDITED
        before = new_state(np.ones(GRID.shape))
        after = apply_event(before, event, GRID)
        self.assertEqual(after.version, before.version + 1)
        self.assertLess(float(after.prob.max()), float(before.prob.max()) * 1.01)

    def test_clear_cases_still_resolve(self):
        event, _ = first_event("두 번째 갈림길 수색 완료")  # 지명만: 사전 좌표
        self.assertEqual((event.location.x, event.location.y, event.location.radius_m), (270000.0, 4182000.0, 150.0))
        event, _ = first_event("두 번째 갈림길에서 북쪽 200m 수색 완료")  # 기준 조사가 있으면 계산한다
        self.assertEqual((event.location.x, event.location.y), (270000.0, 4182200.0))
        event, _ = first_event("여기서 북쪽 200m 수색 완료", reference_xy=(271000.0, 4181000.0))
        self.assertEqual((event.location.x, event.location.y), (271000.0, 4181200.0))

    def test_without_gazetteer_same_rule(self):
        result = extract_report("동쪽 계곡 근처 북쪽 200m 수색 완료", "r")
        self.assertFalse(result.report.events[0].location.resolved)


class RetractionTest(unittest.TestCase):
    RETRACTIONS = ("수색 완료했다가 다시 취소합니다 동쪽 계곡",
                   "동쪽 계곡 수색 완료라고 했는데 정정합니다 서쪽 계곡입니다",
                   "아까 보고는 철회합니다",
                   "방금 말씀드린 건 잘못 보고했습니다",
                   "동쪽 계곡 낙석 위험 보고 취소해 주세요",
                   "북쪽 능선 진입 불가는 착오였습니다")

    def test_retraction_makes_no_event_and_says_why(self):
        for text in self.RETRACTIONS:
            with self.subTest(text=text):
                result = extract_report(text, "r", gazetteer=GAZ)
                self.assertEqual(result.report.events, [])
                self.assertEqual(result.report.status, Status.LOG_ONLY)
                self.assertTrue(any("취소·정정" in w and "다시 보고" in w for w in result.warnings))

    def test_classify_and_skip_agree(self):
        for text in self.RETRACTIONS:
            with self.subTest(text=text):
                self.assertIsNone(classify(text))
                self.assertTrue(is_deliberate_skip(text))

    def test_ai_fallback_is_not_asked_about_retractions(self):
        def must_not_be_called(sentence):
            raise AssertionError(f"보조 해석에 넘기면 안 되는 문장: {sentence}")
        for text in self.RETRACTIONS:
            with self.subTest(text=text):
                result = extract_report(text, "r", fallback=must_not_be_called)
                self.assertEqual(result.report.events, [])

    def test_other_sentences_in_the_same_report_still_work(self):
        result = extract_report("동쪽 계곡 수색 완료. 서쪽 계곡 수색 완료는 취소합니다. 북쪽 능선 진입 불가", "r")
        self.assertEqual([e.type for e in result.report.events], [EventType.SEARCHED, EventType.BLOCKED])
        self.assertEqual(sum("취소·정정" in w for w in result.warnings), 1)

    def test_normal_reports_are_not_mistaken_for_retractions(self):
        for text, expected in (("동쪽 계곡 수색 완료", EventType.SEARCHED),
                               ("북쪽 능선 진입 불가", EventType.BLOCKED),
                               ("서쪽 사면에서 장갑 발견", EventType.CLUE),
                               ("남쪽 등산로 낙석 위험", EventType.HAZARD)):
            with self.subTest(text=text):
                self.assertEqual(classify(text)[0], expected)
                self.assertFalse(is_deliberate_skip(text))


if __name__ == "__main__":
    unittest.main()
