"""Unit tests for repeated Random Walking simulation."""

import unittest

from copy import deepcopy
from unittest.mock import patch

import numpy as np

from .config import ABMConfig
from .agent import Agent
from .grid import TerrainGrid
from .simulation import run_random_walking
from .time_policy import TimePolicy


class RandomWalkingLoopTests(unittest.TestCase):

    def setUp(self):

        self.config = ABMConfig(
            map_size_m=100.0,
            grid_rows=10,
            grid_cols=10,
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

        self.agent = Agent(x=5, y=5)

        self.rng = np.random.default_rng(
            seed=42
        )

    def run_loop(
        self,
        num_steps=10,
        steps_per_hour=850,
    ):

        return run_random_walking(
            agent=self.agent,
            grid=self.grid,
            num_steps=num_steps,
            rng=self.rng,
            steps_per_hour=steps_per_hour,
        )

    def test_original_ten_step_simulation(self):

        records = self.run_loop()

        # Preserve all five original assertions.
        self.assertEqual(
            len(records),
            10,
        )

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            10 * 3600 / 850,
        )

        self.assertTrue(
            all(
                self.grid.is_accessible(
                    *record.position
                )
                for record in records
            )
        )

        previous = (5, 5)
        expected_history = []

        for record in records:

            if record.position != previous:

                expected_history.append(
                    previous
                )

            previous = record.position

        self.assertEqual(
            self.agent.history,
            expected_history,
        )

        self.assertEqual(
            self.agent.position,
            records[-1].position,
        )

    def test_record_numbers_and_timestamps(self):

        records = self.run_loop()

        self.assertEqual(
            [record.step for record in records],
            list(range(1, 11)),
        )

        for step, record in enumerate(
            records,
            start=1,
        ):

            with self.subTest(step=step):

                self.assertAlmostEqual(
                    record.elapsed_seconds,
                    step * 3600 / 850,
                )

    def test_local_movement_and_history(self):

        records = self.run_loop()

        previous = (5, 5)
        expected_history = []

        for record in records:

            dx = record.position[0] - previous[0]
            dy = record.position[1] - previous[1]

            self.assertLessEqual(abs(dx), 1)
            self.assertLessEqual(abs(dy), 1)

            moved = record.position != previous

            if moved:

                self.assertTrue(
                    record.success
                )

                expected_history.append(
                    previous
                )

            if not record.success:

                self.assertFalse(moved)

            previous = record.position

        self.assertEqual(
            self.agent.history,
            expected_history,
        )

    def test_failed_steps_still_advance_time(self):

        # Keep the current cell accessible but
        # block all neighboring cells.
        self.grid.inaccessible_mask[:, :] = True
        self.grid.inaccessible_mask[5, 5] = False

        with patch(
            f"{run_random_walking.__module__}"
            ".random_walking_candidate",
            return_value=(6, 5),
        ):

            records = self.run_loop(
                num_steps=5
            )

        self.assertEqual(
            len(records),
            5,
        )

        self.assertTrue(
            all(
                not record.success
                for record in records
            )
        )

        self.assertTrue(
            all(
                record.position == (5, 5)
                for record in records
            )
        )

        self.assertEqual(
            self.agent.history,
            [],
        )

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            5 * 3600 / 850,
        )

    def test_stationary_steps_still_advance_time(self):

        with patch(
            f"{run_random_walking.__module__}"
            ".random_walking_candidate",
            return_value=(5, 5),
        ):

            records = self.run_loop(
                num_steps=5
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

        self.assertTrue(
            all(
                record.position == (5, 5)
                for record in records
            )
        )

        self.assertEqual(
            self.agent.history,
            [],
        )

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            5 * 3600 / 850,
        )

    def test_resolution_adjusted_time(self):

        policy = TimePolicy.from_config(
            self.config
        )

        records = self.run_loop(
            num_steps=10,
            steps_per_hour=policy.steps_per_hour,
        )

        self.assertEqual(
            len(records),
            10,
        )

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            policy.elapsed_seconds(10),
        )

        for step, record in enumerate(
            records,
            start=1,
        ):

            self.assertAlmostEqual(
                record.elapsed_seconds,
                policy.elapsed_seconds(step),
            )

    def test_zero_steps_preserve_state(self):

        before = deepcopy(self.agent)

        rng_before = deepcopy(
            self.rng.bit_generator.state
        )

        records = self.run_loop(
            num_steps=0
        )

        self.assertEqual(
            records,
            [],
        )

        self.assertEqual(
            self.agent,
            before,
        )

        self.assertEqual(
            self.rng.bit_generator.state,
            rng_before,
        )

    def test_invalid_parameters_rejected(self):

        before = deepcopy(self.agent)

        rng_before = deepcopy(
            self.rng.bit_generator.state
        )

        with self.assertRaises(ValueError):

            self.run_loop(
                num_steps=-1
            )

        for rate in (0, -1):

            with self.subTest(rate=rate):

                with self.assertRaises(ValueError):

                    self.run_loop(
                        steps_per_hour=rate
                    )

        self.assertEqual(
            self.agent,
            before,
        )

        self.assertEqual(
            self.rng.bit_generator.state,
            rng_before,
        )

    def test_same_seed_reproducibility_and_map_integrity(self):

        valid_before = (
            self.grid.valid_mask.copy()
        )

        blocked_before = (
            self.grid.inaccessible_mask.copy()
        )

        records_a = self.run_loop()

        agent_b = Agent(x=5, y=5)

        records_b = run_random_walking(
            agent=agent_b,
            grid=self.grid,
            num_steps=10,
            rng=np.random.default_rng(42),
        )

        self.assertEqual(
            records_a,
            records_b,
        )

        self.assertEqual(
            self.agent,
            agent_b,
        )

        self.assertIsNot(
            self.agent.history,
            agent_b.history,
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