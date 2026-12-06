"""Regression tests for paper-based ABM rules.

These tests cover selected rules and parameters of
the 2022 ABM reproduction, together with the adopted
implementation policies.

Passing these tests does not establish complete
equivalence with the original paper's simulation.
"""

import unittest

import numpy as np

from .config import ABMConfig
from .agent import Agent
from .grid import TerrainGrid
from .behaviors import (
    RW_OFFSETS,
    smooth_position,
)
from .simulation import (
    initialize_simulation,
    run_random_walking_continuous,
)
from .time_policy import TimePolicy


class PaperRulesTests(unittest.TestCase):

    def create_small_grid(self):

        config = ABMConfig(
            map_size_m=100.0,
            grid_rows=10,
            grid_cols=10,
        )

        valid = np.ones(
            config.grid_shape,
            dtype=bool,
        )

        inaccessible = np.zeros(
            config.grid_shape,
            dtype=bool,
        )

        return TerrainGrid(
            config,
            valid,
            inaccessible,
        )

    def test_paper_simulation_parameters(self):

        config = ABMConfig()

        # Preserve the original parameter checks.
        self.assertEqual(
            config.grid_shape,
            (3000, 3000),
        )

        self.assertTrue(
            np.isclose(
                config.cell_size_m,
                20_000 / 3000,
            )
        )

        steps_per_hour = 850
        simulation_hours = 100

        total_steps = (
            steps_per_hour
            * simulation_hours
        )

        self.assertEqual(
            total_steps,
            85000,
        )

        # Verify the actual configuration and
        # time-policy implementation.
        self.assertEqual(
            config.map_size_m,
            20000.0,
        )

        policy = TimePolicy.from_config(
            config
        )

        self.assertAlmostEqual(
            policy.steps_per_hour,
            850.0,
        )

        self.assertAlmostEqual(
            policy.seconds_per_step,
            3600 / 850,
        )

        self.assertAlmostEqual(
            policy.elapsed_seconds(85000),
            100 * 3600,
        )

    def test_random_walking_candidate_offsets(self):

        expected_offsets = {
            (dx, dy)
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
        }

        # Preserve all three original assertions.
        self.assertEqual(
            len(RW_OFFSETS),
            9,
        )

        self.assertEqual(
            len(set(RW_OFFSETS)),
            9,
        )

        self.assertEqual(
            set(RW_OFFSETS),
            expected_offsets,
        )

    def test_smoothing_equation(self):

        alpha = 0.55

        previous = (0, 0)
        current = (1, 0)
        provisional = (1, 1)

        result = smooth_position(
            previous_position=previous,
            current_position=current,
            provisional_position=provisional,
            alpha=alpha,
        )

        velocity = np.subtract(
            provisional,
            current,
        )

        expected = (
            (2 - alpha) * np.array(current)
            + (alpha - 1) * np.array(previous)
            + alpha * velocity
        )

        # Preserve the original equation check.
        np.testing.assert_allclose(
            result,
            expected,
        )

        # Independently check the numeric result.
        np.testing.assert_allclose(
            result,
            (1.45, 0.55),
            rtol=0.0,
            atol=1e-12,
        )

        # The default alpha must match 0.55.
        default_result = smooth_position(
            previous_position=previous,
            current_position=current,
            provisional_position=provisional,
        )

        np.testing.assert_allclose(
            default_result,
            expected,
        )

    def test_initialization_rule(self):

        grid = self.create_small_grid()

        agent = Agent(x=5, y=5)

        rng = np.random.default_rng(
            seed=42
        )

        start_position = agent.position

        state = initialize_simulation(
            agent,
            grid,
            rng,
        )

        initial_dx = (
            agent.x - start_position[0]
        )

        initial_dy = (
            agent.y - start_position[1]
        )

        expected_offsets = {
            (dx, dy)
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
        }

        # Preserve all four original assertions.
        self.assertIn(
            (initial_dx, initial_dy),
            expected_offsets,
        )

        self.assertNotEqual(
            (initial_dx, initial_dy),
            (0, 0),
        )

        self.assertEqual(
            state.previous_position,
            start_position,
        )

        self.assertEqual(
            state.step_count,
            0,
        )

        # Additional implementation-policy checks.
        self.assertTrue(
            grid.is_accessible(
                *agent.position
            )
        )

        self.assertEqual(
            agent.history,
            [start_position],
        )

        self.assertEqual(
            (agent.dx, agent.dy),
            (initial_dx, initial_dy),
        )

        self.assertEqual(
            agent.elapsed_seconds,
            0.0,
        )

    def test_inaccessible_area_rule(self):

        grid = self.create_small_grid()

        agent = Agent(x=5, y=5)

        rng = np.random.default_rng(
            seed=42
        )

        state = initialize_simulation(
            agent,
            grid,
            rng,
        )

        blocked_mask = np.ones(
            grid.config.grid_shape,
            dtype=bool,
        )

        blocked_grid = TerrainGrid(
            grid.config,
            grid.valid_mask,
            blocked_mask,
        )

        old_position = agent.position
        old_history = agent.history.copy()

        old_direction = (
            agent.dx,
            agent.dy,
        )

        records = run_random_walking_continuous(
            agent=agent,
            grid=blocked_grid,
            state=state,
            num_steps=5,
            rng=rng,
        )

        # Preserve all six original assertions.
        self.assertEqual(
            agent.position,
            old_position,
        )

        self.assertEqual(
            agent.history,
            old_history,
        )

        self.assertEqual(
            len(records),
            5,
        )

        self.assertTrue(
            all(
                record.success is False
                for record in records
            )
        )

        self.assertEqual(
            state.step_count,
            5,
        )

        self.assertTrue(
            np.isclose(
                agent.elapsed_seconds,
                5 * 3600 / 850,
            )
        )

        # Additional state consistency checks.
        self.assertEqual(
            (agent.dx, agent.dy),
            old_direction,
        )

        self.assertEqual(
            state.previous_position,
            old_position,
        )

        self.assertTrue(
            all(
                record.position == old_position
                for record in records
            )
        )


if __name__ == "__main__":
    unittest.main()