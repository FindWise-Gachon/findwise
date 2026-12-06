"""Synthetic tests for export contracts and file ownership."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from . import probability_export as export
from .probability_storage import prepare_sparse_probability_map, get_probability_frame
from .test_probability_storage import make_map, options
from .test_simulation_runner import make_terrain


class TestProbabilityExport(unittest.TestCase):
    def setUp(self):
        self.terrain = make_terrain()
        self.sparse = prepare_sparse_probability_map(
            make_map(grid=self.terrain.grid_spec, ipp=(50, 50)), **options())
        self.case = dict(ipp_lonlat=self.sparse.grid_spec.to_lonlat(
            *self.sparse.grid_spec.cell_center(50, 50)), ipp_type='PLS',
            reference_utc='2026-01-01T00:00:00.000Z', reference_kind='demo')
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def timeline(self, **changes):
        return export.build_timeline_document(self.sparse, **(self.case | changes))

    def test_grid(self):
        self.assertEqual(export.build_grid_document(self.sparse), self.sparse.grid_spec.to_dict())

    def test_timeline(self):
        doc = self.timeline()
        self.assertEqual(doc['result_kind'], 'model')
        self.assertNotIn('abm_preview', doc)
        self.assertEqual(doc['grid'], self.sparse.grid_spec.to_dict())
        self.assertEqual(doc['abm_simulation']['num_agents'], self.sparse.num_agents)
        self.assertEqual(doc['abm_simulation']['master_seed'], self.sparse.metadata['master_seed'])
        self.assertEqual(doc['abm_simulation']['pmf'], self.sparse.metadata['pmf'])
        doc['abm_simulation']['pmf']['RW'] = -1
        self.assertNotEqual(doc['abm_simulation']['pmf'], self.sparse.metadata['pmf'])
        self.assertEqual(doc['lkp'], list(self.case['ipp_lonlat']))
        self.assertEqual([f['elapsed_seconds'] for f in doc['frames']], [0, 3596, 10800])
        for i, frame in enumerate(doc['frames']):
            dense = np.zeros(self.sparse.grid_shape)
            for index, mass in frame['cells']:
                dense.flat[index] = mass
            np.testing.assert_array_equal(dense, get_probability_frame(self.sparse, i))

    def test_bad_case(self):
        for changes in (dict(ipp_type='Unknown'), dict(reference_kind='unknown'),
                        dict(reference_utc='2026-01-01T00:00:00Z'),
                        dict(reference_utc='2026-02-30T00:00:00.000Z'),
                        dict(ipp_lonlat=(0, 0)), dict(ipp_lonlat=(True, 0)),
                        dict(ipp_lonlat=(float('nan'), 0))):
            with self.subTest(changes=changes), self.assertRaises((ValueError, TypeError)):
                self.timeline(**changes)

    def test_duplicate_time(self):
        self.sparse = prepare_sparse_probability_map(make_map(
            hours=(0., .0001), grid=self.terrain.grid_spec, ipp=(50, 50)), **options())
        with self.assertRaisesRegex(ValueError, 'strictly increasing'):
            self.timeline()

    def test_single_frame(self):
        self.sparse = prepare_sparse_probability_map(make_map(
            hours=(0.,), grid=self.terrain.grid_spec, ipp=(50, 50)), **options())
        with self.assertRaisesRegex(ValueError, 'two frames'):
            self.timeline()

    def test_metadata(self):
        doc = export.build_export_metadata(self.sparse, **self.case)
        self.assertEqual(doc['elapsed_seconds'], self.sparse.elapsed_seconds.tolist())
        self.assertEqual(doc['target_steps'], self.sparse.target_steps.tolist())
        self.assertEqual(doc['case']['reference_kind'], 'demo')
        doc['probability_metadata']['case_id'] = 'changed'
        self.assertEqual(self.sparse.metadata['case_id'], 'SYNTHETIC')

    def test_json_files(self):
        for name, writer, args in (
            ('grid', export.save_grid_json, {}), ('timeline', export.save_timeline_json, self.case),
            ('case', export.save_case_json, self.case), ('metadata', export.save_export_metadata, self.case)):
            path = self.root / (name + '.json')
            writer(path, self.sparse, **args)
            before = path.read_bytes()
            self.assertIsInstance(json.loads(before), dict)
            with self.assertRaises(FileExistsError):
                writer(path, self.sparse, **args)
            self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(list(self.root.iterdir())), 4)

    def test_size_limit(self):
        with patch.object(export, 'MAX_TIMELINE_BYTES', 1):
            with self.assertRaisesRegex(ValueError, 'size limit'):
                export.save_timeline_json(self.root / 'timeline.json', self.sparse, **self.case)
        self.assertFalse(list(self.root.iterdir()))

    def test_publish_failure_cleanup(self):
        with patch.object(export.os, 'link', side_effect=OSError('test failure')):
            with self.assertRaises(OSError):
                export.save_grid_json(self.root / 'grid.json', self.sparse)
        self.assertFalse(list(self.root.iterdir()))

    def test_mask_roundtrip(self):
        path = self.root / 'terrain.npz'
        export.save_terrain_masks(path, self.sparse, self.terrain)
        masks, metadata = export.load_terrain_masks(path, expected_grid=self.sparse.grid_spec)
        for key, original in zip(export.MASK_KEYS, (self.terrain.terrain_grid.valid_mask,
                self.terrain.terrain_grid.inaccessible_mask, self.terrain.linear_feature_mask)):
            np.testing.assert_array_equal(masks[key], original)
            self.assertFalse(masks[key].flags.writeable)
        self.assertEqual(metadata['grid'], self.sparse.grid_spec.to_dict())
        with self.assertRaises(FileExistsError):
            export.save_terrain_masks(path, self.sparse, self.terrain)

    def test_mask_wrong_grid(self):
        path = self.root / 'terrain.npz'
        export.save_terrain_masks(path, self.sparse, self.terrain)
        with self.assertRaises(ValueError):
            export.load_terrain_masks(path, expected_grid=make_terrain(20.).grid_spec)

    def test_mask_tampering(self):
        path = self.root / 'terrain.npz'
        export.save_terrain_masks(path, self.sparse, self.terrain)
        with np.load(path, allow_pickle=False) as archive:
            arrays = {k: archive[k] for k in archive.files}
        arrays['linear_feature_mask'][50, 50] = False
        np.savez_compressed(path, **arrays)
        with self.assertRaisesRegex(ValueError, 'digest mismatch'):
            export.load_terrain_masks(path, expected_grid=self.sparse.grid_spec)

    def test_corrupt_archive(self):
        path = self.root / 'terrain.npz'
        path.write_bytes(b'PK\x03\x04broken')
        with self.assertRaises(ValueError):
            export.load_terrain_masks(path, expected_grid=self.sparse.grid_spec)
        path.unlink()

    def test_source_unchanged(self):
        arrays = (self.sparse.counts, self.sparse.cell_indices, self.sparse.frame_offsets,
                  self.terrain.terrain_grid.valid_mask, self.terrain.terrain_grid.inaccessible_mask,
                  self.terrain.linear_feature_mask)
        before = [(a.tobytes(), a.flags.writeable) for a in arrays]
        self.timeline()
        export.save_terrain_masks(self.root / 'terrain.npz', self.sparse, self.terrain)
        self.assertEqual(before, [(a.tobytes(), a.flags.writeable) for a in arrays])


if __name__ == '__main__':
    unittest.main()
