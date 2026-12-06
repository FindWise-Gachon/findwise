"""Tests for strict PMF probability value validation."""

import math
import unittest

from copy import deepcopy
from unittest.mock import Mock

import numpy as np

from .behavior_selector import (
    BEHAVIORS,
    Behavior,
    validate_pmf,
    select_behavior,
)


INVALID_VALUES = (
    "1",
    "0",
    "0.5",
    True,
    False,
    np.bool_(True),
    np.bool_(False),
    [1],
    (1,),
    np.array(1),
    np.array([1]),
    np.array([[1]]),
    {"value": 1},
    None,
    1 + 0j,
    np.complex128(1),
    b"1",
)


class PMFValueValidationTests(unittest.TestCase):

    def setUp(self):

        self.pmf = {
            "RW": 1.0,
            "RT": 0.0,
            "DT": 0.0,
            "SP": 0.0,
            "VE": 0.0,
            "BT": 0.0,
        }

    # ------------------------------------
    # Valid probability types
    # ------------------------------------

    def test_python_integer_probabilities(self):

        pmf = {
            key: int(value)
            for key, value in self.pmf.items()
        }

        np.testing.assert_array_equal(
            validate_pmf(pmf),
            [1, 0, 0, 0, 0, 0],
        )

    def test_python_float_probabilities(self):

        np.testing.assert_array_equal(
            validate_pmf(self.pmf),
            [1, 0, 0, 0, 0, 0],
        )

    def test_numpy_integer_probabilities(self):

        for dtype in (
            np.int8,
            np.int16,
            np.int32,
            np.int64,
            np.uint8,
            np.uint32,
            np.uint64,
        ):

            with self.subTest(dtype=dtype):

                pmf = {
                    key: dtype(value)
                    for key, value in self.pmf.items()
                }

                np.testing.assert_array_equal(
                    validate_pmf(pmf),
                    [1, 0, 0, 0, 0, 0],
                )

    def test_numpy_float_probabilities(self):

        for dtype in (
            np.float16,
            np.float32,
            np.float64,
        ):

            with self.subTest(dtype=dtype):

                pmf = {
                    "RW": dtype(0.5),
                    "RT": dtype(0.25),
                    "DT": dtype(0.25),
                    "SP": dtype(0),
                    "VE": dtype(0),
                    "BT": dtype(0),
                }

                np.testing.assert_array_equal(
                    validate_pmf(pmf),
                    [0.5, 0.25, 0.25, 0, 0, 0],
                )

    def test_mixed_numeric_types(self):

        pmf = {
            "RW": 0.5,
            "RT": np.float32(0.25),
            "DT": np.float64(0.25),
            "SP": np.int64(0),
            "VE": np.uint32(0),
            "BT": 0,
        }

        np.testing.assert_array_equal(
            validate_pmf(pmf),
            [0.5, 0.25, 0.25, 0, 0, 0],
        )

    def test_output_shape_and_dtype(self):

        probabilities = validate_pmf(self.pmf)

        self.assertEqual(
            probabilities.shape,
            (6,),
        )

        self.assertEqual(
            probabilities.ndim,
            1,
        )

        self.assertEqual(
            probabilities.dtype,
            np.dtype(float),
        )

    # ------------------------------------
    # Invalid probability types
    # ------------------------------------

    def test_string_probabilities_rejected(self):

        for value in ("1", "0", "0.5"):

            with self.subTest(value=value):

                pmf = self.pmf.copy()
                pmf["RW"] = value

                with self.assertRaises(TypeError):
                    validate_pmf(pmf)

    def test_boolean_probabilities_rejected(self):

        for value in (
            True,
            False,
            np.bool_(True),
            np.bool_(False),
        ):

            with self.subTest(value=value):

                pmf = self.pmf.copy()
                pmf["RW"] = value

                with self.assertRaises(TypeError):
                    validate_pmf(pmf)

    def test_sequence_probabilities_rejected(self):

        for value in (
            [1],
            (1,),
            [1, 0],
        ):

            with self.subTest(value=value):

                pmf = self.pmf.copy()
                pmf["RW"] = value

                with self.assertRaises(TypeError):
                    validate_pmf(pmf)

    def test_array_probabilities_rejected(self):

        for value in (
            np.array(1),
            np.array([1]),
            np.array([[1]]),
        ):

            with self.subTest(value=value):

                pmf = self.pmf.copy()
                pmf["RW"] = value

                with self.assertRaises(TypeError):
                    validate_pmf(pmf)

    def test_complex_probabilities_rejected(self):

        for value in (
            1 + 0j,
            1 + 2j,
            np.complex128(1),
        ):

            with self.subTest(value=value):

                pmf = self.pmf.copy()
                pmf["RW"] = value

                with self.assertRaises(TypeError):
                    validate_pmf(pmf)

    def test_other_invalid_types_rejected(self):

        for value in (
            None,
            {"value": 1},
            b"1",
        ):

            with self.subTest(value=value):

                pmf = self.pmf.copy()
                pmf["RW"] = value

                with self.assertRaises(TypeError):
                    validate_pmf(pmf)

    def test_all_behavior_values_are_validated(self):

        for behavior in BEHAVIORS:

            for value in INVALID_VALUES:

                with self.subTest(
                    behavior=behavior.value,
                    value=value,
                ):

                    pmf = self.pmf.copy()
                    pmf[behavior.value] = value

                    with self.assertRaisesRegex(
                        TypeError,
                        f"PMF probability for {behavior.value}",
                    ):
                        validate_pmf(pmf)

    def test_all_list_probabilities_rejected(self):

        pmf = {
            key: [value]
            for key, value in self.pmf.items()
        }

        with self.assertRaises(TypeError):
            validate_pmf(pmf)

    def test_all_array_probabilities_rejected(self):

        pmf = {
            key: np.array([value])
            for key, value in self.pmf.items()
        }

        with self.assertRaises(TypeError):
            validate_pmf(pmf)

    # ------------------------------------
    # Numerical validation
    # ------------------------------------

    def test_nonfinite_values_remain_value_errors(self):

        for value in (
            math.nan,
            math.inf,
            -math.inf,
            np.float32(np.nan),
        ):

            with self.subTest(value=value):

                pmf = self.pmf.copy()
                pmf["RW"] = value

                with self.assertRaises(ValueError):
                    validate_pmf(pmf)

    def test_negative_values_remain_value_errors(self):

        pmf = self.pmf.copy()

        pmf["RW"] = 1.25
        pmf["RT"] = -0.25

        with self.assertRaises(ValueError):
            validate_pmf(pmf)

    def test_invalid_sum_remains_value_error(self):

        pmf = self.pmf.copy()
        pmf["RW"] = 0.75

        with self.assertRaises(ValueError):
            validate_pmf(pmf)

    def test_probability_conversion_overflow(self):

        pmf = self.pmf.copy()
        pmf["RW"] = 10**400

        with self.assertRaises(ValueError):
            validate_pmf(pmf)

    # ------------------------------------
    # Input and RNG preservation
    # ------------------------------------

    def test_valid_input_is_not_modified(self):

        pmf = self.pmf.copy()
        pmf["RW"] += 5e-10

        before = deepcopy(pmf)

        validate_pmf(pmf)

        self.assertEqual(pmf, before)

    def test_invalid_input_is_not_modified(self):

        pmf = self.pmf.copy()
        pmf["RW"] = [1]

        before = deepcopy(pmf)

        with self.assertRaises(TypeError):
            validate_pmf(pmf)

        self.assertEqual(pmf, before)

    def test_invalid_pmf_does_not_call_rng(self):

        rng = Mock()

        for value in INVALID_VALUES:

            with self.subTest(value=value):

                pmf = self.pmf.copy()
                pmf["RW"] = value

                with self.assertRaises(TypeError):
                    select_behavior(pmf, rng)

        rng.choice.assert_not_called()

    def test_invalid_pmf_preserves_rng_state(self):

        rng = np.random.default_rng(42)

        for value in INVALID_VALUES:

            with self.subTest(value=value):

                before = deepcopy(
                    rng.bit_generator.state
                )

                pmf = self.pmf.copy()
                pmf["RW"] = value

                with self.assertRaises(TypeError):
                    select_behavior(pmf, rng)

                self.assertEqual(
                    rng.bit_generator.state,
                    before,
                )

    # ------------------------------------
    # Behavior selection compatibility
    # ------------------------------------

    def test_enum_keys_remain_supported(self):

        pmf = {
            behavior: float(
                behavior is Behavior.RW
            )
            for behavior in BEHAVIORS
        }

        np.testing.assert_array_equal(
            validate_pmf(pmf),
            [1, 0, 0, 0, 0, 0],
        )

    def test_all_six_numpy_one_hot_profiles(self):

        rng = np.random.default_rng(42)

        for selected in BEHAVIORS:

            with self.subTest(selected=selected):

                pmf = {
                    behavior.value: np.int64(
                        behavior is selected
                    )
                    for behavior in BEHAVIORS
                }

                self.assertIs(
                    select_behavior(pmf, rng),
                    selected,
                )

    def test_paper_pmf_remains_unchanged(self):

        pmf = {
            "RW": 0.055,
            "RT": 0.377,
            "DT": 0.559,
            "SP": 0.003,
            "VE": 0.006,
            "BT": 0.0,
        }

        expected = np.array(
            list(pmf.values()),
            dtype=float,
        )

        expected /= expected.sum()

        np.testing.assert_array_equal(
            validate_pmf(pmf),
            expected,
        )

    def test_numeric_types_preserve_seeded_selection(self):

        python_pmf = {
            "RW": 0.5,
            "RT": 0.25,
            "DT": 0.25,
            "SP": 0.0,
            "VE": 0.0,
            "BT": 0.0,
        }

        numpy_pmf = {
            key: np.float64(value)
            for key, value in python_pmf.items()
        }

        rng1 = np.random.default_rng(42)
        rng2 = np.random.default_rng(42)

        sequence1 = [
            select_behavior(python_pmf, rng1)
            for _ in range(1000)
        ]

        sequence2 = [
            select_behavior(numpy_pmf, rng2)
            for _ in range(1000)
        ]

        self.assertEqual(
            sequence1,
            sequence2,
        )

        self.assertEqual(
            rng1.bit_generator.state,
            rng2.bit_generator.state,
        )


if __name__ == "__main__":
    unittest.main()
