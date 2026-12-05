"""Regression tests for resolution-adjusted ABM time."""

import math
import unittest

import numpy as np

from .config import ABMConfig

from .time_policy import (
    PAPER_CELL_SIZE_M,
    PAPER_STEPS_PER_HOUR,
    PAPER_AXIAL_SPEED_MPS,
    TimePolicy,
)


class TimePolicyTests(unittest.TestCase):

    def setUp(self):

        self.paper_config = ABMConfig(
            map_size_m=20_000.0,
            grid_rows=3000,
            grid_cols=3000,
        )

        self.eval_config = ABMConfig(
            map_size_m=20_000.0,
            grid_rows=2000,
            grid_cols=2000,
        )

        self.paper = TimePolicy.from_config(
            self.paper_config
        )

        self.eval = TimePolicy.from_config(
            self.eval_config
        )

    # ------------------------------------
    # Paper parameters
    # ------------------------------------

    def test_paper_cell_size(self):

        self.assertAlmostEqual(
            PAPER_CELL_SIZE_M,
            20_000.0 / 3000,
        )

    def test_paper_step_rate(self):

        self.assertEqual(
            self.paper.steps_per_hour,
            PAPER_STEPS_PER_HOUR,
        )

    def test_paper_seconds_per_step(self):

        self.assertAlmostEqual(
            self.paper.seconds_per_step,
            3600.0 / 850,
        )

    def test_paper_axial_speed(self):

        self.assertAlmostEqual(
            self.paper.axial_speed_mps,
            PAPER_AXIAL_SPEED_MPS,
        )

    # ------------------------------------
    # Resolution adjustment
    # ------------------------------------

    def test_eval_step_rate(self):

        self.assertAlmostEqual(
            self.eval.steps_per_hour,
            566.6666666666667,
        )

    def test_eval_seconds_per_step(self):

        self.assertAlmostEqual(
            self.eval.seconds_per_step,
            6.352941176470588,
        )

    def test_axial_speed_matches_across_resolutions(self):

        self.assertAlmostEqual(
            self.paper.axial_speed_mps,
            self.eval.axial_speed_mps,
        )

    def test_diagonal_speed_matches_across_resolutions(self):

        self.assertAlmostEqual(
            self.paper.diagonal_speed_mps,
            self.eval.diagonal_speed_mps,
        )

    def test_fixed_rate_would_increase_speed(self):

        unadjusted = TimePolicy(
            cell_size_m=10.0,
            steps_per_hour=850.0,
        )

        self.assertAlmostEqual(
            unadjusted.axial_speed_mps
            / self.paper.axial_speed_mps,
            1.5,
        )

    def test_other_resolutions_preserve_speed(self):

        for size in (1000, 2000, 3000, 4000):

            with self.subTest(size=size):

                config = ABMConfig(
                    map_size_m=20_000.0,
                    grid_rows=size,
                    grid_cols=size,
                )

                policy = TimePolicy.from_config(
                    config
                )

                self.assertAlmostEqual(
                    policy.axial_speed_mps,
                    PAPER_AXIAL_SPEED_MPS,
                )

    # ------------------------------------
    # Duration conversion
    # ------------------------------------

    def test_paper_one_hour(self):

        self.assertEqual(
            self.paper.steps_for_hours(1),
            850,
        )

    def test_paper_100_hours(self):

        self.assertEqual(
            self.paper.steps_for_hours(100),
            85_000,
        )

    def test_eval_one_hour(self):

        self.assertEqual(
            self.eval.steps_for_hours(1),
            566,
        )

    def test_eval_100_hours(self):

        self.assertEqual(
            self.eval.steps_for_hours(100),
            56_666,
        )

    def test_zero_duration(self):

        self.assertEqual(
            self.paper.steps_for_hours(0),
            0,
        )

        self.assertEqual(
            self.eval.steps_for_seconds(0),
            0,
        )

    def test_duration_shorter_than_one_step(self):

        self.assertEqual(
            self.eval.steps_for_seconds(1),
            0,
        )

    def test_exact_step_boundary(self):

        for policy in (self.paper, self.eval):

            for steps in (1, 10, 850, 10_000):

                seconds = policy.elapsed_seconds(
                    steps
                )

                self.assertEqual(
                    policy.steps_for_seconds(seconds),
                    steps,
                )

    def test_duration_does_not_overshoot(self):

        for policy in (self.paper, self.eval):

            for hours in (0.1, 1, 6, 24, 100):

                steps = policy.steps_for_hours(
                    hours
                )

                elapsed = policy.elapsed_seconds(
                    steps
                )

                self.assertLessEqual(
                    elapsed,
                    hours * 3600 + 1e-8,
                )

                self.assertLess(
                    hours * 3600 - elapsed,
                    policy.seconds_per_step + 1e-8,
                )

    def test_elapsed_seconds(self):

        self.assertAlmostEqual(
            self.paper.elapsed_seconds(850),
            3600.0,
        )

    # ------------------------------------
    # Movement distances
    # ------------------------------------

    def test_axial_movement_distance(self):

        self.assertAlmostEqual(
            self.paper.movement_distance_m(
                (5, 5),
                (6, 5),
            ),
            PAPER_CELL_SIZE_M,
        )

        self.assertEqual(
            self.eval.movement_distance_m(
                (5, 5),
                (5, 6),
            ),
            10.0,
        )

    def test_diagonal_movement_distance(self):

        self.assertAlmostEqual(
            self.eval.movement_distance_m(
                (5, 5),
                (6, 6),
            ),
            math.sqrt(2.0) * 10,
        )

    def test_stationary_movement_distance(self):

        self.assertEqual(
            self.eval.movement_distance_m(
                (5, 5),
                (5, 5),
            ),
            0.0,
        )

    def test_all_eight_directions(self):

        for dx in (-1, 0, 1):

            for dy in (-1, 0, 1):

                if dx == 0 and dy == 0:
                    continue

                with self.subTest(dx=dx, dy=dy):

                    self.assertAlmostEqual(
                        self.eval.movement_distance_m(
                            (5, 5),
                            (5 + dx, 5 + dy),
                        ),
                        math.hypot(dx, dy) * 10,
                    )

    def test_nonadjacent_movement_rejected(self):

        with self.assertRaises(ValueError):

            self.eval.movement_distance_m(
                (5, 5),
                (7, 5),
            )

    def test_diagonal_speed_ratio(self):

        self.assertAlmostEqual(
            self.eval.diagonal_speed_mps
            / self.eval.axial_speed_mps,
            math.sqrt(2.0),
        )

    # ------------------------------------
    # Invalid inputs
    # ------------------------------------

    def test_invalid_cell_size(self):

        for value in (
            0, -1, math.nan, math.inf
        ):

            with self.subTest(value=value):

                with self.assertRaises(ValueError):

                    TimePolicy(value, 850)

    def test_invalid_step_rate(self):

        for value in (
            0, -1, math.nan, math.inf
        ):

            with self.subTest(value=value):

                with self.assertRaises(ValueError):

                    TimePolicy(10, value)

    def test_invalid_duration(self):

        for value in (
            -1, math.nan, math.inf
        ):

            with self.subTest(value=value):

                with self.assertRaises(ValueError):

                    self.eval.steps_for_hours(value)

                with self.assertRaises(ValueError):

                    self.eval.steps_for_seconds(value)

    def test_invalid_step_count(self):

        with self.assertRaises(ValueError):

            self.eval.elapsed_seconds(-1)

        for value in (1.5, True, "10"):

            with self.subTest(value=value):

                with self.assertRaises(TypeError):

                    self.eval.elapsed_seconds(value)

    def test_invalid_config_type(self):

        with self.assertRaises(TypeError):

            TimePolicy.from_config(None)

    def test_invalid_numeric_types(self):

        for value in (True, "10", None):

            with self.subTest(value=value):

                with self.assertRaises(TypeError):

                    TimePolicy(value, 850)

                with self.assertRaises(TypeError):

                    TimePolicy(10, value)

                with self.assertRaises(TypeError):

                    self.eval.steps_for_hours(value)

    def test_numpy_integer_step_count(self):

        self.assertAlmostEqual(
            self.eval.elapsed_seconds(
                np.int64(10)
            ),
            10 * self.eval.seconds_per_step,
        )

    def test_noninteger_coordinates_rejected(self):

        for destination in (
            (5.5, 5),
            (True, 5),
            ("5", 5),
        ):

            with self.subTest(destination=destination):

                with self.assertRaises(TypeError):

                    self.eval.movement_distance_m(
                        (5, 5),
                        destination,
                    )


if __name__ == "__main__":
    unittest.main()