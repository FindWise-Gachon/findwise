"""흔적 발견 – 확률이 일부 셀에만 있는 격자(ABM 셀 목록)에서의 반영.

실행 (저장소 루트에서)
  PYTHONPATH=backend python -m unittest backend/tests/test_radio_clue_existing.py
"""
import unittest

import numpy as np

from app.radio.schema import Confidence, EventType, FieldEvent, Location, Status
from app.radio.update_map import ClueParams, GridSpec, apply_event, new_state
from app.radio_preview import radio_preview

GRID = GridSpec(x0=0, y0=2000, cell_m=10, rows=200, cols=200)  # 2km × 2km
ONLY = ClueParams(only_existing=True)


def clue(x, y, eid="c1"):
    return FieldEvent(eid, EventType.CLUE, Location(value="신발", x=x, y=y), Confidence.NORMAL, status=Status.APPROVED)


def sparse(points):
    """points = {(row, col): 질량}. 나머지 셀은 0."""
    prob = np.zeros(GRID.shape)
    for (r, c), m in points.items():
        prob[r, c] = m
    return new_state(prob)


class OnlyExistingClueTest(unittest.TestCase):
    def test_empty_cells_stay_zero_and_sum_is_one(self):
        state = sparse({(100, 100): 0.5, (100, 110): 0.3, (50, 50): 0.2})
        after = apply_event(state, clue(1005, 1000), GRID, clue=ONLY)  # 행 100, 열 100 부근
        self.assertEqual(int((after.prob > 0).sum()), 3)           # 새 셀이 생기지 않는다
        self.assertTrue(np.all(after.prob[state.prob == 0] == 0))
        self.assertAlmostEqual(float(after.prob.sum()), 1.0, places=12)
        self.assertEqual(after.version, state.version + 1)

    def test_nearby_cells_grow_and_far_cells_shrink(self):
        state = sparse({(100, 100): 0.4, (100, 101): 0.4, (10, 10): 0.2})
        after = apply_event(state, clue(1005, 1000), GRID, clue=ONLY)
        self.assertGreater(after.prob[100, 100], state.prob[100, 100])
        self.assertGreater(after.prob[100, 101], state.prob[100, 101])
        self.assertLess(after.prob[10, 10], state.prob[10, 10])    # 정규화로 먼 셀은 상대적으로 줄어든다

    def test_closer_cell_grows_more(self):
        state = sparse({(100, 100): 0.5, (100, 140): 0.5})         # 서로 400 m 떨어진 두 셀
        after = apply_event(state, clue(1005, 1000), GRID, clue=ONLY)
        self.assertGreater(after.prob[100, 100], after.prob[100, 140])

    def test_no_cell_within_reach_keeps_map_and_adds_marker(self):
        state = sparse({(10, 10): 0.6, (10, 20): 0.4})
        after = apply_event(state, clue(1500, 500), GRID, clue=ONLY)  # 가장 가까운 셀도 1 km 이상
        self.assertTrue(np.array_equal(after.prob, state.prob))
        self.assertEqual(len(after.markers), 1)
        self.assertEqual(after.markers[0]["type"], "흔적 발견")
        self.assertTrue(after.log[-1]["applied"])
        self.assertIn("표식만", after.log[-1]["reason"])
        self.assertIn("c1", after.applied_ids)

    def test_duplicate_and_unapproved_are_still_blocked(self):
        state = sparse({(100, 100): 1.0})
        once = apply_event(state, clue(1005, 1000), GRID, clue=ONLY)
        again = apply_event(once, clue(1005, 1000), GRID, clue=ONLY)
        self.assertTrue(np.array_equal(once.prob, again.prob))
        pending = FieldEvent("c2", EventType.CLUE, Location(value="x", x=1005, y=1000), status=Status.PENDING)
        self.assertTrue(np.array_equal(apply_event(state, pending, GRID, clue=ONLY).prob, state.prob))

    def test_unlocated_clue_is_log_only(self):
        state = sparse({(100, 100): 1.0})
        event = FieldEvent("c3", EventType.CLUE, Location(value="어딘가"), status=Status.APPROVED)
        after = apply_event(state, event, GRID, clue=ONLY)
        self.assertTrue(np.array_equal(after.prob, state.prob))
        self.assertFalse(after.log[-1]["applied"])

    def test_bad_parameters_raise(self):
        state = sparse({(100, 100): 1.0})
        for bad in (ClueParams(only_existing=True, boost=0), ClueParams(only_existing=True, reach_sigmas=0)):
            with self.assertRaises(ValueError):
                apply_event(state, clue(1005, 1000), GRID, clue=bad)

    def test_default_mode_is_unchanged_mixture(self):
        state = sparse({(100, 100): 1.0})
        after = apply_event(state, clue(1005, 1000), GRID)          # 기본값: 기존 혼합 방식
        self.assertGreater(int((after.prob > 0).sum()), 1)          # 없던 셀에도 확률이 생긴다
        self.assertAlmostEqual(float(after.prob.sum()), 1.0, places=9)


class ReviewPathTest(unittest.TestCase):
    """서버 검토 경로(radio_preview)가 ABM처럼 성긴 셀 목록에서 흔적 발견을 받아 주는지."""
    MANIFEST = {"grid_id": "t", "origin_north_west": [0, 2000], "cell_size_m": 10, "rows": 200, "columns": 200}

    def request(self, x, y, cells):
        event = {"event_id": "r1-0", "type": "흔적 발견", "confidence": "보통", "note": "신발", "status": "승인 대기",
                 "location": {"kind": "좌표", "value": "x", "x": x, "y": y, "radius_m": 20}}
        return {"action": "review", "event": event, "decision": "승인", "reviewer": "김지휘", "cells": cells,
                "applied_ids": []}

    def test_sparse_cells_are_accepted_and_stay_in_list(self):
        cells = [[100 * 200 + 100, 0.5], [100 * 200 + 110, 0.3], [50 * 200 + 50, 0.2]]
        out = radio_preview(self.MANIFEST, self.request(1005, 1000, cells))
        self.assertTrue(out["applied"])
        self.assertTrue(out["changed"])
        self.assertEqual([i for i, _ in out["cells"]], [i for i, _ in cells])
        self.assertAlmostEqual(sum(m for _, m in out["cells"]), 1.0, places=9)
        self.assertGreater(out["cells"][0][1], 0.5)

    def test_clue_far_from_all_cells_changes_nothing_but_is_applied(self):
        cells = [[10 * 200 + 10, 0.6], [10 * 200 + 20, 0.4]]
        out = radio_preview(self.MANIFEST, self.request(1500, 500, cells))
        self.assertTrue(out["applied"])
        self.assertFalse(out["changed"])
        self.assertEqual(len(out["markers"]), 1)
        self.assertEqual(out["cells"], [[10 * 200 + 10, 0.6], [10 * 200 + 20, 0.4]])

    def test_500_cells_like_abm_run_fast_enough(self):
        rng = np.random.default_rng(0)
        picks = rng.choice(200 * 200, size=500, replace=False)
        cells = [[int(i), 0.002] for i in picks]                    # ABM처럼 0.002의 배수, 합 1
        r, c = divmod(int(picks[0]), 200)
        out = radio_preview(self.MANIFEST, self.request(c * 10 + 5, 2000 - r * 10 - 5, cells))
        self.assertTrue(out["changed"])
        self.assertEqual(len(out["cells"]), 500)


if __name__ == "__main__":
    unittest.main()
