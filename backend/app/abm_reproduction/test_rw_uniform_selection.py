"""Tests for uniform RW provisional candidate selection."""

import unittest

from copy import deepcopy
from unittest.mock import Mock, call

import numpy as np

from .agent import Agent, Behavior
from .behaviors import (
    RW_OFFSETS,
    random_walking_candidate,
)


EXPECTED_OFFSETS = (
    (-1, -1), (0, -1), (1, -1),
    (-1,  0), (0,  0), (1,  0),
    (-1,  1), (0,  1), (1,  1),
)


class RWUniformSelectionTests(unittest.TestCase):

    def setUp(self):

        self.agent = Agent(
            x=10,
            y=20,
        )

    # ------------------------------------
    # Offset mapping
    # ------------------------------------

    def test_exact_offset_order(self):

        self.assertEqual(
            tuple(RW_OFFSETS),
            EXPECTED_OFFSETS,
        )

    def test_all_indices_map_to_expected_candidates(self):

        for index, (dx, dy) in enumerate(
            EXPECTED_OFFSETS
        ):

            with self.subTest(index=index):

                rng = Mock()
                rng.integers.return_value = index

                candidate = random_walking_candidate(
                    self.agent,
                    rng,
                )

                self.assertEqual(
                    candidate,
                    (10 + dx, 20 + dy),
                )

                rng.integers.assert_called_once_with(
                    0,
                    9,
                )

    def test_all_indices_produce_unique_candidates(self):

        rng = Mock()

        rng.integers.side_effect = range(9)

        candidates = [
            random_walking_candidate(
                self.agent,
                rng,
            )
            for _ in range(9)
        ]

        self.assertEqual(
            len(set(candidates)),
            9,
        )

        self.assertEqual(
            rng.integers.call_count,
            9,
        )

    # ------------------------------------
    # RNG call policy
    # ------------------------------------

    def test_uniform_integer_sampling_range(self):

        rng = Mock()
        rng.integers.return_value = 0

        random_walking_candidate(
            self.agent,
            rng,
        )

        self.assertEqual(
            rng.mock_calls,
            [call.integers(0, 9)],
        )

    def test_center_candidate_is_not_resampled(self):

        rng = Mock()
        rng.integers.return_value = 4

        candidate = random_walking_candidate(
            self.agent,
            rng,
        )

        self.assertEqual(
            candidate,
            self.agent.position,
        )

        self.assertEqual(
            rng.mock_calls,
            [call.integers(0, 9)],
        )

    def test_boundary_candidates_are_not_resampled(self):

        agent = Agent(x=0, y=0)

        for index, expected in enumerate(
            EXPECTED_OFFSETS
        ):

            with self.subTest(index=index):

                rng = Mock()
                rng.integers.return_value = index

                candidate = random_walking_candidate(
                    agent,
                    rng,
                )

                self.assertEqual(
                    candidate,
                    expected,
                )

                self.assertEqual(
                    rng.mock_calls,
                    [call.integers(0, 9)],
                )

    def test_repeated_selection_uses_one_draw_per_candidate(self):

        indices = [0, 4, 8, 4, 2, 6, 1, 3, 5, 7]

        rng = Mock()
        rng.integers.side_effect = indices

        actual = [
            random_walking_candidate(
                self.agent,
                rng,
            )
            for _ in indices
        ]

        expected = [
            (
                self.agent.x + EXPECTED_OFFSETS[i][0],
                self.agent.y + EXPECTED_OFFSETS[i][1],
            )
            for i in indices
        ]

        self.assertEqual(
            actual,
            expected,
        )

        self.assertEqual(
            rng.mock_calls,
            [call.integers(0, 9)] * len(indices),
        )

    # ------------------------------------
    # Agent state preservation
    # ------------------------------------

    def test_all_indices_preserve_nondefault_agent_state(self):

        agent = Agent(
            x=10,
            y=20,
            dx=1,
            dy=-1,
            behavior=Behavior.RANDOM_WALKING,
            elapsed_seconds=12.5,
            history=[(8, 22), (9, 21)],
        )

        before = deepcopy(agent)

        history_reference = agent.history

        for index in range(9):

            with self.subTest(index=index):

                rng = Mock()
                rng.integers.return_value = index

                random_walking_candidate(
                    agent,
                    rng,
                )

                self.assertEqual(
                    agent,
                    before,
                )

                self.assertIs(
                    agent.history,
                    history_reference,
                )

    def test_candidate_does_not_change_behavior(self):

        for behavior in Behavior:

            with self.subTest(behavior=behavior):

                agent = Agent(
                    x=10,
                    y=20,
                    behavior=behavior,
                )

                before = deepcopy(agent)

                rng = Mock()
                rng.integers.return_value = 4

                random_walking_candidate(
                    agent,
                    rng,
                )

                self.assertEqual(
                    agent,
                    before,
                )

                self.assertIs(
                    agent.behavior,
                    behavior,
                )

    # ------------------------------------
    # Coordinate translation
    # ------------------------------------

    def test_candidate_mapping_at_multiple_positions(self):

        positions = (
            (0, 0),
            (1, 1),
            (10, 20),
            (100, 200),
            (1999, 1999),
            (2999, 2999),
        )

        for x, y in positions:

            agent = Agent(x=x, y=y)

            for index, (dx, dy) in enumerate(
                EXPECTED_OFFSETS
            ):

                with self.subTest(
                    position=(x, y),
                    index=index,
                ):

                    rng = Mock()
                    rng.integers.return_value = index

                    self.assertEqual(
                        random_walking_candidate(
                            agent,
                            rng,
                        ),
                        (x + dx, y + dy),
                    )

                    rng.integers.assert_called_once_with(
                        0,
                        9,
                    )

    # ------------------------------------
    # Real RNG compatibility
    # ------------------------------------

    def test_seeded_selection_matches_reference(self):

        seeds = (0, 7, 42, 2022, 2026)

        for seed in seeds:

            with self.subTest(seed=seed):

                rng_reference = np.random.default_rng(seed)
                rng_actual = np.random.default_rng(seed)

                for _ in range(1000):

                    index = int(
                        rng_reference.integers(0, 9)
                    )

                    dx, dy = EXPECTED_OFFSETS[index]

                    expected = (
                        self.agent.x + dx,
                        self.agent.y + dy,
                    )

                    actual = random_walking_candidate(
                        self.agent,
                        rng_actual,
                    )

                    self.assertEqual(
                        actual,
                        expected,
                    )

                self.assertEqual(
                    rng_actual.bit_generator.state,
                    rng_reference.bit_generator.state,
                )

    def test_numpy_integer_rng_result_is_supported(self):

        for dtype in (
            np.int32,
            np.int64,
            np.uint64,
        ):

            for index, (dx, dy) in enumerate(
                EXPECTED_OFFSETS
            ):

                with self.subTest(
                    dtype=dtype,
                    index=index,
                ):

                    rng = Mock()

                    rng.integers.return_value = dtype(index)

                    self.assertEqual(
                        random_walking_candidate(
                            self.agent,
                            rng,
                        ),
                        (10 + dx, 20 + dy),
                    )

                    rng.integers.assert_called_once_with(
                        0,
                        9,
                    )


if __name__ == "__main__":
    unittest.main()
