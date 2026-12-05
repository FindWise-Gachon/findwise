"""Regression tests for ABM initialization policies."""

import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

from .agent import Agent
from .config import ABMConfig
from .grid import TerrainGrid

from .simulation import (
    INITIAL_OFFSETS,
    initialize_simulation,
    run_random_walking_continuous,
)

from .strategies.direction_utils import forward_cells


class InitializationTests(unittest.TestCase):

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

        self.agent = Agent(5, 5)
        self.rng = np.random.default_rng(42)

    def initialize(self):

        return initialize_simulation(
            self.agent,
            self.grid,
            self.rng,
        )

    # ------------------------------------
    # Normal initialization
    # ------------------------------------

    def test_initial_offsets(self):

        self.assertEqual(
            set(INITIAL_OFFSETS),
            {
                (-1, -1), (0, -1), (1, -1),
                (-1, 0),           (1, 0),
                (-1, 1),  (0, 1),  (1, 1),
            },
        )

        self.assertEqual(
            len(INITIAL_OFFSETS),
            8,
        )

    def test_initialization_moves_to_adjacent_cell(self):

        self.initialize()

        dx = self.agent.x - 5
        dy = self.agent.y - 5

        self.assertIn(
            (dx, dy),
            INITIAL_OFFSETS,
        )

    def test_initialization_preserves_original_position(self):

        state = self.initialize()

        self.assertEqual(
            state.previous_position,
            (5, 5),
        )

    def test_initialization_records_movement_origin(self):

        self.initialize()

        self.assertEqual(
            self.agent.history,
            [(5, 5)],
        )

    def test_initialization_sets_heading(self):

        self.initialize()

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (
                self.agent.x - 5,
                self.agent.y - 5,
            ),
        )

    def test_initialization_produces_forward_cells(self):

        state = self.initialize()

        self.assertEqual(
            len(
                forward_cells(
                    self.agent,
                    state.previous_position,
                )
            ),
            3,
        )

    def test_initialization_step_count_is_zero(self):

        state = self.initialize()

        self.assertEqual(
            state.step_count,
            0,
        )

    def test_initialization_does_not_advance_time(self):

        self.initialize()

        self.assertEqual(
            self.agent.elapsed_seconds,
            0.0,
        )

    # ------------------------------------
    # Initial position validation
    # ------------------------------------

    def test_outside_initial_positions_rejected(self):

        for position in (
            (-1, 5),
            (5, -1),
            (11, 5),
            (5, 11),
        ):

            with self.subTest(position=position):

                agent = Agent(*position)

                with self.assertRaisesRegex(
                    ValueError,
                    "Initial position is inaccessible",
                ):
                    initialize_simulation(
                        agent,
                        self.grid,
                        self.rng,
                    )

    def test_blocked_initial_position_rejected(self):

        self.grid.inaccessible_mask[5, 5] = True

        with self.assertRaisesRegex(
            ValueError,
            "Initial position is inaccessible",
        ):
            self.initialize()

    def test_invalid_initial_position_rejected(self):

        self.grid.valid_mask[5, 5] = False

        with self.assertRaisesRegex(
            ValueError,
            "Initial position is inaccessible",
        ):
            self.initialize()

    def test_noninteger_coordinates_rejected(self):

        for position in (
            (5.0, 5),
            (5, 5.5),
            ("5", 5),
            (True, 5),
            (5, False),
        ):

            with self.subTest(position=position):

                agent = Agent(*position)

                with self.assertRaises(TypeError):

                    initialize_simulation(
                        agent,
                        self.grid,
                        self.rng,
                    )

    def test_numpy_integer_coordinates_accepted(self):

        agent = Agent(
            np.int64(5),
            np.int64(5),
        )

        state = initialize_simulation(
            agent,
            self.grid,
            self.rng,
        )

        self.assertEqual(
            state.previous_position,
            (5, 5),
        )

    # ------------------------------------
    # Neighbor accessibility
    # ------------------------------------

    def test_corner_initialization(self):

        self.agent = Agent(0, 0)

        self.initialize()

        self.assertIn(
            self.agent.position,
            {(0, 1), (1, 0), (1, 1)},
        )

    def test_single_accessible_neighbor(self):

        for dx, dy in INITIAL_OFFSETS:

            self.grid.inaccessible_mask[
                5 + dy,
                5 + dx,
            ] = True

        self.grid.inaccessible_mask[5, 6] = False

        self.initialize()

        self.assertEqual(
            self.agent.position,
            (6, 5),
        )

    def test_isolated_initial_position_rejected(self):

        for dx, dy in INITIAL_OFFSETS:

            self.grid.inaccessible_mask[
                5 + dy,
                5 + dx,
            ] = True

        with self.assertRaisesRegex(
            ValueError,
            "No accessible adjacent cells",
        ):
            self.initialize()

    def test_invalid_neighbors_excluded(self):

        for dx, dy in INITIAL_OFFSETS:

            self.grid.valid_mask[
                5 + dy,
                5 + dx,
            ] = False

        self.grid.valid_mask[6, 5] = True

        self.initialize()

        self.assertEqual(
            self.agent.position,
            (5, 6),
        )

    # ------------------------------------
    # Agent state validation
    # ------------------------------------

    def test_existing_history_rejected(self):

        self.agent.history.append((4, 5))

        with self.assertRaisesRegex(
            ValueError,
            "Agent must be in its initial state",
        ):
            self.initialize()

    def test_nonzero_elapsed_time_rejected(self):

        self.agent.elapsed_seconds = 1.0

        with self.assertRaisesRegex(
            ValueError,
            "Agent must be in its initial state",
        ):
            self.initialize()

    def test_existing_heading_rejected(self):

        for dx, dy in ((1, 0), (0, -1), (1, 1)):

            with self.subTest(direction=(dx, dy)):

                agent = Agent(
                    5,
                    5,
                    dx=dx,
                    dy=dy,
                )

                with self.assertRaisesRegex(
                    ValueError,
                    "Agent must be in its initial state",
                ):
                    initialize_simulation(
                        agent,
                        self.grid,
                        self.rng,
                    )

    def test_repeated_initialization_rejected(self):

        self.initialize()

        before = deepcopy(self.agent)

        with self.assertRaises(ValueError):
            self.initialize()

        self.assertEqual(
            self.agent,
            before,
        )

    def test_failed_initialization_preserves_state(self):

        self.grid.inaccessible_mask[5, 5] = True

        before = deepcopy(self.agent)

        rng_before = deepcopy(
            self.rng.bit_generator.state
        )

        with self.assertRaises(ValueError):
            self.initialize()

        self.assertEqual(
            self.agent,
            before,
        )

        self.assertEqual(
            self.rng.bit_generator.state,
            rng_before,
        )

    def test_initial_movement_failure_detected(self):

        with patch.object(
            self.agent,
            "move_to",
            return_value=False,
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Initial movement failed",
            ):
                self.initialize()

    # ------------------------------------
    # Reproducibility and integration
    # ------------------------------------

    def test_same_seed_same_initialization(self):

        other = Agent(5, 5)

        state_a = self.initialize()

        state_b = initialize_simulation(
            other,
            self.grid,
            np.random.default_rng(42),
        )

        self.assertEqual(
            self.agent,
            other,
        )

        self.assertEqual(
            state_a,
            state_b,
        )

    def test_all_eight_neighbors_can_be_selected(self):

        observed = set()

        for seed in range(100):

            agent = Agent(5, 5)

            initialize_simulation(
                agent,
                self.grid,
                np.random.default_rng(seed),
            )

            observed.add(
                (
                    agent.x - 5,
                    agent.y - 5,
                )
            )

        self.assertEqual(
            observed,
            set(INITIAL_OFFSETS),
        )

    def test_initialization_followed_by_simulation(self):

        state = self.initialize()

        records = run_random_walking_continuous(
            agent=self.agent,
            grid=self.grid,
            state=state,
            num_steps=10,
            rng=self.rng,
        )

        self.assertEqual(
            len(records),
            10,
        )

        self.assertEqual(
            [r.step for r in records],
            list(range(1, 11)),
        )

        self.assertEqual(
            state.step_count,
            10,
        )

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            10 * 3600.0 / 850,
        )

    def test_initialization_preserves_grid(self):

        valid_before = self.grid.valid_mask.copy()

        blocked_before = (
            self.grid.inaccessible_mask.copy()
        )

        self.initialize()

        np.testing.assert_array_equal(
            self.grid.valid_mask,
            valid_before,
        )

        np.testing.assert_array_equal(
            self.grid.inaccessible_mask,
            blocked_before,
        )


if __name__ == "__main__":
    unittest.main()