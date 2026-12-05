"""Regression tests for the ABM terrain loader."""

import hashlib
import json
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from app.map_module.grid_spec import GridSpec

from app.map_module.osm_schema import MASK_NAMES

from app.map_module.osm_grid import (
    build_common_osm_grid_metadata,
    calculate_common_mask_statistics,
    save_common_osm_grid,
)

from app.map_module.elevation_features import (
    build_elevation_feature_metadata,
    save_elevation_features,
)

from .map_builder import build_model_map

from .terrain_loader import (
    ABMTerrain,
    load_abm_terrain,
)

from dataclasses import (
    FrozenInstanceError,
    fields,
    is_dataclass,
    replace,
)

from .config import ABMConfig
from .grid import TerrainGrid

from .terrain_loader import (
    SPATIAL_ABS_TOL_M,
    config_from_grid_spec,
)

import shutil

import math

from .terrain_loader import (
    lonlat_to_agent_xy,
    agent_xy_to_lonlat,
)


# ============================================================
# 1. Synthetic terrain fixture
# ============================================================

class TerrainLoaderFixture(unittest.TestCase):
    """Create independent synthetic source files for each test."""

    def setUp(self):

        self.temp_dir = TemporaryDirectory()

        self.addCleanup(self.temp_dir.cleanup)

        self.root = Path(self.temp_dir.name)

        # 1. Spatial grid.

        self.spec = GridSpec(
            grid_id="terrain-loader-test",
            crs="EPSG:32611",
            origin_x=500000.0,
            origin_y=4180050.0,
            cell_size_m=10.0,
            rows=5,
            columns=5,
        )

        self.grid_path = self.root / "grid.json"

        self.spec.save(self.grid_path)

        # 2. Common terrain.

        self.valid = np.ones(
            self.spec.shape,
            dtype=bool,
        )

        self.valid[0, 0] = False

        self.elevation = (
            np.arange(
                25,
                dtype=np.float32,
            ).reshape(self.spec.shape)
            + 1000.0
        )

        self.elevation[0, 0] = np.nan

        self.terrain_path = self.root / "terrain.npz"

        np.savez_compressed(
            self.terrain_path,
            elevation_m=self.elevation,
            slope_deg=np.zeros(
                self.spec.shape,
                dtype=np.float32,
            ),
            valid=self.valid,
            metadata=np.array(
                json.dumps({
                    "grid": self.spec.to_dict(),
                })
            ),
        )

        # 3. Synthetic OSM masks.

        self.osm_masks = {
            name: np.zeros(
                self.spec.shape,
                dtype=bool,
            )
            for name in MASK_NAMES
        }

        # Trail across the middle row.
        self.osm_masks["trail_mask"][2, :] = True

        # River interior overlapping a linear waterway.
        self.osm_masks["river_area_mask"][1, 3] = True
        self.osm_masks["waterway_mask"][1, 3] = True

        # River boundary remains accessible.
        self.osm_masks["river_area_mask"][1, 1] = True
        self.osm_masks["river_boundary_mask"][1, 1] = True

        # Lake interior.
        self.osm_masks["lake_mask"][3, 4] = True

        # Maintain common OSM primary-mask unions.
        self.osm_masks["waterbody_mask"] = (
            self.osm_masks["river_area_mask"]
            | self.osm_masks["lake_mask"]
            | self.osm_masks["reservoir_mask"]
            | self.osm_masks["waterbody_other_mask"]
        )

        self.osm_masks["shoreline_mask"] = (
            self.osm_masks["river_boundary_mask"]
            | self.osm_masks["lake_boundary_mask"]
            | self.osm_masks["reservoir_boundary_mask"]
            | self.osm_masks["shoreline_other_mask"]
        )

        # Synthetic vector placeholder for source metadata.
        # Rasterization is intentionally not tested here.

        self.vector_path = self.root / "features.geojson"

        self.vector_path.write_text(
            json.dumps({
                "type": "FeatureCollection",
                "features": [],
            }),
            encoding="utf-8",
        )

        source_metadata = {
            "osm_schema_version": 1,
            "classification_version": 1,
            "coordinate_reference_system": "EPSG:4326",
            "grid": self.spec.to_dict(),
            "source": {
                "provider": "OpenStreetMap",
                "method": "pbf",
            },
            "extraction": {
                "geometry_clipped": False,
            },
            "statistics": {
                "feature_count": 0,
            },
        }

        osm_statistics = calculate_common_mask_statistics(
            self.osm_masks,
            self.spec,
        )

        osm_metadata = build_common_osm_grid_metadata(
            self.spec,
            source_metadata,
            osm_statistics,
            features_path=self.vector_path,
        )

        self.osm_grid_path = self.root / "osm-grid.npz"

        save_common_osm_grid(
            self.osm_masks,
            osm_metadata,
            self.osm_grid_path,
        )

        # 4. Synthetic elevation features.

        self.elevation_features = np.zeros(
            self.spec.shape,
            dtype=bool,
        )

        self.elevation_features[4, 2] = True

        self.elevation_features_path = (
            self.root / "elevation-features.npz"
        )

        elevation_metadata = (
            build_elevation_feature_metadata(
                self.spec,
                self.elevation_features,
                self.valid,
                terrain_path=self.terrain_path,
            )
        )

        save_elevation_features(
            self.elevation_features,
            elevation_metadata,
            self.elevation_features_path,
            valid_mask=self.valid,
        )

        # 5. Build the actual ABM model map.

        self.model_map_path = (
            self.root / "model-map.npz"
        )

        build_model_map(
            grid=self.spec,
            terrain_path=self.terrain_path,
            osm_grid_path=self.osm_grid_path,
            elevation_features_path=(
                self.elevation_features_path
            ),
            output_path=self.model_map_path,
        )

        # 6. Independent expected masks.

        self.expected_blocked = np.zeros(
            self.spec.shape,
            dtype=bool,
        )

        self.expected_blocked[0, 0] = True
        self.expected_blocked[1, 3] = True
        self.expected_blocked[3, 4] = True

        self.expected_linear = np.zeros(
            self.spec.shape,
            dtype=bool,
        )

        self.expected_linear[2, :] = True
        self.expected_linear[1, 1] = True
        self.expected_linear[1, 3] = True
        self.expected_linear[4, 2] = True

        # 7. Default loader arguments.

        self.load_kwargs = {
            "grid_path": self.grid_path,
            "terrain_path": self.terrain_path,
            "model_map_path": self.model_map_path,
            "osm_grid_path": self.osm_grid_path,
            "elevation_features_path": (
                self.elevation_features_path
            ),
        }

    def load_terrain(self, **overrides):
        """Load the fixture with optional argument overrides."""

        return load_abm_terrain(
            **{
                **self.load_kwargs,
                **overrides,
            }
        )

    def source_hashes(self):
        """Return independent SHA-256 hashes of input files."""

        return {
            name: hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for name, path in self.load_kwargs.items()
        }


# ============================================================
# 2. Fixture validation
# ============================================================

class TestTerrainLoaderFixture(TerrainLoaderFixture):

    def test_required_files_exist(self):

        self.assertEqual(len(self.load_kwargs), 5)

        for name, path in self.load_kwargs.items():

            with self.subTest(name=name):

                self.assertTrue(path.is_file())

                self.assertGreater(
                    path.stat().st_size,
                    0,
                )

    def test_fixture_loads_successfully(self):

        terrain = self.load_terrain()

        self.assertIsInstance(terrain, ABMTerrain)

        self.assertEqual(
            terrain.grid_spec,
            self.spec,
        )

    def test_fixture_elevation(self):

        terrain = self.load_terrain()

        np.testing.assert_array_equal(
            terrain.elevation,
            self.elevation,
        )

        self.assertEqual(
            terrain.elevation.dtype,
            np.dtype(np.float32),
        )

    def test_fixture_valid_mask(self):

        terrain = self.load_terrain()

        np.testing.assert_array_equal(
            terrain.terrain_grid.valid_mask,
            self.valid,
        )

        self.assertEqual(
            np.count_nonzero(
                terrain.terrain_grid.valid_mask
            ),
            24,
        )

    def test_fixture_blocked_mask(self):

        terrain = self.load_terrain()

        np.testing.assert_array_equal(
            terrain.terrain_grid.inaccessible_mask,
            self.expected_blocked,
        )

        self.assertEqual(
            np.count_nonzero(
                terrain.terrain_grid.inaccessible_mask
            ),
            3,
        )

    def test_fixture_linear_mask(self):

        terrain = self.load_terrain()

        np.testing.assert_array_equal(
            terrain.linear_feature_mask,
            self.expected_linear,
        )

        self.assertEqual(
            np.count_nonzero(
                terrain.linear_feature_mask
            ),
            8,
        )

    def test_fixture_accessible_cells(self):

        terrain = self.load_terrain()

        accessible = sum(
            terrain.terrain_grid.is_accessible(x, y)
            for y in range(5)
            for x in range(5)
        )

        self.assertEqual(accessible, 22)

    def test_fixture_linear_blocked_overlap(self):

        terrain = self.load_terrain()

        overlap = (
            terrain.linear_feature_mask
            & terrain.terrain_grid.inaccessible_mask
        )

        self.assertEqual(
            np.count_nonzero(overlap),
            1,
        )

        self.assertTrue(overlap[1, 3])

    def test_fixture_river_boundary_accessible(self):

        terrain = self.load_terrain()

        self.assertTrue(
            terrain.terrain_grid.is_accessible(1, 1)
        )

        self.assertTrue(
            terrain.linear_feature_mask[1, 1]
        )

    def test_fixture_source_files_unchanged(self):

        before = self.source_hashes()

        self.load_terrain()

        after = self.source_hashes()

        self.assertEqual(before, after)


# ============================================================
# 3. ABMTerrain container validation
# ============================================================

class TestABMTerrainContainer(TerrainLoaderFixture):

    def test_container_is_dataclass(self):

        terrain = self.load_terrain()

        self.assertTrue(is_dataclass(terrain))

    def test_container_field_names(self):

        expected = (
            "grid_spec",
            "config",
            "terrain_grid",
            "elevation",
            "linear_feature_mask",
            "metadata",
        )

        actual = tuple(
            field.name
            for field in fields(ABMTerrain)
        )

        self.assertEqual(actual, expected)

    def test_container_field_types(self):

        terrain = self.load_terrain()

        self.assertIsInstance(
            terrain.grid_spec, GridSpec
        )

        self.assertIsInstance(
            terrain.config, ABMConfig
        )

        self.assertIsInstance(
            terrain.terrain_grid, TerrainGrid
        )

        self.assertIsInstance(
            terrain.elevation, np.ndarray
        )

        self.assertIsInstance(
            terrain.linear_feature_mask, np.ndarray
        )

        self.assertIsInstance(
            terrain.metadata, dict
        )

    def test_container_is_frozen(self):

        terrain = self.load_terrain()

        self.assertTrue(
            ABMTerrain.__dataclass_params__.frozen
        )

        for field in fields(ABMTerrain):

            with self.subTest(field=field.name):

                with self.assertRaises(
                    FrozenInstanceError
                ):

                    setattr(
                        terrain,
                        field.name,
                        getattr(terrain, field.name),
                    )

    def test_container_grid_spec_preserved(self):

        terrain = self.load_terrain()

        self.assertEqual(
            terrain.grid_spec.to_dict(),
            self.spec.to_dict(),
        )

    def test_container_config_consistency(self):

        terrain = self.load_terrain()

        expected = config_from_grid_spec(
            self.spec
        )

        self.assertEqual(
            terrain.config,
            expected,
        )

    def test_movement_grid_config_consistency(self):

        terrain = self.load_terrain()

        self.assertEqual(
            terrain.terrain_grid.config,
            terrain.config,
        )

    def test_all_array_shapes_match_grid(self):

        terrain = self.load_terrain()

        arrays = {
            "elevation": terrain.elevation,
            "linear": terrain.linear_feature_mask,
            "valid": terrain.terrain_grid.valid_mask,
            "blocked": (
                terrain.terrain_grid.inaccessible_mask
            ),
        }

        for name, array in arrays.items():

            with self.subTest(array=name):

                self.assertEqual(
                    array.shape,
                    terrain.grid_spec.shape,
                )

                self.assertEqual(
                    array.shape,
                    terrain.config.grid_shape,
                )

    def test_container_metadata_matches_file(self):

        terrain = self.load_terrain()

        with np.load(
            self.model_map_path,
            allow_pickle=False,
        ) as data:

            expected = json.loads(
                data["metadata"].item()
            )

        self.assertEqual(
            terrain.metadata,
            expected,
        )

    def test_container_does_not_replace_spatial_geometry(self):

        terrain = self.load_terrain()

        self.assertEqual(
            terrain.grid_spec.extent,
            self.spec.extent,
        )

        self.assertEqual(
            terrain.grid_spec.transform,
            self.spec.transform,
        )

        self.assertEqual(
            terrain.grid_spec.crs,
            self.spec.crs,
        )


# ============================================================
# 4. GridSpec to ABMConfig conversion
# ============================================================

class TestConfigFromGridSpec(unittest.TestCase):

    def make_spec(
        self,
        rows=5,
        columns=5,
        cell_size_m=10.0,
    ):

        return GridSpec(
            grid_id="config-conversion-test",
            crs="EPSG:32611",
            origin_x=500000.0,
            origin_y=4180050.0,
            cell_size_m=cell_size_m,
            rows=rows,
            columns=columns,
        )

    def test_returns_abm_config(self):

        config = config_from_grid_spec(
            self.make_spec()
        )

        self.assertIsInstance(
            config,
            ABMConfig,
        )

    def test_small_square_grid(self):

        config = config_from_grid_spec(
            self.make_spec()
        )

        self.assertEqual(config.grid_rows, 5)
        self.assertEqual(config.grid_cols, 5)
        self.assertEqual(config.grid_shape, (5, 5))
        self.assertEqual(config.map_size_m, 50.0)
        self.assertEqual(config.cell_size_m, 10.0)

    def test_single_cell_grid(self):

        spec = self.make_spec(
            rows=1,
            columns=1,
            cell_size_m=2.5,
        )

        config = config_from_grid_spec(spec)

        self.assertEqual(config.grid_shape, (1, 1))
        self.assertEqual(config.map_size_m, 2.5)
        self.assertEqual(config.cell_size_m, 2.5)

    def test_fractional_cell_size(self):

        spec = self.make_spec(
            rows=7,
            columns=7,
            cell_size_m=0.1,
        )

        config = config_from_grid_spec(spec)

        self.assertEqual(
            config.grid_shape,
            spec.shape,
        )

        self.assertAlmostEqual(
            config.cell_size_m,
            spec.cell_size_m,
            delta=SPATIAL_ABS_TOL_M,
        )

    def test_eval_resolution(self):

        spec = self.make_spec(
            rows=2000,
            columns=2000,
            cell_size_m=10.0,
        )

        config = config_from_grid_spec(spec)

        self.assertEqual(
            config.grid_shape,
            (2000, 2000),
        )

        self.assertEqual(
            config.map_size_m,
            20000.0,
        )

        self.assertEqual(
            config.cell_size_m,
            10.0,
        )

    def test_paper_resolution(self):

        spec = self.make_spec(
            rows=3000,
            columns=3000,
            cell_size_m=20000.0 / 3000,
        )

        config = config_from_grid_spec(spec)

        self.assertEqual(
            config.grid_shape,
            (3000, 3000),
        )

        self.assertAlmostEqual(
            config.map_size_m,
            20000.0,
            delta=SPATIAL_ABS_TOL_M,
        )

        self.assertAlmostEqual(
            config.cell_size_m,
            20000.0 / 3000,
            delta=SPATIAL_ABS_TOL_M,
        )

    def test_paper_serialized_cell_size(self):

        spec = self.make_spec(
            rows=3000,
            columns=3000,
            cell_size_m=6.66666666666667,
        )

        config = config_from_grid_spec(spec)

        self.assertAlmostEqual(
            config.map_size_m,
            20000.0,
            delta=SPATIAL_ABS_TOL_M,
        )

        self.assertAlmostEqual(
            config.cell_size_m,
            spec.cell_size_m,
            delta=SPATIAL_ABS_TOL_M,
        )

    def test_same_extent_different_resolutions(self):

        eval_spec = self.make_spec(
            rows=2000,
            columns=2000,
            cell_size_m=10.0,
        )

        paper_spec = self.make_spec(
            rows=3000,
            columns=3000,
            cell_size_m=20000.0 / 3000,
        )

        eval_config = config_from_grid_spec(
            eval_spec
        )

        paper_config = config_from_grid_spec(
            paper_spec
        )

        self.assertNotEqual(
            eval_config.grid_shape,
            paper_config.grid_shape,
        )

        self.assertAlmostEqual(
            eval_config.map_size_m,
            paper_config.map_size_m,
            delta=SPATIAL_ABS_TOL_M,
        )

        np.testing.assert_allclose(
            eval_spec.extent,
            paper_spec.extent,
            rtol=0.0,
            atol=SPATIAL_ABS_TOL_M,
        )

    def test_origin_does_not_change_config(self):

        spec = self.make_spec()

        shifted = replace(
            spec,
            origin_x=spec.origin_x + 1000.0,
            origin_y=spec.origin_y + 2000.0,
        )

        self.assertNotEqual(
            spec.extent,
            shifted.extent,
        )

        self.assertEqual(
            config_from_grid_spec(spec),
            config_from_grid_spec(shifted),
        )

    def test_grid_id_does_not_change_config(self):

        spec = self.make_spec()

        renamed = replace(
            spec,
            grid_id="another-grid",
        )

        self.assertEqual(
            config_from_grid_spec(spec),
            config_from_grid_spec(renamed),
        )

    def test_input_grid_is_unchanged(self):

        spec = self.make_spec()

        before = spec.to_dict()

        config_from_grid_spec(spec)

        self.assertEqual(
            spec.to_dict(),
            before,
        )

    def test_repeated_conversion_is_deterministic(self):

        spec = self.make_spec()

        first = config_from_grid_spec(spec)
        second = config_from_grid_spec(spec)

        self.assertEqual(first, second)

        self.assertIsNot(first, second)

    def test_rejects_rectangular_grids(self):

        dimensions = (
            (3, 5),
            (5, 3),
            (1, 5),
            (5, 1),
        )

        for rows, columns in dimensions:

            with self.subTest(
                rows=rows,
                columns=columns,
            ):

                spec = self.make_spec(
                    rows=rows,
                    columns=columns,
                )

                with self.assertRaisesRegex(
                    ValueError,
                    "requires a square grid",
                ):

                    config_from_grid_spec(spec)

    def test_rejects_invalid_input_types(self):

        invalid_inputs = (
            None,
            {},
            "grid.json",
            10,
            True,
            ABMConfig(),
        )

        for value in invalid_inputs:

            with self.subTest(value=value):

                with self.assertRaisesRegex(
                    TypeError,
                    "must be a GridSpec instance",
                ):

                    config_from_grid_spec(value)

    def test_rejects_overflowing_map_dimensions(self):

        spec = self.make_spec(
            rows=2,
            columns=2,
            cell_size_m=1e308,
        )

        with self.assertRaisesRegex(
            ValueError,
            "finite and positive",
        ):

            config_from_grid_spec(spec)

    def test_spatial_tolerance_policy(self):

        self.assertEqual(
            SPATIAL_ABS_TOL_M,
            1e-9,
        )


# ============================================================
# 5. Terrain file loading
# ============================================================

class TestTerrainFileLoading(TerrainLoaderFixture):

    def test_load_with_path_objects(self):

        terrain = load_abm_terrain(
            **self.load_kwargs
        )

        self.assertIsInstance(
            terrain,
            ABMTerrain,
        )

    def test_load_with_string_paths(self):

        paths = {
            name: str(path)
            for name, path in self.load_kwargs.items()
        }

        terrain = load_abm_terrain(**paths)

        self.assertIsInstance(
            terrain,
            ABMTerrain,
        )

        self.assertEqual(
            terrain.grid_spec,
            self.spec,
        )

    def test_load_with_mixed_path_types(self):

        terrain = self.load_terrain(
            grid_path=str(self.grid_path),
            osm_grid_path=str(self.osm_grid_path),
        )

        self.assertIsInstance(
            terrain,
            ABMTerrain,
        )

    def test_path_types_produce_identical_results(self):

        first = self.load_terrain()

        second = load_abm_terrain(
            **{
                name: str(path)
                for name, path in self.load_kwargs.items()
            }
        )

        self.assertEqual(
            first.grid_spec,
            second.grid_spec,
        )

        self.assertEqual(
            first.config,
            second.config,
        )

        self.assertEqual(
            first.metadata,
            second.metadata,
        )

        np.testing.assert_array_equal(
            first.elevation,
            second.elevation,
        )

        np.testing.assert_array_equal(
            first.linear_feature_mask,
            second.linear_feature_mask,
        )

        np.testing.assert_array_equal(
            first.terrain_grid.valid_mask,
            second.terrain_grid.valid_mask,
        )

        np.testing.assert_array_equal(
            first.terrain_grid.inaccessible_mask,
            second.terrain_grid.inaccessible_mask,
        )

    def test_loaded_elevation_matches_source_file(self):

        terrain = self.load_terrain()

        with np.load(
            self.terrain_path,
            allow_pickle=False,
        ) as data:

            expected = data["elevation_m"]

        np.testing.assert_array_equal(
            terrain.elevation,
            expected,
        )

    def test_loaded_valid_mask_matches_source_file(self):

        terrain = self.load_terrain()

        with np.load(
            self.terrain_path,
            allow_pickle=False,
        ) as data:

            expected = data["valid"]

        np.testing.assert_array_equal(
            terrain.terrain_grid.valid_mask,
            expected,
        )

    def test_loaded_linear_mask_matches_model_file(self):

        terrain = self.load_terrain()

        with np.load(
            self.model_map_path,
            allow_pickle=False,
        ) as data:

            expected = data["linear_feature_mask"]

        np.testing.assert_array_equal(
            terrain.linear_feature_mask,
            expected,
        )

    def test_loaded_blocked_mask_matches_model_file(self):

        terrain = self.load_terrain()

        with np.load(
            self.model_map_path,
            allow_pickle=False,
        ) as data:

            expected = data["inaccessible_mask"]

        np.testing.assert_array_equal(
            terrain.terrain_grid.inaccessible_mask,
            expected,
        )

    def test_loaded_mask_dtypes(self):

        terrain = self.load_terrain()

        masks = {
            "valid": terrain.terrain_grid.valid_mask,
            "blocked": (
                terrain.terrain_grid.inaccessible_mask
            ),
            "linear": terrain.linear_feature_mask,
        }

        for name, mask in masks.items():

            with self.subTest(mask=name):

                self.assertEqual(
                    mask.dtype,
                    np.dtype(bool),
                )

    def test_model_map_schema_version(self):

        terrain = self.load_terrain()

        self.assertEqual(
            terrain.metadata["model_map_schema_version"],
            1,
        )

    def test_loading_does_not_create_files(self):

        before = {
            path.relative_to(self.root)
            for path in self.root.rglob("*")
        }

        self.load_terrain()

        after = {
            path.relative_to(self.root)
            for path in self.root.rglob("*")
        }

        self.assertEqual(before, after)

    def test_loading_preserves_all_file_contents(self):

        before = {
            path.relative_to(self.root):
                hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
            for path in self.root.rglob("*")
            if path.is_file()
        }

        self.load_terrain()

        after = {
            path.relative_to(self.root):
                hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
            for path in self.root.rglob("*")
            if path.is_file()
        }

        self.assertEqual(before, after)


# ============================================================
# 6. Strict source provenance validation
# ============================================================

class TestTerrainSourceValidation(TerrainLoaderFixture):

    def source_paths(self):

        return {
            "terrain": self.terrain_path,
            "osm_grid": self.osm_grid_path,
            "elevation_features": (
                self.elevation_features_path
            ),
        }

    def make_tampered_copy(self, path):

        destination = (
            self.root / f"tampered-{path.name}"
        )

        shutil.copyfile(path, destination)

        with destination.open("ab") as file:

            file.write(
                b"\nTERRAIN_LOADER_TEST_TAMPER\n"
            )

        return destination

    def assert_source_rejected(self, name):

        source = self.source_paths()[name]

        before = self.source_hashes()

        tampered = self.make_tampered_copy(
            source
        )

        # Confirm that the file bytes changed.

        self.assertNotEqual(
            hashlib.sha256(
                source.read_bytes()
            ).hexdigest(),
            hashlib.sha256(
                tampered.read_bytes()
            ).hexdigest(),
        )

        # Confirm that the NPZ remains readable and
        # its stored arrays have not changed.

        with np.load(
            source,
            allow_pickle=False,
        ) as original, np.load(
            tampered,
            allow_pickle=False,
        ) as modified:

            self.assertEqual(
                set(original.files),
                set(modified.files),
            )

            for key in original.files:

                with self.subTest(array=key):

                    np.testing.assert_array_equal(
                        original[key],
                        modified[key],
                    )

        argument_names = {
            "terrain": "terrain_path",
            "osm_grid": "osm_grid_path",
            "elevation_features": (
                "elevation_features_path"
            ),
        }

        argument = argument_names[name]

        # Reject the source specifically because
        # its recorded SHA-256 no longer matches.

        with self.assertRaisesRegex(
            ValueError,
            rf"Model map source SHA-256 mismatch: {name}",
        ):

            self.load_terrain(
                **{argument: tampered}
            )

        # The original fixture must remain unchanged.

        self.assertEqual(
            before,
            self.source_hashes(),
        )

    def test_required_source_metadata_keys(self):

        terrain = self.load_terrain()

        self.assertEqual(
            set(terrain.metadata["sources"]),
            {
                "terrain",
                "osm_grid",
                "elevation_features",
            },
        )

    def test_recorded_source_hashes_match_files(self):

        terrain = self.load_terrain()

        for name, path in self.source_paths().items():

            with self.subTest(source=name):

                expected = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()

                self.assertEqual(
                    terrain.metadata["sources"][name][
                        "sha256"
                    ],
                    expected,
                )

    def test_recorded_source_filenames(self):

        terrain = self.load_terrain()

        for name, path in self.source_paths().items():

            with self.subTest(source=name):

                self.assertEqual(
                    terrain.metadata["sources"][name][
                        "filename"
                    ],
                    path.name,
                )

    def test_recorded_source_hash_format(self):

        terrain = self.load_terrain()

        for name in self.source_paths():

            with self.subTest(source=name):

                digest = terrain.metadata[
                    "sources"
                ][name]["sha256"]

                self.assertIsInstance(digest, str)

                self.assertRegex(
                    digest,
                    r"^[0-9a-f]{64}$",
                )

    def test_rejects_tampered_terrain_source(self):

        self.assert_source_rejected("terrain")

    def test_rejects_tampered_osm_source(self):

        self.assert_source_rejected("osm_grid")

    def test_rejects_tampered_elevation_source(self):

        self.assert_source_rejected(
            "elevation_features"
        )

    def test_accepts_identical_terrain_copy(self):

        copied = self.root / "terrain-copy.npz"

        shutil.copyfile(
            self.terrain_path,
            copied,
        )

        terrain = self.load_terrain(
            terrain_path=copied,
        )

        np.testing.assert_array_equal(
            terrain.elevation,
            self.elevation,
        )

    def test_accepts_identical_osm_copy(self):

        copied = self.root / "osm-copy.npz"

        shutil.copyfile(
            self.osm_grid_path,
            copied,
        )

        terrain = self.load_terrain(
            osm_grid_path=copied,
        )

        np.testing.assert_array_equal(
            terrain.linear_feature_mask,
            self.expected_linear,
        )

    def test_accepts_identical_elevation_copy(self):

        copied = self.root / "elevation-copy.npz"

        shutil.copyfile(
            self.elevation_features_path,
            copied,
        )

        terrain = self.load_terrain(
            elevation_features_path=copied,
        )

        np.testing.assert_array_equal(
            terrain.linear_feature_mask,
            self.expected_linear,
        )

    def test_accepts_all_identical_source_copies(self):

        copied_paths = {}

        for argument in (
            "terrain_path",
            "osm_grid_path",
            "elevation_features_path",
        ):

            source = self.load_kwargs[argument]

            destination = (
                self.root / f"copy-{source.name}"
            )

            shutil.copyfile(
                source,
                destination,
            )

            copied_paths[argument] = destination

        terrain = self.load_terrain(
            **copied_paths
        )

        np.testing.assert_array_equal(
            terrain.elevation,
            self.elevation,
        )

        np.testing.assert_array_equal(
            terrain.linear_feature_mask,
            self.expected_linear,
        )

        np.testing.assert_array_equal(
            terrain.terrain_grid.inaccessible_mask,
            self.expected_blocked,
        )

    def test_rejects_omitted_required_paths(self):

        for argument in self.load_kwargs:

            with self.subTest(argument=argument):

                arguments = self.load_kwargs.copy()

                del arguments[argument]

                with self.assertRaisesRegex(
                    TypeError,
                    argument,
                ):

                    load_abm_terrain(**arguments)

    def test_rejects_positional_paths(self):

        with self.assertRaises(TypeError):

            load_abm_terrain(
                self.grid_path,
                self.terrain_path,
                self.model_map_path,
                self.osm_grid_path,
                self.elevation_features_path,
            )

    def test_rejects_missing_source_files(self):

        for argument in (
            "terrain_path",
            "osm_grid_path",
            "elevation_features_path",
        ):

            with self.subTest(argument=argument):

                missing = (
                    self.root
                    / f"missing-{argument}.npz"
                )

                self.assertFalse(
                    missing.exists()
                )

                with self.assertRaises(
                    FileNotFoundError
                ):

                    self.load_terrain(
                        **{argument: missing}
                    )

    def test_recovers_after_source_validation_failure(self):

        tampered = self.make_tampered_copy(
            self.osm_grid_path
        )

        with self.assertRaisesRegex(
            ValueError,
            "Model map source SHA-256 mismatch: osm_grid",
        ):

            self.load_terrain(
                osm_grid_path=tampered
            )

        terrain = self.load_terrain()

        self.assertIsInstance(
            terrain,
            ABMTerrain,
        )

        np.testing.assert_array_equal(
            terrain.linear_feature_mask,
            self.expected_linear,
        )

        np.testing.assert_array_equal(
            terrain.terrain_grid.inaccessible_mask,
            self.expected_blocked,
        )


# ============================================================
# 7. Read-only terrain array protection
# ============================================================

class TestTerrainArrayProtection(TerrainLoaderFixture):

    @staticmethod
    def get_arrays(terrain):

        return {
            "elevation": terrain.elevation,
            "linear": terrain.linear_feature_mask,
            "valid": terrain.terrain_grid.valid_mask,
            "blocked": (
                terrain.terrain_grid.inaccessible_mask
            ),
        }

    def test_elevation_is_read_only(self):

        terrain = self.load_terrain()

        self.assertFalse(
            terrain.elevation.flags.writeable
        )

    def test_linear_mask_is_read_only(self):

        terrain = self.load_terrain()

        self.assertFalse(
            terrain.linear_feature_mask.flags.writeable
        )

    def test_valid_mask_is_read_only(self):

        terrain = self.load_terrain()

        self.assertFalse(
            terrain.terrain_grid.valid_mask.flags.writeable
        )

    def test_blocked_mask_is_read_only(self):

        terrain = self.load_terrain()

        self.assertFalse(
            terrain.terrain_grid.inaccessible_mask.flags.writeable
        )

    def test_rejects_elevation_cell_assignment(self):

        terrain = self.load_terrain()

        before = terrain.elevation.copy()

        with self.assertRaises(ValueError):

            terrain.elevation[1, 1] = 9999.0

        np.testing.assert_array_equal(
            terrain.elevation,
            before,
        )

    def test_rejects_linear_mask_cell_assignment(self):

        terrain = self.load_terrain()

        before = terrain.linear_feature_mask.copy()

        with self.assertRaises(ValueError):

            terrain.linear_feature_mask[2, 2] = False

        np.testing.assert_array_equal(
            terrain.linear_feature_mask,
            before,
        )

    def test_rejects_valid_mask_cell_assignment(self):

        terrain = self.load_terrain()

        before = terrain.terrain_grid.valid_mask.copy()

        with self.assertRaises(ValueError):

            terrain.terrain_grid.valid_mask[0, 0] = True

        np.testing.assert_array_equal(
            terrain.terrain_grid.valid_mask,
            before,
        )

    def test_rejects_blocked_mask_cell_assignment(self):

        terrain = self.load_terrain()

        before = (
            terrain.terrain_grid.inaccessible_mask.copy()
        )

        with self.assertRaises(ValueError):

            terrain.terrain_grid.inaccessible_mask[1, 3] = False

        np.testing.assert_array_equal(
            terrain.terrain_grid.inaccessible_mask,
            before,
        )

    def test_rejects_slice_assignment(self):

        terrain = self.load_terrain()

        for name, array in self.get_arrays(
            terrain
        ).items():

            with self.subTest(array=name):

                before = array.copy()

                with self.assertRaises(ValueError):

                    array[:, :] = 0

                np.testing.assert_array_equal(
                    array,
                    before,
                )

    def test_rejects_inplace_ufunc_output(self):

        terrain = self.load_terrain()

        for name, array in self.get_arrays(
            terrain
        ).items():

            with self.subTest(array=name):

                before = array.copy()

                with self.assertRaises(ValueError):

                    if array.dtype == np.dtype(bool):

                        np.logical_not(
                            array,
                            out=array,
                        )

                    else:

                        np.add(
                            array,
                            1,
                            out=array,
                        )

                np.testing.assert_array_equal(
                    array,
                    before,
                )

    def test_array_views_remain_read_only(self):

        terrain = self.load_terrain()

        for name, array in self.get_arrays(
            terrain
        ).items():

            with self.subTest(array=name):

                view = array[1:4, 1:4]

                self.assertTrue(
                    np.shares_memory(array, view)
                )

                self.assertFalse(
                    view.flags.writeable
                )

                before = array.copy()

                with self.assertRaises(ValueError):

                    view[0, 0] = 0

                np.testing.assert_array_equal(
                    array,
                    before,
                )

    def test_array_copies_are_independently_writable(self):

        terrain = self.load_terrain()

        for name, array in self.get_arrays(
            terrain
        ).items():

            with self.subTest(array=name):

                before = array.copy()

                copied = array.copy()

                self.assertTrue(
                    copied.flags.writeable
                )

                self.assertFalse(
                    np.shares_memory(array, copied)
                )

                if copied.dtype == np.dtype(bool):

                    copied[1, 1] = not copied[1, 1]

                else:

                    copied[1, 1] += 100.0

                self.assertNotEqual(
                    copied[1, 1],
                    array[1, 1],
                )

                np.testing.assert_array_equal(
                    array,
                    before,
                )

    def test_read_only_arrays_support_normal_queries(self):

        terrain = self.load_terrain()

        grid = terrain.terrain_grid

        self.assertEqual(
            terrain.elevation[1, 1],
            1006.0,
        )

        self.assertTrue(
            terrain.linear_feature_mask[2, 2]
        )

        self.assertTrue(
            grid.is_accessible(1, 1)
        )

        self.assertFalse(
            grid.is_accessible(0, 0)
        )

        self.assertFalse(
            grid.is_accessible(3, 1)
        )

        self.assertTrue(
            grid.can_move((1, 1), (2, 2))
        )

        self.assertFalse(
            grid.can_move((2, 1), (3, 1))
        )

        self.assertFalse(
            grid.can_move((3, 1), (2, 1))
        )

    def test_grid_queries_do_not_modify_arrays(self):

        terrain = self.load_terrain()

        grid = terrain.terrain_grid

        arrays = self.get_arrays(terrain)

        before = {
            name: array.copy()
            for name, array in arrays.items()
        }

        for y in range(5):

            for x in range(5):

                grid.is_inside(x, y)

                grid.is_accessible(x, y)

                for dy in (-1, 0, 1):

                    for dx in (-1, 0, 1):

                        grid.can_move(
                            (x, y),
                            (x + dx, y + dy),
                        )

        for name, array in arrays.items():

            with self.subTest(array=name):

                np.testing.assert_array_equal(
                    array,
                    before[name],
                )

                self.assertFalse(
                    array.flags.writeable
                )

    def test_failed_writes_do_not_modify_source_files(self):

        terrain = self.load_terrain()

        before = self.source_hashes()

        for name, array in self.get_arrays(
            terrain
        ).items():

            with self.subTest(array=name):

                with self.assertRaises(ValueError):

                    array[1, 1] = 0

        self.assertEqual(
            self.source_hashes(),
            before,
        )


# ============================================================
# 8. Repeated loading and object independence
# ============================================================

class TestTerrainLoadingIndependence(TerrainLoaderFixture):

    @staticmethod
    def get_arrays(terrain):

        return {
            "elevation": terrain.elevation,
            "linear": terrain.linear_feature_mask,
            "valid": terrain.terrain_grid.valid_mask,
            "blocked": (
                terrain.terrain_grid.inaccessible_mask
            ),
        }

    def test_repeated_load_returns_distinct_containers(self):

        first = self.load_terrain()
        second = self.load_terrain()

        self.assertIsNot(first, second)

    def test_repeated_load_returns_distinct_grid_specs(self):

        first = self.load_terrain()
        second = self.load_terrain()

        self.assertIsNot(
            first.grid_spec,
            second.grid_spec,
        )

        self.assertEqual(
            first.grid_spec,
            second.grid_spec,
        )

    def test_repeated_load_returns_distinct_configs(self):

        first = self.load_terrain()
        second = self.load_terrain()

        self.assertIsNot(
            first.config,
            second.config,
        )

        self.assertEqual(
            first.config,
            second.config,
        )

    def test_repeated_load_returns_distinct_movement_grids(self):

        first = self.load_terrain()
        second = self.load_terrain()

        self.assertIsNot(
            first.terrain_grid,
            second.terrain_grid,
        )

    def test_repeated_load_returns_distinct_arrays(self):

        first = self.get_arrays(
            self.load_terrain()
        )

        second = self.get_arrays(
            self.load_terrain()
        )

        for name in first:

            with self.subTest(array=name):

                self.assertIsNot(
                    first[name],
                    second[name],
                )

    def test_repeated_load_arrays_do_not_share_memory(self):

        first = self.get_arrays(
            self.load_terrain()
        )

        second = self.get_arrays(
            self.load_terrain()
        )

        for first_name, first_array in first.items():

            for second_name, second_array in second.items():

                with self.subTest(
                    first=first_name,
                    second=second_name,
                ):

                    self.assertFalse(
                        np.shares_memory(
                            first_array,
                            second_array,
                        )
                    )

    def test_arrays_within_container_do_not_share_memory(self):

        arrays = list(
            self.get_arrays(
                self.load_terrain()
            ).items()
        )

        for i, (first_name, first_array) in enumerate(
            arrays
        ):

            for second_name, second_array in arrays[i + 1:]:

                with self.subTest(
                    first=first_name,
                    second=second_name,
                ):

                    self.assertFalse(
                        np.shares_memory(
                            first_array,
                            second_array,
                        )
                    )

    def test_repeated_load_array_values_are_identical(self):

        first = self.get_arrays(
            self.load_terrain()
        )

        second = self.get_arrays(
            self.load_terrain()
        )

        for name in first:

            with self.subTest(array=name):

                np.testing.assert_array_equal(
                    first[name],
                    second[name],
                )

                self.assertEqual(
                    first[name].dtype,
                    second[name].dtype,
                )

    def test_repeated_load_preserves_array_protection(self):

        for repetition in range(3):

            terrain = self.load_terrain()

            for name, array in self.get_arrays(
                terrain
            ).items():

                with self.subTest(
                    repetition=repetition,
                    array=name,
                ):

                    self.assertFalse(
                        array.flags.writeable
                    )

    def test_repeated_load_returns_distinct_metadata(self):

        first = self.load_terrain()
        second = self.load_terrain()

        self.assertIsNot(
            first.metadata,
            second.metadata,
        )

        self.assertEqual(
            first.metadata,
            second.metadata,
        )

    def test_nested_source_metadata_is_independent(self):

        first = self.load_terrain()
        second = self.load_terrain()

        first_sources = first.metadata["sources"]
        second_sources = second.metadata["sources"]

        self.assertIsNot(
            first_sources,
            second_sources,
        )

        for name in (
            "terrain",
            "osm_grid",
            "elevation_features",
        ):

            with self.subTest(source=name):

                self.assertIsNot(
                    first_sources[name],
                    second_sources[name],
                )

                self.assertEqual(
                    first_sources[name],
                    second_sources[name],
                )

    def test_metadata_mutation_is_local(self):

        first = self.load_terrain()
        second = self.load_terrain()

        first.metadata["test_marker"] = "local-change"

        self.assertNotIn(
            "test_marker",
            second.metadata,
        )

        third = self.load_terrain()

        self.assertNotIn(
            "test_marker",
            third.metadata,
        )

    def test_nested_metadata_mutation_is_local(self):

        first = self.load_terrain()
        second = self.load_terrain()

        expected_hash = second.metadata[
            "sources"
        ]["terrain"]["sha256"]

        first.metadata[
            "sources"
        ]["terrain"]["sha256"] = "0" * 64

        self.assertEqual(
            second.metadata[
                "sources"
            ]["terrain"]["sha256"],
            expected_hash,
        )

        third = self.load_terrain()

        self.assertEqual(
            third.metadata[
                "sources"
            ]["terrain"]["sha256"],
            expected_hash,
        )

    def test_metadata_mutation_does_not_modify_arrays(self):

        terrain = self.load_terrain()

        arrays = self.get_arrays(terrain)

        before = {
            name: array.copy()
            for name, array in arrays.items()
        }

        terrain.metadata["test_marker"] = True

        terrain.metadata[
            "sources"
        ]["terrain"]["sha256"] = "0" * 64

        for name, array in arrays.items():

            with self.subTest(array=name):

                np.testing.assert_array_equal(
                    array,
                    before[name],
                )

                self.assertFalse(
                    array.flags.writeable
                )

    def test_metadata_mutation_does_not_modify_files(self):

        terrain = self.load_terrain()

        before = self.source_hashes()

        terrain.metadata["test_marker"] = True

        terrain.metadata[
            "sources"
        ]["terrain"]["sha256"] = "0" * 64

        self.assertEqual(
            self.source_hashes(),
            before,
        )

    def test_repeated_loading_preserves_source_files(self):

        before = self.source_hashes()

        for repetition in range(5):

            with self.subTest(
                repetition=repetition
            ):

                terrain = self.load_terrain()

                self.assertIsInstance(
                    terrain,
                    ABMTerrain,
                )

                self.assertEqual(
                    self.source_hashes(),
                    before,
                )


# ============================================================
# 9. Geographic and agent coordinate conversion
# ============================================================

class TestTerrainCoordinateConversion(TerrainLoaderFixture):

    def setUp(self):

        super().setUp()

        self.terrain = self.load_terrain()

    def test_lonlat_to_agent_xy_returns_tuple(self):

        lon, lat = self.spec.to_lonlat(
            500015.0,
            4180025.0,
        )

        result = lonlat_to_agent_xy(
            self.terrain,
            lon,
            lat,
        )

        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 2)
        self.assertEqual(result, (1, 2))

    def test_agent_coordinates_are_python_integers(self):

        lon, lat = self.spec.to_lonlat(
            500035.0,
            4180035.0,
        )

        x, y = lonlat_to_agent_xy(
            self.terrain,
            lon,
            lat,
        )

        self.assertIs(type(x), int)
        self.assertIs(type(y), int)

        self.assertEqual((x, y), (3, 1))

    def test_agent_xy_to_lonlat_returns_tuple(self):

        result = agent_xy_to_lonlat(
            self.terrain,
            1,
            2,
        )

        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 2)

    def test_geographic_coordinates_are_python_floats(self):

        lon, lat = agent_xy_to_lonlat(
            self.terrain,
            1,
            2,
        )

        self.assertIs(type(lon), float)
        self.assertIs(type(lat), float)

        self.assertTrue(math.isfinite(lon))
        self.assertTrue(math.isfinite(lat))

        self.assertTrue(-180.0 <= lon <= 180.0)
        self.assertTrue(-90.0 <= lat <= 90.0)

    def test_row_column_order_is_preserved(self):

        projected_x = 500035.0
        projected_y = 4180035.0

        lon, lat = self.spec.to_lonlat(
            projected_x,
            projected_y,
        )

        self.assertEqual(
            self.spec.lonlat_to_cell(lon, lat),
            (1, 3),
        )

        self.assertEqual(
            lonlat_to_agent_xy(
                self.terrain,
                lon,
                lat,
            ),
            (3, 1),
        )

    def test_reverse_conversion_preserves_xy_order(self):

        lon, lat = agent_xy_to_lonlat(
            self.terrain,
            3,
            1,
        )

        px, py = self.spec.to_projected(
            lon,
            lat,
        )

        self.assertAlmostEqual(
            px,
            500035.0,
            delta=1e-6,
        )

        self.assertAlmostEqual(
            py,
            4180035.0,
            delta=1e-6,
        )

    def test_all_cell_centers_convert_correctly(self):

        for y in range(5):

            for x in range(5):

                with self.subTest(x=x, y=y):

                    px = 500000.0 + (x + 0.5) * 10.0
                    py = 4180050.0 - (y + 0.5) * 10.0

                    lon, lat = self.spec.to_lonlat(
                        px,
                        py,
                    )

                    self.assertEqual(
                        lonlat_to_agent_xy(
                            self.terrain,
                            lon,
                            lat,
                        ),
                        (x, y),
                    )

    def test_all_reverse_conversions_match_cell_centers(self):

        for y in range(5):

            for x in range(5):

                with self.subTest(x=x, y=y):

                    lon, lat = agent_xy_to_lonlat(
                        self.terrain,
                        x,
                        y,
                    )

                    px, py = self.spec.to_projected(
                        lon,
                        lat,
                    )

                    expected_x = (
                        500000.0 + (x + 0.5) * 10.0
                    )

                    expected_y = (
                        4180050.0 - (y + 0.5) * 10.0
                    )

                    self.assertAlmostEqual(
                        px,
                        expected_x,
                        delta=1e-6,
                    )

                    self.assertAlmostEqual(
                        py,
                        expected_y,
                        delta=1e-6,
                    )

    def test_all_cells_round_trip(self):

        for y in range(5):

            for x in range(5):

                with self.subTest(x=x, y=y):

                    lon, lat = agent_xy_to_lonlat(
                        self.terrain,
                        x,
                        y,
                    )

                    actual = lonlat_to_agent_xy(
                        self.terrain,
                        lon,
                        lat,
                    )

                    self.assertEqual(
                        actual,
                        (x, y),
                    )

    def test_corner_cells_round_trip(self):

        corners = (
            (0, 0),
            (4, 0),
            (0, 4),
            (4, 4),
        )

        for x, y in corners:

            with self.subTest(x=x, y=y):

                lon, lat = agent_xy_to_lonlat(
                    self.terrain,
                    x,
                    y,
                )

                self.assertEqual(
                    lonlat_to_agent_xy(
                        self.terrain,
                        lon,
                        lat,
                    ),
                    (x, y),
                )

    def test_invalid_terrain_coordinates_are_preserved(self):

        self.assertFalse(
            self.terrain.terrain_grid.valid_mask[0, 0]
        )

        lon, lat = agent_xy_to_lonlat(
            self.terrain,
            0,
            0,
        )

        self.assertEqual(
            lonlat_to_agent_xy(
                self.terrain,
                lon,
                lat,
            ),
            (0, 0),
        )

    def test_river_interior_coordinates_are_preserved(self):

        self.assertFalse(
            self.terrain.terrain_grid.is_accessible(
                3, 1
            )
        )

        lon, lat = agent_xy_to_lonlat(
            self.terrain,
            3,
            1,
        )

        self.assertEqual(
            lonlat_to_agent_xy(
                self.terrain,
                lon,
                lat,
            ),
            (3, 1),
        )

    def test_lake_interior_coordinates_are_preserved(self):

        self.assertFalse(
            self.terrain.terrain_grid.is_accessible(
                4, 3
            )
        )

        lon, lat = agent_xy_to_lonlat(
            self.terrain,
            4,
            3,
        )

        self.assertEqual(
            lonlat_to_agent_xy(
                self.terrain,
                lon,
                lat,
            ),
            (4, 3),
        )

    def test_linear_feature_coordinates_are_preserved(self):

        self.assertTrue(
            self.terrain.linear_feature_mask[2, 3]
        )

        lon, lat = agent_xy_to_lonlat(
            self.terrain,
            3,
            2,
        )

        self.assertEqual(
            lonlat_to_agent_xy(
                self.terrain,
                lon,
                lat,
            ),
            (3, 2),
        )

    def test_numpy_integer_coordinates_are_supported(self):

        expected = agent_xy_to_lonlat(
            self.terrain,
            3,
            1,
        )

        for dtype in (
            np.int32,
            np.int64,
            np.uint32,
            np.uint64,
        ):

            with self.subTest(dtype=dtype):

                actual = agent_xy_to_lonlat(
                    self.terrain,
                    dtype(3),
                    dtype(1),
                )

                self.assertEqual(
                    actual,
                    expected,
                )

    def test_numpy_float_coordinates_are_supported(self):

        lon, lat = agent_xy_to_lonlat(
            self.terrain,
            3,
            1,
        )

        result = lonlat_to_agent_xy(
            self.terrain,
            np.float64(lon),
            np.float64(lat),
        )

        self.assertEqual(
            result,
            (3, 1),
        )

    def test_repeated_conversion_is_deterministic(self):

        expected = agent_xy_to_lonlat(
            self.terrain,
            3,
            1,
        )

        for repetition in range(10):

            with self.subTest(repetition=repetition):

                actual = agent_xy_to_lonlat(
                    self.terrain,
                    3,
                    1,
                )

                self.assertEqual(actual, expected)

                self.assertEqual(
                    lonlat_to_agent_xy(
                        self.terrain,
                        *actual,
                    ),
                    (3, 1),
                )

    def test_coordinate_conversion_preserves_arrays(self):

        arrays = (
            self.terrain.elevation,
            self.terrain.linear_feature_mask,
            self.terrain.terrain_grid.valid_mask,
            self.terrain.terrain_grid.inaccessible_mask,
        )

        before = [
            array.copy()
            for array in arrays
        ]

        for y in range(5):

            for x in range(5):

                lon, lat = agent_xy_to_lonlat(
                    self.terrain,
                    x,
                    y,
                )

                lonlat_to_agent_xy(
                    self.terrain,
                    lon,
                    lat,
                )

        for original, expected in zip(
            arrays,
            before,
        ):

            np.testing.assert_array_equal(
                original,
                expected,
            )

            self.assertFalse(
                original.flags.writeable
            )

    def test_coordinate_conversion_preserves_source_files(self):

        before = self.source_hashes()

        for y in range(5):

            for x in range(5):

                lon, lat = agent_xy_to_lonlat(
                    self.terrain,
                    x,
                    y,
                )

                lonlat_to_agent_xy(
                    self.terrain,
                    lon,
                    lat,
                )

        self.assertEqual(
            self.source_hashes(),
            before,
        )


# ============================================================
# 10. Spatial boundary conditions
# ============================================================

class TestTerrainCoordinateBoundaries(TerrainLoaderFixture):

    def setUp(self):

        super().setUp()

        self.terrain = self.load_terrain()

        (
            self.west,
            self.south,
            self.east,
            self.north,
        ) = self.spec.extent

        self.mid_x = (
            self.west + self.east
        ) / 2.0

        self.mid_y = (
            self.south + self.north
        ) / 2.0

        self.epsilon = 0.001

    def convert_projected(self, px, py):

        lon, lat = self.spec.to_lonlat(
            px,
            py,
        )

        return lonlat_to_agent_xy(
            self.terrain,
            lon,
            lat,
        )

    def test_exact_projected_west_boundary_is_included(self):

        self.assertEqual(
            self.spec.projected_to_cell(
                self.west,
                self.mid_y,
            ),
            (2, 0),
        )

    def test_exact_projected_north_boundary_is_included(self):

        self.assertEqual(
            self.spec.projected_to_cell(
                self.mid_x,
                self.north,
            ),
            (0, 2),
        )

    def test_exact_projected_east_boundary_is_excluded(self):

        self.assertIsNone(
            self.spec.projected_to_cell(
                self.east,
                self.mid_y,
            )
        )

    def test_exact_projected_south_boundary_is_excluded(self):

        self.assertIsNone(
            self.spec.projected_to_cell(
                self.mid_x,
                self.south,
            )
        )

    def test_exact_projected_corner_policy(self):

        corners = (
            (self.west, self.north, (0, 0)),
            (self.east, self.north, None),
            (self.west, self.south, None),
            (self.east, self.south, None),
        )

        for px, py, expected in corners:

            with self.subTest(px=px, py=py):

                self.assertEqual(
                    self.spec.projected_to_cell(
                        px,
                        py,
                    ),
                    expected,
                )

    def test_just_inside_west_boundary(self):

        self.assertEqual(
            self.convert_projected(
                self.west + self.epsilon,
                self.mid_y,
            ),
            (0, 2),
        )

    def test_just_inside_east_boundary(self):

        self.assertEqual(
            self.convert_projected(
                self.east - self.epsilon,
                self.mid_y,
            ),
            (4, 2),
        )

    def test_just_inside_north_boundary(self):

        self.assertEqual(
            self.convert_projected(
                self.mid_x,
                self.north - self.epsilon,
            ),
            (2, 0),
        )

    def test_just_inside_south_boundary(self):

        self.assertEqual(
            self.convert_projected(
                self.mid_x,
                self.south + self.epsilon,
            ),
            (2, 4),
        )

    def test_just_outside_west_boundary(self):

        self.assertIsNone(
            self.convert_projected(
                self.west - self.epsilon,
                self.mid_y,
            )
        )

    def test_just_outside_east_boundary(self):

        self.assertIsNone(
            self.convert_projected(
                self.east + self.epsilon,
                self.mid_y,
            )
        )

    def test_just_outside_north_boundary(self):

        self.assertIsNone(
            self.convert_projected(
                self.mid_x,
                self.north + self.epsilon,
            )
        )

    def test_just_outside_south_boundary(self):

        self.assertIsNone(
            self.convert_projected(
                self.mid_x,
                self.south - self.epsilon,
            )
        )

    def test_near_inside_corners(self):

        e = self.epsilon

        corners = (
            (self.west + e, self.north - e, (0, 0)),
            (self.east - e, self.north - e, (4, 0)),
            (self.west + e, self.south + e, (0, 4)),
            (self.east - e, self.south + e, (4, 4)),
        )

        for px, py, expected in corners:

            with self.subTest(px=px, py=py):

                self.assertEqual(
                    self.convert_projected(px, py),
                    expected,
                )

    def test_near_outside_corners(self):

        e = self.epsilon

        corners = (
            (self.west - e, self.north + e),
            (self.east + e, self.north + e),
            (self.west - e, self.south - e),
            (self.east + e, self.south - e),
        )

        for px, py in corners:

            with self.subTest(px=px, py=py):

                self.assertIsNone(
                    self.convert_projected(px, py)
                )

    def test_exact_internal_vertical_boundaries(self):

        for column in range(1, 5):

            px = self.west + column * 10.0

            with self.subTest(column=column):

                self.assertEqual(
                    self.spec.projected_to_cell(
                        px,
                        self.mid_y,
                    ),
                    (2, column),
                )

    def test_exact_internal_horizontal_boundaries(self):

        for row in range(1, 5):

            py = self.north - row * 10.0

            with self.subTest(row=row):

                self.assertEqual(
                    self.spec.projected_to_cell(
                        self.mid_x,
                        py,
                    ),
                    (row, 2),
                )

    def test_both_sides_of_internal_vertical_boundaries(self):

        for column in range(1, 5):

            px = self.west + column * 10.0

            with self.subTest(column=column):

                self.assertEqual(
                    self.convert_projected(
                        px - self.epsilon,
                        self.mid_y,
                    ),
                    (column - 1, 2),
                )

                self.assertEqual(
                    self.convert_projected(
                        px + self.epsilon,
                        self.mid_y,
                    ),
                    (column, 2),
                )

    def test_both_sides_of_internal_horizontal_boundaries(self):

        for row in range(1, 5):

            py = self.north - row * 10.0

            with self.subTest(row=row):

                self.assertEqual(
                    self.convert_projected(
                        self.mid_x,
                        py + self.epsilon,
                    ),
                    (2, row - 1),
                )

                self.assertEqual(
                    self.convert_projected(
                        self.mid_x,
                        py - self.epsilon,
                    ),
                    (2, row),
                )

    def test_far_outside_grid_returns_none(self):

        points = (
            (self.west - 1000.0, self.mid_y),
            (self.east + 1000.0, self.mid_y),
            (self.mid_x, self.north + 1000.0),
            (self.mid_x, self.south - 1000.0),
        )

        for px, py in points:

            with self.subTest(px=px, py=py):

                self.assertIsNone(
                    self.convert_projected(px, py)
                )


# ============================================================
# 11. Coordinate quantization accuracy
# ============================================================

class TestTerrainCoordinateQuantization(TerrainLoaderFixture):

    def setUp(self):

        super().setUp()

        self.terrain = self.load_terrain()

        self.max_error = (
            self.spec.cell_size_m / math.sqrt(2.0)
        )

        self.tolerance_m = 1e-6

    def quantize_projected_point(self, px, py):

        lon, lat = self.spec.to_lonlat(
            px,
            py,
        )

        xy = lonlat_to_agent_xy(
            self.terrain,
            lon,
            lat,
        )

        self.assertIsNotNone(xy)

        center_lon, center_lat = agent_xy_to_lonlat(
            self.terrain,
            *xy,
        )

        cx, cy = self.spec.to_projected(
            center_lon,
            center_lat,
        )

        error = math.hypot(
            cx - px,
            cy - py,
        )

        return xy, error

    def test_theoretical_quantization_bound(self):

        self.assertAlmostEqual(
            self.max_error,
            math.sqrt(50.0),
            delta=1e-12,
        )

    def test_cell_centers_have_negligible_error(self):

        for y in range(5):

            for x in range(5):

                px = 500000.0 + (x + 0.5) * 10.0
                py = 4180050.0 - (y + 0.5) * 10.0

                with self.subTest(x=x, y=y):

                    xy, error = (
                        self.quantize_projected_point(
                            px,
                            py,
                        )
                    )

                    self.assertEqual(xy, (x, y))

                    self.assertLessEqual(
                        error,
                        self.tolerance_m,
                    )

    def test_known_interior_offset(self):

        center_x = 500025.0
        center_y = 4180025.0

        xy, error = self.quantize_projected_point(
            center_x + 3.0,
            center_y + 4.0,
        )

        self.assertEqual(xy, (2, 2))

        self.assertAlmostEqual(
            error,
            5.0,
            delta=self.tolerance_m,
        )

    def test_different_points_in_same_cell_share_coordinates(self):

        points = (
            (500021.0, 4180021.0),
            (500025.0, 4180025.0),
            (500029.0, 4180029.0),
        )

        for px, py in points:

            with self.subTest(px=px, py=py):

                xy, error = (
                    self.quantize_projected_point(
                        px,
                        py,
                    )
                )

                self.assertEqual(xy, (2, 2))

                self.assertLessEqual(
                    error,
                    self.max_error + self.tolerance_m,
                )

    def test_near_cell_corners_respect_error_bound(self):

        offsets = (
            (-4.999, -4.999),
            (-4.999, 4.999),
            (4.999, -4.999),
            (4.999, 4.999),
        )

        expected_error = math.hypot(
            4.999,
            4.999,
        )

        for y in range(5):

            for x in range(5):

                cx = 500000.0 + (x + 0.5) * 10.0
                cy = 4180050.0 - (y + 0.5) * 10.0

                for dx, dy in offsets:

                    with self.subTest(
                        x=x,
                        y=y,
                        dx=dx,
                        dy=dy,
                    ):

                        xy, error = (
                            self.quantize_projected_point(
                                cx + dx,
                                cy + dy,
                            )
                        )

                        self.assertEqual(
                            xy,
                            (x, y),
                        )

                        self.assertAlmostEqual(
                            error,
                            expected_error,
                            delta=self.tolerance_m,
                        )

                        self.assertLessEqual(
                            error,
                            self.max_error
                            + self.tolerance_m,
                        )

    def test_random_interior_points_respect_error_bound(self):

        rng = np.random.default_rng(2022)

        for index in range(250):

            x = int(rng.integers(0, 5))
            y = int(rng.integers(0, 5))

            cx = 500000.0 + (x + 0.5) * 10.0
            cy = 4180050.0 - (y + 0.5) * 10.0

            dx, dy = rng.uniform(
                -4.999,
                4.999,
                size=2,
            )

            with self.subTest(index=index):

                xy, error = (
                    self.quantize_projected_point(
                        cx + dx,
                        cy + dy,
                    )
                )

                self.assertEqual(
                    xy,
                    (x, y),
                )

                self.assertAlmostEqual(
                    error,
                    math.hypot(dx, dy),
                    delta=self.tolerance_m,
                )

                self.assertLessEqual(
                    error,
                    self.max_error
                    + self.tolerance_m,
                )

    def test_quantization_is_idempotent(self):

        for y in range(5):

            for x in range(5):

                with self.subTest(x=x, y=y):

                    first = agent_xy_to_lonlat(
                        self.terrain,
                        x,
                        y,
                    )

                    xy = lonlat_to_agent_xy(
                        self.terrain,
                        *first,
                    )

                    second = agent_xy_to_lonlat(
                        self.terrain,
                        *xy,
                    )

                    self.assertEqual(
                        xy,
                        (x, y),
                    )

                    self.assertEqual(
                        first,
                        second,
                    )


# ============================================================
# 12. Invalid coordinate input validation
# ============================================================

class TestTerrainInvalidCoordinates(TerrainLoaderFixture):

    def setUp(self):

        super().setUp()

        self.terrain = self.load_terrain()

        self.lon, self.lat = agent_xy_to_lonlat(
            self.terrain,
            2,
            2,
        )

    def test_forward_rejects_invalid_terrain_objects(self):

        invalid = (
            None,
            {},
            self.spec,
            self.terrain.config,
            self.terrain.terrain_grid,
            self.terrain.elevation,
        )

        for value in invalid:

            with self.subTest(type=type(value)):

                with self.assertRaisesRegex(
                    TypeError,
                    "terrain must be an ABMTerrain instance",
                ):

                    lonlat_to_agent_xy(
                        value,
                        self.lon,
                        self.lat,
                    )

    def test_reverse_rejects_invalid_terrain_objects(self):

        invalid = (
            None,
            {},
            self.spec,
            self.terrain.config,
            self.terrain.terrain_grid,
            self.terrain.elevation,
        )

        for value in invalid:

            with self.subTest(type=type(value)):

                with self.assertRaisesRegex(
                    TypeError,
                    "terrain must be an ABMTerrain instance",
                ):

                    agent_xy_to_lonlat(value, 2, 2)

    def test_rejects_invalid_longitude_types(self):

        invalid = (
            None,
            True,
            False,
            np.bool_(True),
            str(self.lon),
            complex(self.lon, 0),
            [self.lon],
            (self.lon,),
            np.array(self.lon),
        )

        for value in invalid:

            with self.subTest(type=type(value)):

                with self.assertRaisesRegex(
                    TypeError,
                    "longitude must be a real number",
                ):

                    lonlat_to_agent_xy(
                        self.terrain,
                        value,
                        self.lat,
                    )

    def test_rejects_invalid_latitude_types(self):

        invalid = (
            None,
            True,
            False,
            np.bool_(False),
            str(self.lat),
            complex(self.lat, 0),
            [self.lat],
            (self.lat,),
            np.array(self.lat),
        )

        for value in invalid:

            with self.subTest(type=type(value)):

                with self.assertRaisesRegex(
                    TypeError,
                    "latitude must be a real number",
                ):

                    lonlat_to_agent_xy(
                        self.terrain,
                        self.lon,
                        value,
                    )

    def test_rejects_nonfinite_longitudes(self):

        invalid = (
            float("nan"),
            float("inf"),
            float("-inf"),
            np.float64("nan"),
            np.float64("inf"),
            np.float64("-inf"),
        )

        for value in invalid:

            with self.subTest(value=value):

                with self.assertRaisesRegex(
                    ValueError,
                    "longitude must be finite",
                ):

                    lonlat_to_agent_xy(
                        self.terrain,
                        value,
                        self.lat,
                    )

    def test_rejects_nonfinite_latitudes(self):

        invalid = (
            float("nan"),
            float("inf"),
            float("-inf"),
            np.float64("nan"),
            np.float64("inf"),
            np.float64("-inf"),
        )

        for value in invalid:

            with self.subTest(value=value):

                with self.assertRaisesRegex(
                    ValueError,
                    "latitude must be finite",
                ):

                    lonlat_to_agent_xy(
                        self.terrain,
                        self.lon,
                        value,
                    )

    def test_rejects_overflowing_longitudes(self):

        for value in (10**400, -(10**400)):

            with self.assertRaisesRegex(
                ValueError,
                "longitude must be finite",
            ):

                lonlat_to_agent_xy(
                    self.terrain,
                    value,
                    self.lat,
                )

    def test_rejects_overflowing_latitudes(self):

        for value in (10**400, -(10**400)):

            with self.assertRaisesRegex(
                ValueError,
                "latitude must be finite",
            ):

                lonlat_to_agent_xy(
                    self.terrain,
                    self.lon,
                    value,
                )

    def test_rejects_longitudes_outside_global_range(self):

        invalid = (
            -180.000001,
            180.000001,
            -181.0,
            181.0,
            360.0,
        )

        for value in invalid:

            with self.subTest(value=value):

                with self.assertRaisesRegex(
                    ValueError,
                    "longitude must be between -180 and 180",
                ):

                    lonlat_to_agent_xy(
                        self.terrain,
                        value,
                        self.lat,
                    )

    def test_rejects_latitudes_outside_global_range(self):

        invalid = (
            -90.000001,
            90.000001,
            -91.0,
            91.0,
            180.0,
        )

        for value in invalid:

            with self.subTest(value=value):

                with self.assertRaisesRegex(
                    ValueError,
                    "latitude must be between -90 and 90",
                ):

                    lonlat_to_agent_xy(
                        self.terrain,
                        self.lon,
                        value,
                    )

    def test_global_longitude_boundaries_are_valid(self):

        for lon in (-180.0, 180.0):

            with self.subTest(lon=lon):

                self.assertIsNone(
                    lonlat_to_agent_xy(
                        self.terrain,
                        lon,
                        self.lat,
                    )
                )

    def test_global_latitude_boundaries_are_valid(self):

        for lat in (-90.0, 90.0):

            with self.subTest(lat=lat):

                self.assertIsNone(
                    lonlat_to_agent_xy(
                        self.terrain,
                        self.lon,
                        lat,
                    )
                )

    def test_rejects_invalid_agent_x_types(self):

        invalid = (
            None,
            True,
            False,
            np.bool_(True),
            2.0,
            2.5,
            np.float64(2.0),
            float("nan"),
            float("inf"),
            float("-inf"),
            "2",
            2 + 0j,
            [2],
            np.array(2),
        )

        for value in invalid:

            with self.subTest(type=type(value)):

                with self.assertRaisesRegex(
                    TypeError,
                    "x must be an integer",
                ):

                    agent_xy_to_lonlat(
                        self.terrain,
                        value,
                        2,
                    )

    def test_rejects_invalid_agent_y_types(self):

        invalid = (
            None,
            True,
            False,
            np.bool_(False),
            2.0,
            2.5,
            np.float64(2.0),
            float("nan"),
            float("inf"),
            float("-inf"),
            "2",
            2 + 0j,
            [2],
            np.array(2),
        )

        for value in invalid:

            with self.subTest(type=type(value)):

                with self.assertRaisesRegex(
                    TypeError,
                    "y must be an integer",
                ):

                    agent_xy_to_lonlat(
                        self.terrain,
                        2,
                        value,
                    )

    def test_rejects_agent_x_outside_grid(self):

        invalid = (
            -1,
            5,
            100,
            10**400,
            np.int64(-1),
            np.uint64(2**64 - 1),
        )

        for value in invalid:

            with self.subTest(value=value):

                with self.assertRaisesRegex(
                    ValueError,
                    "Agent coordinates are outside the grid",
                ):

                    agent_xy_to_lonlat(
                        self.terrain,
                        value,
                        2,
                    )

    def test_rejects_agent_y_outside_grid(self):

        invalid = (
            -1,
            5,
            100,
            10**400,
            np.int64(-1),
            np.uint64(2**64 - 1),
        )

        for value in invalid:

            with self.subTest(value=value):

                with self.assertRaisesRegex(
                    ValueError,
                    "Agent coordinates are outside the grid",
                ):

                    agent_xy_to_lonlat(
                        self.terrain,
                        2,
                        value,
                    )

    def test_recovers_after_forward_conversion_failure(self):

        with self.assertRaises(ValueError):

            lonlat_to_agent_xy(
                self.terrain,
                float("nan"),
                self.lat,
            )

        self.assertEqual(
            lonlat_to_agent_xy(
                self.terrain,
                self.lon,
                self.lat,
            ),
            (2, 2),
        )

    def test_recovers_after_reverse_conversion_failure(self):

        with self.assertRaises(ValueError):

            agent_xy_to_lonlat(
                self.terrain,
                -1,
                2,
            )

        self.assertEqual(
            agent_xy_to_lonlat(
                self.terrain,
                2,
                2,
            ),
            (self.lon, self.lat),
        )

    def test_failed_conversions_preserve_terrain(self):

        arrays = (
            self.terrain.elevation,
            self.terrain.linear_feature_mask,
            self.terrain.terrain_grid.valid_mask,
            self.terrain.terrain_grid.inaccessible_mask,
        )

        before = [
            array.copy()
            for array in arrays
        ]

        metadata_before = json.loads(
            json.dumps(self.terrain.metadata)
        )

        hashes_before = self.source_hashes()

        with self.assertRaises(TypeError):

            lonlat_to_agent_xy(
                self.terrain,
                "invalid",
                self.lat,
            )

        with self.assertRaises(ValueError):

            lonlat_to_agent_xy(
                self.terrain,
                self.lon,
                float("inf"),
            )

        with self.assertRaises(TypeError):

            agent_xy_to_lonlat(
                self.terrain,
                2.0,
                2,
            )

        with self.assertRaises(ValueError):

            agent_xy_to_lonlat(
                self.terrain,
                2,
                -1,
            )

        for array, expected in zip(arrays, before):

            np.testing.assert_array_equal(
                array,
                expected,
            )

            self.assertFalse(array.flags.writeable)

        self.assertEqual(
            self.terrain.metadata,
            metadata_before,
        )

        self.assertEqual(
            self.source_hashes(),
            hashes_before,
        )


# ============================================================
# 13. Invalid terrain files and spatial consistency
# ============================================================

class TestTerrainInvalidFiles(TerrainLoaderFixture):

    def rewrite_npz(self, source, filename, **updates):

        destination = self.root / filename

        with np.load(
            source,
            allow_pickle=False,
        ) as data:

            arrays = {
                key: data[key]
                for key in data.files
            }

        arrays.update(updates)

        np.savez_compressed(
            destination,
            **arrays,
        )

        return destination

    def test_rejects_none_paths(self):

        for argument in self.load_kwargs:

            with self.subTest(argument=argument):

                with self.assertRaises(TypeError):

                    self.load_terrain(
                        **{argument: None}
                    )

    def test_rejects_integer_paths(self):

        for argument in self.load_kwargs:

            with self.subTest(argument=argument):

                with self.assertRaises(TypeError):

                    self.load_terrain(
                        **{argument: 123}
                    )

    def test_rejects_missing_grid_file(self):

        missing = self.root / "missing-grid.json"

        self.assertFalse(missing.exists())

        with self.assertRaises(FileNotFoundError):

            self.load_terrain(
                grid_path=missing,
            )

    def test_rejects_missing_model_map_file(self):

        missing = self.root / "missing-model-map.npz"

        self.assertFalse(missing.exists())

        with self.assertRaises(FileNotFoundError):

            self.load_terrain(
                model_map_path=missing,
            )

    def test_rejects_malformed_grid_json(self):

        malformed = self.root / "malformed-grid.json"

        malformed.write_text(
            '{"grid_id": ',
            encoding="utf-8",
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                grid_path=malformed,
            )

    def test_rejects_rectangular_grid_file(self):

        rectangular = replace(
            self.spec,
            columns=self.spec.columns + 1,
        )

        path = self.root / "rectangular-grid.json"

        path.write_text(
            json.dumps(rectangular.to_dict()),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(
            ValueError,
            "requires a square grid",
        ):

            self.load_terrain(
                grid_path=path,
            )

    def test_rejects_grid_with_different_origin(self):

        shifted = replace(
            self.spec,
            origin_x=self.spec.origin_x + 10.0,
        )

        path = self.root / "shifted-grid.json"

        path.write_text(
            json.dumps(shifted.to_dict()),
            encoding="utf-8",
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                grid_path=path,
            )

    def test_rejects_grid_with_different_cell_size(self):

        resized = replace(
            self.spec,
            cell_size_m=self.spec.cell_size_m * 2,
        )

        path = self.root / "resized-grid.json"

        path.write_text(
            json.dumps(resized.to_dict()),
            encoding="utf-8",
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                grid_path=path,
            )

    def test_rejects_grid_with_different_dimensions(self):

        resized = replace(
            self.spec,
            rows=self.spec.rows + 1,
            columns=self.spec.columns + 1,
        )

        path = self.root / "different-shape-grid.json"

        path.write_text(
            json.dumps(resized.to_dict()),
            encoding="utf-8",
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                grid_path=path,
            )

    def test_rejects_grid_with_different_crs(self):

        changed = replace(
            self.spec,
            crs="EPSG:32610",
        )

        path = self.root / "different-crs-grid.json"

        path.write_text(
            json.dumps(changed.to_dict()),
            encoding="utf-8",
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                grid_path=path,
            )

    def test_rejects_non_npz_terrain_file(self):

        path = self.root / "invalid-terrain.npz"

        path.write_bytes(
            b"not a valid NPZ archive"
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                terrain_path=path,
            )

    def test_rejects_non_npz_model_map_file(self):

        path = self.root / "invalid-model-map.npz"

        path.write_bytes(
            b"not a valid NPZ archive"
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                model_map_path=path,
            )

    def test_rejects_terrain_with_missing_array(self):

        path = self.root / "missing-elevation.npz"

        with np.load(
            self.terrain_path,
            allow_pickle=False,
        ) as data:

            arrays = {
                key: data[key]
                for key in data.files
                if key != "elevation_m"
            }

        np.savez_compressed(path, **arrays)

        with self.assertRaises(ValueError):

            self.load_terrain(
                terrain_path=path,
            )

    def test_rejects_terrain_with_wrong_elevation_shape(self):

        path = self.rewrite_npz(
            self.terrain_path,
            "wrong-elevation-shape.npz",
            elevation_m=np.zeros(
                (4, 5),
                dtype=np.float32,
            ),
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                terrain_path=path,
            )

    def test_rejects_terrain_with_wrong_valid_dtype(self):

        path = self.rewrite_npz(
            self.terrain_path,
            "wrong-valid-dtype.npz",
            valid=np.ones(
                self.spec.shape,
                dtype=np.uint8,
            ),
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                terrain_path=path,
            )

    def test_rejects_terrain_with_nonfinite_valid_elevation(self):

        elevation = self.elevation.copy()

        elevation[1, 1] = np.nan

        path = self.rewrite_npz(
            self.terrain_path,
            "nonfinite-elevation.npz",
            elevation_m=elevation,
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                terrain_path=path,
            )

    def test_rejects_model_map_with_missing_mask(self):

        path = self.root / "missing-linear-mask.npz"

        with np.load(
            self.model_map_path,
            allow_pickle=False,
        ) as data:

            arrays = {
                key: data[key]
                for key in data.files
                if key != "linear_feature_mask"
            }

        np.savez_compressed(path, **arrays)

        with self.assertRaises(ValueError):

            self.load_terrain(
                model_map_path=path,
            )

    def test_rejects_model_map_with_wrong_linear_shape(self):

        path = self.rewrite_npz(
            self.model_map_path,
            "wrong-linear-shape.npz",
            linear_feature_mask=np.zeros(
                (4, 5),
                dtype=bool,
            ),
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                model_map_path=path,
            )

    def test_rejects_model_map_with_wrong_blocked_shape(self):

        path = self.rewrite_npz(
            self.model_map_path,
            "wrong-blocked-shape.npz",
            inaccessible_mask=np.zeros(
                (5, 4),
                dtype=bool,
            ),
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                model_map_path=path,
            )

    def test_rejects_model_map_with_wrong_linear_dtype(self):

        path = self.rewrite_npz(
            self.model_map_path,
            "wrong-linear-dtype.npz",
            linear_feature_mask=np.zeros(
                self.spec.shape,
                dtype=np.uint8,
            ),
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                model_map_path=path,
            )

    def test_rejects_model_map_with_wrong_blocked_dtype(self):

        path = self.rewrite_npz(
            self.model_map_path,
            "wrong-blocked-dtype.npz",
            inaccessible_mask=np.zeros(
                self.spec.shape,
                dtype=np.uint8,
            ),
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                model_map_path=path,
            )

    def test_rejects_model_map_with_malformed_metadata(self):

        path = self.rewrite_npz(
            self.model_map_path,
            "malformed-model-metadata.npz",
            metadata=np.array('{"invalid": '),
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                model_map_path=path,
            )

    def test_rejects_unsupported_model_map_schema(self):

        with np.load(
            self.model_map_path,
            allow_pickle=False,
        ) as data:

            metadata = json.loads(
                data["metadata"].item()
            )

        metadata["model_map_schema_version"] = 999

        path = self.rewrite_npz(
            self.model_map_path,
            "unsupported-schema.npz",
            metadata=np.array(
                json.dumps(metadata)
            ),
        )

        with self.assertRaises(ValueError):

            self.load_terrain(
                model_map_path=path,
            )

    def test_recovers_after_invalid_file_failure(self):

        before = self.source_hashes()

        path = self.root / "invalid-recovery-map.npz"

        path.write_bytes(b"invalid archive")

        with self.assertRaises(ValueError):

            self.load_terrain(
                model_map_path=path,
            )

        terrain = self.load_terrain()

        self.assertIsInstance(
            terrain,
            ABMTerrain,
        )

        np.testing.assert_array_equal(
            terrain.elevation,
            self.elevation,
        )

        np.testing.assert_array_equal(
            terrain.linear_feature_mask,
            self.expected_linear,
        )

        np.testing.assert_array_equal(
            terrain.terrain_grid.inaccessible_mask,
            self.expected_blocked,
        )

        self.assertEqual(
            self.source_hashes(),
            before,
        )


if __name__ == "__main__":

    unittest.main()
