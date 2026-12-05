"""Unit and regression tests for position smoothing."""

import unittest

from copy import deepcopy
from itertools import product

import numpy as np

from .agent import Agent
from .behaviors import (
    RW_OFFSETS,
    random_walking_candidate,
    smooth_position,
)


class SmoothingIntegrationTests(unittest.TestCase):

    def test_original_straight_movement(self):

        result = smooth_position(
            previous_position=(0, 0),
            current_position=(1, 0),
            provisional_position=(2, 0),
        )

        np.testing.assert_allclose(
            result,
            (2.0, 0.0),
        )

    def test_original_direction_change(self):

        result = smooth_position(
            previous_position=(0, 0),
            current_position=(1, 0),
            provisional_position=(1, 1),
        )

        np.testing.assert_allclose(
            result,
            (1.45, 0.55),
        )

    def test_original_random_walking_integration(self):

        agent = Agent(x=1500, y=1500)

        rng = np.random.default_rng(seed=42)

        previous_position = (1499, 1500)
        current_position = agent.position

        candidate = random_walking_candidate(
            agent,
            rng,
        )

        result = smooth_position(
            previous_position=previous_position,
            current_position=current_position,
            provisional_position=candidate,
        )

        # Preserve the original assertions.
        self.assertEqual(
            agent.position,
            (1500, 1500),
        )

        self.assertEqual(
            agent.history,
            [],
        )

        # Independently verify the smoothing result.
        old_velocity = (
            np.array(current_position)
            - np.array(previous_position)
        )

        new_velocity = (
            np.array(candidate)
            - np.array(current_position)
        )

        expected = (
            np.array(current_position)
            + 0.45 * old_velocity
            + 0.55 * new_velocity
        )

        np.testing.assert_allclose(
            result,
            expected,
            rtol=0.0,
            atol=1e-10,
        )

        rounded = tuple(
            round(value)
            for value in result
        )

        displacement = (
            rounded[0] - agent.x,
            rounded[1] - agent.y,
        )

        self.assertIn(
            displacement,
            RW_OFFSETS,
        )

    def test_smoothing_preserves_complete_agent_state(self):

        agent = Agent(
            x=1500,
            y=1500,
            dx=1,
            dy=0,
            elapsed_seconds=12.5,
            history=[(1499, 1500)],
        )

        before = deepcopy(agent)

        rng = np.random.default_rng(seed=42)

        for _ in range(100):

            candidate = random_walking_candidate(
                agent,
                rng,
            )

            smooth_position(
                previous_position=(1499, 1500),
                current_position=agent.position,
                provisional_position=candidate,
            )

            self.assertEqual(
                agent,
                before,
            )

    def test_all_rw_candidates_with_previous_heading(self):

        current = (1500, 1500)
        previous = (1499, 1500)

        for dx, dy in RW_OFFSETS:

            with self.subTest(dx=dx, dy=dy):

                candidate = (
                    current[0] + dx,
                    current[1] + dy,
                )

                result = smooth_position(
                    previous_position=previous,
                    current_position=current,
                    provisional_position=candidate,
                )

                expected = (
                    current[0] + 0.45 + 0.55 * dx,
                    current[1] + 0.55 * dy,
                )

                np.testing.assert_allclose(
                    result,
                    expected,
                    rtol=0.0,
                    atol=1e-10,
                )

                rounded = tuple(
                    round(value)
                    for value in result
                )

                expected_offset = (
                    0 if dx == -1 else dx,
                    dy,
                )

                expected_position = (
                    current[0] + expected_offset[0],
                    current[1] + expected_offset[1],
                )

                self.assertEqual(
                    rounded,
                    expected_position,
                )


# ----------------------------------------
# Formal smoothing regression tests
# ----------------------------------------

import unittest

from itertools import product


class SmoothingRegressionTests(unittest.TestCase):

    def test_paper_equation(self):

        previous = (4, 5)
        current = (5, 5)
        provisional = (5, 6)

        result = smooth_position(
            previous,
            current,
            provisional,
            alpha=0.55,
        )

        np.testing.assert_allclose(
            result,
            (5.45, 5.55),
            rtol=0,
            atol=1e-12,
        )

    def test_straight_movement(self):

        result = smooth_position(
            (4, 5),
            (5, 5),
            (6, 5),
        )

        np.testing.assert_allclose(
            result,
            (6.0, 5.0),
        )

    def test_reverse_direction_cancelled(self):

        result = smooth_position(
            (4, 5),
            (5, 5),
            (4, 5),
        )

        np.testing.assert_allclose(
            result,
            (4.9, 5.0),
        )

        self.assertEqual(
            tuple(round(v) for v in result),
            (5, 5),
        )

    def test_zero_previous_velocity(self):

        result = smooth_position(
            (5, 5),
            (5, 5),
            (6, 5),
        )

        np.testing.assert_allclose(
            result,
            (5.55, 5.0),
        )

        self.assertEqual(
            tuple(round(v) for v in result),
            (6, 5),
        )

    def test_zero_provisional_velocity(self):

        result = smooth_position(
            (4, 5),
            (5, 5),
            (5, 5),
        )

        np.testing.assert_allclose(
            result,
            (5.45, 5.0),
        )

        self.assertEqual(
            tuple(round(v) for v in result),
            (5, 5),
        )

    def test_alpha_zero(self):

        result = smooth_position(
            (4, 5),
            (5, 5),
            (5, 6),
            alpha=0.0,
        )

        np.testing.assert_allclose(
            result,
            (6.0, 5.0),
        )

    def test_alpha_one(self):

        result = smooth_position(
            (4, 5),
            (5, 5),
            (5, 6),
            alpha=1.0,
        )

        np.testing.assert_allclose(
            result,
            (5.0, 6.0),
        )

    def test_invalid_alpha(self):

        for alpha in (
            -0.01,
            1.01,
            np.nan,
            np.inf,
            -np.inf,
        ):

            with self.subTest(alpha=alpha):

                with self.assertRaises(ValueError):

                    smooth_position(
                        (4, 5),
                        (5, 5),
                        (5, 6),
                        alpha=alpha,
                    )

    def test_all_81_local_combinations(self):

        offsets = list(
            product((-1, 0, 1), repeat=2)
        )

        for old in offsets:

            for new in offsets:

                with self.subTest(
                    old=old,
                    new=new,
                ):

                    result = smooth_position(
                        (-old[0], -old[1]),
                        (0, 0),
                        new,
                    )

                    actual = tuple(
                        round(v) for v in result
                    )

                    expected = tuple(
                        0 if o * n == -1 else n
                        for o, n in zip(old, new)
                    )

                    self.assertEqual(
                        actual,
                        expected,
                    )

                    self.assertLessEqual(
                        max(map(abs, actual)),
                        1,
                    )

    def test_translation_invariance(self):

        for cx, cy in (
            (5, 5),
            (1000, 666),
            (1500, 1000),
            (2998, 2998),
        ):

            with self.subTest(cx=cx, cy=cy):

                result = smooth_position(
                    (cx - 1, cy),
                    (cx, cy),
                    (cx, cy + 1),
                )

                np.testing.assert_allclose(
                    result,
                    (cx + 0.45, cy + 0.55),
                    rtol=0,
                    atol=1e-10,
                )

    def test_rounding_half_to_even(self):

        # Python's round() uses ties-to-even.
        # This documents the current rounding policy.

        self.assertEqual(round(4.5), 4)
        self.assertEqual(round(5.5), 6)
        self.assertEqual(round(-0.5), 0)
        self.assertEqual(round(-1.5), -2)

    def test_fractional_coordinates_supported(self):

        result = smooth_position(
            (4.2, 5.1),
            (5.2, 5.1),
            (5.2, 6.1),
        )

        np.testing.assert_allclose(
            result,
            (5.65, 5.65),
            rtol=0,
            atol=1e-12,
        )


if __name__ == "__main__":
    unittest.main()
