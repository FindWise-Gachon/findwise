"""Unit tests for Random Walking candidate selection."""

import unittest

from copy import deepcopy

import numpy as np

from .agent import Agent
from .behaviors import (
    RW_OFFSETS,
    random_walking_candidate,
)


class RandomWalkingCandidateTests(unittest.TestCase):

    def setUp(self):

        self.agent = Agent(
            x=1500,
            y=1500,
        )

        self.rng = np.random.default_rng(
            seed=42
        )

    def test_random_walking_offsets(self):

        expected_offsets = {
            (-1, -1), (0, -1), (1, -1),
            (-1, 0),  (0, 0),  (1, 0),
            (-1, 1),  (0, 1),  (1, 1),
        }

        self.assertEqual(
            len(RW_OFFSETS),
            9,
        )

        self.assertEqual(
            set(RW_OFFSETS),
            expected_offsets,
        )

    def test_original_ten_candidates(self):

        # Preserve the original ten-candidate scenario.
        for step in range(10):

            with self.subTest(step=step + 1):

                candidate = random_walking_candidate(
                    self.agent,
                    self.rng,
                )

                dx = candidate[0] - self.agent.x
                dy = candidate[1] - self.agent.y

                self.assertIn(
                    (dx, dy),
                    RW_OFFSETS,
                )

        self.assertEqual(
            self.agent.position,
            (1500, 1500),
        )

        self.assertEqual(
            self.agent.history,
            [],
        )

    def test_candidate_preserves_agent_state(self):

        # Use a non-default state to detect
        # unintended changes to existing information.
        agent = Agent(
            x=1500,
            y=1500,
            dx=1,
            dy=-1,
            elapsed_seconds=12.5,
            history=[(1499, 1501)],
        )

        before = deepcopy(agent)

        for _ in range(100):

            random_walking_candidate(
                agent,
                self.rng,
            )

            self.assertEqual(
                agent,
                before,
            )

    def test_all_nine_offsets_can_be_selected(self):

        observed = set()

        for _ in range(1000):

            candidate = random_walking_candidate(
                self.agent,
                self.rng,
            )

            offset = (
                candidate[0] - self.agent.x,
                candidate[1] - self.agent.y,
            )

            observed.add(offset)

        self.assertEqual(
            observed,
            set(RW_OFFSETS),
        )

    def test_same_seed_reproducibility(self):

        rng_a = np.random.default_rng(42)
        rng_b = np.random.default_rng(42)

        agent_a = Agent(1500, 1500)
        agent_b = Agent(1500, 1500)

        candidates_a = [
            random_walking_candidate(
                agent_a,
                rng_a,
            )
            for _ in range(100)
        ]

        candidates_b = [
            random_walking_candidate(
                agent_b,
                rng_b,
            )
            for _ in range(100)
        ]

        self.assertEqual(
            candidates_a,
            candidates_b,
        )

        self.assertEqual(
            agent_a,
            agent_b,
        )

    def test_candidate_is_not_filtered_by_grid(self):

        # Candidate generation does not perform
        # terrain or boundary accessibility checks.
        agent = Agent(0, 0)

        observed = {
            random_walking_candidate(
                agent,
                self.rng,
            )
            for _ in range(1000)
        }

        self.assertEqual(
            observed,
            set(RW_OFFSETS),
        )

        self.assertTrue(
            any(
                x < 0 or y < 0
                for x, y in observed
            )
        )

        self.assertEqual(
            agent.position,
            (0, 0),
        )

        self.assertEqual(
            agent.history,
            [],
        )


if __name__ == "__main__":
    unittest.main()