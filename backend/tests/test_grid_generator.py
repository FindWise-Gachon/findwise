"""Unit tests for the common grid generator."""

import math
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

from app.map_module.grid_spec import GridSpec
from app.map_module.grid_generator import (
    build_grid_from_dem,
    build_grid_from_ipp,
    generate_grid,
    generate_ipp_grid,
)


class TestGridGenerator(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.root = Path(self.temp_dir.name)

    # --------------------------------------------------
    # Helper functions
    # --------------------------------------------------

    def create_dem(
        self,
        filename="test_dem.tif",
        crs="EPSG:5179",
        count=1,
        origin_x=949973,
        origin_y=1971177,
        pixel_size=10,
        rows=3,
        columns=4,
    ):
        """Create a small synthetic DEM for testing."""

        path = self.root / filename

        data = np.full(
            (count, rows, columns),
            100.0,
            dtype=np.float32,
        )

        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            height=rows,
            width=columns,
            count=count,
            dtype="float32",
            crs=crs,
            transform=from_origin(
                origin_x,
                origin_y,
                pixel_size,
                pixel_size,
            ),
        ) as dem:
            dem.write(data)

        return path

    def create_ipp_grid(self, **kwargs):
        """Create an IPP-centered grid with default settings."""

        options = {
            "ipp_lon": -119.59,
            "ipp_lat": 37.745,
            "grid_id": "yosemite-test",
            "target_crs": "EPSG:32611",
            "cell_size_m": 20000 / 3000,
            "rows": 3000,
            "columns": 3000,
        }

        options.update(kwargs)

        return build_grid_from_ipp(**options)

    # --------------------------------------------------
    # 1. DEM-based grid tests
    # --------------------------------------------------

    def test_dem_default_settings(self):
        dem = self.create_dem()

        grid = build_grid_from_dem(
            dem,
            "dem-test",
        )

        self.assertIsInstance(grid, GridSpec)
        self.assertEqual(grid.crs, "EPSG:5179")
        self.assertEqual(grid.cell_size_m, 10)

    def test_dem_boundary_alignment(self):
        dem = self.create_dem()

        grid = build_grid_from_dem(
            dem,
            "dem-test",
        )

        self.assertEqual(
            grid.extent,
            (949970, 1971140, 950020, 1971180),
        )

        self.assertEqual(grid.shape, (4, 5))
        self.assertEqual(grid.cell_count, 20)

    def test_dem_extent_is_covered(self):
        dem = self.create_dem()

        grid = build_grid_from_dem(
            dem,
            "dem-test",
        )

        with rasterio.open(dem) as source:
            bounds = source.bounds

        west, south, east, north = grid.extent

        self.assertLessEqual(west, bounds.left)
        self.assertLessEqual(south, bounds.bottom)
        self.assertGreaterEqual(east, bounds.right)
        self.assertGreaterEqual(north, bounds.top)

    def test_dem_already_aligned(self):
        dem = self.create_dem(
            origin_x=949970,
            origin_y=1971180,
        )

        grid = build_grid_from_dem(
            dem,
            "aligned-test",
        )

        self.assertEqual(grid.shape, (3, 4))
        self.assertEqual(grid.cell_count, 12)

    def test_dem_custom_cell_size(self):
        dem = self.create_dem()

        grid = build_grid_from_dem(
            dem,
            "custom-test",
            cell_size_m=5,
        )

        self.assertEqual(grid.cell_size_m, 5)
        self.assertEqual(grid.shape, (7, 9))
        self.assertEqual(grid.cell_count, 63)

    def test_dem_yosemite_crs(self):
        dem = self.create_dem(
            crs="EPSG:32611",
            origin_x=270000,
            origin_y=4180000,
        )

        grid = build_grid_from_dem(
            dem,
            "yosemite-dem-test",
            target_crs="EPSG:32611",
        )

        self.assertEqual(grid.crs, "EPSG:32611")
        self.assertEqual(grid.shape, (3, 4))

    def test_dem_reprojection(self):
        dem = self.create_dem(
            crs="EPSG:4326",
            origin_x=-119.60,
            origin_y=37.75,
            pixel_size=0.001,
        )

        grid = build_grid_from_dem(
            dem,
            "reprojection-test",
            target_crs="EPSG:32611",
            cell_size_m=10,
        )

        self.assertEqual(grid.crs, "EPSG:32611")
        self.assertGreater(grid.rows, 0)
        self.assertGreater(grid.columns, 0)

        x, y = grid.to_projected(
            -119.598,
            37.7485,
        )

        self.assertIsNotNone(
            grid.projected_to_cell(x, y)
        )

    def test_dem_missing_crs(self):
        dem = self.create_dem(crs=None)

        with self.assertRaises(ValueError):
            build_grid_from_dem(
                dem,
                "invalid-test",
            )

    def test_dem_multiple_bands(self):
        dem = self.create_dem(count=2)

        with self.assertRaises(ValueError):
            build_grid_from_dem(
                dem,
                "invalid-test",
            )

    def test_dem_invalid_cell_size(self):
        dem = self.create_dem()

        for value in (0, -10, math.nan, math.inf):
            with self.subTest(cell_size=value):
                with self.assertRaises(ValueError):
                    build_grid_from_dem(
                        dem,
                        "invalid-test",
                        cell_size_m=value,
                    )

    def test_dem_geographic_target_crs(self):
        dem = self.create_dem()

        with self.assertRaises(ValueError):
            build_grid_from_dem(
                dem,
                "invalid-test",
                target_crs="EPSG:4326",
            )

    # --------------------------------------------------
    # 2. IPP-based grid tests
    # --------------------------------------------------

    def test_ipp_paper_grid(self):
        grid = self.create_ipp_grid()

        self.assertEqual(grid.shape, (3000, 3000))
        self.assertEqual(grid.cell_count, 9000000)

        self.assertAlmostEqual(grid.width_m, 20000)
        self.assertAlmostEqual(grid.height_m, 20000)

    def test_ipp_evaluation_grid(self):
        grid = self.create_ipp_grid(
            cell_size_m=10,
            rows=2000,
            columns=2000,
        )

        self.assertEqual(grid.shape, (2000, 2000))
        self.assertEqual(grid.cell_count, 4000000)

        self.assertAlmostEqual(grid.width_m, 20000)
        self.assertAlmostEqual(grid.height_m, 20000)

    def test_ipp_geometric_center(self):
        grid = self.create_ipp_grid()

        ipp_x, ipp_y = grid.to_projected(
            -119.59,
            37.745,
        )

        center_x = grid.origin_x + grid.width_m / 2
        center_y = grid.origin_y - grid.height_m / 2

        self.assertAlmostEqual(
            ipp_x,
            center_x,
            places=7,
        )

        self.assertAlmostEqual(
            ipp_y,
            center_y,
            places=7,
        )

    def test_ipp_same_extent_different_resolution(self):
        paper_grid = self.create_ipp_grid()

        eval_grid = self.create_ipp_grid(
            cell_size_m=10,
            rows=2000,
            columns=2000,
        )

        for actual, expected in zip(
            paper_grid.extent,
            eval_grid.extent,
        ):
            self.assertAlmostEqual(
                actual,
                expected,
                places=7,
            )

    def test_ipp_rectangular_grid(self):
        grid = self.create_ipp_grid(
            cell_size_m=10,
            rows=1000,
            columns=2000,
        )

        self.assertEqual(grid.shape, (1000, 2000))
        self.assertEqual(grid.width_m, 20000)
        self.assertEqual(grid.height_m, 10000)

    def test_ipp_odd_grid_center_cell(self):
        grid = self.create_ipp_grid(
            cell_size_m=10,
            rows=101,
            columns=101,
        )

        self.assertEqual(
            grid.lonlat_to_cell(-119.59, 37.745),
            (50, 50),
        )

    def test_ipp_korean_crs(self):
        grid = self.create_ipp_grid(
            ipp_lon=126.985,
            ipp_lat=37.658,
            target_crs="EPSG:5179",
            cell_size_m=10,
            rows=1000,
            columns=1000,
        )

        self.assertEqual(grid.crs, "EPSG:5179")
        self.assertEqual(grid.shape, (1000, 1000))
        self.assertEqual(grid.cell_count, 1000000)

        self.assertIsNotNone(
            grid.lonlat_to_cell(126.985, 37.658)
        )

    def test_ipp_invalid_longitude(self):
        for value in (-181, 181, math.nan, math.inf):
            with self.subTest(longitude=value):
                with self.assertRaises(ValueError):
                    self.create_ipp_grid(
                        ipp_lon=value,
                    )

    def test_ipp_invalid_latitude(self):
        for value in (-91, 91, math.nan, math.inf):
            with self.subTest(latitude=value):
                with self.assertRaises(ValueError):
                    self.create_ipp_grid(
                        ipp_lat=value,
                    )

    def test_ipp_invalid_cell_size(self):
        for value in (0, -10, math.nan, math.inf):
            with self.subTest(cell_size=value):
                with self.assertRaises(ValueError):
                    self.create_ipp_grid(
                        cell_size_m=value,
                    )

    def test_ipp_invalid_rows(self):
        for value in (0, -1, 10.5, True):
            with self.subTest(rows=value):
                with self.assertRaises(ValueError):
                    self.create_ipp_grid(
                        rows=value,
                    )

    def test_ipp_invalid_columns(self):
        for value in (0, -1, 10.5, True):
            with self.subTest(columns=value):
                with self.assertRaises(ValueError):
                    self.create_ipp_grid(
                        columns=value,
                    )

    def test_ipp_geographic_crs(self):
        with self.assertRaises(ValueError):
            self.create_ipp_grid(
                target_crs="EPSG:4326",
            )

    def test_ipp_non_meter_crs(self):
        with self.assertRaises(ValueError):
            self.create_ipp_grid(
                target_crs="EPSG:2263",
                ipp_lon=-74.0,
                ipp_lat=40.7,
            )

    # --------------------------------------------------
    # 3. File output and compatibility tests
    # --------------------------------------------------

    def test_generate_grid_legacy_interface(self):
        dem = self.create_dem()
        output = self.root / "grid.json"

        grid = generate_grid(
            dem,
            output,
            "legacy-test",
        )

        self.assertTrue(output.is_file())

        loaded = GridSpec.load(output)

        self.assertEqual(grid, loaded)
        self.assertEqual(loaded.crs, "EPSG:5179")
        self.assertEqual(loaded.cell_size_m, 10)

    def test_generate_ipp_grid_save_and_load(self):
        output = self.root / "ipp-grid.json"

        grid = generate_ipp_grid(
            ipp_lon=-119.59,
            ipp_lat=37.745,
            output_path=output,
            grid_id="ipp-test",
            target_crs="EPSG:32611",
            cell_size_m=10,
            rows=2000,
            columns=2000,
        )

        self.assertTrue(output.is_file())
        self.assertEqual(grid, GridSpec.load(output))

    def test_generate_grid_prevent_overwrite(self):
        dem = self.create_dem()
        output = self.root / "grid.json"

        generate_grid(
            dem,
            output,
            "first-grid",
        )

        with self.assertRaises(FileExistsError):
            generate_grid(
                dem,
                output,
                "second-grid",
            )

        self.assertEqual(
            GridSpec.load(output).grid_id,
            "first-grid",
        )

    def test_generate_ipp_grid_prevent_overwrite(self):
        output = self.root / "ipp-grid.json"

        options = {
            "ipp_lon": -119.59,
            "ipp_lat": 37.745,
            "output_path": output,
            "grid_id": "ipp-test",
            "target_crs": "EPSG:32611",
            "cell_size_m": 10,
            "rows": 2000,
            "columns": 2000,
        }

        generate_ipp_grid(**options)

        with self.assertRaises(FileExistsError):
            generate_ipp_grid(**options)

    def test_ipp_even_paper_grid_center_cell(self):
        grid = self.create_ipp_grid()

        self.assertEqual(
            grid.lonlat_to_cell(-119.59, 37.745),
            (1500, 1500),
        )

    def test_ipp_even_grid_cli_precision(self):
        grid = self.create_ipp_grid(
            cell_size_m=6.66666666666667,
        )

        self.assertEqual(
            grid.lonlat_to_cell(-119.59, 37.745),
            (1500, 1500),
        )

    def test_ipp_even_evaluation_grid_center_cell(self):
        grid = self.create_ipp_grid(
            cell_size_m=10,
            rows=2000,
            columns=2000,
        )

        self.assertEqual(
            grid.lonlat_to_cell(-119.59, 37.745),
            (1000, 1000),
        )

    def test_ipp_center_cell_after_save_and_load(self):
        grid = self.create_ipp_grid(
            cell_size_m=6.66666666666667,
        )

        output = self.root / "paper-grid.json"

        grid.save(output)
        loaded = GridSpec.load(output)

        self.assertEqual(
            loaded.lonlat_to_cell(-119.59, 37.745),
            (1500, 1500),
        )


if __name__ == "__main__":
    unittest.main()
