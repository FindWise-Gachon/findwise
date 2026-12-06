"""Regression tests for Backtracking and behavior transitions."""

import unittest
from copy import deepcopy

import numpy as np

from ..agent import Agent
from ..config import ABMConfig
from ..grid import TerrainGrid
from ..simulation import SimulationState

from .backtracking import (
    BacktrackState,
    backtracking_candidate,
    is_continuing_backtrack,
    run_backtracking_continuous,
)

from .staying_put import run_staying_put_continuous

from .direction_traveling import (
    run_direction_traveling_continuous,
)


class BacktrackingPolicyTests(unittest.TestCase):

    def setUp(self):

        self.config = ABMConfig(
            map_size_m=110.0,
            grid_rows=11,
            grid_cols=11,
        )

        valid = np.ones(
            self.config.grid_shape,
            dtype=bool,
        )

        blocked = np.zeros(
            self.config.grid_shape,
            dtype=bool,
        )

        self.grid = TerrainGrid(
            self.config,
            valid,
            blocked,
        )

        self.agent = Agent(2, 5)

        for x in range(3, 7):

            self.assertTrue(
                self.agent.move_to(x, 5, self.grid)
            )

        self.state = SimulationState(
            previous_position=(5, 5),
            step_count=0,
        )

        self.backtrack = BacktrackState()

        self.rng = np.random.default_rng(42)

    def bt(self, num_steps=1):

        return run_backtracking_continuous(
            agent=self.agent,
            grid=self.grid,
            state=self.state,
            backtrack=self.backtrack,
            num_steps=num_steps,
            rng=self.rng,
        )

    def sp(self, num_steps=1):

        return run_staying_put_continuous(
            agent=self.agent,
            grid=self.grid,
            state=self.state,
            num_steps=num_steps,
            rng=self.rng,
        )

    def candidate(self):

        return backtracking_candidate(
            self.agent,
            self.backtrack,
            self.state,
        )

    # ------------------------------------
    # Initial and continuous Backtracking
    # ------------------------------------

    def test_new_bt_uses_previous_position(self):

        self.assertEqual(
            self.candidate(),
            (5, 5),
        )

    def test_first_bt_moves_back(self):

        record = self.bt()[0]

        self.assertTrue(record.success)

        self.assertEqual(
            self.agent.position,
            (5, 5),
        )

    def test_continuous_bt_retraces_route(self):

        records = self.bt(4)

        self.assertEqual(
            [r.position for r in records],
            [(5, 5), (4, 5), (3, 5), (2, 5)],
        )

    def test_bt_cursor_points_to_next_target(self):

        self.bt()

        self.assertEqual(
            self.backtrack.index,
            2,
        )

        self.assertEqual(
            self.candidate(),
            (4, 5),
        )

    def test_bt_history_appends_actual_movements(self):

        before = self.agent.history.copy()

        self.bt(2)

        self.assertEqual(
            self.agent.history,
            before + [(6, 5), (5, 5)],
        )

    def test_bt_exhaustion_stays(self):

        records = self.bt(8)

        self.assertEqual(
            [r.position for r in records],
            [
                (5, 5),
                (4, 5),
                (3, 5),
                (2, 5),
                (2, 5),
                (2, 5),
                (2, 5),
                (2, 5),
            ],
        )

        self.assertTrue(
            all(r.success for r in records)
        )

        self.assertEqual(
            self.backtrack.index,
            -1,
        )

    def test_exhausted_bt_preserves_history(self):

        self.bt(4)

        before = self.agent.history.copy()

        self.bt(5)

        self.assertEqual(
            self.agent.history,
            before,
        )

    # ------------------------------------
    # Behavior transitions
    # ------------------------------------

    def test_sp_then_bt_uses_temporal_position(self):

        self.sp()

        self.assertEqual(
            self.candidate(),
            (6, 5),
        )

    def test_sp_then_bt_first_step_stays(self):

        self.sp()

        before = self.agent.history.copy()

        record = self.bt()[0]

        self.assertTrue(record.success)

        self.assertEqual(
            record.position,
            (6, 5),
        )

        self.assertEqual(
            self.agent.history,
            before,
        )

    def test_sp_then_continuous_bt_retraces_route(self):

        self.sp(3)

        records = self.bt(5)

        self.assertEqual(
            [r.position for r in records],
            [
                (6, 5),
                (5, 5),
                (4, 5),
                (3, 5),
                (2, 5),
            ],
        )

    def test_bt_sp_bt_starts_new_backtrack(self):

        self.bt(2)

        self.assertEqual(
            self.agent.position,
            (4, 5),
        )

        self.sp()

        self.assertFalse(
            is_continuing_backtrack(
                self.backtrack,
                self.state,
            )
        )

        self.assertEqual(
            self.candidate(),
            (4, 5),
        )

        records = self.bt(2)

        self.assertEqual(
            [r.position for r in records],
            [(4, 5), (5, 5)],
        )

    def test_bt_dt_bt_reverses_latest_movement(self):

        self.bt()

        run_direction_traveling_continuous(
            agent=self.agent,
            grid=self.grid,
            state=self.state,
            num_steps=1,
            rng=self.rng,
        )

        self.assertEqual(
            self.agent.position,
            (4, 5),
        )

        self.assertEqual(
            self.candidate(),
            (5, 5),
        )

        self.bt()

        self.assertEqual(
            self.agent.position,
            (5, 5),
        )

    # ------------------------------------
    # Failure and retry policies
    # ------------------------------------

    def test_blocked_bt_preserves_position(self):

        self.grid.inaccessible_mask[5, 5] = True

        record = self.bt()[0]

        self.assertFalse(record.success)

        self.assertEqual(
            self.agent.position,
            (6, 5),
        )

    def test_blocked_bt_preserves_history(self):

        self.grid.inaccessible_mask[5, 5] = True

        before = self.agent.history.copy()

        self.bt()

        self.assertEqual(
            self.agent.history,
            before,
        )

    def test_blocked_bt_retains_target(self):

        self.grid.inaccessible_mask[5, 5] = True

        self.bt()

        self.assertEqual(
            self.backtrack.pending_target,
            (5, 5),
        )

        self.assertEqual(
            self.candidate(),
            (5, 5),
        )

    def test_bt_retries_until_target_accessible(self):

        self.grid.inaccessible_mask[5, 5] = True

        records = self.bt(3)

        self.assertTrue(
            all(not r.success for r in records)
        )

        self.grid.inaccessible_mask[5, 5] = False

        records = self.bt(2)

        self.assertEqual(
            [r.position for r in records],
            [(5, 5), (4, 5)],
        )

        self.assertIsNone(
            self.backtrack.pending_target
        )

    def test_failure_during_continuous_bt(self):

        self.bt()

        self.grid.inaccessible_mask[5, 4] = True

        record = self.bt()[0]

        self.assertFalse(record.success)

        self.assertEqual(
            self.agent.position,
            (5, 5),
        )

        self.assertEqual(
            self.candidate(),
            (4, 5),
        )

    def test_new_bt_ignores_old_failed_target(self):

        self.grid.inaccessible_mask[5, 5] = True

        self.bt()

        self.sp()

        self.assertEqual(
            self.candidate(),
            (6, 5),
        )

        self.assertTrue(
            self.bt()[0].success
        )

        self.assertIsNone(
            self.backtrack.pending_target
        )

    def test_exhausted_bt_checks_accessibility(self):

        self.bt(4)

        self.grid.inaccessible_mask[5, 2] = True

        record = self.bt()[0]

        self.assertFalse(record.success)

        self.assertEqual(
            self.agent.position,
            (2, 5),
        )

    # ------------------------------------
    # Time and reproducibility
    # ------------------------------------

    def test_bt_advances_time_after_failure(self):

        self.grid.inaccessible_mask[5, 5] = True

        self.bt(3)

        self.assertEqual(
            self.state.step_count,
            3,
        )

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            3 * 3600.0 / 850,
        )

        self.assertEqual(
            self.state.previous_position,
            (6, 5),
        )

    def test_bt_does_not_consume_rng(self):

        before = deepcopy(
            self.rng.bit_generator.state
        )

        self.bt(6)

        self.assertEqual(
            self.rng.bit_generator.state,
            before,
        )

    def test_split_bt_matches_continuous_bt(self):

        other_agent = deepcopy(self.agent)
        other_state = deepcopy(self.state)
        other_backtrack = deepcopy(self.backtrack)

        expected = run_backtracking_continuous(
            agent=other_agent,
            grid=self.grid,
            state=other_state,
            backtrack=other_backtrack,
            num_steps=8,
            rng=np.random.default_rng(42),
        )

        actual = self.bt(2)
        actual += self.bt(3)
        actual += self.bt(3)

        self.assertEqual(actual, expected)

        self.assertEqual(
            self.agent,
            other_agent,
        )

        self.assertEqual(
            self.state,
            other_state,
        )

        self.assertEqual(
            self.backtrack,
            other_backtrack,
        )


if __name__ == "__main__":
    unittest.main()