"""Unit tests for the Staying Put behavior."""

import unittest

from copy import deepcopy

import numpy as np

from ..config import ABMConfig
from ..agent import Agent
from ..grid import TerrainGrid
from ..simulation import initialize_simulation

from .staying_put import (
    run_staying_put_continuous,
    staying_put_candidate,
)


class StayingPutTests(unittest.TestCase):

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

        self.state = initialize_simulation(
            self.agent,
            self.grid,
            self.rng,
        )

        self.start_position = (
            self.agent.position
        )

        self.start_history = (
            self.agent.history.copy()
        )

    def run_sp(self, num_steps=10):

        return run_staying_put_continuous(
            agent=self.agent,
            grid=self.grid,
            state=self.state,
            num_steps=num_steps,
            rng=self.rng,
        )

    def test_candidate_is_current_position(self):

        before = deepcopy(self.agent)

        candidate = staying_put_candidate(
            self.agent
        )

        self.assertEqual(
            candidate,
            self.agent.position,
        )

        self.assertEqual(
            self.agent,
            before,
        )

    def test_staying_put_preserves_position_and_history(self):

        direction_before = (
            self.agent.dx,
            self.agent.dy,
        )

        rng_before = deepcopy(
            self.rng.bit_generator.state
        )

        records = self.run_sp()

        self.assertEqual(
            self.agent.position,
            self.start_position,
        )

        self.assertEqual(
            self.agent.history,
            self.start_history,
        )

        self.assertTrue(
            all(
                record.position == self.start_position
                for record in records
            )
        )

        self.assertTrue(
            all(
                record.success
                for record in records
            )
        )

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            direction_before,
        )

        self.assertEqual(
            self.rng.bit_generator.state,
            rng_before,
        )

    def test_staying_put_advances_time_and_step_count(self):

        records = self.run_sp()

        self.assertEqual(
            len(records),
            10,
        )

        self.assertEqual(
            self.state.step_count,
            10,
        )

        self.assertEqual(
            self.state.previous_position,
            self.start_position,
        )

        self.assertAlmostEqual(
            self.agent.elapsed_seconds,
            10 * 3600 / 850,
        )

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


if __name__ == "__main__":
    unittest.main()