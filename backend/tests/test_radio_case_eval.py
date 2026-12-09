import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from app.radio.case_eval import (build_scenario, evaluate, main, metrics, read_find, sha256_file, verify_hashes)
from app.radio.locate import Gazetteer
from app.radio.schema import Confidence, EventType
from app.radio.update_map import GridSpec

GRID = GridSpec(x0=0.0, y0=2000.0, cell_m=10.0, rows=200, cols=200, crs="EPSG:32611", grid_id="t")
# 이름, x, y, 반경
PLACES = [("가 계곡", 500, 1500, 120), ("나 능선", 1500, 1500, 120), ("다 갈림길", 500, 500, 120),
          ("라 고개", 1500, 500, 120), ("마 샘터", 1000, 1000, 120)]
GAZ = Gazetteer.from_dict({"places": [{"name": n, "x": x, "y": y, "radius_m": r} for n, x, y, r in PLACES]})
FIND = {"x": 1500.0, "y": 500.0, "unc_m": 40.0}  # '라 고개' 안


def frame(seconds, weights):
    """장소별 확률 비율(weights)에 따라 각 장소 중심 셀 10개씩에 확률을 놓은 프레임."""
    cells = {}
    total = sum(weights.values())
    for name, x, y, _ in PLACES:
        col, row = int(x // 10), int((2000 - y) // 10)
        for k in range(10):
            cells[(row) * 200 + col + k] = weights[name] / total / 10
    return {"elapsed_seconds": seconds, "cells": [[i, m] for i, m in cells.items()]}


W = {"가 계곡": 5, "나 능선": 3, "다 갈림길": 2, "라 고개": 1, "마 샘터": 4}
FRAMES = [frame(h * 3600, W) for h in range(0, 7)]


class CaseEvalTest(unittest.TestCase):
    def test_places_containing_the_find_point_are_excluded(self):
        scenario = build_scenario(GRID, GAZ, FRAMES, FIND, find_hour=6)
        self.assertIn("라 고개", scenario["excluded"])
        self.assertNotIn("라 고개", [r["place"] for r in scenario["reports"]])

    def test_greedy_picks_the_highest_probability_place_first(self):
        scenario = build_scenario(GRID, GAZ, FRAMES, FIND, find_hour=6)
        self.assertEqual(scenario["reports"][0]["place"], "가 계곡")
        self.assertEqual(scenario["reports"][1]["place"], "마 샘터")  # 가 계곡 반영 후 가장 큰 곳

    def test_reports_are_before_the_find_hour_and_read_as_searched(self):
        scenario = build_scenario(GRID, GAZ, FRAMES, FIND, find_hour=6, first_hour=2, interval_hours=2)
        self.assertEqual([r["hour"] for r in scenario["reports"]], [2.0, 4.0])
        for report in scenario["reports"]:
            self.assertEqual(report["type"], EventType.SEARCHED.value)
            self.assertEqual(report["radius_m"], 120.0)

    def test_radio_changes_only_from_the_first_report_hour(self):
        result = evaluate(GRID, GAZ, FRAMES, FIND, find_hour=6)
        for row in result["series"]:
            if row["hour"] < 2:
                self.assertEqual(row["model_only"], row["with_radio"])
            else:
                self.assertLess(row["with_radio"]["mean_distance_m"], row["model_only"]["mean_distance_m"] + 1e-9)

    def test_negative_reports_move_probability_toward_the_find_point(self):
        result = evaluate(GRID, GAZ, FRAMES, FIND, find_hour=6)
        delta = result["at_find_hour"]["delta"]
        self.assertGreater(delta["mass_within_250m"], 0)
        self.assertLess(delta["mean_distance_m"], 0)

    def test_confidence_changes_the_amount_removed(self):
        strong = evaluate(GRID, GAZ, FRAMES, FIND, find_hour=6, confidence=Confidence.THOROUGH)
        weak = evaluate(GRID, GAZ, FRAMES, FIND, find_hour=6, confidence=Confidence.ROUGH)
        self.assertGreater(strong["at_find_hour"]["delta"]["mass_within_250m"],
                           weak["at_find_hour"]["delta"]["mass_within_250m"])

    def test_same_input_gives_the_same_result_and_random_follows_seed(self):
        self.assertEqual(evaluate(GRID, GAZ, FRAMES, FIND, find_hour=6),
                         evaluate(GRID, GAZ, FRAMES, FIND, find_hour=6))
        a = evaluate(GRID, GAZ, FRAMES, FIND, find_hour=6, order="random", seed=1)
        self.assertEqual(a, evaluate(GRID, GAZ, FRAMES, FIND, find_hour=6, order="random", seed=1))
        for seed in range(5):
            run = evaluate(GRID, GAZ, FRAMES, FIND, find_hour=6, order="random", seed=seed)
            self.assertNotIn("라 고개", [r["place"] for r in run["reports"]])

    def test_metrics_of_a_single_cell(self):
        prob = np.zeros(200 * 200)
        prob[(2000 - 505) // 10 * 200 + 150] = 1.0  # 발견점 (1500, 500) 근처 한 칸
        values = metrics(prob, GRID, (1505.0, 495.0))
        self.assertLess(values["mean_distance_m"], 20)
        self.assertEqual(values["mass_within_250m"], 1.0)

    def test_hash_check_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            files = {"grid.json": {"array_order": "row-major", "origin_north_west": [0, 2000], "cell_size_m": 10,
                                   "rows": 200, "columns": 200, "crs": "EPSG:32611", "grid_id": "t"},
                     "timeline.json": {"frames": FRAMES},
                     "gazetteer.json": {"places": [{"name": n, "x": x, "y": y, "radius_m": r} for n, x, y, r in PLACES]},
                     "find.json": {"x": 1500, "y": 500, "unc_m": 40}}
            for name, body in files.items():
                (tmp / name).write_text(json.dumps(body), encoding="utf-8")
            paths = {k.split(".")[0]: tmp / k for k in files}
            good = sha256_file(paths["find"])
            verify_hashes(paths, {"find": good})
            with self.assertRaises(ValueError):
                verify_hashes(paths, {"find": "0" * 64})
            out = tmp / "r.json"
            main(["--grid", str(paths["grid"]), "--timeline", str(paths["timeline"]), "--gazetteer",
                  str(paths["gazetteer"]), "--find", str(paths["find"]), "--find-hour", "6", "--sha256",
                  f"find={good}", "--out", str(out)])
            result = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(result["input_sha256"]["find"], good)
            self.assertEqual(len(result["runs"]), 1)
            find = read_find(paths["find"], GRID)
            self.assertEqual(find["x"], 1500.0)


if __name__ == "__main__":
    unittest.main()
