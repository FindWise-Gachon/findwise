import unittest
from copy import deepcopy

import numpy as np

from ..agent import Agent
from ..config import ABMConfig
from ..grid import TerrainGrid
from ..behaviors import random_walking_candidate
from ..simulation import SimulationState

from .direction_utils import forward_cells

from .direction_traveling import (
    direction_traveling_candidate,
    direction_traveling_step,
    run_direction_traveling_continuous,
)

from .route_traveling import (
    route_traveling_candidate,
    run_route_traveling_continuous,
)


class RTDTTests(unittest.TestCase):

    def setUp(self):

        cfg = ABMConfig(
            map_size_m=2010.0,
            grid_rows=201,
            grid_cols=201,
        )

        self.grid = TerrainGrid(
            cfg,
            np.ones(cfg.grid_shape, dtype=bool),
            np.zeros(cfg.grid_shape, dtype=bool),
        )

        self.agent = Agent(100, 100)
        self.rng = np.random.default_rng(7)

        self.features = np.zeros(
            cfg.grid_shape,
            dtype=bool,
        )

    # ----------------------------------------
    # Shared direction utility tests
    # ----------------------------------------

    def test_forward_east(self):

        self.assertEqual(
            set(forward_cells(self.agent, (99, 100))),
            {(101, 99), (101, 100), (101, 101)},
        )

    def test_forward_diagonal(self):

        self.assertEqual(
            set(forward_cells(self.agent, (99, 99))),
            {(100, 101), (101, 101), (101, 100)},
        )

    # ----------------------------------------
    # Direction Traveling tests
    # ----------------------------------------

    def test_dt_only_forward(self):

        for _ in range(100):

            candidate = direction_traveling_candidate(
                self.agent,
                (99, 100),
                self.rng,
            )

            self.assertEqual(candidate, (101, 100))

    def test_dt_all_eight_headings(self):

        headings = [
            (-1, -1), (0, -1), (1, -1),
            (-1, 0),           (1, 0),
            (-1, 1),  (0, 1),  (1, 1),
        ]

        for dx, dy in headings:

            with self.subTest(dx=dx, dy=dy):

                previous = (100 - dx, 100 - dy)
                expected = (100 + dx, 100 + dy)

                candidate = direction_traveling_candidate(
                    self.agent,
                    previous,
                    self.rng,
                )

                self.assertEqual(candidate, expected)

    def test_dt_middle_cell_is_directly_forward(self):

        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):

                if dx == 0 and dy == 0:
                    continue

                with self.subTest(dx=dx, dy=dy):

                    previous = (100 - dx, 100 - dy)

                    choices = forward_cells(
                        self.agent,
                        previous,
                    )

                    self.assertEqual(len(choices), 3)

                    self.assertEqual(
                        choices[1],
                        (100 + dx, 100 + dy),
                    )

    def test_dt_deterministic_across_seeds(self):

        for seed in range(20):

            with self.subTest(seed=seed):

                candidate = direction_traveling_candidate(
                    self.agent,
                    (99, 100),
                    np.random.default_rng(seed),
                )

                self.assertEqual(candidate, (101, 100))

    def test_dt_does_not_consume_rng_with_heading(self):

        before = deepcopy(
            self.rng.bit_generator.state
        )

        direction_traveling_candidate(
            self.agent,
            (99, 100),
            self.rng,
        )

        self.assertEqual(
            before,
            self.rng.bit_generator.state,
        )

    def test_dt_zero_heading_falls_back_to_rw(self):

        rng_dt = np.random.default_rng(42)
        rng_rw = np.random.default_rng(42)

        for _ in range(100):

            actual = direction_traveling_candidate(
                self.agent,
                self.agent.position,
                rng_dt,
            )

            expected = random_walking_candidate(
                self.agent,
                rng_rw,
            )

            self.assertEqual(actual, expected)

    def test_dt_step_moves_directly_forward(self):

        success = direction_traveling_step(
            self.agent,
            self.grid,
            (99, 100),
            self.rng,
        )

        self.assertTrue(success)
        self.assertEqual(
            self.agent.position,
            (101, 100),
        )

        self.assertEqual(
            self.agent.history,
            [(100, 100)],
        )

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (1, 0),
        )

    def test_dt_step_diagonal(self):

        success = direction_traveling_step(
            self.agent,
            self.grid,
            (99, 99),
            self.rng,
        )

        self.assertTrue(success)
        self.assertEqual(
            self.agent.position,
            (101, 101),
        )

    def test_dt_blocked_forward_cell(self):

        self.grid.inaccessible_mask[100, 101] = True

        # The two forward-side cells remain accessible.
        # DT must not select either of them instead.

        success = direction_traveling_step(
            self.agent,
            self.grid,
            (99, 100),
            self.rng,
        )

        self.assertFalse(success)
        self.assertEqual(
            self.agent.position,
            (100, 100),
        )

        self.assertEqual(self.agent.history, [])

    def test_dt_invalid_forward_cell(self):

        self.grid.valid_mask[100, 101] = False

        success = direction_traveling_step(
            self.agent,
            self.grid,
            (99, 100),
            self.rng,
        )

        self.assertFalse(success)
        self.assertEqual(
            self.agent.position,
            (100, 100),
        )

        self.assertEqual(self.agent.history, [])

    def test_dt_map_boundary(self):

        agent = Agent(200, 100)

        success = direction_traveling_step(
            agent,
            self.grid,
            (199, 100),
            self.rng,
        )

        self.assertFalse(success)
        self.assertEqual(
            agent.position,
            (200, 100),
        )

        self.assertEqual(agent.history, [])

    def test_dt_continuous_straight_trajectory(self):

        state = SimulationState(
            previous_position=(99, 100)
        )

        records = run_direction_traveling_continuous(
            self.agent,
            self.grid,
            state,
            5,
            self.rng,
        )

        expected = [
            (101, 100),
            (102, 100),
            (103, 100),
            (104, 100),
            (105, 100),
        ]

        self.assertEqual(
            [r.position for r in records],
            expected,
        )

        self.assertTrue(
            all(r.success for r in records)
        )

        self.assertEqual(state.step_count, 5)

        self.assertEqual(
            state.previous_position,
            (104, 100),
        )

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            5 * 3600 / 850,
        )

    def test_continuous_updates_time(self):

        state = SimulationState(
            previous_position=(99, 100)
        )

        records = run_direction_traveling_continuous(
            self.agent,
            self.grid,
            state,
            3,
            self.rng,
        )

        self.assertEqual(len(records), 3)
        self.assertEqual(state.step_count, 3)

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            3 * 3600 / 850,
        )

    # ----------------------------------------
    # Route Traveling regression tests
    # ----------------------------------------

    def test_rt_uses_feature(self):

        self.features[99, 101] = True

        self.assertEqual(
            route_traveling_candidate(
                self.agent,
                self.grid,
                self.features,
                (99, 100),
                self.rng,
            ),
            (101, 99),
        )

    def test_rt_falls_back_to_rw(self):

        for _ in range(30):

            x, y = route_traveling_candidate(
                self.agent,
                self.grid,
                self.features,
                (99, 100),
                self.rng,
            )

            self.assertLessEqual(abs(x - 100), 1)
            self.assertLessEqual(abs(y - 100), 1)

    def test_rt_continuous_updates_time(self):

        state = SimulationState(
            previous_position=(99, 100)
        )

        records = run_route_traveling_continuous(
            self.agent,
            self.grid,
            self.features,
            state,
            2,
            self.rng,
        )

        self.assertEqual(len(records), 2)
        self.assertEqual(state.step_count, 2)


if __name__ == '__main__':
    unittest.main()
