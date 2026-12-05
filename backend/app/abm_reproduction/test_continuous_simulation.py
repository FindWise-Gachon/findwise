"""Unit tests for persistent simulation state."""

import unittest

from copy import deepcopy
from unittest.mock import patch

import numpy as np

from .config import ABMConfig
from .agent import Agent
from .grid import TerrainGrid
from .simulation import (
    initialize_simulation,
    run_random_walking_continuous,
)
from .time_policy import TimePolicy


class ContinuousSimulationTests(unittest.TestCase):

    def setUp(self):

        self.config = ABMConfig(
            map_size_m=1000.0,
            grid_rows=100,
            grid_cols=100,
        )

        valid = np.ones(
            self.config.grid_shape,
            dtype=bool,
        )

        inaccessible = np.zeros(
            self.config.grid_shape,
            dtype=bool,
        )

        self.grid = TerrainGrid(
            self.config,
            valid,
            inaccessible,
        )

    def create_simulation(self, seed=42):

        agent = Agent(x=50, y=50)

        rng = np.random.default_rng(seed)

        state = initialize_simulation(
            agent,
            self.grid,
            rng,
        )

        return agent, state, rng

    def run_chunks(
        self,
        chunks,
        seed=42,
        steps_per_hour=850,
    ):

        agent, state, rng = (
            self.create_simulation(seed)
        )

        records = []

        for num_steps in chunks:

            records.extend(
                run_random_walking_continuous(
                    agent=agent,
                    grid=self.grid,
                    state=state,
                    num_steps=num_steps,
                    rng=rng,
                    steps_per_hour=steps_per_hour,
                )
            )

        return agent, state, rng, records

    def test_original_split_simulation(self):

        # Preserve all six original assertions.
        agent_a, state_a, _, records_a = (
            self.run_chunks([5, 5])
        )

        agent_b, state_b, _, records_b = (
            self.run_chunks([10])
        )

        positions_a = [
            record.position
            for record in records_a
        ]

        positions_b = [
            record.position
            for record in records_b
        ]

        self.assertEqual(
            positions_a,
            positions_b,
        )

        self.assertEqual(
            agent_a.position,
            agent_b.position,
        )

        self.assertEqual(
            state_a.previous_position,
            state_b.previous_position,
        )

        self.assertEqual(
            state_a.step_count,
            10,
        )

        self.assertEqual(
            state_b.step_count,
            10,
        )

        self.assertTrue(
            np.isclose(
                agent_a.elapsed_seconds,
                10 * 3600 / 850,
            )
        )

    def test_split_run_preserves_complete_state(self):

        agent_a, state_a, rng_a, records_a = (
            self.run_chunks([5, 5])
        )

        agent_b, state_b, rng_b, records_b = (
            self.run_chunks([10])
        )

        self.assertEqual(
            records_a,
            records_b,
        )

        self.assertEqual(
            agent_a,
            agent_b,
        )

        self.assertEqual(
            state_a,
            state_b,
        )

        self.assertEqual(
            rng_a.bit_generator.state,
            rng_b.bit_generator.state,
        )

        self.assertIsNot(
            agent_a.history,
            agent_b.history,
        )

    def test_multiple_chunk_sizes(self):

        agent_ref, state_ref, rng_ref, records_ref = (
            self.run_chunks([100])
        )

        for chunks in (
            [25, 25, 50],
            [1] * 100,
            [0, 30, 0, 70, 0],
        ):

            with self.subTest(chunks=chunks):

                agent, state, rng, records = (
                    self.run_chunks(chunks)
                )

                self.assertEqual(
                    records,
                    records_ref,
                )

                self.assertEqual(
                    agent,
                    agent_ref,
                )

                self.assertEqual(
                    state,
                    state_ref,
                )

                self.assertEqual(
                    rng.bit_generator.state,
                    rng_ref.bit_generator.state,
                )

    def test_step_numbers_and_elapsed_time(self):

        agent, state, _, records = (
            self.run_chunks([3, 4, 3])
        )

        self.assertEqual(
            len(records),
            10,
        )

        self.assertEqual(
            [record.step for record in records],
            list(range(1, 11)),
        )

        for step, record in enumerate(
            records,
            start=1,
        ):

            self.assertAlmostEqual(
                record.elapsed_seconds,
                step * 3600 / 850,
            )

        self.assertEqual(
            state.step_count,
            10,
        )

        self.assertAlmostEqual(
            agent.elapsed_seconds,
            records[-1].elapsed_seconds,
        )

    def test_previous_position_is_preserved(self):

        agent, state, rng = (
            self.create_simulation()
        )

        initial_position = agent.position

        for _ in range(10):

            before = agent.position

            records = run_random_walking_continuous(
                agent,
                self.grid,
                state,
                1,
                rng,
            )

            self.assertEqual(
                len(records),
                1,
            )

            self.assertEqual(
                state.previous_position,
                before,
            )

            self.assertEqual(
                records[0].position,
                agent.position,
            )

        self.assertEqual(
            state.step_count,
            10,
        )

        self.assertTrue(
            self.grid.is_accessible(
                *initial_position
            )
        )

    def test_failed_and_stationary_steps(self):

        agent, state, rng = (
            self.create_simulation()
        )

        current = agent.position

        # Make only the current cell accessible.
        self.grid.inaccessible_mask[:, :] = True

        self.grid.inaccessible_mask[
            current[1],
            current[0],
        ] = False

        # Start with zero temporal displacement.
        state.previous_position = current

        history_before = agent.history.copy()

        direction_before = (
            agent.dx,
            agent.dy,
        )

        blocked_candidate = (
            current[0] + 1,
            current[1],
        )

        candidates = [
            blocked_candidate,
            current,
            blocked_candidate,
            current,
        ]

        with patch(
            f"{run_random_walking_continuous.__module__}"
            ".random_walking_candidate",
            side_effect=candidates,
        ):

            records = run_random_walking_continuous(
                agent,
                self.grid,
                state,
                4,
                rng,
            )

        self.assertEqual(
            [record.success for record in records],
            [False, True, False, True],
        )

        self.assertTrue(
            all(
                record.position == current
                for record in records
            )
        )

        self.assertEqual(
            agent.position,
            current,
        )

        self.assertEqual(
            agent.history,
            history_before,
        )

        self.assertEqual(
            (agent.dx, agent.dy),
            direction_before,
        )

        self.assertEqual(
            state.previous_position,
            current,
        )

        self.assertEqual(
            state.step_count,
            4,
        )

        self.assertAlmostEqual(
            agent.elapsed_seconds,
            4 * 3600 / 850,
        )

    def test_zero_and_invalid_steps_preserve_state(self):

        agent, state, rng = (
            self.create_simulation()
        )

        agent_before = deepcopy(agent)
        state_before = deepcopy(state)

        rng_before = deepcopy(
            rng.bit_generator.state
        )

        records = run_random_walking_continuous(
            agent,
            self.grid,
            state,
            0,
            rng,
        )

        self.assertEqual(
            records,
            [],
        )

        with self.assertRaises(ValueError):

            run_random_walking_continuous(
                agent,
                self.grid,
                state,
                -1,
                rng,
            )

        for rate in (0, -1):

            with self.subTest(rate=rate):

                with self.assertRaises(ValueError):

                    run_random_walking_continuous(
                        agent,
                        self.grid,
                        state,
                        1,
                        rng,
                        steps_per_hour=rate,
                    )

        self.assertEqual(
            agent,
            agent_before,
        )

        self.assertEqual(
            state,
            state_before,
        )

        self.assertEqual(
            rng.bit_generator.state,
            rng_before,
        )

    def test_adjusted_time_and_shared_map_integrity(self):

        policy = TimePolicy.from_config(
            self.config
        )

        valid_before = (
            self.grid.valid_mask.copy()
        )

        blocked_before = (
            self.grid.inaccessible_mask.copy()
        )

        agent_a, state_a, _, records_a = (
            self.run_chunks(
                [5, 5],
                steps_per_hour=policy.steps_per_hour,
            )
        )

        agent_b, state_b, _, records_b = (
            self.run_chunks(
                [10],
                steps_per_hour=policy.steps_per_hour,
            )
        )

        self.assertEqual(
            records_a,
            records_b,
        )

        self.assertEqual(
            agent_a,
            agent_b,
        )

        self.assertEqual(
            state_a,
            state_b,
        )

        self.assertAlmostEqual(
            agent_a.elapsed_seconds,
            policy.elapsed_seconds(10),
        )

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