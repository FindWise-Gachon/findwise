"""Integration tests for the 2022 model map pipeline and CLI.

Use the existing synthetic terrain fixture; never touch real incident data.
"""
import hashlib
import os
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

from . import map_builder as mb
from .terrain_loader import (
    load_abm_terrain, agent_xy_to_lonlat, lonlat_to_agent_xy,
)
from .test_terrain_loader import TerrainLoaderFixture


class IntegrationFixture(TerrainLoaderFixture):
    """Reuse the existing real-format sources and independent expected masks."""

    def setUp(self):
        super().setUp()
        self.output = self.root / "integration.npz"
        self.sources = {
            "terrain": self.terrain_path,
            "osm_grid": self.osm_grid_path,
            "elevation_features": self.elevation_features_path,
        }
        self.source_args = {name + "_path": path for name, path in self.sources.items()}
        self.original_hashes = self.hashes()

    def hashes(self):
        return {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (
            self.grid_path, self.terrain_path, self.osm_grid_path,
            self.elevation_features_path, self.vector_path, self.model_map_path,
        )}

    def build(self, **overrides):
        return mb.build_model_map(**{
            "grid": self.spec, "output_path": self.output,
            **self.source_args, **overrides,
        })

    def read_map(self, **overrides):
        return mb.load_model_map(self.output, **{
            "valid_mask": self.valid, "expected_grid": self.spec,
            **self.source_args, **overrides,
        })

    def assert_masks(self, linear, blocked):
        np.testing.assert_array_equal(linear, self.expected_linear)
        np.testing.assert_array_equal(blocked, self.expected_blocked)
        self.assertEqual(linear.dtype, np.dtype(bool))
        self.assertEqual(blocked.dtype, np.dtype(bool))

    def assert_no_output(self):
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".model-map-*")), [])


class TestModelMapPipeline(IntegrationFixture):
    def test_complete_build(self):
        linear, blocked, metadata = self.build()
        self.assert_masks(linear, blocked)
        self.assertTrue(self.output.is_file())
        self.assertEqual(metadata["grid"], self.spec.to_dict())
        self.assertEqual(self.hashes(), self.original_hashes)

    def test_source_hashes_recorded(self):
        _, _, metadata = self.build()
        for name, path in self.sources.items():
            with self.subTest(source=name):
                self.assertEqual(metadata["sources"][name]["sha256"], self.original_hashes[path])
                self.assertEqual(metadata["sources"][name]["filename"], path.name)

    def test_existing_output_rejected_before_loading(self):
        self.output.write_bytes(b"keep")
        with patch.object(mb, "load_elevation_feature_terrain") as loader:
            with self.assertRaises(FileExistsError):
                self.build()
            loader.assert_not_called()
        self.assertEqual(self.output.read_bytes(), b"keep")

    def test_invalid_output_suffix_before_loading(self):
        with patch.object(mb, "load_elevation_feature_terrain") as loader:
            with self.assertRaises(ValueError):
                self.build(output_path=self.root / "bad.json")
            loader.assert_not_called()
        self.assert_no_output()

    def test_missing_sources(self):
        for name in self.source_args:
            with self.subTest(source=name):
                with self.assertRaises(FileNotFoundError):
                    self.build(**{name: self.root / "missing.npz"})
                self.assert_no_output()

    def test_wrong_source_suffixes(self):
        for name in self.source_args:
            with self.subTest(source=name):
                with self.assertRaises(ValueError):
                    self.build(**{name: self.root / "wrong.json"})
                self.assert_no_output()

    def test_grid_mismatch(self):
        with self.assertRaises(ValueError):
            self.build(grid=replace(self.spec, origin_x=self.spec.origin_x + 10))
        self.assert_no_output()

    def test_corrupt_sources(self):
        corrupt = self.root / "corrupt.npz"
        corrupt.write_bytes(b"not an npz")
        for name in self.source_args:
            with self.subTest(source=name):
                with self.assertRaises(ValueError):
                    self.build(**{name: corrupt})
                self.assert_no_output()
        self.assertEqual(self.hashes(), self.original_hashes)

    def test_nested_output(self):
        path = self.root / "nested" / "maps" / "map.npz"
        self.build(output_path=path)
        self.assertTrue(path.is_file())


class TestModelMapSourceMutationDetection(IntegrationFixture):
    def check_mutations(self, after_metadata):
        original = mb.build_model_map_metadata
        for name, path in self.sources.items():
            with self.subTest(source=name, after_metadata=after_metadata):
                data = path.read_bytes()

                def mutate(*args, **kwargs):
                    if not after_metadata:
                        path.write_bytes(data + b"changed")
                    result = original(*args, **kwargs)
                    if after_metadata:
                        path.write_bytes(data + b"changed")
                    return result

                try:
                    with patch.object(mb, "build_model_map_metadata", side_effect=mutate):
                        with self.assertRaisesRegex(ValueError, "source changed during construction: " + name):
                            self.build()
                    self.assert_no_output()
                finally:
                    path.write_bytes(data)
                self.assertEqual(self.hashes(), self.original_hashes)

    def test_mutation_before_metadata(self):
        self.check_mutations(False)

    def test_mutation_after_metadata(self):
        self.check_mutations(True)

    def test_recovery_after_mutation(self):
        self.check_mutations(True)
        self.assert_masks(*self.build()[:2])


class TestModelMapRoundTrip(IntegrationFixture):
    def test_exact_round_trip(self):
        a, b, meta = self.build()
        c, d, loaded = self.read_map()
        np.testing.assert_array_equal(a, c)
        np.testing.assert_array_equal(b, d)
        self.assertEqual(meta, loaded)
        self.assert_masks(c, d)

    def test_repeat_build(self):
        a, b, meta = self.build()
        c, d, other = self.build(output_path=self.root / "second.npz")
        np.testing.assert_array_equal(a, c)
        np.testing.assert_array_equal(b, d)
        self.assertEqual({k:v for k,v in meta.items() if k != "created_at"},
                         {k:v for k,v in other.items() if k != "created_at"})
        self.assertFalse(np.shares_memory(a, c))
        self.assertFalse(np.shares_memory(b, d))
        self.assertEqual(self.hashes(), self.original_hashes)

    def test_loaded_arrays_independent(self):
        self.build()
        a, b, _ = self.read_map()
        c, d, _ = self.read_map()
        self.assertFalse(np.shares_memory(a, c))
        self.assertFalse(np.shares_memory(b, d))
        a[:] = False
        b[:] = False
        self.assert_masks(c, d)
        self.assert_masks(*self.read_map()[:2])


class TestModelMapTerrainIntegration(IntegrationFixture):
    def load_new(self):
        return load_abm_terrain(**{**self.load_kwargs, "model_map_path": self.output})

    def test_terrain_arrays(self):
        self.build()
        terrain = self.load_new()
        self.assert_masks(terrain.linear_feature_mask, terrain.terrain_grid.inaccessible_mask)
        np.testing.assert_array_equal(terrain.elevation, self.elevation)
        np.testing.assert_array_equal(terrain.terrain_grid.valid_mask, self.valid)
        self.assertEqual(terrain.grid_spec, self.spec)
        self.assertEqual(terrain.config.grid_shape, self.spec.shape)
        self.assertEqual(terrain.config.cell_size_m, 10)

    def test_accessibility_all_cells(self):
        self.build()
        terrain = self.load_new()
        for y, x in np.ndindex(self.spec.shape):
            with self.subTest(x=x, y=y):
                self.assertEqual(terrain.terrain_grid.is_accessible(x, y),
                                 bool(not self.expected_blocked[y, x]))

    def test_read_only_arrays(self):
        self.build()
        t = self.load_new()
        for array in (t.elevation, t.linear_feature_mask, t.terrain_grid.valid_mask,
                      t.terrain_grid.inaccessible_mask):
            self.assertFalse(array.flags.writeable)
            with self.assertRaises(ValueError):
                array[0, 0] = 0

    def test_coordinate_round_trip_all_cells(self):
        self.build()
        t = self.load_new()
        for y, x in np.ndindex(self.spec.shape):
            with self.subTest(x=x, y=y):
                lon, lat = agent_xy_to_lonlat(t, x, y)
                self.assertEqual(lonlat_to_agent_xy(t, lon, lat), (x, y))

    def test_metadata_and_sources_preserved(self):
        _, _, metadata = self.build()
        self.assertEqual(self.load_new().metadata, metadata)
        self.assertEqual(self.hashes(), self.original_hashes)


class TestModelMapCLI(IntegrationFixture):
    def cli(self, args):
        backend = Path(mb.__file__).resolve().parents[2]
        env = os.environ.copy()
        env["PYTHONPATH"] = str(backend) + os.pathsep + env.get("PYTHONPATH", "")
        return subprocess.run([sys.executable, "-m", "app.abm_reproduction.map_builder", *map(str, args)],
                              cwd=self.root, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=60)

    def args(self):
        return ["--grid", self.grid_path, "--terrain", self.terrain_path,
                "--osm-grid", self.osm_grid_path, "--elevation-features",
                self.elevation_features_path, "--output", self.output]

    def test_help(self):
        result = self.cli(["--help"])
        self.assertEqual(result.returncode, 0, result.stderr)
        for flag in self.args()[::2]:
            self.assertIn(flag, result.stdout)

    def test_missing_required_arguments(self):
        result = self.cli([])
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("required", result.stderr)
        self.assert_no_output()

    def test_success(self):
        result = self.cli(self.args())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("MODEL MAP CONSTRUCTION COMPLETED", result.stdout)
        self.assert_masks(*self.read_map()[:2])
        self.assertEqual(self.hashes(), self.original_hashes)

    def test_existing_output(self):
        self.output.write_bytes(b"keep")
        result = self.cli(self.args())
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FileExistsError", result.stderr)
        self.assertEqual(self.output.read_bytes(), b"keep")

    def test_missing_grid(self):
        args = self.args()
        args[1] = self.root / "missing.json"
        result = self.cli(args)
        self.assertNotEqual(result.returncode, 0)
        self.assert_no_output()

    def test_missing_source(self):
        args = self.args()
        args[3] = self.root / "missing.npz"
        result = self.cli(args)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FileNotFoundError", result.stderr)
        self.assert_no_output()


if __name__ == "__main__":
    unittest.main()
