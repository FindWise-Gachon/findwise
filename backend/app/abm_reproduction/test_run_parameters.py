"""Tests for shared ABM run parameter validation."""

import math
import sys
import unittest

import numpy as np

from .time_policy import (
    PAPER_STEPS_PER_HOUR,
    SECONDS_PER_HOUR,
    validate_run_parameters,
)

class RunParameterTests(unittest.TestCase):

    # ------------------------------------
    # Valid step counts
    # ------------------------------------

    def test_positive_integer_step_count(self):

        result = validate_run_parameters(
            10,
            850,
        )

        self.assertEqual(
            result,
            3600.0 / 850,
        )

    def test_zero_step_count(self):

        result = validate_run_parameters(
            0,
            850,
        )

        self.assertEqual(
            result,
            3600.0 / 850,
        )

    def test_numpy_integer_step_counts(self):

        for value in (
            np.int32(10),
            np.int64(10),
            np.uint32(10),
            np.uint64(10),
        ):

            with self.subTest(value=value):

                self.assertEqual(
                    validate_run_parameters(
                        value,
                        850,
                    ),
                    3600.0 / 850,
                )

    # ------------------------------------
    # Invalid step counts
    # ------------------------------------

    def test_negative_step_counts(self):

        for value in (
            -1,
            -100,
            np.int64(-1),
        ):

            with self.subTest(value=value):

                with self.assertRaises(ValueError):

                    validate_run_parameters(
                        value,
                        850,
                    )

    def test_float_step_counts_rejected(self):

        for value in (
            1.0,
            1.5,
            np.float32(1.0),
            np.float64(1.0),
            math.nan,
            math.inf,
        ):

            with self.subTest(value=value):

                with self.assertRaises(TypeError):

                    validate_run_parameters(
                        value,
                        850,
                    )

    def test_boolean_step_counts_rejected(self):

        for value in (
            True,
            False,
            np.bool_(True),
            np.bool_(False),
        ):

            with self.subTest(value=value):

                with self.assertRaises(TypeError):

                    validate_run_parameters(
                        value,
                        850,
                    )

    def test_other_invalid_step_count_types(self):

        for value in (
            "10",
            None,
            [10],
            (10,),
            np.array(10),
            1 + 0j,
        ):

            with self.subTest(value=value):

                with self.assertRaises(TypeError):

                    validate_run_parameters(
                        value,
                        850,
                    )

    # ------------------------------------
    # Valid step rates
    # ------------------------------------

    def test_paper_step_rate(self):

        result = validate_run_parameters(
            85_000,
            PAPER_STEPS_PER_HOUR,
        )

        self.assertEqual(
            result,
            SECONDS_PER_HOUR
            / PAPER_STEPS_PER_HOUR,
        )

    def test_eval_fractional_step_rate(self):

        rate = 566.6666666666667

        result = validate_run_parameters(
            56_666,
            rate,
        )

        self.assertAlmostEqual(
            result,
            6.352941176470588,
        )

    def test_numpy_numeric_step_rates(self):

        for rate in (
            np.int32(850),
            np.int64(850),
            np.float32(850),
            np.float64(850),
        ):

            with self.subTest(rate=rate):

                self.assertEqual(
                    validate_run_parameters(
                        10,
                        rate,
                    ),
                    3600.0 / 850,
                )

    def test_fractional_rate_below_one(self):

        self.assertEqual(
            validate_run_parameters(
                1,
                0.5,
            ),
            7200.0,
        )

    def test_result_is_positive_finite_float(self):

        for rate in (
            0.5,
            1,
            100,
            850,
            566.6666666666667,
            sys.float_info.max,
        ):

            with self.subTest(rate=rate):

                result = validate_run_parameters(
                    10,
                    rate,
                )

                self.assertIsInstance(
                    result,
                    float,
                )

                self.assertTrue(
                    math.isfinite(result)
                )

                self.assertGreater(
                    result,
                    0.0,
                )

    # ------------------------------------
    # Invalid step rates
    # ------------------------------------

    def test_zero_step_rates_rejected(self):

        for rate in (
            0,
            0.0,
            -0.0,
            np.float64(0),
        ):

            with self.subTest(rate=rate):

                with self.assertRaises(ValueError):

                    validate_run_parameters(
                        10,
                        rate,
                    )

    def test_negative_step_rates_rejected(self):

        for rate in (
            -1,
            -850,
            -0.5,
        ):

            with self.subTest(rate=rate):

                with self.assertRaises(ValueError):

                    validate_run_parameters(
                        10,
                        rate,
                    )

    def test_nonfinite_step_rates_rejected(self):

        for rate in (
            math.nan,
            math.inf,
            -math.inf,
            np.float32(np.nan),
            np.float64(np.inf),
        ):

            with self.subTest(rate=rate):

                with self.assertRaises(ValueError):

                    validate_run_parameters(
                        10,
                        rate,
                    )

    def test_boolean_step_rates_rejected(self):

        for rate in (
            True,
            False,
            np.bool_(True),
            np.bool_(False),
        ):

            with self.subTest(rate=rate):

                with self.assertRaises(TypeError):

                    validate_run_parameters(
                        10,
                        rate,
                    )

    def test_other_invalid_step_rate_types(self):

        for rate in (
            "850",
            None,
            [850],
            (850,),
            np.array(850),
            850 + 0j,
        ):

            with self.subTest(rate=rate):

                with self.assertRaises(TypeError):

                    validate_run_parameters(
                        10,
                        rate,
                    )

    # ------------------------------------
    # Numerical edge cases
    # ------------------------------------

    def test_step_rate_conversion_overflow(self):

        with self.assertRaises(ValueError):

            validate_run_parameters(
                1,
                10 ** 400,
            )

    def test_seconds_per_step_overflow(self):

        for rate in (
            1e-308,
            math.ulp(0.0),
        ):

            with self.subTest(rate=rate):

                with self.assertRaises(ValueError):

                    validate_run_parameters(
                        1,
                        rate,
                    )

    def test_zero_steps_still_validate_rate(self):

        for rate in (
            0,
            -1,
            math.nan,
            math.inf,
            1e-308,
        ):

            with self.subTest(rate=rate):

                with self.assertRaises(ValueError):

                    validate_run_parameters(
                        0,
                        rate,
                    )

        for rate in (
            True,
            "850",
            None,
        ):

            with self.subTest(rate=rate):

                with self.assertRaises(TypeError):

                    validate_run_parameters(
                        0,
                        rate,
                    )

    def test_step_duration_independent_of_step_count(self):

        expected = validate_run_parameters(
            0,
            850,
        )

        for num_steps in (
            1,
            10,
            850,
            85_000,
        ):

            with self.subTest(num_steps=num_steps):

                self.assertEqual(
                    validate_run_parameters(
                        num_steps,
                        850,
                    ),
                    expected,
                )

if __name__ == "__main__":
    unittest.main()