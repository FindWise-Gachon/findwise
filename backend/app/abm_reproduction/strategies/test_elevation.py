"""Elevation validation and VE regression tests."""

import unittest

import numpy as np

from ..agent import Agent
from ..config import ABMConfig
from ..grid import TerrainGrid

from .elevation import (
    check_elevation,
    elevation_at,
)

from .view_enhancing import (
    view_enhancing_candidate,
    view_enhancing_step,
)


class ElevationTests(unittest.TestCase):

    def setUp(self):

        self.config = ABMConfig(
            map_size_m=110.0,
            grid_rows=11,
            grid_cols=11,
        )

        self.valid = np.ones(
            self.config.grid_shape,
            dtype=bool,
        )

        self.inaccessible = np.zeros(
            self.config.grid_shape,
            dtype=bool,
        )

        self.grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.elevation = np.full(
            self.config.grid_shape,
            100.0,
            dtype=float,
        )

        self.rng = np.random.default_rng(42)

    # ----------------------------------------
    # Array validation
    # ----------------------------------------

    def test_accept_float_arrays(self):

        for dtype in (np.float32, np.float64):

            with self.subTest(dtype=dtype):

                elevation = self.elevation.astype(dtype)

                check_elevation(
                    self.grid,
                    elevation,
                )

    def test_accept_integer_arrays(self):

        for dtype in (
            np.int16,
            np.int32,
            np.uint16,
        ):

            with self.subTest(dtype=dtype):

                elevation = self.elevation.astype(dtype)

                check_elevation(
                    self.grid,
                    elevation,
                )

    def test_reject_non_array_inputs(self):

        for elevation in (
            None,
            self.elevation.tolist(),
        ):

            with self.subTest(
                input_type=type(elevation)
            ):

                with self.assertRaises(TypeError):

                    check_elevation(
                        self.grid,
                        elevation,
                    )

    def test_reject_invalid_shape(self):

        for shape in (
            (10, 11),
            (11, 10),
            (11,),
            (11, 11, 1),
            (0, 0),
        ):

            with self.subTest(shape=shape):

                with self.assertRaisesRegex(
                    ValueError,
                    "Invalid elevation shape",
                ):

                    check_elevation(
                        self.grid,
                        np.zeros(shape),
                    )

    def test_reject_unsupported_dtypes(self):

        for dtype in (
            bool,
            str,
            object,
            np.complex64,
            np.complex128,
        ):

            with self.subTest(dtype=dtype):

                elevation = self.elevation.astype(dtype)

                with self.assertRaises(TypeError):

                    check_elevation(
                        self.grid,
                        elevation,
                    )

    def test_shape_validation_allows_unknown_values(self):

        self.elevation[5, 5] = np.nan
        self.elevation[5, 6] = np.inf
        self.elevation[6, 5] = -np.inf

        # Full-array finite-value validation is not
        # performed on every VE step.
        check_elevation(
            self.grid,
            self.elevation,
        )

    # ----------------------------------------
    # Cell elevation lookup
    # ----------------------------------------

    def test_finite_elevation(self):

        self.elevation[5, 5] = 123.45

        value = elevation_at(
            self.grid,
            self.elevation,
            5,
            5,
        )

        self.assertAlmostEqual(value, 123.45)
        self.assertIsInstance(value, float)

    def test_zero_elevation(self):

        self.elevation[5, 5] = 0.0

        self.assertEqual(
            elevation_at(
                self.grid,
                self.elevation,
                5,
                5,
            ),
            0.0,
        )

    def test_negative_elevation(self):

        self.elevation[5, 5] = -50.0

        self.assertEqual(
            elevation_at(
                self.grid,
                self.elevation,
                5,
                5,
            ),
            -50.0,
        )

    def test_nan_returns_none(self):

        self.elevation[5, 5] = np.nan

        self.assertIsNone(
            elevation_at(
                self.grid,
                self.elevation,
                5,
                5,
            )
        )

    def test_positive_infinity_returns_none(self):

        self.elevation[5, 5] = np.inf

        self.assertIsNone(
            elevation_at(
                self.grid,
                self.elevation,
                5,
                5,
            )
        )

    def test_negative_infinity_returns_none(self):

        self.elevation[5, 5] = -np.inf

        self.assertIsNone(
            elevation_at(
                self.grid,
                self.elevation,
                5,
                5,
            )
        )

    def test_invalid_terrain_returns_none(self):

        self.grid.valid_mask[5, 5] = False

        self.elevation[5, 5] = 999.0

        self.assertIsNone(
            elevation_at(
                self.grid,
                self.elevation,
                5,
                5,
            )
        )

    def test_outside_grid_returns_none(self):

        for x, y in (
            (-1, 5),
            (5, -1),
            (11, 5),
            (5, 11),
        ):

            with self.subTest(x=x, y=y):

                self.assertIsNone(
                    elevation_at(
                        self.grid,
                        self.elevation,
                        x,
                        y,
                    )
                )

    def test_inaccessible_cell_elevation_preserved(self):

        self.grid.inaccessible_mask[5, 5] = True

        self.elevation[5, 5] = 200.0

        self.assertEqual(
            elevation_at(
                self.grid,
                self.elevation,
                5,
                5,
            ),
            200.0,
        )

    def test_xy_index_order(self):

        self.elevation[2, 7] = 250.0

        self.assertEqual(
            elevation_at(
                self.grid,
                self.elevation,
                7,
                2,
            ),
            250.0,
        )

        self.assertEqual(
            elevation_at(
                self.grid,
                self.elevation,
                2,
                7,
            ),
            100.0,
        )

    # ----------------------------------------
    # VE regression tests
    # ----------------------------------------

    def test_ve_ignores_nonfinite_neighbors(self):

        agent = Agent(5, 5)

        self.elevation[4, 5] = np.inf
        self.elevation[6, 5] = -np.inf
        self.elevation[5, 4] = np.nan
        self.elevation[5, 6] = 200.0

        candidate = view_enhancing_candidate(
            agent,
            self.grid,
            self.elevation,
            self.rng,
        )

        self.assertEqual(candidate, (6, 5))

    def test_ve_unknown_current_elevation(self):

        for value in (
            np.nan,
            np.inf,
            -np.inf,
        ):

            with self.subTest(value=value):

                agent = Agent(5, 5)

                self.elevation[5, 5] = value
                self.elevation[5, 6] = 200.0

                candidate = view_enhancing_candidate(
                    agent,
                    self.grid,
                    self.elevation,
                    self.rng,
                )

                self.assertEqual(
                    candidate,
                    (6, 5),
                )

    def test_ve_all_neighbors_unknown(self):

        agent = Agent(5, 5)

        self.elevation[4:7, 4:7] = np.nan

        self.elevation[4, 5] = np.inf
        self.elevation[6, 5] = -np.inf

        self.elevation[5, 5] = 100.0

        candidate = view_enhancing_candidate(
            agent,
            self.grid,
            self.elevation,
            self.rng,
        )

        self.assertEqual(
            candidate,
            agent.position,
        )

    def test_ve_all_local_elevations_unknown(self):

        agent = Agent(5, 5)

        self.elevation[4:7, 4:7] = np.nan

        candidate = view_enhancing_candidate(
            agent,
            self.grid,
            self.elevation,
            self.rng,
        )

        self.assertEqual(
            candidate,
            agent.position,
        )

    def test_ve_moves_to_finite_highest_cell(self):

        agent = Agent(5, 5)

        self.elevation[4, 5] = np.inf
        self.elevation[5, 6] = 200.0

        success = view_enhancing_step(
            agent=agent,
            grid=self.grid,
            elevation=self.elevation,
            previous_position=agent.position,
            rng=self.rng,
        )

        self.assertTrue(success)
        self.assertEqual(agent.position, (6, 5))

    def test_ve_blocked_highest_cell_policy_preserved(self):

        agent = Agent(5, 5)

        self.elevation[5, 6] = 300.0
        self.elevation[4, 5] = 200.0

        self.grid.inaccessible_mask[5, 6] = True

        candidate = view_enhancing_candidate(
            agent,
            self.grid,
            self.elevation,
            self.rng,
        )

        self.assertEqual(candidate, (6, 5))

        success = view_enhancing_step(
            agent=agent,
            grid=self.grid,
            elevation=self.elevation,
            previous_position=agent.position,
            rng=self.rng,
        )

        self.assertFalse(success)
        self.assertEqual(agent.position, (5, 5))
        self.assertEqual(agent.history, [])

    def test_ve_rejects_invalid_elevation_dtype(self):

        agent = Agent(5, 5)

        with self.assertRaises(TypeError):

            view_enhancing_candidate(
                agent,
                self.grid,
                self.elevation.astype(bool),
                self.rng,
            )

    def test_elevation_input_not_modified(self):

        agent = Agent(5, 5)

        self.elevation[4, 5] = np.inf
        self.elevation[6, 5] = -np.inf
        self.elevation[5, 4] = np.nan
        self.elevation[5, 6] = 200.0

        before = self.elevation.copy()

        self.elevation.setflags(write=False)

        check_elevation(
            self.grid,
            self.elevation,
        )

        view_enhancing_step(
            agent=agent,
            grid=self.grid,
            elevation=self.elevation,
            previous_position=agent.position,
            rng=self.rng,
        )

        np.testing.assert_array_equal(
            self.elevation,
            before,
        )


if __name__ == "__main__":
    unittest.main()
