"""추출 규칙 개선: 부정("가 아니라"), 수색 완료 부정, 해소된 위험, 끊긴 말, 위치 없이 먼저 나온 "발견하지 못했습니다".

실행 (저장소 루트에서)
  PYTHONPATH=backend python -m unittest backend/tests/test_radio_rules2.py
"""
import unittest

from app.radio.extract import classify, extract_report, is_deliberate_skip
from app.radio.schema import EventType


def events(text, **kw):
    return extract_report(text, "t", **kw).report.events


def summary(text):
    return [(e.type, e.location.value, e.note) for e in events(text)]


class NotButTest(unittest.TestCase):
    def test_negated_content_is_not_an_event(self):
        for text in ("흔적이 아니라 그냥 낙엽입니다.",
                     "발견했다고 했는데 실종자 물건이 아니라 등산객 쓰레기였습니다.",
                     "동쪽 계곡 수색 완료가 아니고 아직 진행 중입니다.",
                     "서쪽 능선은 수색 완료는 아니고 절반만 봤습니다.",
                     "서쪽 임도는 막혀 있는 게 아니라 문만 닫혀 있습니다.",
                     "북쪽 임도 진입 불가가 아니라 통행 가능합니다."):
            self.assertEqual(events(text), [], text)
            self.assertTrue(is_deliberate_skip(text), text)  # AI 보조에도 넘기지 않는다

    def test_affirmed_part_after_is_still_read(self):
        self.assertEqual(summary("동쪽 계곡에서 수색 완료가 아니라 신발 흔적을 발견했습니다."),
                         [(EventType.CLUE, "동쪽 계곡", "동쪽 계곡에서 수색 완료가 아니라 신발 흔적을 발견했습니다")])

    def test_additive_expression_is_not_a_negation(self):
        self.assertIsNotNone(classify("낙석 위험뿐만 아니라 길도 끊겼습니다"))
        self.assertFalse(is_deliberate_skip("길이 끊겼을 뿐만 아니라 낙석도 많습니다"))

    def test_plain_sentences_are_unchanged(self):
        self.assertEqual(classify("동쪽 계곡 수색 완료"), (EventType.SEARCHED, "searched"))
        self.assertEqual(classify("신발 한 짝을 발견했습니다"), (EventType.CLUE, "clue"))

    def test_ai_fallback_is_not_called_for_negations(self):
        calls = []
        extract_report("흔적이 아니라 그냥 낙엽입니다.", "t", fallback=lambda s: calls.append(s))
        self.assertEqual(calls, [])


class ResolvedHazardTest(unittest.TestCase):
    def test_removed_and_resolved_hazard_is_log_only(self):
        for text in ("서쪽 능선 낙석을 치워서 위험이 해소됐습니다.", "남쪽 사면 낙석이 치워서 해소됐습니다.",
                     "동쪽 계곡 낙석 위험 해제됐습니다."):
            self.assertEqual(events(text), [], text)

    def test_unresolved_hazard_is_still_a_hazard(self):
        self.assertEqual([e.type for e in events("남쪽 사면에 낙석 위험이 있습니다.")], [EventType.HAZARD])


class BrokenSpeechTest(unittest.TestCase):
    def test_stutter_is_joined_not_split(self):
        self.assertEqual(summary("동쪽 계곡 수색 완... 완료했습니다. 아무것도 없습니다."),
                         [(EventType.SEARCHED, "동쪽 계곡", "흔적 없음")])
        self.assertEqual([(e.type, e.location.value) for e in events("서쪽 능선 수색... 수색 끝났습니다.")],
                         [(EventType.SEARCHED, "서쪽 능선")])

    def test_filler_is_dropped(self):
        self.assertEqual([(e.type, e.location.value) for e in events("음... 북쪽 임도 진입 불가입니다.")],
                         [(EventType.BLOCKED, "북쪽 임도")])

    def test_raw_text_is_kept_as_spoken(self):
        report = extract_report("동쪽 계곡 수색 완... 완료했습니다.", "t").report
        self.assertEqual(report.raw_text, "동쪽 계곡 수색 완... 완료했습니다.")

    def test_ellipsis_between_sentences_still_splits(self):
        self.assertEqual(len(events("동쪽 계곡 수색 완료했습니다... 서쪽 능선 진입 불가입니다.")), 2)

    def test_decimal_distance_is_untouched(self):
        self.assertEqual(len(events("여기서 북쪽 1.5 km 수색 완료.")), 1)


class LeadingNotFoundTest(unittest.TestCase):
    def test_leading_sentence_without_location_joins_the_searched_event(self):
        self.assertEqual(summary("발견하지 못했습니다. 남쪽 사면 수색 완료."),
                         [(EventType.SEARCHED, "남쪽 사면", "흔적 없음")])
        self.assertEqual(summary("아무것도 못 찾았습니다. 서쪽 계곡 수색 마무리했습니다."),
                         [(EventType.SEARCHED, "서쪽 계곡", "흔적 없음")])

    def test_alone_it_is_still_an_event_without_location(self):
        self.assertEqual(summary("아무것도 발견하지 못했습니다."), [(EventType.SEARCHED, "", "흔적 없음")])

    def test_following_sentence_form_is_unchanged(self):
        self.assertEqual(summary("서쪽 능선 수색 완료. 아무것도 발견하지 못했습니다."),
                         [(EventType.SEARCHED, "서쪽 능선", "흔적 없음")])

    def test_it_is_not_merged_when_a_different_event_follows(self):
        out = [e.type for e in events("발견하지 못했습니다. 북쪽 임도 진입 불가입니다.")]
        self.assertEqual(out, [EventType.SEARCHED, EventType.BLOCKED])


if __name__ == "__main__":
    unittest.main()
