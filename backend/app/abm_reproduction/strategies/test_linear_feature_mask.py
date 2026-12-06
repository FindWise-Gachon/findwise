"""Tests for RT linear-feature mask validation."""

import unittest

from copy import deepcopy
from unittest.mock import Mock

import numpy as np

from ..agent import Agent
from ..config import ABMConfig
from ..grid import TerrainGrid
from ..simulation import SimulationState

from .route_traveling import (
    validate_linear_feature_mask,
    route_traveling_candidate,
    route_traveling_step,
    run_route_traveling_continuous,
)


class LinearFeatureMaskTests(unittest.TestCase):

    def setUp(self):

        config = ABMConfig(
            map_size_m=50.0,
            grid_rows=5,
            grid_cols=5,
        )

        valid = np.ones(
            config.grid_shape,
            dtype=bool,
        )

        inaccessible = np.zeros(
            config.grid_shape,
            dtype=bool,
        )

        self.grid = TerrainGrid(
            config,
            valid,
            inaccessible,
        )

        self.mask = np.zeros(
            config.grid_shape,
            dtype=bool,
        )

        self.agent = Agent(x=2, y=2)

        self.state = SimulationState(
            previous_position=(1, 2),
        )

        self.rng = np.random.default_rng(42)

    # ------------------------------------
    # Valid masks
    # ------------------------------------

    def test_valid_boolean_mask(self):

        self.mask[2, 3] = True

        self.assertIsNone(
            validate_linear_feature_mask(
                self.mask,
                self.grid,
            )
        )

    def test_all_false_mask(self):

        self.assertIsNone(
            validate_linear_feature_mask(
                self.mask,
                self.grid,
            )
        )

    def test_all_true_mask(self):

        self.mask[:] = True

        self.assertIsNone(
            validate_linear_feature_mask(
                self.mask,
                self.grid,
            )
        )

    def test_read_only_mask(self):

        self.mask.flags.writeable = False

        self.assertIsNone(
            validate_linear_feature_mask(
                self.mask,
                self.grid,
            )
        )

        self.assertFalse(
            self.mask.flags.writeable
        )

    def test_noncontiguous_boolean_mask(self):

        mask = np.zeros(
            (5, 10),
            dtype=bool,
        )[:, ::2]

        self.assertFalse(
            mask.flags.c_contiguous
        )

        self.assertIsNone(
            validate_linear_feature_mask(
                mask,
                self.grid,
            )
        )

    # ------------------------------------
    # Invalid mask objects and dimensions
    # ------------------------------------

    def test_non_ndarray_objects_rejected(self):

        for mask in (
            None,
            True,
            1,
            "mask",
            self.mask.tolist(),
            tuple(self.mask.tolist()),
            {"mask": self.mask},
        ):

            with self.subTest(
                mask_type=type(mask)
            ):

                with self.assertRaisesRegex(
                    TypeError,
                    "must be a NumPy ndarray",
                ):

                    validate_linear_feature_mask(
                        mask,
                        self.grid,
                    )

    def test_zero_dimensional_mask_rejected(self):

        with self.assertRaisesRegex(
            ValueError,
            "must be two-dimensional",
        ):

            validate_linear_feature_mask(
                np.array(True),
                self.grid,
            )

    def test_one_dimensional_mask_rejected(self):

        with self.assertRaisesRegex(
            ValueError,
            "must be two-dimensional",
        ):

            validate_linear_feature_mask(
                np.zeros(25, dtype=bool),
                self.grid,
            )

    def test_three_dimensional_mask_rejected(self):

        with self.assertRaisesRegex(
            ValueError,
            "must be two-dimensional",
        ):

            validate_linear_feature_mask(
                np.zeros((5, 5, 1), dtype=bool),
                self.grid,
            )

    def test_wrong_shape_rejected(self):

        for shape in (
            (4, 5),
            (5, 4),
            (6, 6),
            (1, 25),
            (0, 5),
        ):

            with self.subTest(shape=shape):

                with self.assertRaisesRegex(
                    ValueError,
                    "shape must match grid",
                ):

                    validate_linear_feature_mask(
                        np.zeros(shape, dtype=bool),
                        self.grid,
                    )

    # ------------------------------------
    # Invalid dtypes
    # ------------------------------------

    def test_integer_masks_rejected(self):

        for dtype in (
            np.int8,
            np.int32,
            np.int64,
            np.uint8,
            np.uint64,
        ):

            with self.subTest(dtype=dtype):

                with self.assertRaisesRegex(
                    TypeError,
                    "dtype must be bool",
                ):

                    validate_linear_feature_mask(
                        np.ones((5, 5), dtype=dtype),
                        self.grid,
                    )

    def test_float_masks_rejected(self):

        for dtype in (
            np.float16,
            np.float32,
            np.float64,
        ):

            with self.subTest(dtype=dtype):

                with self.assertRaisesRegex(
                    TypeError,
                    "dtype must be bool",
                ):

                    validate_linear_feature_mask(
                        np.ones((5, 5), dtype=dtype),
                        self.grid,
                    )

    def test_nan_and_infinity_masks_rejected(self):

        for value in (
            np.nan,
            np.inf,
            -np.inf,
        ):

            with self.subTest(value=value):

                mask = np.zeros((5, 5), dtype=float)
                mask[2, 3] = value

                with self.assertRaisesRegex(
                    TypeError,
                    "dtype must be bool",
                ):

                    validate_linear_feature_mask(
                        mask,
                        self.grid,
                    )

    def test_string_mask_rejected(self):

        mask = np.full(
            (5, 5),
            "False",
        )

        with self.assertRaisesRegex(
            TypeError,
            "dtype must be bool",
        ):

            validate_linear_feature_mask(
                mask,
                self.grid,
            )

    def test_object_mask_rejected(self):

        mask = np.full(
            (5, 5),
            False,
            dtype=object,
        )

        with self.assertRaisesRegex(
            TypeError,
            "dtype must be bool",
        ):

            validate_linear_feature_mask(
                mask,
                self.grid,
            )

    def test_complex_mask_rejected(self):

        mask = np.zeros(
            (5, 5),
            dtype=complex,
        )

        with self.assertRaisesRegex(
            TypeError,
            "dtype must be bool",
        ):

            validate_linear_feature_mask(
                mask,
                self.grid,
            )

    # ------------------------------------
    # Shared state helpers
    # ------------------------------------

    def snapshot(self):

        return (
            deepcopy(self.agent),
            deepcopy(self.state),
            deepcopy(self.rng.bit_generator.state),
        )

    def assert_state_unchanged(self, before):

        agent, state, rng_state = before

        self.assertEqual(self.agent, agent)
        self.assertEqual(self.state, state)

        self.assertEqual(
            self.rng.bit_generator.state,
            rng_state,
        )

    # ------------------------------------
    # Invalid execution
    # ------------------------------------

    def test_invalid_candidate_does_not_call_rng(self):

        rng = Mock()

        with self.assertRaisesRegex(
            TypeError,
            "dtype must be bool",
        ):

            route_traveling_candidate(
                self.agent,
                self.grid,
                self.mask.astype(float),
                self.state.previous_position,
                rng,
            )

        rng.integers.assert_not_called()

    def test_invalid_candidate_preserves_state(self):

        before = self.snapshot()

        with self.assertRaisesRegex(
            TypeError,
            "dtype must be bool",
        ):

            route_traveling_candidate(
                self.agent,
                self.grid,
                self.mask.astype(float),
                self.state.previous_position,
                self.rng,
            )

        self.assert_state_unchanged(before)

    def test_invalid_step_preserves_state(self):

        before = self.snapshot()

        with self.assertRaisesRegex(
            TypeError,
            "dtype must be bool",
        ):

            route_traveling_step(
                self.agent,
                self.grid,
                self.mask.astype(float),
                self.state.previous_position,
                self.rng,
            )

        self.assert_state_unchanged(before)

    def test_invalid_continuous_run_preserves_state(self):

        before = self.snapshot()

        with self.assertRaisesRegex(
            TypeError,
            "dtype must be bool",
        ):

            run_route_traveling_continuous(
                self.agent,
                self.grid,
                self.mask.astype(float),
                self.state,
                10,
                self.rng,
            )

        self.assert_state_unchanged(before)

    def test_zero_steps_reject_invalid_mask(self):

        before = self.snapshot()

        with self.assertRaisesRegex(
            TypeError,
            "dtype must be bool",
        ):

            run_route_traveling_continuous(
                self.agent,
                self.grid,
                self.mask.astype(float),
                self.state,
                0,
                self.rng,
            )

        self.assert_state_unchanged(before)

    # ------------------------------------
    # Valid RT behavior compatibility
    # ------------------------------------

    def test_zero_steps_with_valid_mask(self):

        before = self.snapshot()

        records = run_route_traveling_continuous(
            self.agent,
            self.grid,
            self.mask,
            self.state,
            0,
            self.rng,
        )

        self.assertEqual(records, [])
        self.assert_state_unchanged(before)

    def test_single_forward_feature_selected(self):

        self.mask[2, 3] = True

        candidate = route_traveling_candidate(
            self.agent,
            self.grid,
            self.mask,
            self.state.previous_position,
            self.rng,
        )

        self.assertEqual(candidate, (3, 2))

    def test_all_forward_features_remain_candidates(self):

        self.mask[1:4, 3] = True

        expected = {
            (3, 1),
            (3, 2),
            (3, 3),
        }

        observed = set()

        for _ in range(300):

            candidate = route_traveling_candidate(
                self.agent,
                self.grid,
                self.mask,
                self.state.previous_position,
                self.rng,
            )

            self.assertIn(candidate, expected)

            observed.add(candidate)

        self.assertEqual(observed, expected)

    def test_inaccessible_feature_remains_candidate(self):

        self.mask[2, 3] = True

        self.grid.inaccessible_mask[2, 3] = True

        candidate = route_traveling_candidate(
            self.agent,
            self.grid,
            self.mask,
            self.state.previous_position,
            self.rng,
        )

        self.assertEqual(candidate, (3, 2))

        self.assertFalse(
            route_traveling_step(
                self.agent,
                self.grid,
                self.mask,
                self.state.previous_position,
                self.rng,
            )
        )

        self.assertEqual(
            self.agent.position,
            (2, 2),
        )

    def test_continuous_run_preserves_mask(self):

        self.mask[2, :] = True

        before = self.mask.copy()

        self.mask.flags.writeable = False

        records = run_route_traveling_continuous(
            self.agent,
            self.grid,
            self.mask,
            self.state,
            20,
            self.rng,
        )

        self.assertEqual(len(records), 20)

        self.assertEqual(
            self.state.step_count,
            20,
        )

        np.testing.assert_array_equal(
            self.mask,
            before,
        )

        self.assertFalse(
            self.mask.flags.writeable
        )


if __name__ == "__main__":
    unittest.main()
