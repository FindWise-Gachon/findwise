import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio

from rasterio.transform import from_origin
from app.terrain import align_terrain
from app.map_module.grid_spec import GridSpec

class AlignTerrainTest(unittest.TestCase):
    def test_resamples_plane_and_preserves_missing_terrain(self):
        source_transform = from_origin(500000, 100, 5, 5)
        grid = {
            "schema_version": 1, "crs": "EPSG:32611", "rows": 8, "columns": 9,
            "origin_north_west": [499990, 110], "cell_size_m": 10,
            "geo_transform": [499990, 10, 0, 110, 0, -10], "cell_count": 72,
        }
        grid = GridSpec(
            grid_id="terrain-test-grid",
            crs=grid["crs"],
            origin_x=grid["origin_north_west"][0],
            origin_y=grid["origin_north_west"][1],
            cell_size_m=grid["cell_size_m"],
            rows=grid["rows"],
            columns=grid["columns"],
        ).to_dict()
        values = np.tile(np.arange(16, dtype=np.float32) * 5, (16, 1))
        values[6:12, 6:12] = -9999
        with tempfile.TemporaryDirectory() as directory:
            dem = Path(directory) / "plane.tif"
            with rasterio.open(
                dem, "w", driver="GTiff", width=16, height=16, count=1,
                dtype="float32", crs=grid["crs"], transform=source_transform, nodata=-9999,
            ) as dataset:
                dataset.write(values, 1)

            elevation, slope, valid, source = align_terrain(dem, grid)
            self.assertEqual(elevation.shape, (8, 9))
            self.assertEqual(source["pixel_size"], [5, 5])
            self.assertTrue(np.isnan(elevation[0]).all())
            self.assertTrue(np.isnan(elevation[:, 0]).all())
            self.assertAlmostEqual(elevation[2, 3], 22.5)
            self.assertAlmostEqual(slope[2, 3], 45.0, delta=0.001)
            self.assertTrue(np.isnan(elevation[5, 5]))
            self.assertFalse(valid[5, 5])
            self.assertFalse(valid[5, 6])
            np.testing.assert_array_equal(valid, np.isfinite(slope))

            with self.assertRaisesRegex(ValueError, "Inconsistent cell count"):
                align_terrain(dem, {**grid, "cell_count": 1})

    def create_halo_grid(self):
        return GridSpec(
            grid_id="halo-test-grid",
            crs="EPSG:32611",
            origin_x=500020,
            origin_y=80,
            cell_size_m=10,
            rows=6,
            columns=6,
        )

    def create_halo_dem(
        self,
        directory,
        *,
        size=10,
        origin_x=500000,
        origin_y=100,
        missing_cells=(),
    ):
        dem = Path(directory) / "halo-plane.tif"

        values = np.tile(
            np.arange(size, dtype=np.float32) * 10,
            (size, 1),
        )

        for row, column in missing_cells:
            values[row, column] = -9999

        with rasterio.open(
            dem,
            "w",
            driver="GTiff",
            width=size,
            height=size,
            count=1,
            dtype="float32",
            crs="EPSG:32611",
            transform=from_origin(
                origin_x,
                origin_y,
                10,
                10,
            ),
            nodata=-9999,
        ) as dataset:
            dataset.write(values, 1)

        return dem
    
    def test_halo_default_matches_zero(self):
        grid = self.create_halo_grid()

        with tempfile.TemporaryDirectory() as directory:
            dem = self.create_halo_dem(directory)

            a = align_terrain(dem, grid)
            b = align_terrain(dem, grid, halo_cells=0)

            for index in range(3):
                np.testing.assert_array_equal(
                    a[index], b[index]
                )

    def test_without_halo_boundary_is_invalid(self):
        grid = self.create_halo_grid()

        with tempfile.TemporaryDirectory() as directory:
            dem = self.create_halo_dem(directory)

            elevation, slope, valid, _ = align_terrain(
                dem, grid, halo_cells=0
            )

            self.assertEqual(elevation.shape, (6, 6))
            self.assertEqual(int(valid.sum()), 16)

            self.assertFalse(valid[0, :].any())
            self.assertFalse(valid[-1, :].any())
            self.assertFalse(valid[:, 0].any())
            self.assertFalse(valid[:, -1].any())

    def test_halo_recovers_boundary_slopes(self):
        grid = self.create_halo_grid()

        with tempfile.TemporaryDirectory() as directory:
            dem = self.create_halo_dem(directory)

            elevation, slope, valid, _ = align_terrain(
                dem, grid, halo_cells=1
            )

            self.assertEqual(int(valid.sum()), 36)
            self.assertTrue(valid.all())

            np.testing.assert_allclose(
                slope,
                45.0,
                atol=0.001,
                rtol=0,
            )
    
    def test_halo_preserves_output_shape(self):
        grid = self.create_halo_grid()

        with tempfile.TemporaryDirectory() as directory:
            dem = self.create_halo_dem(directory)

            elevation, slope, valid, _ = align_terrain(
                dem, grid, halo_cells=1
            )

            self.assertEqual(elevation.shape, grid.shape)
            self.assertEqual(slope.shape, grid.shape)
            self.assertEqual(valid.shape, grid.shape)

    def test_halo_preserves_elevation_alignment(self):
        grid = self.create_halo_grid()

        with tempfile.TemporaryDirectory() as directory:
            dem = self.create_halo_dem(directory)

            a = align_terrain(dem, grid, halo_cells=0)
            b = align_terrain(dem, grid, halo_cells=1)

            np.testing.assert_array_equal(a[0], b[0])

            self.assertAlmostEqual(b[0][0, 0], 20.0)
            self.assertAlmostEqual(b[0][-1, -1], 70.0)

    def test_halo_preserves_interior_slopes(self):
        grid = self.create_halo_grid()

        with tempfile.TemporaryDirectory() as directory:
            dem = self.create_halo_dem(directory)

            a = align_terrain(dem, grid, halo_cells=0)
            b = align_terrain(dem, grid, halo_cells=1)

            np.testing.assert_array_equal(
                a[1][1:-1, 1:-1],
                b[1][1:-1, 1:-1],
            )

    def test_halo_preserves_missing_elevation(self):
        grid = self.create_halo_grid()

        with tempfile.TemporaryDirectory() as directory:
            dem = self.create_halo_dem(
                directory,
                missing_cells=[(4, 4)],
            )

            elevation, slope, valid, _ = align_terrain(
                dem, grid, halo_cells=1
            )

            self.assertTrue(np.isnan(elevation[2, 2]))
            self.assertTrue(np.isnan(slope[2, 2]))
            self.assertFalse(valid[2, 2])

            self.assertFalse(valid[1, 2])
            self.assertFalse(valid[3, 2])
            self.assertFalse(valid[2, 1])
            self.assertFalse(valid[2, 3])

            self.assertEqual(int(valid.sum()), 31)

    def test_halo_missing_neighbor_invalidates_boundary(self):
        grid = self.create_halo_grid()

        with tempfile.TemporaryDirectory() as directory:
            dem = self.create_halo_dem(
                directory,
                missing_cells=[(1, 4)],
            )

            elevation, slope, valid, _ = align_terrain(
                dem, grid, halo_cells=1
            )

            self.assertTrue(np.isfinite(elevation[0, 2]))
            self.assertTrue(np.isnan(slope[0, 2]))
            self.assertFalse(valid[0, 2])

            self.assertEqual(int(valid.sum()), 35)

    def test_halo_does_not_invent_outside_dem(self):
        grid = self.create_halo_grid()

        with tempfile.TemporaryDirectory() as directory:
            dem = self.create_halo_dem(
                directory,
                size=6,
                origin_x=grid.origin_x,
                origin_y=grid.origin_y,
            )

            elevation, slope, valid, _ = align_terrain(
                dem, grid, halo_cells=1
            )

            self.assertTrue(np.isfinite(elevation).all())
            self.assertEqual(int(valid.sum()), 16)

            self.assertFalse(valid[0, :].any())
            self.assertFalse(valid[-1, :].any())
            self.assertFalse(valid[:, 0].any())
            self.assertFalse(valid[:, -1].any())

    def test_invalid_halo_cells(self):
        grid = self.create_halo_grid()

        with tempfile.TemporaryDirectory() as directory:
            dem = self.create_halo_dem(directory)

            for value in (-1, 2, 0.5, "1", None, True):
                with self.subTest(halo_cells=value):
                    with self.assertRaisesRegex(
                        ValueError,
                        "halo_cells must be 0 or 1",
                    ):
                        align_terrain(
                            dem,
                            grid,
                            halo_cells=value,
                        )


class ReprojectTerrainTest(unittest.TestCase):
    def test_explicit_mask_without_nodata(self):
        self.check_explicit_mask(None)

    def test_explicit_mask_with_nodata(self):
        self.check_explicit_mask(-9999)

    def check_explicit_mask(self, nodata):
        grid = GridSpec(grid_id="mask-test", crs="EPSG:32611",
                        origin_x=500020, origin_y=80,
                        cell_size_m=10, rows=6, columns=6)
        with tempfile.TemporaryDirectory() as directory:
            dem = Path(directory) / "masked.tif"
            values = np.tile(np.arange(10, dtype=np.float32) * 10, (10, 1))
            values[4, 4] = 99999
            mask = np.full((10, 10), 255, dtype=np.uint8)
            mask[4, 4] = 0
            with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
                with rasterio.open(dem, "w", driver="GTiff", width=10,
                                   height=10, count=1, dtype="float32",
                                   crs=grid.crs, transform=from_origin(500000, 100, 10, 10),
                                   nodata=nodata) as dst:
                    dst.write(values, 1)
                    dst.write_mask(mask)
            elevation, slope, valid, _ = align_terrain(dem, grid, halo_cells=1)
            self.assertTrue(np.isnan(elevation[2, 2]))
            self.assertTrue(np.isnan(slope[2, 2]))
            self.assertEqual(int(valid.sum()), 31)
            np.testing.assert_allclose(slope[valid], 45, atol=0.001, rtol=0)

    def test_cross_crs_full_and_clipped(self):
        from rasterio.warp import transform
        from rasterio.windows import Window

        x, y = transform("EPSG:4269", "EPSG:32611", [-119.59], [37.745])
        grid = GridSpec(grid_id="cross-crs-test", crs="EPSG:32611",
                        origin_x=x[0]-200, origin_y=y[0]+200,
                        cell_size_m=10, rows=40, columns=40)
        pixel = 1 / 10800
        t = from_origin(-119.59-100*pixel, 37.745+100*pixel, pixel, pixel)
        r, c = np.indices((200, 200))
        values = (1500 + 100*np.sin(c/5) + 80*np.cos(r/7)).astype(np.float32)
        with tempfile.TemporaryDirectory() as directory:
            full = Path(directory) / "full.tif"
            clip = Path(directory) / "clip.tif"
            with rasterio.open(full, "w", driver="GTiff", width=200,
                               height=200, count=1, dtype="float32",
                               crs="EPSG:4269", transform=t, nodata=-999999) as dst:
                dst.write(values, 1)
            with rasterio.open(full) as src:
                window = Window(50, 50, 100, 100)
                profile = src.profile.copy()
                profile.update(width=100, height=100, transform=src.window_transform(window))
                with rasterio.open(clip, "w", **profile) as dst:
                    dst.write(src.read(1, window=window), 1)
                    dst.write_mask(src.read_masks(1, window=window))
            a = align_terrain(full, grid, halo_cells=1)
            b = align_terrain(clip, grid, halo_cells=1)
            self.assertTrue(a[2].all())
            np.testing.assert_array_equal(a[2], b[2])
            for i in (0, 1):
                np.testing.assert_allclose(a[i], b[i], atol=0.02, rtol=0)

    def test_nodata_bilinear_does_not_mix_sentinel(self):
        grid = GridSpec(grid_id="nodata-test", crs="EPSG:32611",
                        origin_x=500010, origin_y=90,
                        cell_size_m=5, rows=16, columns=16)
        with tempfile.TemporaryDirectory() as directory:
            dem = Path(directory) / "nodata.tif"
            values = np.full((10, 10), 100, dtype=np.float32)
            values[4:6, 4:6] = -9999
            with rasterio.open(dem, "w", driver="GTiff", width=10,
                               height=10, count=1, dtype="float32",
                               crs=grid.crs, transform=from_origin(500000, 100, 10, 10),
                               nodata=-9999) as dst:
                dst.write(values, 1)
            elevation, slope, valid, _ = align_terrain(dem, grid, halo_cells=1)
            self.assertTrue(np.isnan(elevation).any())
            self.assertTrue(valid.any())
            np.testing.assert_allclose(elevation[np.isfinite(elevation)], 100, atol=0.001, rtol=0)
            np.testing.assert_allclose(slope[valid], 0, atol=0.001, rtol=0)
