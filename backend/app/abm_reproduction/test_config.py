"""Input validation tests for ABMConfig."""

import unittest

from dataclasses import FrozenInstanceError

import numpy as np

from .config import ABMConfig


class ABMConfigTests(unittest.TestCase):

    # ----------------------------------------
    # Valid configurations
    # ----------------------------------------

    def test_default_paper_config(self):

        config = ABMConfig()

        self.assertEqual(
            config.map_size_m,
            20000.0,
        )

        self.assertEqual(
            config.grid_shape,
            (3000, 3000),
        )

        self.assertAlmostEqual(
            config.cell_size_m,
            20000.0 / 3000,
        )

    def test_eval_10m_config(self):

        config = ABMConfig(
            map_size_m=20000.0,
            grid_rows=2000,
            grid_cols=2000,
        )

        self.assertEqual(
            config.grid_shape,
            (2000, 2000),
        )

        self.assertEqual(
            config.cell_size_m,
            10.0,
        )

    def test_small_synthetic_config(self):

        config = ABMConfig(
            map_size_m=110.0,
            grid_rows=11,
            grid_cols=11,
        )

        self.assertEqual(
            config.grid_shape,
            (11, 11),
        )

        self.assertEqual(
            config.cell_size_m,
            10.0,
        )

    def test_integer_map_size(self):

        config = ABMConfig(
            map_size_m=20000,
        )

        self.assertAlmostEqual(
            config.cell_size_m,
            20000 / 3000,
        )

    def test_numpy_numeric_types(self):

        config = ABMConfig(
            map_size_m=np.float64(20000.0),
            grid_rows=np.int64(2000),
            grid_cols=np.int64(2000),
        )

        self.assertEqual(
            config.grid_shape,
            (2000, 2000),
        )

        self.assertEqual(
            config.cell_size_m,
            10.0,
        )

    def test_config_remains_frozen(self):

        config = ABMConfig()

        with self.assertRaises(FrozenInstanceError):

            config.grid_rows = 2000

    # ----------------------------------------
    # Invalid physical map size
    # ----------------------------------------

    def test_reject_zero_map_size(self):

        with self.assertRaises(ValueError):

            ABMConfig(map_size_m=0)

    def test_reject_negative_map_size(self):

        with self.assertRaises(ValueError):

            ABMConfig(map_size_m=-20000)

    def test_reject_nan_map_size(self):

        with self.assertRaises(ValueError):

            ABMConfig(map_size_m=np.nan)

    def test_reject_infinite_map_size(self):

        for value in (np.inf, -np.inf):

            with self.subTest(value=value):

                with self.assertRaises(ValueError):

                    ABMConfig(map_size_m=value)

    def test_reject_non_numeric_map_size(self):

        for value in ("20000", None, 1 + 2j):

            with self.subTest(value=value):

                with self.assertRaises(TypeError):

                    ABMConfig(map_size_m=value)

    def test_reject_boolean_map_size(self):

        for value in (True, False, np.bool_(True)):

            with self.subTest(value=value):

                with self.assertRaises(TypeError):

                    ABMConfig(map_size_m=value)

    # ----------------------------------------
    # Invalid grid dimensions
    # ----------------------------------------

    def test_reject_zero_grid_rows(self):

        with self.assertRaises(ValueError):

            ABMConfig(grid_rows=0)

    def test_reject_zero_grid_cols(self):

        with self.assertRaises(ValueError):

            ABMConfig(grid_cols=0)

    def test_reject_negative_dimensions(self):

        for field in ("grid_rows", "grid_cols"):

            with self.subTest(field=field):

                with self.assertRaises(ValueError):

                    ABMConfig(**{field: -1})

    def test_reject_float_dimensions(self):

        for field in ("grid_rows", "grid_cols"):

            for value in (2000.0, 2000.5):

                with self.subTest(
                    field=field,
                    value=value,
                ):

                    with self.assertRaises(TypeError):

                        ABMConfig(**{field: value})

    def test_reject_boolean_dimensions(self):

        for field in ("grid_rows", "grid_cols"):

            for value in (
                True,
                False,
                np.bool_(True),
            ):

                with self.subTest(
                    field=field,
                    value=value,
                ):

                    with self.assertRaises(TypeError):

                        ABMConfig(**{field: value})

    def test_reject_non_numeric_dimensions(self):

        for field in ("grid_rows", "grid_cols"):

            for value in ("2000", None):

                with self.subTest(
                    field=field,
                    value=value,
                ):

                    with self.assertRaises(TypeError):

                        ABMConfig(**{field: value})

    def test_reject_non_square_grid(self):

        for rows, cols in (
            (2000, 3000),
            (3000, 2000),
        ):

            with self.subTest(rows=rows, cols=cols):

                with self.assertRaises(ValueError):

                    ABMConfig(
                        grid_rows=rows,
                        grid_cols=cols,
                    )

    def test_reject_underflowed_cell_size(self):

        # Smallest positive subnormal float.
        tiny = float.fromhex(
            "0x0.0000000000001p-1022"
        )

        with self.assertRaises(ValueError):

            ABMConfig(
                map_size_m=tiny,
                grid_rows=3000,
                grid_cols=3000,
            )


if __name__ == "__main__":
    unittest.main()
