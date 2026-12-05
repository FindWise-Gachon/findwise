"""Unit tests for basic Agent movement."""

import unittest

import numpy as np

from .config import ABMConfig
from .grid import TerrainGrid
from .agent import Agent


class AgentMovementTests(unittest.TestCase):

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

        inaccessible = np.zeros(
            self.config.grid_shape,
            dtype=bool,
        )

        # Block the cell immediately east of (6, 5).
        inaccessible[5, 7] = True

        self.grid = TerrainGrid(
            self.config,
            valid,
            inaccessible,
        )

        self.agent = Agent(x=5, y=5)

    def test_move_to_accessible_cell(self):

        success = self.agent.move_to(
            6,
            5,
            self.grid,
        )

        self.assertIs(success, True)

        self.assertEqual(
            self.agent.position,
            (6, 5),
        )

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (1, 0),
        )

        self.assertEqual(
            self.agent.history,
            [(5, 5)],
        )

    def test_move_to_inaccessible_cell(self):

        self.assertTrue(
            self.agent.move_to(6, 5, self.grid)
        )

        success = self.agent.move_to(
            7,
            5,
            self.grid,
        )

        self.assertIs(success, False)

        self.assertEqual(
            self.agent.position,
            (6, 5),
        )

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (1, 0),
        )

        self.assertEqual(
            self.agent.history,
            [(5, 5)],
        )

    def test_move_outside_grid(self):

        # Preserve the original outside-grid scenario.
        self.assertTrue(
            self.agent.move_to(6, 5, self.grid)
        )

        success = self.agent.move_to(
            11,
            5,
            self.grid,
        )

        self.assertIs(success, False)

        self.assertEqual(
            self.agent.position,
            (6, 5),
        )

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (1, 0),
        )

        self.assertEqual(
            self.agent.history,
            [(5, 5)],
        )

    def test_adjacent_move_outside_grid(self):

        # Isolate the boundary condition from
        # the non-adjacent movement restriction.
        agent = Agent(x=10, y=5)

        success = agent.move_to(
            11,
            5,
            self.grid,
        )

        self.assertIs(success, False)

        self.assertEqual(
            agent.position,
            (10, 5),
        )

        self.assertEqual(
            (agent.dx, agent.dy),
            (0, 0),
        )

        self.assertEqual(
            agent.history,
            [],
        )

    def test_original_movement_sequence(self):

        # Preserve the original sequential scenario.
        destinations = [
            (6, 5),
            (7, 5),
            (11, 5),
        ]

        results = []

        for x, y in destinations:

            results.append(
                self.agent.move_to(
                    x,
                    y,
                    self.grid,
                )
            )

        self.assertEqual(
            results,
            [True, False, False],
        )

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


if __name__ == "__main__":
    unittest.main()