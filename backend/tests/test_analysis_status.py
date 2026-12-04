import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from app.abm_preview import PreviewInputError, abm_preview, load_dem
from app.analysis_status import analysis_status


class AnalysisStatusTest(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "dem.npz"
        self.grid = {"schema_version": 1, "grid_id": "test", "crs": "EPSG:5179",
                     "origin_north_west": [0, 30], "rows": 3, "columns": 3, "cell_size_m": 10}
        self.metadata = {"terrain_schema_version": 1, "grid": self.grid,
                         "source": {"elevation_unit": "m", "version": "synthetic-v1"}}

    def write(self, **changes):
        arrays = {"elevation_m": np.arange(9).reshape(3, 3),
                  "slope_deg": np.zeros((3, 3)), "valid": np.ones((3, 3), bool),
                  "metadata": json.dumps(self.metadata)}
        arrays.update(changes)
        np.savez(self.path, **arrays)

    def test_missing_file_is_not_reported_as_connected_and_paths_are_private(self):
        result = analysis_status(self.grid, self.path)
        self.assertEqual(result["dem"]["state"], "missing")
        self.assertNotIn(str(self.path), json.dumps(result))

    def test_validity_mask_is_shared_with_model_and_summary_counts(self):
        valid = np.ones((3, 3), bool)
        valid[1, 1] = False
        self.write(valid=valid)
        dem = analysis_status(self.grid, self.path)["dem"]
        self.assertEqual(dem["state"], "ready")
        self.assertEqual((dem["valid_cells"], dem["total_cells"]), (8, 9))
        elevation, slope, _ = load_dem(self.grid, self.path)
        self.assertTrue(np.isnan(elevation[1, 1]) and np.isnan(slope[1, 1]))
        case = {"point": [15, 15], "lkp": [127, 37], "behavior": "ve", "hours": 1,
                "last_seen_utc": "2026-12-04T00:00:00.000Z"}
        with self.assertRaisesRegex(PreviewInputError, "고도·경사"):
            abm_preview(self.grid, case, samples=1, dem_path=self.path)

    def test_same_shape_from_another_grid_is_rejected(self):
        self.write()
        for changed in ({"grid_id": "other"}, {"crs": "EPSG:32611"},
                        {"origin_north_west": [10, 30]}, {"cell_size_m": 6}):
            with self.subTest(changed=changed):
                result = analysis_status({**self.grid, **changed}, self.path)
                self.assertEqual(result["dem"]["state"], "invalid")

    def test_invalid_arrays_masks_units_and_versions_are_rejected(self):
        for changes in ({"valid": np.zeros((3, 3), bool)}, {"valid": np.ones((3, 3), int)},
                        {"valid": np.ones((2, 3), bool)}, {"slope_deg": np.full((3, 3), np.nan)},
                        {"slope_deg": np.full((3, 3), 91)}, {"slope_deg": np.full((3, 3), -1)},
                        {"elevation_m": np.full((3, 3), np.inf)},
                        {"elevation_m": np.full((3, 3), "height")},
                        {"metadata": json.dumps({**self.metadata, "source": {"elevation_unit": "ft", "version": "v"}})},
                        {"metadata": json.dumps({**self.metadata, "source": {"elevation_unit": "m", "version": ""}})}):
            with self.subTest(changes=changes):
                self.write(**changes)
                self.assertEqual(analysis_status(self.grid, self.path)["dem"]["state"], "invalid")

    def test_corrupt_archive_and_missing_mask_are_invalid(self):
        self.path.write_bytes(b"not an npz")
        self.assertEqual(analysis_status(self.grid, self.path)["dem"]["state"], "invalid")
        np.savez(self.path, elevation_m=np.ones((3, 3)), slope_deg=np.zeros((3, 3)),
                 metadata=json.dumps(self.metadata))
        self.assertEqual(analysis_status(self.grid, self.path)["dem"]["state"], "invalid")
