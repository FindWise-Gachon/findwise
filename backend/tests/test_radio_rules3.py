"""위치 없이 바로 이어진 진입 불가·위험 문장은 앞 이벤트의 설명이다 (녹음 n06에서 확인된 중복).

실행 (저장소 루트에서)
  PYTHONPATH=backend python -m unittest backend/tests/test_radio_rules3.py
"""
import unittest

from app.radio.extract import extract_report
from app.radio.schema import EventType


def events(text):
    return extract_report(text, "t").report.events


class ContinuationTest(unittest.TestCase):
    def test_blocked_followup_is_a_note_not_a_new_event(self):
        out = events("북쪽 등산로 진입 불가입니다. 길이 끊겼습니다.")
        self.assertEqual([(e.type, e.location.value) for e in out], [(EventType.BLOCKED, "북쪽 등산로")])
        self.assertIn("길이 끊겼습니다", out[0].note)

    def test_hazard_followup_is_merged(self):
        out = events("서쪽 능선에 낙석 위험이 있습니다. 붕괴 위험도 있습니다.")
        self.assertEqual([e.type for e in out], [EventType.HAZARD])
        self.assertIn("붕괴 위험도 있습니다", out[0].note)

    def test_followup_with_its_own_location_is_a_new_event(self):
        out = events("북쪽 임도 진입 불가입니다. 서쪽 능선도 진입 불가입니다.")
        self.assertEqual([e.location.value for e in out], ["북쪽 임도", "서쪽 능선"])

    def test_clues_are_never_merged(self):
        out = events("동쪽 계곡에서 배낭을 발견했습니다. 장갑도 발견했습니다.")
        self.assertEqual([e.type for e in out], [EventType.CLUE, EventType.CLUE])

    def test_different_type_is_not_merged(self):
        out = events("북쪽 임도 진입 불가입니다. 낙석 위험이 있습니다.")
        self.assertEqual([e.type for e in out], [EventType.BLOCKED, EventType.HAZARD])

    def test_only_the_next_sentence_is_merged(self):
        out = events("북쪽 등산로 진입 불가입니다. 대원은 대기합니다. 길이 끊겼습니다.")
        self.assertEqual([e.type for e in out], [EventType.BLOCKED, EventType.BLOCKED])

    def test_no_missing_location_warning_for_merged_sentence(self):
        extraction = extract_report("북쪽 등산로 진입 불가입니다. 길이 끊겼습니다.", "t")
        self.assertFalse([w for w in extraction.warnings if "위치 표현을 찾지 못했습니다" in w])

    def test_first_sentence_without_location_is_still_an_event(self):
        out = events("길이 끊겼습니다.")
        self.assertEqual([e.type for e in out], [EventType.BLOCKED])


if __name__ == "__main__":
    unittest.main()
