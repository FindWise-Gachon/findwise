"""Input validation and regression tests for TerrainGrid."""

import unittest

import numpy as np

from .config import ABMConfig
from .grid import TerrainGrid


class TerrainGridTests(unittest.TestCase):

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

    # ----------------------------------------
    # Valid inputs
    # ----------------------------------------

    def test_valid_boolean_masks(self):

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertIs(grid.config, self.config)

        self.assertEqual(
            grid.valid_mask.shape,
            self.config.grid_shape,
        )

        self.assertEqual(
            grid.inaccessible_mask.shape,
            self.config.grid_shape,
        )

        self.assertEqual(
            grid.valid_mask.dtype,
            np.dtype(bool),
        )

        self.assertEqual(
            grid.inaccessible_mask.dtype,
            np.dtype(bool),
        )

    def test_mask_values_preserved(self):

        self.valid[2, 3] = False
        self.inaccessible[4, 5] = True

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        np.testing.assert_array_equal(
            grid.valid_mask,
            self.valid,
        )

        np.testing.assert_array_equal(
            grid.inaccessible_mask,
            self.inaccessible,
        )

    def test_input_masks_not_modified(self):

        valid_before = self.valid.copy()

        inaccessible_before = (
            self.inaccessible.copy()
        )

        TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        np.testing.assert_array_equal(
            self.valid,
            valid_before,
        )

        np.testing.assert_array_equal(
            self.inaccessible,
            inaccessible_before,
        )

    def test_masks_do_not_share_memory(self):

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertFalse(
            np.shares_memory(
                grid.valid_mask,
                self.valid,
            )
        )

        self.assertFalse(
            np.shares_memory(
                grid.inaccessible_mask,
                self.inaccessible,
            )
        )

    def test_external_changes_do_not_affect_grid(self):

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.valid[5, 5] = False
        self.inaccessible[5, 5] = True

        self.assertTrue(
            grid.is_accessible(5, 5)
        )

    def test_internal_changes_do_not_affect_input(self):

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        grid.valid_mask[5, 5] = False
        grid.inaccessible_mask[5, 5] = True

        self.assertTrue(self.valid[5, 5])

        self.assertFalse(
            self.inaccessible[5, 5]
        )

    def test_readonly_input_masks(self):

        self.valid.setflags(write=False)

        self.inaccessible.setflags(
            write=False
        )

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertTrue(
            grid.is_accessible(5, 5)
        )

        self.assertTrue(
            grid.valid_mask.flags.writeable
        )

        self.assertTrue(
            grid.inaccessible_mask.flags.writeable
        )

    def test_noncontiguous_boolean_masks(self):

        valid = np.ones(
            (11, 22),
            dtype=bool,
        )[:, ::2]

        inaccessible = np.zeros(
            (11, 22),
            dtype=bool,
        )[:, ::2]

        self.assertFalse(
            valid.flags.c_contiguous
        )

        grid = TerrainGrid(
            self.config,
            valid,
            inaccessible,
        )

        np.testing.assert_array_equal(
            grid.valid_mask,
            valid,
        )

        np.testing.assert_array_equal(
            grid.inaccessible_mask,
            inaccessible,
        )

    # ----------------------------------------
    # Invalid inputs
    # ----------------------------------------

    def test_reject_invalid_config_type(self):

        for config in (None, {}, "config"):

            with self.subTest(config=config):

                with self.assertRaises(TypeError):

                    TerrainGrid(
                        config,
                        self.valid,
                        self.inaccessible,
                    )

    def test_reject_non_array_valid_mask(self):

        for mask in (
            None,
            self.valid.tolist(),
        ):

            with self.subTest(mask_type=type(mask)):

                with self.assertRaises(TypeError):

                    TerrainGrid(
                        self.config,
                        mask,
                        self.inaccessible,
                    )

    def test_reject_non_array_inaccessible_mask(self):

        for mask in (
            None,
            self.inaccessible.tolist(),
        ):

            with self.subTest(mask_type=type(mask)):

                with self.assertRaises(TypeError):

                    TerrainGrid(
                        self.config,
                        self.valid,
                        mask,
                    )

    def test_reject_invalid_valid_mask_shape(self):

        for shape in (
            (10, 11),
            (11, 10),
            (11,),
            (11, 11, 1),
            (0, 0),
        ):

            with self.subTest(shape=shape):

                mask = np.ones(
                    shape,
                    dtype=bool,
                )

                with self.assertRaisesRegex(
                    ValueError,
                    "Invalid valid_mask shape",
                ):

                    TerrainGrid(
                        self.config,
                        mask,
                        self.inaccessible,
                    )

    def test_reject_invalid_inaccessible_mask_shape(self):

        for shape in (
            (10, 11),
            (11, 10),
            (11,),
            (11, 11, 1),
            (0, 0),
        ):

            with self.subTest(shape=shape):

                mask = np.zeros(
                    shape,
                    dtype=bool,
                )

                with self.assertRaisesRegex(
                    ValueError,
                    "Invalid inaccessible_mask shape",
                ):

                    TerrainGrid(
                        self.config,
                        self.valid,
                        mask,
                    )

    def test_reject_integer_masks(self):

        for dtype in (
            np.uint8,
            np.int32,
            np.int64,
        ):

            with self.subTest(dtype=dtype):

                valid = self.valid.astype(dtype)

                inaccessible = (
                    self.inaccessible.astype(dtype)
                )

                with self.assertRaises(TypeError):

                    TerrainGrid(
                        self.config,
                        valid,
                        self.inaccessible,
                    )

                with self.assertRaises(TypeError):

                    TerrainGrid(
                        self.config,
                        self.valid,
                        inaccessible,
                    )

    def test_reject_float_masks(self):

        for dtype in (
            np.float32,
            np.float64,
        ):

            with self.subTest(dtype=dtype):

                valid = self.valid.astype(dtype)

                inaccessible = (
                    self.inaccessible.astype(dtype)
                )

                with self.assertRaises(TypeError):

                    TerrainGrid(
                        self.config,
                        valid,
                        self.inaccessible,
                    )

                with self.assertRaises(TypeError):

                    TerrainGrid(
                        self.config,
                        self.valid,
                        inaccessible,
                    )

    def test_reject_nonfinite_numeric_masks(self):

        for value in (
            np.nan,
            np.inf,
            -np.inf,
        ):

            with self.subTest(value=value):

                valid = self.valid.astype(float)

                inaccessible = (
                    self.inaccessible.astype(float)
                )

                valid[5, 5] = value
                inaccessible[5, 5] = value

                with self.assertRaises(TypeError):

                    TerrainGrid(
                        self.config,
                        valid,
                        self.inaccessible,
                    )

                with self.assertRaises(TypeError):

                    TerrainGrid(
                        self.config,
                        self.valid,
                        inaccessible,
                    )

    def test_reject_string_and_object_masks(self):

        for dtype in (str, object):

            with self.subTest(dtype=dtype):

                valid = self.valid.astype(dtype)

                inaccessible = (
                    self.inaccessible.astype(dtype)
                )

                with self.assertRaises(TypeError):

                    TerrainGrid(
                        self.config,
                        valid,
                        self.inaccessible,
                    )

                with self.assertRaises(TypeError):

                    TerrainGrid(
                        self.config,
                        self.valid,
                        inaccessible,
                    )

    # ----------------------------------------
    # Existing accessibility rules
    # ----------------------------------------

    def test_all_four_mask_combinations(self):

        for valid, blocked, expected in (
            (True, False, True),
            (True, True, False),
            (False, False, False),
            (False, True, False),
        ):

            with self.subTest(
                valid=valid,
                blocked=blocked,
            ):

                self.valid[5, 5] = valid

                self.inaccessible[5, 5] = blocked

                grid = TerrainGrid(
                    self.config,
                    self.valid,
                    self.inaccessible,
                )

                self.assertIs(
                    grid.is_accessible(5, 5),
                    expected,
                )

    def test_xy_array_index_order(self):

        self.inaccessible[2, 7] = True

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertFalse(
            grid.is_accessible(7, 2)
        )

        self.assertTrue(
            grid.is_accessible(2, 7)
        )

    def test_grid_boundaries(self):

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        for x, y in (
            (0, 0),
            (10, 0),
            (0, 10),
            (10, 10),
        ):

            with self.subTest(x=x, y=y):

                self.assertTrue(
                    grid.is_inside(x, y)
                )

                self.assertTrue(
                    grid.is_accessible(x, y)
                )

        for x, y in (
            (-1, 0),
            (0, -1),
            (11, 0),
            (0, 11),
        ):

            with self.subTest(x=x, y=y):

                self.assertFalse(
                    grid.is_inside(x, y)
                )

                self.assertFalse(
                    grid.is_accessible(x, y)
                )

    def test_all_invalid_grid_is_allowed(self):

        self.valid[:] = False

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertFalse(
            grid.is_accessible(5, 5)
        )

    def test_all_inaccessible_grid_is_allowed(self):

        self.inaccessible[:] = True

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertFalse(
            grid.is_accessible(5, 5)
        )

    def test_can_move_destination_accessibility(self):

        self.inaccessible[5, 6] = True

        self.valid[6, 5] = False

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertTrue(
            grid.can_move((5, 5), (4, 5))
        )

        self.assertFalse(
            grid.can_move((5, 5), (6, 5))
        )

        self.assertFalse(
            grid.can_move((5, 5), (5, 6))
        )

        self.assertFalse(
            grid.can_move((5, 5), (11, 5))
        )

    def test_all_eight_adjacent_moves_allowed(self):

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):

                if dx == 0 and dy == 0:
                    continue

                with self.subTest(dx=dx, dy=dy):

                    self.assertTrue(
                        grid.can_move(
                            (5, 5),
                            (5 + dx, 5 + dy),
                        )
                    )

    def test_same_cell_allowed(self):

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertTrue(
            grid.can_move((5, 5), (5, 5))
        )

    def test_nonadjacent_axial_moves_rejected(self):

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        for destination in (
            (7, 5),
            (3, 5),
            (5, 7),
            (5, 3),
            (10, 5),
        ):

            with self.subTest(destination=destination):

                self.assertFalse(
                    grid.can_move(
                        (5, 5),
                        destination,
                    )
                )

    def test_nonadjacent_diagonal_moves_rejected(self):

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        for destination in (
            (7, 7),
            (3, 3),
            (7, 6),
            (6, 7),
            (3, 4),
        ):

            with self.subTest(destination=destination):

                self.assertFalse(
                    grid.can_move(
                        (5, 5),
                        destination,
                    )
                )

    def test_jump_over_blocked_cell_rejected(self):

        self.inaccessible[5, 6] = True

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertFalse(
            grid.can_move((5, 5), (7, 5))
        )

    def test_blocked_start_rejected(self):

        self.inaccessible[5, 5] = True

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertFalse(
            grid.can_move((5, 5), (6, 5))
        )

    def test_invalid_start_rejected(self):

        self.valid[5, 5] = False

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertFalse(
            grid.can_move((5, 5), (6, 5))
        )

    def test_outside_start_rejected(self):

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertFalse(
            grid.can_move((-1, 5), (0, 5))
        )

    def test_same_blocked_cell_rejected(self):

        self.inaccessible[5, 5] = True

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        self.assertFalse(
            grid.can_move((5, 5), (5, 5))
        )

    def test_diagonal_corner_policy_preserved(self):

        self.inaccessible[5, 6] = True
        self.inaccessible[6, 5] = True

        grid = TerrainGrid(
            self.config,
            self.valid,
            self.inaccessible,
        )

        # The diagonal destination is accessible.
        # No additional corner-cutting restriction.

        self.assertTrue(
            grid.can_move((5, 5), (6, 6))
        )


if __name__ == "__main__":
    unittest.main()
