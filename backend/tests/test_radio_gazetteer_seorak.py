"""설악산 구역명 사전(data/samples/radio-gazetteer-seorak.json) 시험.

격자는 모델 담당 grid.json(SEORAK-2023-0526-01)과 같은 값을 아래에 직접 적었다(저장소에 격자 파일이 없어도 돌도록).
좌표는 인터넷 지도 서비스에서 확인한 대략값이므로, 이 시험은 '형식·격자 안 여부·위치 확정 규칙'을 확인할 뿐 좌표의 정확성을 보증하지 않는다.
"""
import unittest
from pathlib import Path

from app.radio.extract import extract_report
from app.radio.locate import Gazetteer
from app.radio.update_map import GridSpec

PATH = Path(__file__).resolve().parents[2] / "data" / "samples" / "radio-gazetteer-seorak.json"
GRID = GridSpec.from_dict({
    "grid_id": "SEORAK-2023-0526-01", "crs": "EPSG:5179",
    "origin_north_west": [1076685.7936216195, 2026722.5129916077],
    "cell_size_m": 10, "rows": 2000, "columns": 2000})
X_MIN, X_MAX = GRID.x0, GRID.x0 + GRID.cols * GRID.cell_m
Y_MIN, Y_MAX = GRID.y0 - GRID.rows * GRID.cell_m, GRID.y0


class SeorakGazetteerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gazetteer = Gazetteer.from_json_file(PATH, GRID)

    def event(self, text):
        result = extract_report(text, "r", gazetteer=self.gazetteer, grid=GRID)
        return result.report.events[0], result.warnings

    def test_loads_and_every_place_is_inside_the_grid(self):
        places = self.gazetteer.places
        self.assertEqual(len(places), 15)
        for place in places:
            with self.subTest(place=place.name):
                self.assertTrue(X_MIN <= place.x < X_MAX and Y_MIN < place.y <= Y_MAX)
                self.assertGreater(place.radius_m, 0)

    def test_find_location_is_not_in_the_dictionary(self):
        # 발견 장소는 평가 정답이라 사전에 넣지 않는다.
        self.assertFalse(any("형제바위" in p.name or any("형제바위" in a for a in p.aliases)
                             for p in self.gazetteer.places))

    def test_names_resolve_with_coordinates_and_radius(self):
        for name, radius in (("칠성봉", 100.0), ("대청봉", 100.0), ("비선대", 100.0), ("천불동계곡", 250.0)):
            with self.subTest(name=name):
                event, _ = self.event(f"{name} 쪽 수색 완료.")
                self.assertEqual(event.location.value, name)
                self.assertTrue(event.location.resolved)
                self.assertEqual(event.location.radius_m, radius)

    def test_alias_maps_to_the_official_name(self):
        for alias, name in (("오색", "남설악탐방지원센터"), ("소공원", "설악산소공원"), ("양폭", "양폭대피소"),
                            ("희운각", "희운각대피소"), ("천불동", "천불동계곡")):
            with self.subTest(alias=alias):
                event, _ = self.event(f"{alias} 수색 완료.")
                self.assertEqual(event.location.value, name)

    def test_relative_position_from_a_named_base(self):
        base = next(p for p in self.gazetteer.places if p.name == "칠성봉")
        event, _ = self.event("칠성봉에서 북쪽 200m 수색 완료.")
        self.assertEqual((event.location.x, event.location.y), (base.x, base.y + 200.0))

    def test_two_places_in_one_sentence_are_not_confirmed(self):
        event, warnings = self.event("비선대와 귀면암 사이 수색 완료.")
        self.assertFalse(event.location.resolved)
        self.assertTrue(warnings)


if __name__ == "__main__":
    unittest.main()
