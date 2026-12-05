"""Unit tests for a single Random Walking step."""

import unittest

from copy import deepcopy
from unittest.mock import patch

import numpy as np

from .config import ABMConfig
from .agent import Agent
from .grid import TerrainGrid
from .simulation import random_walking_step


class RandomWalkingStepTests(unittest.TestCase):

    def setUp(self):

        self.config = ABMConfig(
            map_size_m=50.0,
            grid_rows=5,
            grid_cols=5,
        )

        self.valid = np.ones(
            self.config.grid_shape,
            dtype=bool,
        )

        self.inaccessible = np.zeros(
            self.config.grid_shape,
            dtype=bool,
        )

        self.grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.agent = Agent(x=2, y=2)

        self.rng = np.random.default_rng(
            seed=42
        )

    def run_step(self, candidate, previous_position):

        # Control only the provisional destination.
        # Smoothing, rounding and movement remain real.
        with patch(
            f"{random_walking_step.__module__}"
            ".random_walking_candidate",
            return_value=candidate,
        ):

            return random_walking_step(
                agent=self.agent,
                grid=self.grid,
                previous_position=previous_position,
                rng=self.rng,
            )

    def test_original_accessible_movement(self):

        # Preserve the original seed-based scenario.
        success = random_walking_step(
            agent=self.agent,
            grid=self.grid,
            previous_position=(2, 2),
            rng=self.rng,
        )

        self.assertIs(success, True)

        self.assertEqual(
            len(self.agent.history),
            1,
        )

        self.assertTrue(
            self.grid.is_accessible(
                *self.agent.position
            )
        )

        self.assertEqual(
            self.agent.history,
            [(2, 2)],
        )

    def test_original_fully_blocked_grid(self):

        # Preserve the original two-step sequence.
        self.assertTrue(
            random_walking_step(
                agent=self.agent,
                grid=self.grid,
                previous_position=(2, 2),
                rng=self.rng,
            )
        )

        blocked = np.ones(
            self.config.grid_shape,
            dtype=bool,
        )

        blocked_grid = TerrainGrid(
            self.config,
            self.valid,
            blocked,
        )

        before = deepcopy(self.agent)

        success = random_walking_step(
            agent=self.agent,
            grid=blocked_grid,
            previous_position=(2, 2),
            rng=self.rng,
        )

        self.assertIs(success, False)

        self.assertEqual(
            self.agent,
            before,
        )

    def test_accessible_destination(self):

        success = self.run_step(
            candidate=(3, 2),
            previous_position=(2, 2),
        )

        self.assertIs(success, True)

        self.assertEqual(
            self.agent.position,
            (3, 2),
        )

        self.assertEqual(
            self.agent.history,
            [(2, 2)],
        )

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (1, 0),
        )

    def test_blocked_destination(self):

        self.grid.inaccessible_mask[2, 3] = True

        before = deepcopy(self.agent)

        success = self.run_step(
            candidate=(3, 2),
            previous_position=(2, 2),
        )

        self.assertIs(success, False)

        self.assertEqual(
            self.agent,
            before,
        )

    def test_outside_destination(self):

        self.agent = Agent(x=0, y=2)

        before = deepcopy(self.agent)

        success = self.run_step(
            candidate=(-1, 2),
            previous_position=(0, 2),
        )

        self.assertIs(success, False)

        self.assertEqual(
            self.agent,
            before,
        )

    def test_stationary_candidate(self):

        before = deepcopy(self.agent)

        success = self.run_step(
            candidate=(2, 2),
            previous_position=(2, 2),
        )

        self.assertIs(success, True)

        self.assertEqual(
            self.agent,
            before,
        )

    def test_smoothing_cancels_reverse_movement(self):

        self.agent = Agent(x=1, y=2)

        self.assertTrue(
            self.agent.move_to(
                2, 2, self.grid
            )
        )

        before = deepcopy(self.agent)

        success = self.run_step(
            candidate=(1, 2),
            previous_position=(1, 2),
        )

        # The smoothed coordinate is (1.9, 2).
        # Rounding produces the current cell.
        self.assertIs(success, True)

        self.assertEqual(
            self.agent,
            before,
        )

    def test_single_step_does_not_advance_time(self):

        self.agent.elapsed_seconds = 12.5

        success = self.run_step(
            candidate=(3, 2),
            previous_position=(2, 2),
        )

        self.assertTrue(success)

        self.assertEqual(
            self.agent.position,
            (3, 2),
        )

        self.assertEqual(
            self.agent.elapsed_seconds,
            12.5,
        )


if __name__ == "__main__":
    unittest.main()