"""Tests for ABM coordinate validation."""

import math
import unittest

from copy import deepcopy

import numpy as np

from .agent import Agent
from .config import ABMConfig
from .grid import TerrainGrid


INVALID_COORDINATES = (
    2.0,
    2.5,
    np.float32(2),
    np.float64(2),
    True,
    False,
    np.bool_(True),
    np.bool_(False),
    "2",
    None,
    math.nan,
    math.inf,
    -math.inf,
    [2],
    (2,),
    np.array(2),
    np.array([2]),
    2 + 0j,
)


class CoordinateValidationTests(unittest.TestCase):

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

        valid[0, 0] = False
        inaccessible[4, 4] = True

        self.grid = TerrainGrid(
            config,
            valid,
            inaccessible,
        )

        self.agent = Agent(
            x=2,
            y=2,
        )

    # ------------------------------------
    # Valid coordinate types
    # ------------------------------------

    def test_python_integer_coordinates(self):

        self.assertIs(
            self.grid.is_inside(2, 2),
            True,
        )

        self.assertIs(
            self.grid.is_accessible(2, 2),
            True,
        )

    def test_numpy_signed_integer_coordinates(self):

        for dtype in (
            np.int8,
            np.int16,
            np.int32,
            np.int64,
        ):

            with self.subTest(dtype=dtype):

                self.assertIs(
                    self.grid.is_inside(
                        dtype(2),
                        dtype(2),
                    ),
                    True,
                )

                self.assertIs(
                    self.grid.is_accessible(
                        dtype(2),
                        dtype(2),
                    ),
                    True,
                )

    def test_numpy_unsigned_integer_coordinates(self):

        for dtype in (
            np.uint8,
            np.uint16,
            np.uint32,
            np.uint64,
        ):

            with self.subTest(dtype=dtype):

                self.assertIs(
                    self.grid.is_inside(
                        dtype(2),
                        dtype(2),
                    ),
                    True,
                )

                self.assertIs(
                    self.grid.is_accessible(
                        dtype(2),
                        dtype(2),
                    ),
                    True,
                )

    def test_mixed_integer_coordinate_types(self):

        for x, y in (
            (2, np.int64(2)),
            (np.int32(2), 2),
            (np.uint64(2), np.int64(2)),
        ):

            with self.subTest(x=x, y=y):

                self.assertIs(
                    self.grid.is_accessible(x, y),
                    True,
                )

    # ------------------------------------
    # Invalid coordinate types
    # ------------------------------------

    def test_is_inside_rejects_invalid_x(self):

        for value in INVALID_COORDINATES:

            with self.subTest(value=value):

                self.assertIs(
                    self.grid.is_inside(value, 2),
                    False,
                )

    def test_is_inside_rejects_invalid_y(self):

        for value in INVALID_COORDINATES:

            with self.subTest(value=value):

                self.assertIs(
                    self.grid.is_inside(2, value),
                    False,
                )

    def test_is_accessible_rejects_invalid_x(self):

        for value in INVALID_COORDINATES:

            with self.subTest(value=value):

                self.assertIs(
                    self.grid.is_accessible(value, 2),
                    False,
                )

    def test_is_accessible_rejects_invalid_y(self):

        for value in INVALID_COORDINATES:

            with self.subTest(value=value):

                self.assertIs(
                    self.grid.is_accessible(2, value),
                    False,
                )

    def test_both_coordinates_invalid(self):

        for value in INVALID_COORDINATES:

            with self.subTest(value=value):

                self.assertIs(
                    self.grid.is_inside(value, value),
                    False,
                )

                self.assertIs(
                    self.grid.is_accessible(value, value),
                    False,
                )

    # ------------------------------------
    # Boundary and accessibility
    # ------------------------------------

    def test_integer_coordinates_outside_grid(self):

        for x, y in (
            (-1, 2),
            (2, -1),
            (5, 2),
            (2, 5),
            (10**100, 2),
            (np.uint64(2**64 - 1), 2),
        ):

            with self.subTest(x=x, y=y):

                self.assertIs(
                    self.grid.is_inside(x, y),
                    False,
                )

                self.assertIs(
                    self.grid.is_accessible(x, y),
                    False,
                )

    def test_valid_integer_boundary_coordinates(self):

        for x, y in (
            (0, 0),
            (0, 4),
            (4, 0),
            (4, 4),
        ):

            with self.subTest(x=x, y=y):

                self.assertIs(
                    self.grid.is_inside(x, y),
                    True,
                )

    def test_terrain_masks_still_apply(self):

        self.assertIs(
            self.grid.is_accessible(0, 0),
            False,
        )

        self.assertIs(
            self.grid.is_accessible(4, 4),
            False,
        )

        self.assertIs(
            self.grid.is_accessible(2, 2),
            True,
        )

    # ------------------------------------
    # Movement validation
    # ------------------------------------

    def test_can_move_rejects_invalid_start(self):

        for value in INVALID_COORDINATES:

            for start in (
                (value, 2),
                (2, value),
            ):

                with self.subTest(start=start):

                    self.assertIs(
                        self.grid.can_move(
                            start,
                            (2, 2),
                        ),
                        False,
                    )

    def test_can_move_rejects_invalid_destination(self):

        for value in INVALID_COORDINATES:

            for destination in (
                (value, 2),
                (2, value),
            ):

                with self.subTest(
                    destination=destination
                ):

                    self.assertIs(
                        self.grid.can_move(
                            (2, 2),
                            destination,
                        ),
                        False,
                    )

    def test_can_move_accepts_all_local_cells(self):

        for dx in (-1, 0, 1):

            for dy in (-1, 0, 1):

                with self.subTest(dx=dx, dy=dy):

                    self.assertIs(
                        self.grid.can_move(
                            (2, 2),
                            (2 + dx, 2 + dy),
                        ),
                        True,
                    )

    def test_can_move_rejects_nonadjacent_cells(self):

        for destination in (
            (0, 2),
            (4, 2),
            (2, 0),
            (2, 4),
        ):

            with self.subTest(
                destination=destination
            ):

                self.assertIs(
                    self.grid.can_move(
                        (2, 2),
                        destination,
                    ),
                    False,
                )

    def test_unsigned_coordinate_arithmetic(self):

        for dtype in (
            np.uint8,
            np.uint32,
            np.uint64,
        ):

            for dx in (-1, 0, 1):

                for dy in (-1, 0, 1):

                    with self.subTest(
                        dtype=dtype,
                        dx=dx,
                        dy=dy,
                    ):

                        self.assertIs(
                            self.grid.can_move(
                                (dtype(2), dtype(2)),
                                (
                                    dtype(2 + dx),
                                    dtype(2 + dy),
                                ),
                            ),
                            True,
                        )

    def test_unsigned_nonadjacent_movement(self):

        self.assertIs(
            self.grid.can_move(
                (np.uint64(3), np.uint64(2)),
                (np.uint64(1), np.uint64(2)),
            ),
            False,
        )

    # ------------------------------------
    # Agent state preservation
    # ------------------------------------

    def test_agent_rejects_invalid_x(self):

        for value in INVALID_COORDINATES:

            with self.subTest(value=value):

                before = deepcopy(self.agent)

                self.assertIs(
                    self.agent.move_to(
                        value,
                        2,
                        self.grid,
                    ),
                    False,
                )

                self.assertEqual(
                    self.agent,
                    before,
                )

    def test_agent_rejects_invalid_y(self):

        for value in INVALID_COORDINATES:

            with self.subTest(value=value):

                before = deepcopy(self.agent)

                self.assertIs(
                    self.agent.move_to(
                        2,
                        value,
                        self.grid,
                    ),
                    False,
                )

                self.assertEqual(
                    self.agent,
                    before,
                )

    def test_agent_preserves_existing_movement_state(self):

        self.assertTrue(
            self.agent.move_to(3, 2, self.grid)
        )

        self.agent.elapsed_seconds = 12.5

        before = deepcopy(self.agent)

        for value in INVALID_COORDINATES:

            with self.subTest(value=value):

                self.assertIs(
                    self.agent.move_to(
                        value,
                        2,
                        self.grid,
                    ),
                    False,
                )

                self.assertEqual(
                    self.agent,
                    before,
                )

    def test_agent_accepts_numpy_signed_coordinates(self):

        self.assertIs(
            self.agent.move_to(
                np.int64(3),
                np.int64(2),
                self.grid,
            ),
            True,
        )

        self.assertEqual(
            self.agent.position,
            (3, 2),
        )

        self.assertEqual(
            self.agent.history,
            [(2, 2)],
        )

        self.assertEqual(
            (self.agent.dx, self.agent.dy),
            (1, 0),
        )

    def test_agent_same_cell_numpy_coordinates(self):

        before = deepcopy(self.agent)

        self.assertIs(
            self.agent.move_to(
                np.int64(2),
                np.int64(2),
                self.grid,
            ),
            True,
        )

        self.assertEqual(
            self.agent,
            before,
        )

    def test_invalid_moves_preserve_map_arrays(self):

        valid_before = self.grid.valid_mask.copy()

        inaccessible_before = (
            self.grid.inaccessible_mask.copy()
        )

        for value in INVALID_COORDINATES:

            self.assertIs(
                self.agent.move_to(
                    value,
                    2,
                    self.grid,
                ),
                False,
            )

        np.testing.assert_array_equal(
            self.grid.valid_mask,
            valid_before,
        )

        np.testing.assert_array_equal(
            self.grid.inaccessible_mask,
            inaccessible_before,
        )


if __name__ == "__main__":
    unittest.main()
