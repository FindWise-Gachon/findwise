"""Regression tests for staying and movement history policies."""

import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

from .agent import Agent
from .config import ABMConfig
from .grid import TerrainGrid

from .simulation import (
    SimulationState,
    random_walking_step,
    run_random_walking_continuous,
)

from .strategies.staying_put import (
    staying_put_candidate,
    staying_put_step,
    run_staying_put_continuous,
)


class StayPolicyTests(unittest.TestCase):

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

        self.agent = Agent(4, 5)

        self.agent.move_to(
            5,
            5,
            self.grid,
        )

        self.state = SimulationState(
            previous_position=(4, 5),
            step_count=0,
        )

        self.rng = np.random.default_rng(42)

    def snapshot(self):

        return (
            self.agent.position,
            self.agent.dx,
            self.agent.dy,
            tuple(self.agent.history),
            self.agent.elapsed_seconds,
            self.agent.behavior,
        )

    def sp_step(self):

        return staying_put_step(
            self.agent,
            self.grid,
            self.state.previous_position,
            self.rng,
        )

    def test_same_cell_move_succeeds(self):

        self.assertTrue(
            self.agent.move_to(5, 5, self.grid)
        )

    def test_same_cell_preserves_position(self):

        self.agent.move_to(5, 5, self.grid)

        self.assertEqual(
            self.agent.position,
            (5, 5),
        )

    def test_same_cell_preserves_history(self):

        before = self.agent.history.copy()

        self.agent.move_to(5, 5, self.grid)

        self.assertEqual(
            self.agent.history,
            before,
        )

    def test_same_cell_preserves_direction(self):

        self.agent.move_to(5, 5, self.grid)

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (1, 0),
        )

    def test_same_cell_preserves_complete_state(self):

        before = self.snapshot()

        self.agent.move_to(5, 5, self.grid)

        self.assertEqual(
            self.snapshot(),
            before,
        )

    def test_blocked_same_cell_rejected(self):

        self.grid.inaccessible_mask[5, 5] = True

        before = self.snapshot()

        self.assertFalse(
            self.agent.move_to(5, 5, self.grid)
        )

        self.assertEqual(
            self.snapshot(),
            before,
        )

    def test_actual_movement_records_origin(self):

        self.assertTrue(
            self.agent.move_to(6, 5, self.grid)
        )

        self.assertEqual(
            self.agent.history,
            [(4, 5), (5, 5)],
        )

    def test_actual_movement_updates_direction(self):

        self.agent.move_to(5, 6, self.grid)

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (0, 1),
        )

    def test_sp_candidate_is_current_position(self):

        self.assertEqual(
            staying_put_candidate(self.agent),
            self.agent.position,
        )

    def test_sp_preserves_complete_state(self):

        before = self.snapshot()

        self.assertTrue(self.sp_step())

        self.assertEqual(
            self.snapshot(),
            before,
        )

    def test_sp_rejects_blocked_position(self):

        self.grid.inaccessible_mask[5, 5] = True

        before = self.snapshot()

        self.assertFalse(self.sp_step())

        self.assertEqual(
            self.snapshot(),
            before,
        )

    def test_sp_rejects_invalid_position(self):

        self.grid.valid_mask[5, 5] = False

        self.assertFalse(self.sp_step())

    def test_sp_rejects_outside_position(self):

        outside = Agent(-1, 5)

        self.assertFalse(
            staying_put_step(
                outside,
                self.grid,
                (-1, 5),
                self.rng,
            )
        )

    def test_sp_does_not_consume_rng(self):

        before = deepcopy(
            self.rng.bit_generator.state
        )

        self.sp_step()

        self.assertEqual(
            self.rng.bit_generator.state,
            before,
        )

    def test_sp_continuous_records_every_step(self):

        records = run_staying_put_continuous(
            agent=self.agent,
            grid=self.grid,
            state=self.state,
            num_steps=10,
            rng=self.rng,
        )

        self.assertEqual(len(records), 10)

        self.assertEqual(
            [r.step for r in records],
            list(range(1, 11)),
        )

        self.assertTrue(
            all(r.position == (5, 5) for r in records)
        )

        self.assertTrue(
            all(r.success for r in records)
        )

    def test_sp_continuous_preserves_movement_history(self):

        before = self.agent.history.copy()

        run_staying_put_continuous(
            agent=self.agent,
            grid=self.grid,
            state=self.state,
            num_steps=10,
            rng=self.rng,
        )

        self.assertEqual(
            self.agent.history,
            before,
        )

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (1, 0),
        )

    def test_sp_continuous_advances_time(self):

        run_staying_put_continuous(
            agent=self.agent,
            grid=self.grid,
            state=self.state,
            num_steps=10,
            rng=self.rng,
        )

        self.assertEqual(
            self.state.step_count,
            10,
        )

        self.assertEqual(
            self.state.previous_position,
            (5, 5),
        )

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            10 * 3600.0 / 850,
        )

    def test_rw_same_cell_preserves_state(self):

        before = self.snapshot()

        with patch(
            "app.abm_reproduction.simulation."
            "random_walking_candidate",
            return_value=(5, 5),
        ):

            success = random_walking_step(
                agent=self.agent,
                grid=self.grid,
                previous_position=(4, 5),
                rng=self.rng,
            )

        self.assertTrue(success)

        self.assertEqual(
            self.snapshot(),
            before,
        )

    def test_smoothing_cancelled_move_preserves_state(self):

        before = self.snapshot()

        with patch(
            "app.abm_reproduction.simulation."
            "random_walking_candidate",
            return_value=(4, 5),
        ):

            success = random_walking_step(
                agent=self.agent,
                grid=self.grid,
                previous_position=(4, 5),
                rng=self.rng,
            )

        self.assertTrue(success)

        self.assertEqual(
            self.snapshot(),
            before,
        )

    def test_failed_rw_records_time_not_movement(self):

        self.grid.inaccessible_mask[5, 6] = True

        before = self.agent.history.copy()

        with patch(
            "app.abm_reproduction.simulation."
            "random_walking_candidate",
            return_value=(6, 5),
        ):

            records = run_random_walking_continuous(
                agent=self.agent,
                grid=self.grid,
                state=self.state,
                num_steps=1,
                rng=self.rng,
            )

        self.assertEqual(len(records), 1)

        self.assertFalse(records[0].success)

        self.assertEqual(
            records[0].position,
            (5, 5),
        )

        self.assertEqual(
            self.agent.history,
            before,
        )

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (1, 0),
        )

        self.assertEqual(
            self.state.previous_position,
            (5, 5),
        )

        self.assertEqual(
            self.state.step_count,
            1,
        )

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            3600.0 / 850,
        )


if __name__ == "__main__":
    unittest.main()
