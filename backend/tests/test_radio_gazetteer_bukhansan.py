"""북한산 구역명 사전(data/samples/radio-gazetteer-bukhansan.json) 시험.

격자는 지도 담당이 내려받은 bukhansan---test-grid JSON과 같은 값을 아래에 직접 적었다(저장소에 격자 파일이 없어도 돌도록).
좌표는 지도 서비스에서 확인한 대략값이므로, 이 시험은 '형식·격자 안 여부·위치 확정 규칙'을 확인할 뿐 좌표의 정확성을 보증하지 않는다.
"""
import unittest
from pathlib import Path

from app.radio.extract import extract_report
from app.radio.locate import Gazetteer
from app.radio.update_map import GridSpec

PATH = Path(__file__).resolve().parents[2] / "data" / "samples" / "radio-gazetteer-bukhansan.json"
GRID = GridSpec.from_dict({
    "grid_id": "bukhansan---test-grid", "crs": "EPSG:5179", "origin_north_west": [949970, 1971170],
    "cell_size_m": 10, "rows": 1584, "columns": 980})
X_MIN, X_MAX = GRID.x0, GRID.x0 + GRID.cols * GRID.cell_m
Y_MIN, Y_MAX = GRID.y0 - GRID.rows * GRID.cell_m, GRID.y0


class BukhansanGazetteerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gazetteer = Gazetteer.from_json_file(PATH, GRID)

    def event(self, text):
        result = extract_report(text, "r", gazetteer=self.gazetteer, grid=GRID)
        return result.report.events[0], result.warnings

    def test_loads_with_expected_size_and_every_place_is_inside_the_grid(self):
        places = self.gazetteer.places
        self.assertGreaterEqual(len(places), 15)
        for place in places:
            with self.subTest(place=place.name):
                self.assertTrue(X_MIN <= place.x < X_MAX and Y_MIN < place.y <= Y_MAX)
                self.assertGreater(place.radius_m, 0)

    def test_names_resolve_with_coordinates_and_radius(self):
        for name in ("대동문", "보국문", "하루재", "백련사", "원효봉"):
            with self.subTest(name=name):
                event, _ = self.event(f"{name} 쪽 수색 완료.")
                self.assertEqual(event.location.value, name)
                self.assertTrue(event.location.resolved)
                self.assertEqual(event.location.radius_m, 100.0)

    def test_alias_maps_to_the_official_name(self):
        event, _ = self.event("사기막야영장 진입 불가.")
        self.assertEqual(event.location.value, "북한산사기막야영장")
        self.assertEqual(event.location.radius_m, 150.0)

    def test_relative_position_needs_a_stated_base(self):
        base = next(p for p in self.gazetteer.places if p.name == "대동문")
        anchored, _ = self.event("대동문에서 북쪽 200m 수색 완료.")
        self.assertEqual((anchored.location.x, anchored.location.y), (base.x, base.y + 200.0))
        vague, warnings = self.event("대동문 근처 북쪽 200m 수색 완료.")
        self.assertFalse(vague.location.resolved)  # 지명 중심을 확정 위치로 돌려주지 않는다
        self.assertTrue(any("기준 지점이 불분명" in w for w in warnings))

    def test_two_places_in_one_sentence_are_not_confirmed(self):
        event, warnings = self.event("대동문과 보국문 사이 수색 완료.")
        self.assertFalse(event.location.resolved)
        self.assertTrue(warnings)

    def test_unknown_place_is_left_unresolved(self):
        event, _ = self.event("백운대 수색 완료.")
        self.assertFalse(event.location.resolved)


if __name__ == "__main__":
    unittest.main()
