"""Direct storage and metadata regression tests for the 2022 model map."""
import copy
import hashlib
import itertools
import json
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

import numpy as np
from app.map_module.grid_spec import GridSpec
from app.abm_reproduction import map_builder as mb


class StorageFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.grid = GridSpec(grid_id='storage-test', crs='EPSG:32611',
                             origin_x=500000., origin_y=4180000.,
                             cell_size_m=10., rows=4, columns=5)
        self.valid = np.ones((4, 5), bool)
        self.valid[0, 0] = False
        self.linear = np.zeros((4, 5), bool)
        self.linear[1, :3] = True
        self.linear[3, 3] = True
        self.blocked = np.zeros((4, 5), bool)
        self.blocked[0, 0] = self.blocked[1, 1] = self.blocked[2, 2] = True
        self.paths = {name + '_path': self.root / (name + '.npz')
                      for name in ('terrain', 'osm_grid', 'elevation_features')}
        # Only byte identity is required by the storage layer. Real NPZ source
        # decoding belongs to the pipeline integration tests.
        for name, path in self.paths.items():
            path.write_bytes(name.encode('ascii'))
        self.output = self.root / 'model.npz'
        self.metadata = mb.build_model_map_metadata(
            self.grid, self.linear, self.blocked, self.valid, **self.paths)

    def validate(self, metadata=None, **kwargs):
        return mb.validate_model_map_metadata(
            self.metadata if metadata is None else metadata,
            self.linear, self.blocked, self.valid, **kwargs)

    def reject(self, keys, value, message, error=ValueError):
        data = copy.deepcopy(self.metadata)
        target = data
        for key in keys[:-1]:
            target = target[key]
        target[keys[-1]] = value
        with self.assertRaisesRegex(error, message):
            self.validate(data)

    def save(self, path=None, metadata=None):
        return mb.save_model_map(self.linear, self.blocked,
                                 self.metadata if metadata is None else metadata,
                                 self.output if path is None else path,
                                 valid_mask=self.valid)

    def load(self, path=None, **kwargs):
        return mb.load_model_map(self.output if path is None else path,
                                 valid_mask=self.valid, **kwargs)

    def raw(self, **changes):
        data = dict(linear_feature_mask=self.linear, inaccessible_mask=self.blocked,
                    metadata=np.array(json.dumps(self.metadata)))
        data.update(changes)
        np.savez_compressed(self.output, **data)

    def assert_roundtrip(self, result):
        linear, blocked, metadata = result
        np.testing.assert_array_equal(linear, self.linear)
        np.testing.assert_array_equal(blocked, self.blocked)
        self.assertEqual(linear.dtype, np.dtype(bool))
        self.assertEqual(blocked.dtype, np.dtype(bool))
        self.assertEqual(metadata, self.metadata)


class TestSourceSHA256(StorageFixture):
    def test_known_vectors(self):
        for content, expected in [(b'', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'),
                                  (b'abc', 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')]:
            with self.subTest(content=content):
                self.output.write_bytes(content)
                self.assertEqual(mb.calculate_model_map_source_sha256(self.output), expected)

    def test_chunk_boundaries(self):
        for size in (1048575, 1048576, 1048577, 2097153):
            with self.subTest(size=size):
                content = (bytes(range(256)) * (size // 256 + 1))[:size]
                self.output.write_bytes(content)
                self.assertEqual(mb.calculate_model_map_source_sha256(self.output), hashlib.sha256(content).hexdigest())
                self.assertEqual(self.output.read_bytes(), content)

    def test_missing_and_directory(self):
        for path in (self.output, self.root):
            with self.subTest(path=path), self.assertRaisesRegex(FileNotFoundError, 'Source file not found'):
                mb.calculate_model_map_source_sha256(path)

    def test_string_path(self):
        path = self.paths['terrain_path']
        self.assertEqual(mb.calculate_model_map_source_sha256(str(path)), hashlib.sha256(path.read_bytes()).hexdigest())


class TestModelMapMetadataConstruction(StorageFixture):
    def test_keys_and_identity(self):
        self.assertEqual(set(self.metadata), {'model_map_schema_version', 'algorithm_version', 'model', 'grid', 'coordinate_reference_system', 'sources', 'policy', 'statistics', 'software', 'created_at'})
        self.assertEqual(self.metadata['model'], {'name': 'abm_reproduction_2022', 'reference_year': 2022})
        self.assertEqual(self.metadata['model_map_schema_version'], 1)
        self.assertEqual(self.metadata['algorithm_version'], 1)

    def test_grid(self):
        self.assertEqual(self.metadata['grid'], self.grid.to_dict())
        self.assertEqual(self.metadata['coordinate_reference_system'], 'EPSG:32611')
        self.assertEqual(self.validate(expected_grid=self.grid), self.grid)

    def test_sources(self):
        types = {'terrain': 'common_terrain_npz', 'osm_grid': 'common_osm_grid_npz', 'elevation_features': 'elevation_features_2022_npz'}
        for name, kind in types.items():
            with self.subTest(name=name):
                path = self.paths[name + '_path']
                self.assertEqual(self.metadata['sources'][name], dict(type=kind, filename=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest()))

    def test_statistics(self):
        self.assertEqual(self.metadata['statistics'], dict(cell_count=20, valid_cell_count=19, invalid_cell_count=1, linear_feature_cell_count=4, inaccessible_cell_count=3, accessible_cell_count=17, linear_inaccessible_overlap_cell_count=1, accessible_linear_feature_cell_count=3, valid_inaccessible_cell_count=2, linear_feature_coverage_ratio=4/20, inaccessible_coverage_ratio=3/20, accessible_coverage_ratio=17/20, valid_linear_feature_coverage_ratio=4/19, valid_inaccessible_coverage_ratio=2/19, blocked_linear_feature_ratio=1/4))

    def test_provenance(self):
        self.assertEqual(datetime.fromisoformat(self.metadata['created_at']).utcoffset().total_seconds(), 0)
        self.assertEqual(self.metadata['software']['numpy'], np.__version__)
        self.assertTrue(self.metadata['software']['python'])

    def test_repeat_except_timestamp(self):
        other = mb.build_model_map_metadata(self.grid, self.linear, self.blocked, self.valid, **self.paths)
        self.assertEqual({k:v for k,v in other.items() if k != 'created_at'}, {k:v for k,v in self.metadata.items() if k != 'created_at'})
        self.assertIsNot(other['policy'], self.metadata['policy'])


class TestMetadataValidation(StorageFixture):
    def test_versions(self):
        for key, value in itertools.product(('model_map_schema_version', 'algorithm_version'), (True, 1., '1', 0, 2, None)):
            with self.subTest(key=key, value=value):
                self.reject((key,), value, 'Unsupported ' + key)

    def test_identity(self):
        for key, value, message in [('name', 'abm_reproduction_2026', 'model name'), ('reference_year', 2022., 'reference year'), ('reference_year', '2022', 'reference year'), ('reference_year', 2026, 'reference year')]:
            with self.subTest(key=key, value=value):
                self.reject(('model', key), value, message)

    def test_invalid_sections(self):
        for key in ('model', 'grid', 'sources', 'policy', 'statistics'):
            with self.subTest(key=key):
                self.reject((key,), [], 'Invalid')
        with self.assertRaisesRegex(TypeError, 'dictionary'):
            self.validate([])

    def test_grid_mismatch(self):
        other = GridSpec(grid_id='storage-test', crs='EPSG:32611', origin_x=500010., origin_y=4180000., cell_size_m=10., rows=4, columns=5)
        with self.assertRaisesRegex(ValueError, 'grid mismatch'):
            self.validate(expected_grid=other)
        with self.assertRaisesRegex(TypeError, 'GridSpec'):
            self.validate(expected_grid={})
        self.reject(('coordinate_reference_system',), 'EPSG:5179', 'reference system mismatch')

    def test_source_names(self):
        for name in self.metadata['sources']:
            data = copy.deepcopy(self.metadata)
            del data['sources'][name]
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'source names'):
                self.validate(data)
        data = copy.deepcopy(self.metadata)
        data['sources']['extra'] = {}
        with self.assertRaisesRegex(ValueError, 'source names'):
            self.validate(data)

    def test_source_fields(self):
        for name in self.metadata['sources']:
            for field, value, message in [('type', 'wrong', 'source type'), ('filename', '', 'source filename'), ('filename', ' ', 'source filename'), ('filename', 3, 'source filename'), ('sha256', 'a'*63, 'source SHA-256'), ('sha256', 'a'*65, 'source SHA-256'), ('sha256', 'A'*64, 'source SHA-256'), ('sha256', 'g'*64, 'source SHA-256'), ('sha256', 123, 'source SHA-256')]:
                with self.subTest(name=name, field=field, value=value):
                    self.reject(('sources', name, field), value, message)

    def test_policy_flags(self):
        for section in ('linear_features', 'inaccessible_areas'):
            for key, value in self.metadata['policy'][section].items():
                if type(value) is bool:
                    for wrong in (not value, int(value), None):
                        with self.subTest(section=section, key=key, wrong=wrong):
                            self.reject(('policy', section, key), wrong, 'policy mismatch')
        self.reject(('policy', 'linear_inaccessible_overlap_preserved'), 1, 'overlap policy mismatch')

    def test_policy_values(self):
        for keys, value, message in [(('linear_features','osm_mask_names'), [], 'mask policy mismatch'), (('linear_features','combination'), 'and', 'combination policy mismatch'), (('inaccessible_areas','water_interior_pairs'), [], 'mask policy mismatch'), (('inaccessible_areas','water_interior_method'), 'union', 'method mismatch'), (('output_dtype',), 'uint8', 'dtype policy'), (('array_order',), 'column,row', 'array order')]:
            with self.subTest(keys=keys):
                self.reject(('policy',)+keys, value, message)

    def test_statistics_keys(self):
        for key in self.metadata['statistics']:
            data = copy.deepcopy(self.metadata)
            del data['statistics'][key]
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'statistics keys'):
                self.validate(data)
        data = copy.deepcopy(self.metadata)
        data['statistics']['extra'] = 0
        with self.assertRaisesRegex(ValueError, 'statistics keys'):
            self.validate(data)

    def test_statistics_values(self):
        for key, value in self.metadata['statistics'].items():
            wrong = (value+1, float(value), True, str(value)) if type(value) is int else (value+1, True, str(value), float('nan'), float('inf'), -float('inf'))
            for item in wrong:
                with self.subTest(key=key, value=item):
                    self.reject(('statistics', key), item, 'Inconsistent statistics')

    def test_ratio_tolerance(self):
        key = 'linear_feature_coverage_ratio'
        data = copy.deepcopy(self.metadata)
        data['statistics'][key] += 1e-11
        self.assertEqual(self.validate(data), self.grid)
        self.reject(('statistics', key), .2+1e-6, 'Inconsistent statistics')

    def test_optional_provenance_current_contract(self):
        data = copy.deepcopy(self.metadata)
        del data['software'], data['created_at']
        data['extra'] = 'extension'
        self.assertEqual(self.validate(data), self.grid)

    def test_equal_statistics_not_spatial_integrity(self):
        # Characterization of a known limitation, not an integrity guarantee.
        other = self.linear.copy()
        other[1, 0] = False
        other[3, 4] = True
        self.assertFalse(np.array_equal(other, self.linear))
        self.assertEqual(mb.validate_model_map_metadata(self.metadata, other, self.blocked, self.valid), self.grid)


class TestModelMapSourceVerification(StorageFixture):
    def test_all_match(self):
        self.assertIsNone(mb.validate_model_map_sources(self.metadata, **self.paths))

    def test_each_changed(self):
        for name, path in self.paths.items():
            with self.subTest(name=name):
                original = path.read_bytes()
                try:
                    path.write_bytes(original+b'!')
                    with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch: '+name[:-5]):
                        mb.validate_model_map_sources(self.metadata, **self.paths)
                finally:
                    path.write_bytes(original)

    def test_each_missing(self):
        for name in self.paths:
            with self.subTest(name=name), self.assertRaises(FileNotFoundError):
                mb.validate_model_map_sources(self.metadata, **dict(self.paths, **{name:self.root/'missing'}))

    def test_renamed_identical(self):
        paths = {}
        for name, path in self.paths.items():
            target = path.with_name('renamed-'+path.name)
            target.write_bytes(path.read_bytes())
            paths[name] = target
        self.assertIsNone(mb.validate_model_map_sources(self.metadata, **paths))


class TestModelMapSaving(StorageFixture):
    def test_roundtrip(self):
        self.assertEqual(self.save(), self.output)
        self.assert_roundtrip(self.load(expected_grid=self.grid, **self.paths))

    def test_npz_structure(self):
        self.save()
        with np.load(self.output, allow_pickle=False) as data:
            self.assertEqual(set(data.files), {'linear_feature_mask','inaccessible_mask','metadata'})
            self.assertEqual(data['metadata'].shape, ())
            self.assertEqual(data['metadata'].dtype.kind, 'U')
            self.assertEqual(json.loads(data['metadata'].item()), self.metadata)
        with zipfile.ZipFile(self.output) as archive:
            self.assertTrue(all(i.compress_type == zipfile.ZIP_DEFLATED for i in archive.infolist()))

    def test_nested_uppercase(self):
        path = self.root/'nested'/'map.NPZ'
        self.assertEqual(self.save(path), path)
        self.assert_roundtrip(self.load(path))

    def test_wrong_suffix(self):
        for name in ('map', 'map.npy', 'map.json'):
            path = self.root/name
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'NPZ'):
                self.save(path)
            self.assertFalse(path.exists())

    def test_invalid_metadata(self):
        data = copy.deepcopy(self.metadata)
        data['algorithm_version'] = 99
        with self.assertRaisesRegex(ValueError, 'Unsupported'):
            self.save(metadata=data)
        self.assertFalse(self.output.exists())

    def test_nonfinite_json(self):
        for value in (float('nan'), float('inf'), -float('inf')):
            data = dict(self.metadata, extra=value)
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.save(metadata=data)
            self.assertFalse(self.output.exists())

    def test_inputs_unchanged(self):
        before = copy.deepcopy(self.metadata)
        arrays = [a.copy() for a in (self.linear,self.blocked,self.valid)]
        sources = {k:p.read_bytes() for k,p in self.paths.items()}
        self.save()
        self.assertEqual(self.metadata,before)
        for actual, expected in zip((self.linear,self.blocked,self.valid),arrays):
            np.testing.assert_array_equal(actual,expected)
        self.assertEqual({k:p.read_bytes() for k,p in self.paths.items()},sources)
        self.assertEqual(list(self.root.glob('.model-map-*')), [])


class TestModelMapOverwriteProtection(StorageFixture):
    def test_existing_file(self):
        self.output.write_bytes(b'original')
        with self.assertRaises(FileExistsError):
            self.save()
        self.assertEqual(self.output.read_bytes(), b'original')

    def test_existing_directory(self):
        self.output.mkdir()
        with self.assertRaises(FileExistsError):
            self.save()
        self.assertTrue(self.output.is_dir())

    def test_publish_collision(self):
        real_link = mb.os.link
        def collide(src, dst):
            Path(dst).write_bytes(b'competitor')
            return real_link(src,dst)
        with patch.object(mb.os,'link',side_effect=collide), self.assertRaises(FileExistsError):
            self.save()
        self.assertEqual(self.output.read_bytes(),b'competitor')
        self.assertEqual(list(self.root.glob('.model-map-*')),[])


class TestModelMapTemporaryFileCleanup(StorageFixture):
    def test_failure_stages(self):
        for owner, name in ((mb.np,'savez_compressed'),(mb.os,'fsync'),(mb.os,'link')):
            with self.subTest(stage=name):
                with patch.object(owner,name,side_effect=OSError('injected failure')) as mocked:
                    with self.assertRaisesRegex(OSError,'injected failure'):
                        self.save()
                    mocked.assert_called_once()
                self.assertFalse(self.output.exists())
                self.assertEqual(list(self.root.glob('.model-map-*')),[])

    def test_partial_write(self):
        def partial(file, **kwargs):
            file.write(b'incomplete')
            raise OSError('partial write')
        with patch.object(mb.np,'savez_compressed',side_effect=partial), self.assertRaisesRegex(OSError,'partial write'):
            self.save()
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob('.model-map-*')),[])
        self.save()
        self.assert_roundtrip(self.load())


class TestModelMapLoading(StorageFixture):
    def test_paths(self):
        with self.assertRaises(FileNotFoundError):
            self.load()
        self.output.mkdir()
        with self.assertRaises(FileNotFoundError):
            self.load()
        with self.assertRaisesRegex(ValueError,'NPZ'):
            self.load(self.root/'map.npy')

    def test_independent_loads(self):
        self.save()
        before = self.output.read_bytes()
        a,b = self.load(),self.load()
        self.assert_roundtrip(a)
        self.assert_roundtrip(b)
        self.assertFalse(np.shares_memory(a[0],b[0]))
        self.assertFalse(np.shares_memory(a[1],b[1]))
        a[0][:] = False
        a[2]['model']['name'] = 'changed'
        self.assert_roundtrip(b)
        self.assert_roundtrip(self.load())
        self.assertEqual(self.output.read_bytes(),before)

    def test_source_mismatch(self):
        self.save()
        self.paths['terrain_path'].write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'SHA-256 mismatch: terrain'):
            self.load(**self.paths)
        self.assert_roundtrip(self.load())


class TestModelMapNPZValidation(StorageFixture):
    def test_missing_keys(self):
        data = dict(linear_feature_mask=self.linear,inaccessible_mask=self.blocked,metadata=np.array(json.dumps(self.metadata)))
        for key in data:
            with self.subTest(key=key):
                np.savez(self.output,**{k:v for k,v in data.items() if k!=key})
                with self.assertRaisesRegex(ValueError,'NPZ keys'):
                    self.load()

    def test_extra_key(self):
        self.raw(extra=np.array(1))
        with self.assertRaisesRegex(ValueError,'NPZ keys'):
            self.load()

    def test_duplicate_key(self):
        self.raw()
        with zipfile.ZipFile(self.output,'a') as archive:
            payload = archive.read('metadata.npy')
            with warnings.catch_warnings():
                warnings.simplefilter('ignore',UserWarning)
                archive.writestr('metadata.npy',payload)
        with self.assertRaisesRegex(ValueError,'NPZ keys'):
            self.load()

    def test_mask_shape_and_dtype(self):
        for key in ('linear_feature_mask','inaccessible_mask'):
            for array in (np.zeros((5,4),bool),np.zeros((4,5),np.uint8)):
                with self.subTest(key=key,shape=array.shape,dtype=array.dtype):
                    self.raw(**{key:array})
                    with self.assertRaises((ValueError,TypeError)):
                        self.load()

    def test_metadata_array(self):
        for array in (np.array(['{}']),np.array(b'{}'),np.array(1),np.array(True)):
            with self.subTest(dtype=array.dtype,shape=array.shape):
                self.raw(metadata=array)
                with self.assertRaisesRegex(ValueError,'scalar Unicode'):
                    self.load()

    def test_object_array(self):
        self.raw(metadata=np.array({},dtype=object))
        with self.assertRaisesRegex(ValueError,'allow_pickle=False'):
            self.load()


class TestModelMapJSONValidation(StorageFixture):
    def test_malformed(self):
        for value in ('{','', '{"a":}', '{"a":1,}'):
            with self.subTest(value=value):
                self.raw(metadata=np.array(value))
                with self.assertRaisesRegex(ValueError,'metadata JSON'):
                    self.load()

    def test_nonstandard_constants(self):
        for value in ('NaN','Infinity','-Infinity'):
            with self.subTest(value=value):
                self.raw(metadata=np.array('{"extra":'+value+'}'))
                with self.assertRaisesRegex(ValueError,'Invalid JSON constant'):
                    self.load()

    def test_non_dictionary(self):
        for value in ('[]','null','true','1','"text"'):
            with self.subTest(value=value):
                self.raw(metadata=np.array(value))
                with self.assertRaisesRegex(TypeError,'dictionary'):
                    self.load()

    def test_duplicate_key_current_contract(self):
        # Characterize the current parser, not a recommended JSON policy.
        raw = '{"algorithm_version":999,'+json.dumps(self.metadata)[1:]
        self.raw(metadata=np.array(raw))
        self.assert_roundtrip(self.load())

    def test_overflow_optional_field_current_contract(self):
        raw = '{"extra":1e400,'+json.dumps(self.metadata)[1:]
        self.raw(metadata=np.array(raw))
        self.assertTrue(np.isposinf(self.load()[2]['extra']))


class TestModelMapSourcePathOptions(StorageFixture):
    def test_all_eight_combinations(self):
        self.save()
        for flags in itertools.product((False,True),repeat=3):
            paths = {k:v for (k,v),flag in zip(self.paths.items(),flags) if flag}
            with self.subTest(flags=flags):
                if sum(flags) in (0,3):
                    self.assert_roundtrip(self.load(**paths))
                else:
                    with self.assertRaisesRegex(ValueError,'all three model map source paths'):
                        self.load(**paths)


if __name__ == '__main__':
    unittest.main()
