"""지명 비교의 숫자 표기 통일 (두 번째 = 2번째 = 둘째).

실행 (저장소 루트에서)
  PYTHONPATH=backend python -m unittest backend/tests/test_radio_locate_numbers.py
"""
import unittest

from app.radio.extract import extract_report
from app.radio.locate import Gazetteer
from app.radio.update_map import GridSpec

GRID = GridSpec(x0=261800.126, y0=4190681.399, cell_m=10, rows=2000, cols=2000, crs="EPSG:32611")
GAZ = Gazetteer.from_dict({"places": [
    {"name": "두 번째 갈림길", "x": 270000, "y": 4182000, "radius_m": 50},
    {"name": "10번째 쉼터", "x": 270500, "y": 4182500, "radius_m": 30},
    {"name": "2번 갈림길", "x": 271000, "y": 4183000, "radius_m": 40},
]})


def names(text):
    return [place.name for place, _ in GAZ.find(text)]


class NumberMatchTest(unittest.TestCase):
    def test_digit_form_matches_word_name(self):
        for text in ("2번째 갈림길에서 수색 완료", "2 번째 갈림길 수색 완료", "둘째 갈림길 수색 완료",
                     "두번째갈림길", "두 번째 갈림길"):
            self.assertEqual(names(text), ["두 번째 갈림길"], text)

    def test_word_form_matches_digit_name(self):
        self.assertEqual(names("열 번째 쉼터에서 흔적 발견"), ["10번째 쉼터"])
        self.assertEqual(names("열번째 쉼터"), ["10번째 쉼터"])

    def test_other_numbers_do_not_match(self):
        self.assertEqual(names("세 번째 갈림길"), [])
        self.assertEqual(names("3번째 갈림길"), [])

    def test_larger_number_does_not_match_inside(self):
        self.assertEqual(names("12번째 갈림길"), [])
        self.assertEqual(names("열두 번째 갈림길"), [])
        self.assertEqual(names("스물두 번째 갈림길"), [])

    def test_ordinal_and_plain_number_names_stay_distinct(self):
        self.assertEqual(names("2번 갈림길"), ["2번 갈림길"])      # '번째'가 아닌 2번은 다른 지명
        self.assertEqual(names("2번째 갈림길"), ["두 번째 갈림길"])

    def test_alias_collision_is_still_detected(self):
        with self.assertRaises(ValueError):
            Gazetteer.from_dict({"places": [
                {"name": "두 번째 갈림길", "x": 1, "y": 1},
                {"name": "2번째 갈림길", "x": 2, "y": 2}]})

    def test_stt_style_report_resolves_with_offset(self):
        """실제 STT 출력(숫자 표기, 'm' 앞 공백)이 사전과 이어지는지."""
        result = extract_report("2번째 갈림길에서 북쪽 100 m 수색 완료했습니다. 아무것도 없습니다.", "t1", gazetteer=GAZ, grid=GRID)
        location = result.report.events[0].location
        self.assertEqual((location.x, location.y), (270000.0, 4182100.0))
        self.assertFalse(result.warnings)


if __name__ == "__main__":
    unittest.main()
