"""Unit tests for the Backtracking behavior."""

import unittest

from copy import deepcopy

import numpy as np

from ..config import ABMConfig
from ..agent import Agent
from ..grid import TerrainGrid

from ..simulation import (
    initialize_simulation,
    run_random_walking_continuous,
)

from .backtracking import (
    BacktrackState,
    backtracking_candidate,
    run_backtracking_continuous,
)


class BacktrackingTests(unittest.TestCase):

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

    def create_walked_agent(
        self,
        seed=42,
        num_steps=8,
    ):

        agent = Agent(x=5, y=5)

        rng = np.random.default_rng(seed)

        state = initialize_simulation(
            agent,
            self.grid,
            rng,
        )

        run_random_walking_continuous(
            agent=agent,
            grid=self.grid,
            state=state,
            num_steps=num_steps,
            rng=rng,
        )

        return agent, state, rng

    def run_bt(
        self,
        agent,
        state,
        backtrack,
        rng,
        num_steps,
    ):

        return run_backtracking_continuous(
            agent=agent,
            grid=self.grid,
            state=state,
            backtrack=backtrack,
            num_steps=num_steps,
            rng=rng,
        )

    def test_new_backtrack_starts_from_previous_position(self):

        agent, state, _ = (
            self.create_walked_agent()
        )

        route = agent.history.copy()

        backtrack = BacktrackState()

        agent_before = deepcopy(agent)
        state_before = deepcopy(state)
        backtrack_before = deepcopy(backtrack)

        candidate = backtracking_candidate(
            agent,
            backtrack,
            state,
        )

        # Preserve the original seed-42 assertion.
        self.assertEqual(
            candidate,
            route[-1],
        )

        # The adopted policy uses the previous
        # temporal position for a new BT.
        self.assertEqual(
            candidate,
            state.previous_position,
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
            backtrack,
            backtrack_before,
        )

    def test_continuous_backtrack_retraces_route(self):

        agent, state, rng = (
            self.create_walked_agent()
        )

        route = agent.history.copy()

        backtrack = BacktrackState()

        step_before = state.step_count

        elapsed_before = (
            agent.elapsed_seconds
        )

        rng_before = deepcopy(
            rng.bit_generator.state
        )

        records = self.run_bt(
            agent,
            state,
            backtrack,
            rng,
            len(route),
        )

        visited = [
            record.position
            for record in records
        ]

        self.assertEqual(
            visited,
            list(reversed(route)),
        )

        self.assertEqual(
            agent.position,
            (5, 5),
        )

        self.assertEqual(
            len(records),
            len(route),
        )

        self.assertTrue(
            all(
                record.success
                for record in records
            )
        )

        self.assertEqual(
            state.step_count,
            step_before + len(route),
        )

        self.assertAlmostEqual(
            agent.elapsed_seconds,
            elapsed_before
            + len(route) * 3600 / 850,
        )

        self.assertEqual(
            rng.bit_generator.state,
            rng_before,
        )

    def test_stays_after_history_is_exhausted(self):

        agent, state, rng = (
            self.create_walked_agent()
        )

        route = agent.history.copy()

        backtrack = BacktrackState()

        # First exhaust the original route.
        self.run_bt(
            agent,
            state,
            backtrack,
            rng,
            len(route),
        )

        self.assertEqual(
            agent.position,
            (5, 5),
        )

        history_before = agent.history.copy()

        step_before = state.step_count

        elapsed_before = (
            agent.elapsed_seconds
        )

        records = self.run_bt(
            agent,
            state,
            backtrack,
            rng,
            3,
        )

        self.assertTrue(
            all(
                record.position == (5, 5)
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
            len(records),
            3,
        )

        self.assertEqual(
            agent.history,
            history_before,
        )

        self.assertEqual(
            state.step_count,
            step_before + 3,
        )

        self.assertAlmostEqual(
            agent.elapsed_seconds,
            elapsed_before + 3 * 3600 / 850,
        )

    def test_restarts_after_another_behavior(self):

        agent, state, rng = (
            self.create_walked_agent(
                seed=7,
                num_steps=6,
            )
        )

        backtrack = BacktrackState()

        self.run_bt(
            agent,
            state,
            backtrack,
            rng,
            2,
        )

        # Interrupt continuous BT with RW.
        run_random_walking_continuous(
            agent,
            self.grid,
            state,
            1,
            rng,
        )

        previous_cell = (
            state.previous_position
        )

        history_before = (
            agent.history.copy()
        )

        position_before = agent.position

        candidate = backtracking_candidate(
            agent,
            backtrack,
            state,
        )

        self.assertEqual(
            candidate,
            previous_cell,
        )

        records = self.run_bt(
            agent,
            state,
            backtrack,
            rng,
            1,
        )

        self.assertEqual(
            len(records),
            1,
        )

        self.assertTrue(
            records[0].success
        )

        self.assertEqual(
            records[0].position,
            previous_cell,
        )

        self.assertEqual(
            agent.position,
            previous_cell,
        )

        # A successful stationary BT must not
        # append an additional history entry.
        if previous_cell == position_before:

            self.assertEqual(
                agent.history,
                history_before,
            )

        else:

            self.assertEqual(
                agent.history,
                history_before + [position_before],
            )


if __name__ == "__main__":
    unittest.main()