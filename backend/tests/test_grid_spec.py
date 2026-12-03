"""Unit tests for the common spatial grid specification."""

import math
import tempfile
import unittest
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

from rasterio.transform import Affine

from app.map_module.grid_spec import GridSpec


class TestGridSpec(unittest.TestCase):

    def setUp(self):
        """Create a small grid for independent unit tests."""
        self.grid = GridSpec(
            grid_id="test-grid",
            crs="EPSG:5179",
            origin_x=950000,
            origin_y=1970000,
            cell_size_m=10,
            rows=4,
            columns=5,
        )

    # 1. Grid geometry

    def test_grid_shape(self):
        self.assertEqual(self.grid.shape, (4, 5))

    def test_cell_count(self):
        self.assertEqual(self.grid.cell_count, 20)

    def test_grid_dimensions(self):
        self.assertEqual(self.grid.width_m, 50)
        self.assertEqual(self.grid.height_m, 40)

    def test_grid_extent(self):
        self.assertEqual(
            self.grid.extent,
            (950000, 1969960, 950050, 1970000),
        )

    def test_affine_transform(self):
        expected = Affine(
            10, 0, 950000,
            0, -10, 1970000,
        )

        self.assertEqual(self.grid.transform, expected)

    def test_paper_grid(self):
        grid = GridSpec(
            grid_id="paper-test",
            crs="EPSG:32611",
            origin_x=260000,
            origin_y=4190000,
            cell_size_m=20000 / 3000,
            rows=3000,
            columns=3000,
        )

        self.assertEqual(grid.shape, (3000, 3000))
        self.assertEqual(grid.cell_count, 9000000)
        self.assertAlmostEqual(grid.width_m, 20000)
        self.assertAlmostEqual(grid.height_m, 20000)

    def test_immutable_grid(self):
        with self.assertRaises(FrozenInstanceError):
            self.grid.rows = 100

    # 2. Input validation

    def test_empty_grid_id(self):
        with self.assertRaises(ValueError):
            replace(self.grid, grid_id="")

    def test_geographic_crs(self):
        with self.assertRaises(ValueError):
            replace(self.grid, crs="EPSG:4326")

    def test_non_meter_crs(self):
        with self.assertRaises(ValueError):
            replace(self.grid, crs="EPSG:2263")

    def test_invalid_cell_size(self):
        for value in (0, -10, math.nan, math.inf):
            with self.subTest(cell_size=value):
                with self.assertRaises(ValueError):
                    replace(self.grid, cell_size_m=value)

    def test_invalid_rows(self):
        for value in (0, -1, 2.5, True):
            with self.subTest(rows=value):
                with self.assertRaises(ValueError):
                    replace(self.grid, rows=value)

    def test_invalid_columns(self):
        for value in (0, -1, 2.5, True):
            with self.subTest(columns=value):
                with self.assertRaises(ValueError):
                    replace(self.grid, columns=value)

    def test_invalid_origin(self):
        with self.assertRaises(ValueError):
            replace(self.grid, origin_x=math.nan)

        with self.assertRaises(ValueError):
            replace(self.grid, origin_y=math.inf)

    # 3. Cell and coordinate conversion

    def test_cell_center(self):
        self.assertEqual(
            self.grid.cell_center(0, 0),
            (950005.0, 1969995.0),
        )

        self.assertEqual(
            self.grid.cell_center(3, 4),
            (950045.0, 1969965.0),
        )

    def test_projected_to_cell(self):
        self.assertEqual(
            self.grid.projected_to_cell(950025, 1969985),
            (1, 2),
        )

    def test_cell_round_trip(self):
        for row in range(self.grid.rows):
            for column in range(self.grid.columns):
                with self.subTest(row=row, column=column):
                    x, y = self.grid.cell_center(row, column)

                    self.assertEqual(
                        self.grid.projected_to_cell(x, y),
                        (row, column),
                    )

    def test_lonlat_round_trip(self):
        x, y = self.grid.cell_center(1, 2)

        lon, lat = self.grid.to_lonlat(x, y)
        converted_x, converted_y = self.grid.to_projected(
            lon, lat
        )

        self.assertAlmostEqual(x, converted_x, places=5)
        self.assertAlmostEqual(y, converted_y, places=5)

        self.assertEqual(
            self.grid.lonlat_to_cell(lon, lat),
            (1, 2),
        )

    def test_yosemite_lonlat_round_trip(self):
        grid = GridSpec(
            grid_id="yosemite-test",
            crs="EPSG:32611",
            origin_x=260000,
            origin_y=4190000,
            cell_size_m=10,
            rows=4,
            columns=5,
        )

        x, y = grid.cell_center(1, 2)
        lon, lat = grid.to_lonlat(x, y)

        self.assertEqual(
            grid.lonlat_to_cell(lon, lat),
            (1, 2),
        )

    def test_invalid_cell_indices(self):
        for row, column in (
            (-1, 0),
            (0, -1),
            (4, 0),
            (0, 5),
            (1.5, 2),
        ):
            with self.subTest(row=row, column=column):
                with self.assertRaises(ValueError):
                    self.grid.cell_center(row, column)

    # 4. Grid boundary handling

    def test_north_west_boundary(self):
        self.assertEqual(
            self.grid.projected_to_cell(950000, 1970000),
            (0, 0),
        )

    def test_east_boundary(self):
        self.assertIsNone(
            self.grid.projected_to_cell(950050, 1969980)
        )

    def test_south_boundary(self):
        self.assertIsNone(
            self.grid.projected_to_cell(950025, 1969960)
        )

    def test_internal_boundary(self):
        self.assertEqual(
            self.grid.projected_to_cell(950010, 1969990),
            (1, 1),
        )

    def test_outside_grid(self):
        points = (
            (949999, 1969980),
            (950051, 1969980),
            (950025, 1970001),
            (950025, 1969959),
        )

        for x, y in points:
            with self.subTest(x=x, y=y):
                self.assertIsNone(
                    self.grid.projected_to_cell(x, y)
                )

    def test_non_finite_coordinates(self):
        self.assertIsNone(
            self.grid.projected_to_cell(math.nan, 1970000)
        )

        self.assertIsNone(
            self.grid.projected_to_cell(950000, math.inf)
        )

    # 5. Grid serialization

    def test_to_dict(self):
        data = self.grid.to_dict()

        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["grid_id"], "test-grid")
        self.assertEqual(data["crs"], "EPSG:5179")
        self.assertEqual(data["cell_count"], 20)

        self.assertEqual(
            data["origin_north_west"],
            [950000, 1970000],
        )

        self.assertEqual(
            data["geo_transform"],
            [950000, 10, 0, 1970000, 0, -10],
        )

    def test_dictionary_round_trip(self):
        data = self.grid.to_dict()
        restored = GridSpec.from_dict(data)

        self.assertEqual(restored, self.grid)

    def test_unsupported_schema_version(self):
        data = self.grid.to_dict()
        data["schema_version"] = 999

        with self.assertRaises(ValueError):
            GridSpec.from_dict(data)

    def test_inconsistent_cell_count(self):
        data = self.grid.to_dict()
        data["cell_count"] = 999

        with self.assertRaises(ValueError):
            GridSpec.from_dict(data)

    def test_inconsistent_extent(self):
        data = self.grid.to_dict()
        data["projected_extent"][0] += 10

        with self.assertRaises(ValueError):
            GridSpec.from_dict(data)

    def test_inconsistent_transform(self):
        data = self.grid.to_dict()
        data["geo_transform"][1] = 20

        with self.assertRaises(ValueError):
            GridSpec.from_dict(data)

    # 6. JSON file handling

    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "grid.json"

            self.grid.save(path)

            self.assertTrue(path.exists())

            restored = GridSpec.load(path)

            self.assertEqual(restored, self.grid)

    def test_prevent_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "grid.json"

            self.grid.save(path)
            original = path.read_bytes()

            with self.assertRaises(FileExistsError):
                self.grid.save(path)

            self.assertEqual(path.read_bytes(), original)

    def test_internal_boundary_floating_point(self):
        grid = GridSpec(
            "precision-test",
            "EPSG:32611",
            0,
            100,
            10,
            10,
            10,
        )

        self.assertEqual(
            grid.projected_to_cell(
                50 - 1e-10,
                50 + 1e-10,
            ),
            (5, 5),
        )

    def test_near_boundary_without_snapping(self):
        grid = GridSpec(
            "precision-test",
            "EPSG:32611",
            0,
            100,
            10,
            10,
            10,
        )

        self.assertEqual(
            grid.projected_to_cell(
                50 - 0.001,
                50 + 0.001,
            ),
            (4, 4),
        )

    def test_near_outer_boundary_inside(self):
        grid = GridSpec(
            "precision-test",
            "EPSG:32611",
            0,
            100,
            10,
            10,
            10,
        )

        self.assertEqual(
            grid.projected_to_cell(
                100 - 1e-10,
                1e-10,
            ),
            (9, 9),
        )

    def test_near_outer_boundary_outside(self):
        grid = GridSpec(
            "precision-test",
            "EPSG:32611",
            0,
            100,
            10,
            10,
            10,
        )

        self.assertIsNone(
            grid.projected_to_cell(
                100 + 1e-10,
                50,
            )
        )

        self.assertIsNone(
            grid.projected_to_cell(
                50,
                -1e-10,
            )
        )


if __name__ == "__main__":
    unittest.main()
