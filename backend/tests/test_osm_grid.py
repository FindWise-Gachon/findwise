import copy
import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from pyproj import Transformer
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Polygon, box, mapping
from shapely.ops import transform

from app.map_module.grid_spec import GridSpec
from app.map_module.osm_schema import MASK_NAMES
from app.osm import build_osm_features
from app.map_module import osm_grid as og

MODULE = 'app.map_module.osm_grid'


def make_grid():
    return GridSpec(grid_id='osm-grid-test', crs='EPSG:32611',
                    origin_x=500000, origin_y=4180050,
                    cell_size_m=10, rows=5, columns=5)


def line(y=25):
    return LineString([(500001, 4180000+y), (500049, 4180000+y)])


def make_masks(grid):
    return {name: np.zeros(grid.shape, dtype=bool) for name in MASK_NAMES}


def make_metadata(grid, count):
    return {'osm_schema_version': 1, 'classification_version': 1,
            'coordinate_reference_system': 'EPSG:4326', 'grid': grid.to_dict(),
            'source': {'provider': 'OpenStreetMap', 'method': 'pbf'},
            'extraction': {'geometry_clipped': False},
            'statistics': {'feature_count': count}}


def make_features(grid, geometry=None, tags=None, osm_id=1):
    inverse = Transformer.from_crs(grid.crs, 'EPSG:4326', always_xy=True)
    return build_osm_features(osm_type='way', osm_id=osm_id,
                              tags=tags or {'highway': 'path'},
                              geometry=mapping(transform(inverse.transform,
                                                         geometry if geometry is not None else line())))


class TestCommonOSMMetadata(unittest.TestCase):
    def setUp(self):
        self.grid = make_grid()
        self.metadata = make_metadata(self.grid, 0)

    def test_valid_metadata(self):
        self.assertEqual(og.validate_common_osm_metadata(self.metadata, self.grid), self.metadata)

    def test_invalid_metadata(self):
        for key, value in [('osm_schema_version', 2), ('classification_version', 2),
                           ('coordinate_reference_system', 'EPSG:32611'), ('grid', None),
                           ('source', None), ('source', {'provider': 'other', 'method': 'pbf'}),
                           ('source', {'provider': 'OpenStreetMap', 'method': 'other'}),
                           ('extraction', {'geometry_clipped': True})]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                og.validate_common_osm_metadata({**self.metadata, key: value}, self.grid)

    def test_grid_mismatch(self):
        from dataclasses import replace
        with self.assertRaisesRegex(ValueError, 'does not match'):
            og.validate_common_osm_metadata(self.metadata, replace(self.grid, grid_id='other'))


class TestCommonOSMFeature(unittest.TestCase):
    def setUp(self):
        self.feature = make_features(make_grid())[0]

    def test_valid_feature(self):
        classification, geometry = og.validate_common_osm_feature(self.feature)
        self.assertEqual(classification.kind, 'trail')
        self.assertEqual(geometry.geom_type, 'LineString')

    def test_invalid_feature(self):
        for key, value in [('id', 'wrong'), ('type', 'Point'), ('properties', None), ('geometry', None)]:
            with self.subTest(key=key), self.assertRaises(TypeError if key == 'geometry' else ValueError):
                og.validate_common_osm_feature({**self.feature, key: value})

    def test_inconsistent_tags(self):
        feature = copy.deepcopy(self.feature)
        feature['properties']['osm_tags'] = {'highway': 'secondary'}
        with self.assertRaises(ValueError):
            og.validate_common_osm_feature(feature)

    def test_waterbody_and_shoreline(self):
        features = make_features(make_grid(), box(500005,4180005,500045,4180045),
                                 {'natural':'water','water':'lake'})
        self.assertEqual({og.validate_common_osm_feature(f)[0].kind for f in features},
                         {'waterbody','shoreline'})


class TestCommonOSMRasterization(unittest.TestCase):
    def setUp(self):
        self.grid = make_grid()

    def test_horizontal_line(self):
        expected = np.zeros((5,5), bool)
        expected[2,:] = True
        np.testing.assert_array_equal(og.rasterize_common_mask([line()], self.grid, 'trail_mask'), expected)

    def test_vertical_line(self):
        expected = np.zeros((5,5), bool)
        expected[:,2] = True
        geom = LineString([(500025,4180001),(500025,4180049)])
        np.testing.assert_array_equal(og.rasterize_common_mask([geom], self.grid, 'road_mask'), expected)

    def test_polygon_hole(self):
        geom = Polygon(box(500000,4180000,500050,4180050).exterior.coords,
                       [box(500020,4180020,500030,4180030).exterior.coords])
        expected = np.ones((5,5), bool)
        expected[2,2] = False
        np.testing.assert_array_equal(og.rasterize_common_mask([geom], self.grid, 'lake_mask'), expected)
        self.assertTrue(og.rasterize_common_mask([geom.boundary], self.grid, 'shoreline_mask').any())

    def test_outside_and_empty(self):
        for geometries in ([], [line(100)]):
            with self.subTest(geometries=geometries):
                self.assertFalse(og.rasterize_common_mask(geometries, self.grid, 'trail_mask').any())

    def test_crossing_line(self):
        geom = LineString([(499900,4180025),(500100,4180025)])
        self.assertEqual(og.rasterize_common_mask([geom], self.grid, 'trail_mask').sum(), 5)

    def test_multiline(self):
        geom = MultiLineString([line(5),line(45)])
        self.assertEqual(og.rasterize_common_mask([geom], self.grid, 'trail_mask').sum(), 10)

    def test_multipolygon(self):
        geom = MultiPolygon([box(500001,4180001,500009,4180009),box(500041,4180041,500049,4180049)])
        self.assertEqual(og.rasterize_common_mask([geom], self.grid, 'lake_mask').sum(), 2)

    def test_polygon_center_policy(self):
        self.assertFalse(og.rasterize_common_mask([box(500001,4180001,500002,4180002)], self.grid, 'lake_mask').any())

    def test_duplicate_line(self):
        self.assertEqual(og.rasterize_common_mask([line(),line()], self.grid, 'trail_mask').sum(), 5)

    def test_invalid_geometry_or_mask(self):
        for geom, name in [(line(),'unknown'), (line(),'lake_mask'), (box(0,0,1,1),'trail_mask'), (LineString(),'trail_mask')]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                og.rasterize_common_mask([geom], self.grid, name)


class TestCommonOSMMaskValidation(unittest.TestCase):
    def setUp(self):
        self.grid = make_grid()
        self.masks = make_masks(self.grid)

    def test_valid_masks(self):
        self.assertTrue(og.validate_common_osm_masks(self.masks, self.grid))

    def test_invalid_masks(self):
        for case in ('missing','extra','shape','dtype','union'):
            masks = make_masks(self.grid)
            if case == 'missing': masks.pop('trail_mask')
            elif case == 'extra': masks['extra'] = masks['trail_mask']
            elif case == 'shape': masks['trail_mask'] = np.zeros((2,2),bool)
            elif case == 'dtype': masks['trail_mask'] = np.zeros(self.grid.shape,np.uint8)
            else: masks['road_mask'][0,0] = True
            with self.subTest(case=case), self.assertRaises(ValueError):
                og.validate_common_osm_masks(masks,self.grid)

    def test_statistics(self):
        self.masks['trail_mask'][0,:2] = True
        stats = og.calculate_common_mask_statistics(self.masks,self.grid)
        self.assertEqual(stats['cell_count'],25)
        self.assertEqual(stats['mask_count'],19)
        self.assertEqual(stats['cell_counts']['trail_mask'],2)
        self.assertAlmostEqual(stats['coverage_ratios']['trail_mask'],2/25)


class TestCommonOSMPipeline(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.grid = make_grid()
        self.path = self.directory / 'features.geojson'
        self.output = self.directory / 'osm-grid.npz'
        self.features = make_features(self.grid) + make_features(self.grid, line(), {'highway':'secondary'}, 2)
        self.write_features(self.features)

    def write_features(self, features):
        self.path.write_text(json.dumps({'type':'FeatureCollection','features':features,
                                        'metadata':make_metadata(self.grid,len(features))}),encoding='utf-8')

    def test_load_and_projection(self):
        records, _ = og.load_common_osm_features(self.path,self.grid)
        self.assertEqual(len(records),2)
        projected = og.project_common_geometry(records[0]['geometry'], Transformer.from_crs('EPSG:4326',self.grid.crs,always_xy=True))
        np.testing.assert_allclose(projected.bounds,line().bounds,atol=1e-6,rtol=0)

    def test_duplicate_feature(self):
        self.write_features([self.features[0]]*2)
        with self.assertRaisesRegex(ValueError,'Duplicate OSM feature ID'):
            og.load_common_osm_features(self.path,self.grid)

    def test_inconsistent_feature_count(self):
        data = json.loads(self.path.read_text(encoding='utf-8'))
        data['metadata']['statistics']['feature_count'] = 99
        self.path.write_text(json.dumps(data),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'Inconsistent OSM feature count'):
            og.load_common_osm_features(self.path,self.grid)

    def test_geometry_groups(self):
        geometries, _, stats = og.prepare_common_osm_geometries(self.path,self.grid)
        self.assertEqual(set(geometries),set(MASK_NAMES))
        self.assertEqual(stats['geometry_counts']['road_mask'],1)
        self.assertEqual(stats['geometry_counts']['road_secondary_mask'],1)

    def test_pipeline_and_overlap(self):
        masks, _, stats = og.rasterize_common_osm(self.path,self.grid)
        self.assertEqual(tuple(masks),tuple(MASK_NAMES))
        self.assertEqual(stats['feature_count'],2)
        self.assertEqual((masks['trail_mask'] & masks['road_mask']).sum(),5)
        np.testing.assert_array_equal(masks['road_mask'],masks['road_secondary_mask'])

    def test_empty_collection(self):
        self.write_features([])
        masks, _, stats = og.rasterize_common_osm(self.path,self.grid)
        self.assertEqual(stats['feature_count'],0)
        self.assertTrue(all(not mask.any() for mask in masks.values()))

    def build(self):
        return og.build_common_osm_grid(grid=self.grid,features_path=self.path,output_path=self.output)

    def test_roundtrip(self):
        masks, metadata = self.build()
        restored, saved = og.load_common_osm_grid(self.output,expected_grid=self.grid)
        self.assertEqual(saved,metadata)
        self.assertEqual(saved['vector_input']['sha256'],hashlib.sha256(self.path.read_bytes()).hexdigest())
        for name in MASK_NAMES:
            np.testing.assert_array_equal(restored[name],masks[name])

    def test_existing_output_preserved(self):
        self.output.write_bytes(b'existing')
        with self.assertRaises(FileExistsError): self.build()
        self.assertEqual(self.output.read_bytes(),b'existing')

    def test_invalid_statistics_rejected_before_save(self):
        masks, source, stats = og.rasterize_common_osm(self.path,self.grid)
        metadata = og.build_common_osm_grid_metadata(self.grid,source,stats,features_path=self.path)
        metadata['statistics']['cell_counts']['trail_mask'] = 99
        with self.assertRaisesRegex(ValueError,'Inconsistent saved statistic'):
            og.save_common_osm_grid(masks,metadata,self.output)
        self.assertFalse(self.output.exists())

    def test_save_failure_cleanup(self):
        with patch(f'{MODULE}.np.savez_compressed',side_effect=OSError('mock write failure')):
            with self.assertRaises(OSError): self.build()
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.directory.glob('.osm-grid-*')),[])

    def test_publish_failure_cleanup(self):
        with patch(f'{MODULE}.os.link',side_effect=OSError('mock link failure')):
            with self.assertRaises(OSError): self.build()
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.directory.glob('.osm-grid-*')),[])

    def test_corrupt_npz(self):
        self.output.write_bytes(b'not an npz')
        with self.assertRaises(ValueError): og.load_common_osm_grid(self.output)

    def test_invalid_npz_keys(self):
        np.savez_compressed(self.output,trail_mask=np.zeros(self.grid.shape,bool))
        with self.assertRaisesRegex(ValueError,'NPZ keys'): og.load_common_osm_grid(self.output)

    def test_inconsistent_saved_statistics(self):
        masks, metadata = self.build()
        metadata['statistics']['cell_counts']['trail_mask'] = 99
        np.savez_compressed(self.output,**masks,metadata=np.array(json.dumps(metadata)))
        with self.assertRaisesRegex(ValueError,'Inconsistent saved statistic'):
            og.load_common_osm_grid(self.output)

    def test_expected_grid_mismatch(self):
        from dataclasses import replace
        self.build()
        with self.assertRaisesRegex(ValueError,'does not match expected grid'):
            og.load_common_osm_grid(self.output,expected_grid=replace(self.grid,grid_id='other'))

    def test_common_cli(self):
        grid_path = self.directory / 'grid.json'
        self.grid.save(grid_path)
        result = subprocess.run([sys.executable,'-m',MODULE,'--common','--grid',str(grid_path),
                                 '--features',str(self.path),'--output',str(self.output)],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('COMMON OSM RASTERIZATION COMPLETED',result.stdout)
        masks,_ = og.load_common_osm_grid(self.output,expected_grid=self.grid)
        self.assertEqual(masks['trail_mask'].sum(),5)

    def test_legacy_cli(self):
        grid_path = self.directory / 'grid.json'
        self.grid.save(grid_path)
        result = subprocess.run([sys.executable,str(Path(og.__file__)),'--grid',str(grid_path),
                                 '--trails',str(self.path),'--waterways',str(self.path),'--output',str(self.output)],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        with np.load(self.output,allow_pickle=False) as data:
            self.assertEqual(set(data.files),{'trail_mask','waterway_mask','crs','geo_transform'})
            self.assertEqual(data['trail_mask'].sum(),5)


if __name__ == '__main__':
    unittest.main()
