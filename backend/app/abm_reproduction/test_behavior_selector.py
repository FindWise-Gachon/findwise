# test_valid_pmf: 확률의 합이 1인 pmf를 정상 처리하는지
# test_invalid_pmf: 잘못돈 확률 분포에서 오류 발생시키는지
# test_select_behavior: 6가지 행동 중 하나를 선택하는지
# test_sampling_distribution: 반복 선택 시 설정한 확률과 비슷한 비율이 나타나는지
# test_reproducibility: 동일한 시드에서 동일한 결과가 나오는지

import unittest

import numpy as np

from .behavior_selector import (
    Behavior,
    validate_pmf,
    select_behavior,
)


class TestBehaviorSelector(unittest.TestCase):

    def setUp(self):
        self.pmf = {
            "RW": 0.50,
            "RT": 0.20,
            "DT": 0.10,
            "SP": 0.10,
            "VE": 0.05,
            "BT": 0.05,
        }

    def test_valid_pmf(self):
        probabilities = validate_pmf(self.pmf)
        self.assertAlmostEqual(probabilities.sum(), 1.0)

    def test_invalid_pmf(self):
        invalid = self.pmf.copy()
        invalid["RW"] = 0.80

        with self.assertRaises(ValueError):
            validate_pmf(invalid)

    def test_select_behavior(self):
        rng = np.random.default_rng(42)
        selected = select_behavior(self.pmf, rng)

        self.assertIsInstance(selected, Behavior)

    def test_sampling_distribution(self):
        rng = np.random.default_rng(42)

        results = [
            select_behavior(self.pmf, rng)
            for _ in range(10000)
        ]

        rw_ratio = results.count(Behavior.RW) / len(results)

        self.assertAlmostEqual(
            rw_ratio,
            0.50,
            delta=0.03,
        )

    def test_reproducibility(self):
        rng1 = np.random.default_rng(42)
        rng2 = np.random.default_rng(42)

        results1 = [
            select_behavior(self.pmf, rng1)
            for _ in range(100)
        ]

        results2 = [
            select_behavior(self.pmf, rng2)
            for _ in range(100)
        ]

        self.assertEqual(results1, results2)


class PMFValidationRegressionTests(unittest.TestCase):

    def setUp(self):

        self.pmf = {
            "RW": 0.055,
            "RT": 0.377,
            "DT": 0.559,
            "SP": 0.003,
            "VE": 0.006,
            "BT": 0.0,
        }

    def test_paper_pmf_is_valid(self):

        probabilities = validate_pmf(self.pmf)

        expected = np.array([
            0.055,
            0.377,
            0.559,
            0.003,
            0.006,
            0.0,
        ])

        np.testing.assert_allclose(
            probabilities,
            expected,
            rtol=0.0,
            atol=1e-15,
        )

    def test_reject_previous_tolerance_mismatch(self):

        pmf = self.pmf.copy()
        pmf["RW"] += 5e-6

        with self.assertRaises(ValueError):
            validate_pmf(pmf)

        with self.assertRaises(ValueError):
            select_behavior(
                pmf,
                np.random.default_rng(42),
            )

    def test_reject_sum_above_tolerance(self):

        pmf = self.pmf.copy()
        pmf["RW"] += 2e-9

        with self.assertRaises(ValueError):
            validate_pmf(pmf)

    def test_reject_sum_below_tolerance(self):

        pmf = self.pmf.copy()
        pmf["RW"] -= 2e-9

        with self.assertRaises(ValueError):
            validate_pmf(pmf)

    def test_normalize_small_positive_error(self):

        pmf = self.pmf.copy()
        pmf["RW"] += 5e-10

        probabilities = validate_pmf(pmf)

        self.assertAlmostEqual(
            float(probabilities.sum()),
            1.0,
            places=15,
        )

        expected = np.array(list(pmf.values()))
        expected = expected / expected.sum()

        np.testing.assert_allclose(
            probabilities,
            expected,
            rtol=0.0,
            atol=1e-15,
        )

    def test_normalize_small_negative_error(self):

        pmf = self.pmf.copy()
        pmf["RW"] -= 5e-10

        probabilities = validate_pmf(pmf)

        self.assertAlmostEqual(
            float(probabilities.sum()),
            1.0,
            places=15,
        )

    def test_accepted_pmf_can_be_sampled(self):

        for error in (-5e-10, 0.0, 5e-10):

            with self.subTest(error=error):

                pmf = self.pmf.copy()
                pmf["RW"] += error

                rng = np.random.default_rng(42)

                for _ in range(100):

                    selected = select_behavior(
                        pmf,
                        rng,
                    )

                    self.assertIsInstance(
                        selected,
                        Behavior,
                    )

    def test_validation_does_not_mutate_input(self):

        pmf = self.pmf.copy()
        pmf["RW"] += 5e-10

        original = pmf.copy()

        validate_pmf(pmf)

        self.assertEqual(pmf, original)

    def test_reversed_dictionary_order(self):

        reversed_pmf = dict(
            reversed(list(self.pmf.items()))
        )

        np.testing.assert_array_equal(
            validate_pmf(self.pmf),
            validate_pmf(reversed_pmf),
        )

    def test_zero_probability_is_preserved(self):

        pmf = self.pmf.copy()
        pmf["RW"] += 5e-10

        probabilities = validate_pmf(pmf)

        self.assertEqual(probabilities[5], 0.0)

    def test_reject_nonfinite_probabilities(self):

        for value in (np.nan, np.inf, -np.inf):

            with self.subTest(value=value):

                pmf = self.pmf.copy()
                pmf["RW"] = value

                with self.assertRaises(ValueError):
                    validate_pmf(pmf)

    def test_reject_negative_probability(self):

        pmf = self.pmf.copy()

        # Preserve the sum while introducing a negative value.
        pmf["BT"] = -0.01
        pmf["RW"] += 0.01

        with self.assertRaises(ValueError):
            validate_pmf(pmf)

    def test_reject_missing_and_extra_behaviors(self):

        missing = self.pmf.copy()
        del missing["BT"]

        extra = self.pmf.copy()
        extra["UNKNOWN"] = 0.0

        for pmf in (missing, extra):

            with self.subTest(pmf=pmf):

                with self.assertRaises(ValueError):
                    validate_pmf(pmf)

    def test_all_six_deterministic_profiles(self):

        rng = np.random.default_rng(42)

        for name in self.pmf:

            with self.subTest(behavior=name):

                pmf = {
                    key: float(key == name)
                    for key in self.pmf
                }

                for _ in range(20):

                    selected = select_behavior(
                        pmf,
                        rng,
                    )

                    self.assertEqual(
                        selected.value,
                        name,
                    )

    def test_seed_reproducibility_after_normalization(self):

        pmf = self.pmf.copy()
        pmf["RW"] += 5e-10

        rng1 = np.random.default_rng(42)
        rng2 = np.random.default_rng(42)

        sequence1 = [
            select_behavior(pmf, rng1)
            for _ in range(100)
        ]

        sequence2 = [
            select_behavior(pmf, rng2)
            for _ in range(100)
        ]

        self.assertEqual(sequence1, sequence2)


if __name__ == "__main__":
    unittest.main()
