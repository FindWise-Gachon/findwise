"""Regression tests for movement and heading policies."""

import unittest

import numpy as np

from .agent import Agent
from .config import ABMConfig
from .grid import TerrainGrid
from .simulation import SimulationState
from .behaviors import random_walking_candidate

from .strategies.direction_utils import forward_cells

from .strategies.direction_traveling import (
    direction_traveling_candidate,
    run_direction_traveling_continuous,
)

from .strategies.route_traveling import (
    route_traveling_candidate,
)


class HeadingPolicyTests(unittest.TestCase):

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

        blocked[5, 7] = True

        self.grid = TerrainGrid(
            self.config,
            valid,
            blocked,
        )

        self.agent = Agent(5, 5)

        self.agent.move_to(6, 5, self.grid)

        self.state = SimulationState(
            previous_position=(5, 5),
            step_count=0,
        )

        self.rng = np.random.default_rng(42)

    def blocked_step(self):

        return run_direction_traveling_continuous(
            agent=self.agent,
            grid=self.grid,
            state=self.state,
            num_steps=1,
            rng=self.rng,
        )[0]

    def test_initial_forward_heading(self):

        self.assertEqual(
            forward_cells(
                self.agent,
                self.state.previous_position,
            ),
            ((7, 4), (7, 5), (7, 6)),
        )

    def test_blocked_step_preserves_position(self):

        record = self.blocked_step()

        self.assertFalse(record.success)

        self.assertEqual(
            self.agent.position,
            (6, 5),
        )

    def test_blocked_step_preserves_history(self):

        before = self.agent.history.copy()

        self.blocked_step()

        self.assertEqual(
            self.agent.history,
            before,
        )

    def test_blocked_step_preserves_stored_direction(self):

        self.blocked_step()

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (1, 0),
        )

    def test_blocked_step_advances_time(self):

        self.blocked_step()

        self.assertEqual(
            self.state.step_count,
            1,
        )

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            3600.0 / 850,
        )

    def test_blocked_step_updates_previous_position(self):

        self.blocked_step()

        self.assertEqual(
            self.state.previous_position,
            self.agent.position,
        )

    def test_zero_velocity_has_no_forward_cells(self):

        self.blocked_step()

        self.assertEqual(
            forward_cells(
                self.agent,
                self.state.previous_position,
            ),
            (),
        )

    def test_dt_zero_heading_uses_rw_fallback(self):

        self.blocked_step()

        rng_dt = np.random.default_rng(123)
        rng_rw = np.random.default_rng(123)

        for _ in range(100):

            actual = direction_traveling_candidate(
                self.agent,
                self.state.previous_position,
                rng_dt,
            )

            expected = random_walking_candidate(
                self.agent,
                rng_rw,
            )

            self.assertEqual(actual, expected)

    def test_rt_zero_heading_uses_rw_fallback(self):

        self.blocked_step()

        features = np.ones(
            self.config.grid_shape,
            dtype=bool,
        )

        rng_rt = np.random.default_rng(123)
        rng_rw = np.random.default_rng(123)

        for _ in range(100):

            actual = route_traveling_candidate(
                self.agent,
                self.grid,
                features,
                self.state.previous_position,
                rng_rt,
            )

            expected = random_walking_candidate(
                self.agent,
                rng_rw,
            )

            self.assertEqual(actual, expected)

    def test_heading_recovers_after_movement(self):

        self.blocked_step()

        previous = self.agent.position

        self.assertTrue(
            self.agent.move_to(
                6,
                6,
                self.grid,
            )
        )

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (0, 1),
        )

        self.assertEqual(
            forward_cells(
                self.agent,
                previous,
            ),
            ((5, 7), (6, 7), (7, 7)),
        )

    def test_same_cell_success_is_not_displacement(self):

        before = self.agent.position

        success = self.agent.move_to(
            *before,
            self.grid,
        )

        self.assertTrue(success)

        self.assertEqual(
            self.agent.position,
            before,
        )

    def test_forward_heading_uses_position_difference(self):

        # Deliberately create a different stored direction.
        self.agent.dx = -1
        self.agent.dy = 0

        # The actual previous-to-current displacement
        # remains eastward.
        self.assertEqual(
            forward_cells(
                self.agent,
                self.state.previous_position,
            ),
            ((7, 4), (7, 5), (7, 6)),
        )


if __name__ == "__main__":
    unittest.main()
