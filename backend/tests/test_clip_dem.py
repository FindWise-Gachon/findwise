import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio

from rasterio.transform import from_origin
from rasterio.warp import transform

from app.map_module.grid_spec import GridSpec

from app.map_module.clip_dem import (
    clip_dem,
    clip_dem_bounds,
    clip_dem_to_grid,
)


class ClipDemTest(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.directory = Path(self.temp.name)

        self.dem = self.directory / "source.tif"
        self.output = self.directory / "clipped.tif"

        self.values = np.arange(
            400,
            dtype=np.float32,
        ).reshape(20, 20)

        self.values[8, 8] = -9999

        with rasterio.open(
            self.dem,
            "w",
            driver="GTiff",
            width=20,
            height=20,
            count=1,
            dtype="float32",
            crs="EPSG:32611",
            transform=from_origin(
                500000,
                4200000,
                10,
                10,
            ),
            nodata=-9999,
        ) as dst:

            dst.write(self.values, 1)

        self.grid = GridSpec(
            grid_id="clip-test-grid",
            crs="EPSG:32611",
            origin_x=500050,
            origin_y=4199950,
            cell_size_m=10,
            rows=10,
            columns=10,
        )

    def test_clip_to_grid(self):

        result = clip_dem_to_grid(
            self.dem,
            self.output,
            self.grid,
            padding_pixels=0,
        )

        self.assertEqual(result, self.output)

        with rasterio.open(result) as src:

            self.assertEqual(src.shape, (10, 10))

            np.testing.assert_array_equal(
                src.read(1),
                self.values[5:15, 5:15],
            )

    def test_preserves_source_crs(self):

        clip_dem_to_grid(
            self.dem,
            self.output,
            self.grid,
        )

        with rasterio.open(self.output) as src:

            self.assertEqual(
                src.crs.to_epsg(),
                32611,
            )

    def test_preserves_source_resolution(self):

        clip_dem_to_grid(
            self.dem,
            self.output,
            self.grid,
        )

        with rasterio.open(self.output) as src:

            self.assertEqual(
                src.res,
                (10.0, 10.0),
            )

    def test_preserves_transform(self):

        clip_dem_to_grid(
            self.dem,
            self.output,
            self.grid,
            padding_pixels=0,
        )

        with rasterio.open(self.output) as src:

            self.assertEqual(
                src.transform,
                self.grid.transform,
            )

    def test_preserves_nodata(self):

        clip_dem_to_grid(
            self.dem,
            self.output,
            self.grid,
            padding_pixels=0,
        )

        with rasterio.open(self.output) as src:

            self.assertEqual(src.nodata, -9999)

            self.assertEqual(
                src.read(1)[3, 3],
                -9999,
            )

            self.assertEqual(
                src.read_masks(1)[3, 3],
                0,
            )

    def test_halo_expands_clip(self):

        clip_dem_to_grid(
            self.dem,
            self.output,
            self.grid,
            halo_cells=1,
            padding_pixels=0,
        )

        with rasterio.open(self.output) as src:

            self.assertEqual(src.shape, (12, 12))

            np.testing.assert_array_equal(
                src.read(1),
                self.values[4:16, 4:16],
            )

    def test_buffer_expands_clip(self):

        clip_dem_to_grid(
            self.dem,
            self.output,
            self.grid,
            buffer_m=20,
            padding_pixels=0,
        )

        with rasterio.open(self.output) as src:

            self.assertEqual(src.shape, (14, 14))

    def test_pixel_padding_expands_clip(self):

        clip_dem_to_grid(
            self.dem,
            self.output,
            self.grid,
            padding_pixels=2,
        )

        with rasterio.open(self.output) as src:

            self.assertEqual(src.shape, (14, 14))

    def test_combined_margins(self):

        clip_dem_to_grid(
            self.dem,
            self.output,
            self.grid,
            halo_cells=1,
            buffer_m=20,
            padding_pixels=1,
        )

        with rasterio.open(self.output) as src:

            self.assertEqual(src.shape, (18, 18))

    def test_grid_remains_unchanged(self):

        original_extent = self.grid.extent

        clip_dem_to_grid(
            self.dem,
            self.output,
            self.grid,
            halo_cells=1,
        )

        self.assertEqual(
            self.grid.extent,
            original_extent,
        )

        self.assertEqual(
            self.grid.shape,
            (10, 10),
        )

    def test_grid_dictionary_input(self):

        clip_dem_to_grid(
            self.dem,
            self.output,
            self.grid.to_dict(),
            padding_pixels=0,
        )

        with rasterio.open(self.output) as src:

            self.assertEqual(src.shape, (10, 10))

    def test_center_based_clip(self):

        lon, lat = transform(
            "EPSG:32611",
            "EPSG:4326",
            [500100],
            [4199900],
        )

        clip_dem(
            self.dem,
            self.output,
            lon[0],
            lat[0],
            0.1,
            target_crs="EPSG:32611",
        )

        with rasterio.open(self.output) as src:

            # Coordinate round-trip may add edge pixels.
            self.assertGreaterEqual(src.height, 10)
            self.assertGreaterEqual(src.width, 10)

            self.assertLessEqual(src.height, 12)
            self.assertLessEqual(src.width, 12)

    def test_outside_dem_rejected(self):

        with self.assertRaisesRegex(
            ValueError,
            "does not overlap",
        ):

            clip_dem_bounds(
                self.dem,
                self.output,
                (
                    600000,
                    4300000,
                    600100,
                    4300100,
                ),
                "EPSG:32611",
            )

    def test_partial_overlap_rejected(self):

        with self.assertRaisesRegex(
            ValueError,
            "extends outside",
        ):

            clip_dem_bounds(
                self.dem,
                self.output,
                (
                    499990,
                    4199900,
                    500100,
                    4200000,
                ),
                "EPSG:32611",
            )

    def test_invalid_halo_rejected(self):

        for value in (-1, 2, 0.5, True):

            with self.subTest(halo_cells=value):

                with self.assertRaisesRegex(
                    ValueError,
                    "halo_cells",
                ):

                    clip_dem_to_grid(
                        self.dem,
                        self.output,
                        self.grid,
                        halo_cells=value,
                    )

    def test_invalid_buffer_rejected(self):

        for value in (-1, float("nan"), float("inf")):

            with self.subTest(buffer_m=value):

                with self.assertRaisesRegex(
                    ValueError,
                    "buffer_m",
                ):

                    clip_dem_to_grid(
                        self.dem,
                        self.output,
                        self.grid,
                        buffer_m=value,
                    )

    def test_invalid_padding_rejected(self):

        for value in (-1, 0.5, True):

            with self.subTest(padding_pixels=value):

                with self.assertRaisesRegex(
                    ValueError,
                    "padding_pixels",
                ):

                    clip_dem_to_grid(
                        self.dem,
                        self.output,
                        self.grid,
                        padding_pixels=value,
                    )

    def test_geographic_target_crs_rejected(self):

        with self.assertRaisesRegex(
            ValueError,
            "must be projected",
        ):

            clip_dem(
                self.dem,
                self.output,
                -117,
                37,
                0.1,
                target_crs="EPSG:4326",
            )

    def test_missing_input_rejected(self):

        with self.assertRaises(FileNotFoundError):

            clip_dem_to_grid(
                self.directory / "missing.tif",
                self.output,
                self.grid,
            )

    def test_existing_output_not_overwritten(self):

        self.output.write_bytes(b"existing data")

        with self.assertRaises(FileExistsError):

            clip_dem_to_grid(
                self.dem,
                self.output,
                self.grid,
            )

        self.assertEqual(
            self.output.read_bytes(),
            b"existing data",
        )


if __name__ == "__main__":
    unittest.main()
