"""Unit tests for the View Enhancing behavior."""

import unittest

from copy import deepcopy

import numpy as np

from ..config import ABMConfig
from ..agent import Agent
from ..grid import TerrainGrid
from ..simulation import SimulationState

from .view_enhancing import (
    run_view_enhancing_continuous,
    view_enhancing_candidate,
    view_enhancing_step,
)


class ViewEnhancingTests(unittest.TestCase):

    def setUp(self):

        self.config = ABMConfig(
            map_size_m=100.0,
            grid_rows=10,
            grid_cols=10,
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

        self.rng = np.random.default_rng(
            seed=42
        )

        self.elevation = np.zeros(
            self.config.grid_shape,
            dtype=float,
        )

        # One hill east of the agent.
        self.elevation[5, 6] = 10.0

        self.agent = Agent(x=5, y=5)

    def test_moves_to_highest_adjacent_cell(self):

        before = deepcopy(self.agent)

        candidate = view_enhancing_candidate(
            self.agent,
            self.grid,
            self.elevation,
            self.rng,
        )

        self.assertEqual(
            candidate,
            (6, 5),
        )

        self.assertEqual(
            self.agent,
            before,
        )

        success = view_enhancing_step(
            agent=self.agent,
            grid=self.grid,
            elevation=self.elevation,
            previous_position=self.agent.position,
            rng=self.rng,
        )

        self.assertTrue(success)

        self.assertEqual(
            self.agent.position,
            (6, 5),
        )

        self.assertEqual(
            self.agent.history,
            [(5, 5)],
        )

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (1, 0),
        )

    def test_stays_on_peak(self):

        # Reproduce the original movement
        # before testing the peak behavior.
        success = view_enhancing_step(
            agent=self.agent,
            grid=self.grid,
            elevation=self.elevation,
            previous_position=self.agent.position,
            rng=self.rng,
        )

        self.assertTrue(success)

        self.assertEqual(
            self.agent.position,
            (6, 5),
        )

        history_before = (
            self.agent.history.copy()
        )

        candidate = view_enhancing_candidate(
            self.agent,
            self.grid,
            self.elevation,
            self.rng,
        )

        self.assertEqual(
            candidate,
            self.agent.position,
        )

        state = SimulationState(
            previous_position=self.agent.position
        )

        records = run_view_enhancing_continuous(
            agent=self.agent,
            grid=self.grid,
            elevation=self.elevation,
            state=state,
            num_steps=5,
            rng=self.rng,
        )

        self.assertTrue(
            all(
                record.position == (6, 5)
                for record in records
            )
        )

        self.assertEqual(
            state.step_count,
            5,
        )

        self.assertEqual(
            len(records),
            5,
        )

        self.assertTrue(
            all(
                record.success
                for record in records
            )
        )

        self.assertEqual(
            self.agent.history,
            history_before,
        )

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            5 * 3600 / 850,
        )

    def test_random_tie_breaking(self):

        tie_elevation = np.zeros(
            self.config.grid_shape,
            dtype=float,
        )

        tie_elevation[4, 5] = 3.0
        tie_elevation[6, 5] = 3.0

        before = deepcopy(self.agent)

        candidates = {
            view_enhancing_candidate(
                self.agent,
                self.grid,
                tie_elevation,
                self.rng,
            )
            for _ in range(50)
        }

        self.assertEqual(
            candidates,
            {(5, 4), (5, 6)},
        )

        self.assertEqual(
            self.agent,
            before,
        )

    def test_inaccessible_highest_cell_blocks_movement(self):

        blocked = np.zeros(
            self.config.grid_shape,
            dtype=bool,
        )

        blocked[5, 6] = True

        blocked_grid = TerrainGrid(
            self.config,
            self.valid,
            blocked,
        )

        before = deepcopy(self.agent)

        # The highest cell remains a candidate.
        candidate = view_enhancing_candidate(
            self.agent,
            blocked_grid,
            self.elevation,
            self.rng,
        )

        self.assertEqual(
            candidate,
            (6, 5),
        )

        success = view_enhancing_step(
            agent=self.agent,
            grid=blocked_grid,
            elevation=self.elevation,
            previous_position=self.agent.position,
            rng=self.rng,
        )

        self.assertFalse(success)

        self.assertEqual(
            self.agent.position,
            (5, 5),
        )

        self.assertEqual(
            self.agent.history,
            [],
        )

        self.assertEqual(
            self.agent,
            before,
        )

    def test_ignores_unknown_elevations(self):

        unknown_elevation = (
            self.elevation.copy()
        )

        # NaN hill.
        unknown_elevation[5, 6] = np.nan

        # High elevation in an invalid terrain cell.
        unknown_elevation[4, 4] = 5.0

        invalid = self.valid.copy()
        invalid[4, 4] = False

        # Highest known valid cell.
        unknown_elevation[6, 4] = 2.0

        unknown_grid = TerrainGrid(
            self.config,
            invalid,
            self.inaccessible,
        )

        candidate = view_enhancing_candidate(
            self.agent,
            unknown_grid,
            unknown_elevation,
            self.rng,
        )

        self.assertEqual(
            candidate,
            (4, 6),
        )

    def test_rejects_invalid_elevation_shape(self):

        before = deepcopy(self.agent)

        with self.assertRaises(ValueError):

            view_enhancing_candidate(
                self.agent,
                self.grid,
                np.zeros((3, 3)),
                self.rng,
            )

        self.assertEqual(
            self.agent,
            before,
        )


if __name__ == "__main__":
    unittest.main()