import unittest

import numpy as np

from app.map_module.elevation_features import (
    validate_elevation,
    smooth_elevation,
    calculate_gradient_magnitude,
    normalize_gradient,
    extract_paper_2022_elevation_features,
)

import copy
import json
import os
import subprocess
import sys
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from app.map_module.grid_spec import GridSpec

from app.map_module.elevation_features import (
    validate_elevation_feature_mask,
    calculate_elevation_feature_statistics,
    calculate_terrain_sha256,
    build_elevation_feature_metadata,
    validate_elevation_feature_metadata,
    save_elevation_features,
    load_elevation_features,
    load_elevation_feature_terrain,
    build_elevation_features,
    extract_paper_2022_elevation_features,
)


class TestElevationValidation(unittest.TestCase):

    def test_valid_elevation(self):
        elevation = np.ones((10, 10), dtype=np.float32)

        result = validate_elevation(elevation)

        self.assertEqual(result.shape, (10, 10))
        self.assertEqual(result.dtype, np.dtype(np.float64))

    def test_integer_elevation(self):
        elevation = np.full((10, 10), 1000, dtype=np.int16)

        result = validate_elevation(elevation)

        np.testing.assert_array_equal(result, elevation)
        self.assertEqual(result.dtype, np.dtype(np.float64))

    def test_invalid_dimension(self):
        for shape in [(10,), (3, 3, 3)]:
            with self.subTest(shape=shape):
                with self.assertRaises(ValueError):
                    validate_elevation(np.ones(shape))

    def test_invalid_size(self):
        for shape in [(2, 10), (10, 2), (0, 0)]:
            with self.subTest(shape=shape):
                with self.assertRaises(ValueError):
                    validate_elevation(np.ones(shape))

    def test_invalid_dtype(self):
        for dtype in [bool, complex, str, object]:
            with self.subTest(dtype=dtype):
                with self.assertRaises(ValueError):
                    validate_elevation(
                        np.ones((10, 10), dtype=dtype)
                    )

    def test_nonfinite_elevation(self):
        for value in [np.nan, np.inf, -np.inf]:
            with self.subTest(value=value):
                elevation = np.ones((10, 10))
                elevation[5, 5] = value

                with self.assertRaises(ValueError):
                    validate_elevation(elevation)

    def test_valid_mask(self):
        elevation = np.ones((10, 10))
        valid = np.ones((10, 10), dtype=bool)

        result = validate_elevation(elevation, valid)

        np.testing.assert_array_equal(result, elevation)

    def test_invalid_mask_shape(self):
        elevation = np.ones((10, 10))
        valid = np.ones((5, 5), dtype=bool)

        with self.assertRaises(ValueError):
            validate_elevation(elevation, valid)

    def test_invalid_mask_dtype(self):
        elevation = np.ones((10, 10))
        valid = np.ones((10, 10), dtype=np.uint8)

        with self.assertRaises(ValueError):
            validate_elevation(elevation, valid)

    def test_invalid_dem_cells(self):
        elevation = np.ones((10, 10))
        valid = np.ones((10, 10), dtype=bool)
        valid[5, 5] = False

        with self.assertRaises(ValueError):
            validate_elevation(elevation, valid)


class TestGaussianSmoothing(unittest.TestCase):

    def test_constant_elevation(self):
        elevation = np.full((30, 30), 1000.0)

        result = smooth_elevation(elevation)

        np.testing.assert_allclose(
            result, elevation, rtol=0, atol=1e-10
        )

    def test_impulse_smoothing(self):
        elevation = np.zeros((31, 31))
        elevation[15, 15] = 100.0

        result = smooth_elevation(elevation)

        self.assertGreater(result[15, 15], 0)
        self.assertLess(result[15, 15], 100)
        self.assertGreater(result[15, 16], 0)

        self.assertAlmostEqual(
            result[15, 14], result[15, 16]
        )

        self.assertAlmostEqual(result.sum(), 100.0)

    def test_output_shape_and_dtype(self):
        elevation = np.ones((20, 30), dtype=np.float32)

        result = smooth_elevation(elevation)

        self.assertEqual(result.shape, elevation.shape)
        self.assertEqual(result.dtype, np.dtype(np.float64))

    def test_invalid_sigma(self):
        elevation = np.ones((10, 10))

        for sigma in [0, -1, np.nan, np.inf]:
            with self.subTest(sigma=sigma):
                with self.assertRaises(ValueError):
                    smooth_elevation(elevation, sigma=sigma)


class TestGradientMagnitude(unittest.TestCase):

    def test_constant_elevation(self):
        elevation = np.full((10, 10), 1000.0)

        gradient = calculate_gradient_magnitude(elevation)

        np.testing.assert_array_equal(
            gradient, np.zeros_like(elevation)
        )

    def test_horizontal_gradient(self):
        elevation = np.tile(
            np.arange(10, dtype=float) * 10,
            (10, 1),
        )

        gradient = calculate_gradient_magnitude(elevation)

        np.testing.assert_allclose(
            gradient[1:-1, 1:-1], 10.0
        )

    def test_vertical_gradient(self):
        elevation = np.tile(
            (np.arange(10, dtype=float) * 10)[:, None],
            (1, 10),
        )

        gradient = calculate_gradient_magnitude(elevation)

        np.testing.assert_allclose(
            gradient[1:-1, 1:-1], 10.0
        )

    def test_combined_gradient(self):
        elevation = np.array([
            [100, 110, 120],
            [110, 120, 130],
            [120, 130, 140],
        ], dtype=float)

        gradient = calculate_gradient_magnitude(elevation)

        expected = np.array([
            [np.sqrt(50), np.sqrt(125), np.sqrt(50)],
            [np.sqrt(125), np.sqrt(200), np.sqrt(125)],
            [np.sqrt(50), np.sqrt(125), np.sqrt(50)],
        ])

        np.testing.assert_allclose(gradient, expected)


class TestGradientNormalization(unittest.TestCase):

    def test_normalization_range(self):
        gradient = np.arange(9, dtype=float).reshape(3, 3)

        result = normalize_gradient(gradient)

        self.assertAlmostEqual(result.min(), 0.0)
        self.assertAlmostEqual(result.max(), 1.0)
        self.assertAlmostEqual(result[1, 1], 0.5)

    def test_constant_gradient(self):
        gradient = np.full((10, 10), 5.0)

        result = normalize_gradient(gradient)

        np.testing.assert_array_equal(
            result, np.zeros_like(gradient)
        )

    def test_negative_gradient(self):
        gradient = np.ones((10, 10))
        gradient[5, 5] = -1.0

        with self.assertRaises(ValueError):
            normalize_gradient(gradient)


class TestPaper2022ElevationFeatures(unittest.TestCase):

    @staticmethod
    def create_step_elevation():
        elevation = np.full((100, 100), 1000.0)
        elevation[:, 50:] = 1200.0
        return elevation

    def test_output_shape_and_dtype(self):
        elevation = self.create_step_elevation()

        result = extract_paper_2022_elevation_features(
            elevation
        )

        self.assertEqual(result.shape, elevation.shape)
        self.assertEqual(result.dtype, np.dtype(bool))

    def test_constant_elevation(self):
        elevation = np.full((100, 100), 1000.0)

        result = extract_paper_2022_elevation_features(
            elevation
        )

        self.assertEqual(np.count_nonzero(result), 0)

    def test_elevation_step_detection(self):
        elevation = self.create_step_elevation()

        result = extract_paper_2022_elevation_features(
            elevation
        )

        rows, cols = np.where(result)

        self.assertGreater(len(rows), 0)
        self.assertTrue(np.all(cols >= 40))
        self.assertTrue(np.all(cols <= 60))

    def test_repeatability(self):
        elevation = self.create_step_elevation()

        first = extract_paper_2022_elevation_features(
            elevation
        )
        second = extract_paper_2022_elevation_features(
            elevation
        )

        np.testing.assert_array_equal(first, second)

    def test_input_not_modified(self):
        elevation = self.create_step_elevation()
        original = elevation.copy()

        extract_paper_2022_elevation_features(elevation)

        np.testing.assert_array_equal(elevation, original)

    def test_valid_mask(self):
        elevation = self.create_step_elevation()
        valid = np.ones(elevation.shape, dtype=bool)

        without_mask = extract_paper_2022_elevation_features(
            elevation
        )

        with_mask = extract_paper_2022_elevation_features(
            elevation,
            valid_mask=valid,
        )

        np.testing.assert_array_equal(
            without_mask, with_mask
        )

    def test_invalid_mask(self):
        elevation = self.create_step_elevation()
        valid = np.ones(elevation.shape, dtype=bool)
        valid[50, 50] = False

        with self.assertRaises(ValueError):
            extract_paper_2022_elevation_features(
                elevation,
                valid_mask=valid,
            )

    def test_invalid_canny_sigma(self):
        elevation = self.create_step_elevation()

        for sigma in [-1, np.nan, np.inf]:
            with self.subTest(sigma=sigma):
                with self.assertRaises(ValueError):
                    extract_paper_2022_elevation_features(
                        elevation,
                        canny_sigma=sigma,
                    )

    def test_invalid_thresholds(self):
        elevation = self.create_step_elevation()

        cases = [
            (-0.1, 0.3),
            (0.3, 0.1),
            (0.3, 0.3),
            (0.01, 1.1),
            (np.nan, 0.3),
            (0.01, np.nan),
        ]

        for low, high in cases:
            with self.subTest(low=low, high=high):
                with self.assertRaises(ValueError):
                    extract_paper_2022_elevation_features(
                        elevation,
                        low_threshold=low,
                        high_threshold=high,
                    )


class ElevationFeatureStorageTestBase(unittest.TestCase):

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)

        self.grid = GridSpec(
            grid_id="elevation-storage-test",
            crs="EPSG:32611",
            origin_x=270000.0,
            origin_y=4180000.0,
            cell_size_m=10.0,
            rows=100,
            columns=100,
        )

        self.elevation = np.full(
            self.grid.shape,
            1000.0,
            dtype=np.float32,
        )

        self.elevation[:, 50:] = 1200.0

        self.valid_mask = np.ones(
            self.grid.shape,
            dtype=bool,
        )

        self.feature_mask = np.zeros(
            self.grid.shape,
            dtype=bool,
        )

        self.feature_mask[10, 10] = True
        self.feature_mask[20, 20] = True
        self.feature_mask[30, 30] = True

        self.terrain_path = self.root / "terrain.npz"
        self.output_path = self.root / "features.npz"
        self.grid_path = self.root / "grid.json"

        self.write_terrain()

        self.grid.save(self.grid_path)

        self.metadata = build_elevation_feature_metadata(
            self.grid,
            self.feature_mask,
            self.valid_mask,
            terrain_path=self.terrain_path,
        )

    def write_terrain(self, **overrides):

        arrays = {
            "elevation_m": self.elevation,
            "slope_deg": np.zeros(
                self.grid.shape,
                dtype=np.float32,
            ),
            "valid": self.valid_mask,
            "metadata": np.array(
                json.dumps({
                    "grid": self.grid.to_dict(),
                })
            ),
        }

        arrays.update(overrides)

        np.savez_compressed(
            self.terrain_path,
            **arrays,
        )

    def save_features(self):

        return save_elevation_features(
            self.feature_mask,
            self.metadata,
            self.output_path,
            valid_mask=self.valid_mask,
        )

    def different_grid(self):

        return GridSpec(
            grid_id=self.grid.grid_id,
            crs=self.grid.crs,
            origin_x=self.grid.origin_x + 10.0,
            origin_y=self.grid.origin_y,
            cell_size_m=self.grid.cell_size_m,
            rows=self.grid.rows,
            columns=self.grid.columns,
        )


class TestElevationFeatureMaskValidation(
    ElevationFeatureStorageTestBase
):

    def test_valid_feature_mask(self):

        validate_elevation_feature_mask(
            self.feature_mask,
            self.grid,
            valid_mask=self.valid_mask,
        )

    def test_invalid_mask_shape(self):

        mask = np.zeros((5, 5), dtype=bool)

        with self.assertRaises(ValueError):
            validate_elevation_feature_mask(
                mask,
                self.grid,
            )

    def test_invalid_mask_dtype(self):

        mask = self.feature_mask.astype(np.uint8)

        with self.assertRaises(ValueError):
            validate_elevation_feature_mask(
                mask,
                self.grid,
            )

    def test_invalid_terrain_overlap(self):

        valid = self.valid_mask.copy()
        valid[10, 10] = False

        with self.assertRaises(ValueError):
            validate_elevation_feature_mask(
                self.feature_mask,
                self.grid,
                valid_mask=valid,
            )

    def test_feature_statistics(self):

        valid = self.valid_mask.copy()
        valid[0, 0] = False

        stats = calculate_elevation_feature_statistics(
            self.feature_mask,
            valid,
            self.grid,
        )

        self.assertEqual(stats["cell_count"], 10000)
        self.assertEqual(stats["valid_cell_count"], 9999)
        self.assertEqual(stats["invalid_cell_count"], 1)
        self.assertEqual(stats["feature_cell_count"], 3)
        self.assertEqual(stats["non_feature_cell_count"], 9997)

        self.assertAlmostEqual(
            stats["coverage_ratio"],
            3 / 10000,
        )

        self.assertAlmostEqual(
            stats["valid_coverage_ratio"],
            3 / 9999,
        )


class TestElevationFeatureMetadata(
    ElevationFeatureStorageTestBase
):

    def test_metadata_versions(self):

        self.assertEqual(
            self.metadata["elevation_feature_schema_version"],
            2,
        )

        self.assertEqual(
            self.metadata["algorithm_version"],
            1,
        )

    def test_metadata_parameters(self):

        params = self.metadata["parameters"]

        self.assertEqual(params["sigma"], 2.0)
        self.assertEqual(params["sigma_m"], 20.0)
        self.assertEqual(params["sigma_unit"], "cells")

        self.assertEqual(params["canny_sigma"], 1.0)
        self.assertEqual(params["canny_sigma_m"], 10.0)
        self.assertEqual(params["canny_sigma_unit"], "cells")

        self.assertEqual(params["low_threshold"], 0.01)
        self.assertEqual(params["high_threshold"], 0.3)

    def test_metadata_source_hash(self):

        self.assertEqual(
            self.metadata["source"]["sha256"],
            calculate_terrain_sha256(self.terrain_path),
        )

        self.assertEqual(
            self.metadata["source"]["filename"],
            self.terrain_path.name,
        )

    def test_invalid_schema_version(self):

        metadata = copy.deepcopy(self.metadata)

        metadata["elevation_feature_schema_version"] = 1

        with self.assertRaises(ValueError):
            validate_elevation_feature_metadata(
                metadata,
                self.feature_mask,
            )

    def test_invalid_canny_parameters(self):

        cases = [
            ("canny_sigma", -1.0),
            ("canny_sigma", float("nan")),
            ("canny_sigma", True),
            ("canny_sigma_m", 999.0),
            ("canny_sigma_unit", "meters"),
        ]

        for key, value in cases:

            with self.subTest(key=key, value=value):

                metadata = copy.deepcopy(self.metadata)
                metadata["parameters"][key] = value

                with self.assertRaises(ValueError):
                    validate_elevation_feature_metadata(
                        metadata,
                        self.feature_mask,
                    )

    def test_missing_canny_parameter(self):

        metadata = copy.deepcopy(self.metadata)

        del metadata["parameters"]["canny_sigma"]

        with self.assertRaises(ValueError):
            validate_elevation_feature_metadata(
                metadata,
                self.feature_mask,
            )

    def test_inconsistent_statistics(self):

        metadata = copy.deepcopy(self.metadata)

        metadata["statistics"]["feature_cell_count"] = 999

        with self.assertRaises(ValueError):
            validate_elevation_feature_metadata(
                metadata,
                self.feature_mask,
                valid_mask=self.valid_mask,
            )


class TestElevationFeatureStorage(
    ElevationFeatureStorageTestBase
):

    def test_save_load_round_trip(self):

        self.save_features()

        mask, metadata = load_elevation_features(
            self.output_path,
            expected_grid=self.grid,
            valid_mask=self.valid_mask,
            terrain_path=self.terrain_path,
        )

        np.testing.assert_array_equal(
            mask,
            self.feature_mask,
        )

        self.assertEqual(metadata, self.metadata)

    def test_npz_structure(self):

        self.save_features()

        with np.load(
            self.output_path,
            allow_pickle=False,
        ) as data:

            self.assertEqual(
                set(data.files),
                {"elevation_feature_mask", "metadata"},
            )

            self.assertEqual(len(data.files), 2)

            self.assertEqual(
                data["elevation_feature_mask"].dtype,
                np.dtype(bool),
            )

            self.assertEqual(
                data["metadata"].shape,
                (),
            )

            self.assertEqual(
                data["metadata"].dtype.kind,
                "U",
            )

    def test_overwrite_protection(self):

        self.save_features()

        original = self.output_path.read_bytes()

        with self.assertRaises(FileExistsError):
            self.save_features()

        self.assertEqual(
            self.output_path.read_bytes(),
            original,
        )

    def test_grid_mismatch(self):

        self.save_features()

        with self.assertRaises(ValueError):
            load_elevation_features(
                self.output_path,
                expected_grid=self.different_grid(),
            )

    def test_terrain_hash_mismatch(self):

        self.save_features()

        other = self.root / "other-terrain.npz"
        other.write_bytes(b"different terrain")

        with self.assertRaises(ValueError):
            load_elevation_features(
                self.output_path,
                terrain_path=other,
            )

    def test_invalid_npz_keys(self):

        np.savez_compressed(
            self.output_path,
            elevation_feature_mask=self.feature_mask,
        )

        with self.assertRaises(ValueError):
            load_elevation_features(self.output_path)

    def test_invalid_metadata_json(self):

        np.savez_compressed(
            self.output_path,
            elevation_feature_mask=self.feature_mask,
            metadata=np.array("invalid-json"),
        )

        with self.assertRaises(ValueError):
            load_elevation_features(self.output_path)

    def test_cleanup_after_write_failure(self):

        with patch(
            "app.map_module.elevation_features.np.savez_compressed",
            side_effect=OSError("Simulated write failure"),
        ):

            with self.assertRaises(OSError):
                self.save_features()

        self.assertFalse(self.output_path.exists())

        self.assertEqual(
            list(self.root.glob(".elevation-features-*.npz")),
            [],
        )

    def test_cleanup_after_link_failure(self):

        with patch(
            "app.map_module.elevation_features.os.link",
            side_effect=OSError("Simulated link failure"),
        ):

            with self.assertRaises(OSError):
                self.save_features()

        self.assertFalse(self.output_path.exists())

        self.assertEqual(
            list(self.root.glob(".elevation-features-*.npz")),
            [],
        )


class TestElevationFeatureTerrainLoading(
    ElevationFeatureStorageTestBase
):

    def test_load_valid_terrain(self):

        elevation, valid = load_elevation_feature_terrain(
            self.terrain_path,
            self.grid,
        )

        np.testing.assert_array_equal(
            elevation,
            self.elevation,
        )

        np.testing.assert_array_equal(
            valid,
            self.valid_mask,
        )

    def test_terrain_grid_mismatch(self):

        with self.assertRaises(ValueError):
            load_elevation_feature_terrain(
                self.terrain_path,
                self.different_grid(),
            )

    def test_invalid_elevation_shape(self):

        self.write_terrain(
            elevation_m=np.zeros(
                (5, 5),
                dtype=np.float32,
            ),
        )

        with self.assertRaises(ValueError):
            load_elevation_feature_terrain(
                self.terrain_path,
                self.grid,
            )

    def test_invalid_validity_dtype(self):

        self.write_terrain(
            valid=self.valid_mask.astype(np.uint8),
        )

        with self.assertRaises(ValueError):
            load_elevation_feature_terrain(
                self.terrain_path,
                self.grid,
            )

    def test_nonfinite_valid_elevation(self):

        elevation = self.elevation.copy()
        elevation[10, 10] = np.nan

        self.write_terrain(
            elevation_m=elevation,
        )

        with self.assertRaises(ValueError):
            load_elevation_feature_terrain(
                self.terrain_path,
                self.grid,
            )


class TestElevationFeaturePipeline(
    ElevationFeatureStorageTestBase
):

    def test_pipeline_matches_direct_extraction(self):

        mask, metadata = build_elevation_features(
            grid=self.grid,
            terrain_path=self.terrain_path,
            output_path=self.output_path,
        )

        expected = extract_paper_2022_elevation_features(
            self.elevation,
            valid_mask=self.valid_mask,
            gaussian_sigma=2.0,
            canny_sigma=1.0,
            low_threshold=0.01,
            high_threshold=0.3,
        )

        np.testing.assert_array_equal(
            mask,
            expected,
        )

        self.assertEqual(
            np.count_nonzero(mask),
            196,
        )

        self.assertTrue(self.output_path.is_file())

    def test_pipeline_output_reload(self):

        mask, metadata = build_elevation_features(
            grid=self.grid,
            terrain_path=self.terrain_path,
            output_path=self.output_path,
        )

        loaded_mask, loaded_metadata = load_elevation_features(
            self.output_path,
            expected_grid=self.grid,
            valid_mask=self.valid_mask,
            terrain_path=self.terrain_path,
        )

        np.testing.assert_array_equal(
            loaded_mask,
            mask,
        )

        self.assertEqual(
            loaded_metadata,
            metadata,
        )

    def test_pipeline_overwrite_protection(self):

        build_elevation_features(
            grid=self.grid,
            terrain_path=self.terrain_path,
            output_path=self.output_path,
        )

        original = self.output_path.read_bytes()

        with self.assertRaises(FileExistsError):
            build_elevation_features(
                grid=self.grid,
                terrain_path=self.terrain_path,
                output_path=self.output_path,
            )

        self.assertEqual(
            self.output_path.read_bytes(),
            original,
        )

    def test_pipeline_source_change_detection(self):

        with patch(
            "app.map_module.elevation_features.calculate_terrain_sha256",
            side_effect=["a" * 64, "b" * 64],
        ):

            with self.assertRaisesRegex(
                ValueError,
                "Terrain source changed",
            ):
                build_elevation_features(
                    grid=self.grid,
                    terrain_path=self.terrain_path,
                    output_path=self.output_path,
                )

        self.assertFalse(self.output_path.exists())


class TestElevationFeatureCLI(
    ElevationFeatureStorageTestBase
):

    def run_cli(self, *args):

        backend_dir = (
            Path(__file__).resolve().parents[1]
        )

        env = os.environ.copy()

        existing = env.get("PYTHONPATH")

        env["PYTHONPATH"] = (
            str(backend_dir) + os.pathsep + existing
            if existing
            else str(backend_dir)
        )

        return subprocess.run(
            [
                sys.executable,
                "-m",
                "app.map_module.elevation_features",
                *map(str, args),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=60,
        )

    def test_cli_help(self):

        result = self.run_cli("--help")

        self.assertEqual(
            result.returncode,
            0,
            msg=result.stderr,
        )

        self.assertIn("--grid", result.stdout)
        self.assertIn("--terrain", result.stdout)
        self.assertIn("--output", result.stdout)

    def test_cli_success(self):

        result = self.run_cli(
            "--grid", self.grid_path,
            "--terrain", self.terrain_path,
            "--output", self.output_path,
        )

        self.assertEqual(
            result.returncode,
            0,
            msg=result.stderr,
        )

        self.assertIn(
            "ELEVATION FEATURE EXTRACTION COMPLETED",
            result.stdout,
        )

        self.assertTrue(self.output_path.is_file())

        mask, metadata = load_elevation_features(
            self.output_path,
            expected_grid=self.grid,
            valid_mask=self.valid_mask,
            terrain_path=self.terrain_path,
        )

        self.assertEqual(
            np.count_nonzero(mask),
            196,
        )

        self.assertEqual(
            metadata["elevation_feature_schema_version"],
            2,
        )

    def test_cli_missing_required_arguments(self):

        result = self.run_cli()

        self.assertNotEqual(result.returncode, 0)

        self.assertFalse(self.output_path.exists())
        
              
if __name__ == "__main__":
    unittest.main()
