"""Direct regression tests for 2022 ABM map masks and statistics."""

import unittest
import numpy as np

from app.map_module.grid_spec import GridSpec
from app.map_module.osm_schema import MASK_NAMES
from app.abm_reproduction import map_builder as mb


class MaskFixture(unittest.TestCase):
    def setUp(self):
        self.grid = GridSpec(grid_id="mask-test", crs="EPSG:32611",
                             origin_x=500000.0, origin_y=4180050.0,
                             cell_size_m=10.0, rows=4, columns=5)
        self.osm = {name: self.blank() for name in MASK_NAMES}
        self.valid = np.ones(self.grid.shape, dtype=bool)
        self.elevation = self.blank()

    def blank(self):
        return np.zeros(self.grid.shape, dtype=bool)

    def cells(self, *positions):
        result = self.blank()
        for position in positions:
            result[position] = True
        return result

    def sync_unions(self):
        groups = {
            "road_mask": ("road_major_mask", "road_secondary_mask",
                          "road_connecting_mask", "road_local_mask"),
            "waterbody_mask": ("river_area_mask", "lake_mask",
                               "reservoir_mask", "waterbody_other_mask"),
            "shoreline_mask": ("river_boundary_mask", "lake_boundary_mask",
                               "reservoir_boundary_mask", "shoreline_other_mask"),
        }
        for primary, names in groups.items():
            self.osm[primary] = np.logical_or.reduce([self.osm[n] for n in names])

    def linear(self):
        return mb.build_linear_feature_mask(self.grid, self.osm, self.elevation, self.valid)

    def water(self):
        return mb.build_water_interior_mask(self.grid, self.osm)

    def blocked(self):
        return mb.build_inaccessible_mask(self.grid, self.osm, self.valid)

    def build(self):
        return mb.build_model_masks(self.grid, self.osm, self.elevation, self.valid)

    def validate(self):
        return mb.validate_model_map_inputs(self.grid, self.osm, self.elevation, self.valid)

    def assertMask(self, actual, expected):
        self.assertEqual(actual.dtype, np.dtype(bool))
        self.assertEqual(actual.shape, self.grid.shape)
        np.testing.assert_array_equal(actual, expected)

    def example(self):
        self.valid[0, 0] = False
        self.osm["trail_mask"][1, :3] = True
        self.osm["river_area_mask"][1, 1] = True
        self.osm["lake_mask"][2, 2] = True
        self.elevation[3, 3] = True
        self.sync_unions()


class TestBooleanMaskValidation(MaskFixture):
    def test_list(self):
        with self.assertRaisesRegex(TypeError, 'numpy array'):
            mb.validate_boolean_mask([], self.grid, name="probe")

    def test_scalar(self):
        with self.assertRaisesRegex(TypeError, 'numpy array'):
            mb.validate_boolean_mask(True, self.grid, name="probe")

    def test_grid(self):
        with self.assertRaisesRegex(TypeError, 'GridSpec'):
            mb.validate_boolean_mask(self.blank(), None, name="probe")

    def test_flat(self):
        with self.assertRaisesRegex(ValueError, 'shape'):
            mb.validate_boolean_mask(np.zeros(20, bool), self.grid, name="probe")

    def test_transposed(self):
        with self.assertRaisesRegex(ValueError, 'shape'):
            mb.validate_boolean_mask(self.blank().T, self.grid, name="probe")

    def test_three_dimensions(self):
        with self.assertRaisesRegex(ValueError, 'shape'):
            mb.validate_boolean_mask(self.blank()[None], self.grid, name="probe")

    def test_integer(self):
        with self.assertRaisesRegex(ValueError, 'boolean dtype'):
            mb.validate_boolean_mask(self.blank().astype(int), self.grid, name="probe")

    def test_float(self):
        with self.assertRaisesRegex(ValueError, 'boolean dtype'):
            mb.validate_boolean_mask(self.blank().astype(float), self.grid, name="probe")

    def test_normal(self):
        self.assertIsNone(mb.validate_boolean_mask(self.blank(), self.grid, name="probe"))

    def test_readonly(self):
        mask = self.blank()
        mask.setflags(write=False)
        self.assertIsNone(mb.validate_boolean_mask(mask, self.grid, name="probe"))


class TestModelMapInputValidation(MaskFixture):
    def test_normal(self):
        self.assertIsNone(self.validate())

    def test_missing(self):
        del self.osm["trail_mask"]
        with self.assertRaisesRegex(ValueError, 'Invalid mask names'):
            self.validate()

    def test_extra(self):
        self.osm["extra"] = self.blank()
        with self.assertRaisesRegex(ValueError, 'Invalid mask names'):
            self.validate()

    def test_not_dict(self):
        self.osm = []
        with self.assertRaisesRegex(TypeError, 'dictionary'):
            self.validate()

    def test_osm_dtype(self):
        self.osm["trail_mask"] = self.blank().astype(int)
        with self.assertRaisesRegex(ValueError, 'dtype'):
            self.validate()

    def test_osm_shape(self):
        self.osm["trail_mask"] = self.blank().T
        with self.assertRaisesRegex(ValueError, 'shape'):
            self.validate()

    def test_osm_type(self):
        self.osm["trail_mask"] = []
        with self.assertRaisesRegex(TypeError, 'NumPy array'):
            self.validate()

    def test_union(self):
        self.osm["road_mask"][0,0] = True
        with self.assertRaisesRegex(ValueError, '.*'):
            self.validate()

    def test_invalid_all(self):
        self.valid[:] = False
        with self.assertRaisesRegex(ValueError, 'No valid terrain'):
            self.validate()

    def test_elevation_invalid(self):
        self.valid[0,0] = False
        self.elevation[0,0] = True
        with self.assertRaisesRegex(ValueError, 'Elevation features overlap'):
            self.validate()

    def test_valid_dtype(self):
        self.valid = self.valid.astype(int)
        with self.assertRaisesRegex(ValueError, 'boolean dtype'):
            self.validate()

    def test_elevation_shape(self):
        self.elevation = self.elevation.T
        with self.assertRaisesRegex(ValueError, 'shape'):
            self.validate()


class TestLinearFeatureMask(MaskFixture):
    def test_trail(self):
        self.osm["trail_mask"][1,2] = True
        self.assertMask(self.linear(), self.cells((1,2)))

    def test_road(self):
        self.osm["road_mask"][1,2] = True
        self.assertMask(self.linear(), self.cells((1,2)))

    def test_railway(self):
        self.osm["railway_mask"][1,2] = True
        self.assertMask(self.linear(), self.cells((1,2)))

    def test_powerline(self):
        self.osm["powerline_mask"][1,2] = True
        self.assertMask(self.linear(), self.cells((1,2)))

    def test_waterway(self):
        self.osm["waterway_mask"][1,2] = True
        self.assertMask(self.linear(), self.cells((1,2)))

    def test_river_boundary(self):
        self.osm["river_boundary_mask"][1,2] = True
        self.assertMask(self.linear(), self.cells((1,2)))

    def test_lake_boundary(self):
        self.osm["lake_boundary_mask"][1,2] = True
        self.assertMask(self.linear(), self.cells((1,2)))

    def test_elevation(self):
        self.elevation[2,3] = True
        self.assertMask(self.linear(), self.cells((2,3)))

    def test_empty(self):
        self.assertMask(self.linear(), self.blank())

    def test_union(self):
        self.osm["trail_mask"][1,1:3] = True
        self.elevation[1,2:4] = True
        self.assertMask(self.linear(), self.cells((1,1),(1,2),(1,3)))

    def test_invalid_osm(self):
        self.valid[1,1] = False
        self.osm["trail_mask"][1,1] = True
        self.assertMask(self.linear(), self.blank())

    def test_invalid_elevation(self):
        self.valid[1,1] = False
        self.elevation[1,1] = True
        with self.assertRaisesRegex(ValueError, 'Elevation features overlap'):
            self.linear()

    def test_excluded(self):
        for name in set(MASK_NAMES) - {'river_boundary_mask', 'lake_boundary_mask', 'road_mask', 'railway_mask', 'trail_mask', 'powerline_mask', 'waterway_mask'}:
            self.osm[name][:] = True
        self.assertMask(self.linear(), self.blank())

    def test_missing(self):
        del self.osm["road_mask"]
        with self.assertRaisesRegex(ValueError, 'Missing OSM mask'):
            self.linear()

    def test_dtype(self):
        self.osm["road_mask"] = self.blank().astype(int)
        with self.assertRaisesRegex(ValueError, 'boolean dtype'):
            self.linear()

    def test_all(self):
        self.osm["trail_mask"][:] = True
        self.assertMask(self.linear(), self.valid)


class TestWaterInteriorMask(MaskFixture):
    def test_river_area_mask_0_0(self):
        self.osm["river_area_mask"][1,1] = False
        self.osm["river_boundary_mask"][1,1] = False
        self.assertMask(self.water(), self.blank())

    def test_river_area_mask_0_1(self):
        self.osm["river_area_mask"][1,1] = False
        self.osm["river_boundary_mask"][1,1] = True
        self.assertMask(self.water(), self.blank())

    def test_river_area_mask_1_0(self):
        self.osm["river_area_mask"][1,1] = True
        self.osm["river_boundary_mask"][1,1] = False
        self.assertMask(self.water(), self.cells((1,1)))

    def test_river_area_mask_1_1(self):
        self.osm["river_area_mask"][1,1] = True
        self.osm["river_boundary_mask"][1,1] = True
        self.assertMask(self.water(), self.blank())

    def test_lake_mask_0_0(self):
        self.osm["lake_mask"][1,1] = False
        self.osm["lake_boundary_mask"][1,1] = False
        self.assertMask(self.water(), self.blank())

    def test_lake_mask_0_1(self):
        self.osm["lake_mask"][1,1] = False
        self.osm["lake_boundary_mask"][1,1] = True
        self.assertMask(self.water(), self.blank())

    def test_lake_mask_1_0(self):
        self.osm["lake_mask"][1,1] = True
        self.osm["lake_boundary_mask"][1,1] = False
        self.assertMask(self.water(), self.cells((1,1)))

    def test_lake_mask_1_1(self):
        self.osm["lake_mask"][1,1] = True
        self.osm["lake_boundary_mask"][1,1] = True
        self.assertMask(self.water(), self.blank())

    def test_cross_river(self):
        self.osm["river_area_mask"][1,1] = True
        self.osm["lake_boundary_mask"][1,1] = True
        self.assertMask(self.water(), self.cells((1,1)))

    def test_cross_lake(self):
        self.osm["lake_mask"][1,1] = True
        self.osm["river_boundary_mask"][1,1] = True
        self.assertMask(self.water(), self.cells((1,1)))

    def test_union(self):
        self.osm["river_area_mask"][1,1] = True
        self.osm["lake_mask"][2,2] = True
        self.assertMask(self.water(), self.cells((1,1),(2,2)))

    def test_excluded(self):
        self.osm["reservoir_mask"][:] = True
        self.osm["waterbody_other_mask"][:] = True
        self.assertMask(self.water(), self.blank())

    def test_missing(self):
        del self.osm["lake_mask"]
        with self.assertRaisesRegex(ValueError, 'Missing OSM mask'):
            self.water()

    def test_dtype(self):
        self.osm["lake_mask"] = self.blank().astype(int)
        with self.assertRaisesRegex(ValueError, 'boolean dtype'):
            self.water()


class TestInaccessibleMask(MaskFixture):
    def test_empty(self):
        self.assertMask(self.blocked(), self.blank())

    def test_invalid(self):
        self.valid[0,0] = False
        self.assertMask(self.blocked(), self.cells((0,0)))

    def test_river(self):
        self.osm["river_area_mask"][1,1] = True
        self.assertMask(self.blocked(), self.cells((1,1)))

    def test_lake(self):
        self.osm["lake_mask"][1,1] = True
        self.assertMask(self.blocked(), self.cells((1,1)))

    def test_boundary(self):
        self.osm["lake_mask"][1,1] = True
        self.osm["lake_boundary_mask"][1,1] = True
        self.assertMask(self.blocked(), self.blank())

    def test_invalid_boundary(self):
        self.valid[1,1] = False
        self.osm["lake_boundary_mask"][1,1] = True
        self.assertMask(self.blocked(), self.cells((1,1)))

    def test_linear_no_override(self):
        self.osm["trail_mask"][1,1] = True
        self.osm["lake_mask"][1,1] = True
        self.assertMask(self.blocked(), self.cells((1,1)))

    def test_all_invalid_helper(self):
        self.valid[:] = False
        self.assertMask(self.blocked(), ~self.valid)

    def test_combined(self):
        self.example()
        self.assertMask(self.blocked(), self.cells((0,0),(1,1),(2,2)))

    def test_invalid_dtype(self):
        self.valid = self.valid.astype(int)
        with self.assertRaisesRegex(ValueError, 'boolean dtype'):
            self.blocked()


class TestModelMaskConstruction(MaskFixture):
    def test_example(self):
        self.example()
        a,b = self.build()
        self.assertMask(a,self.cells((1,0),(1,1),(1,2),(3,3)))
        self.assertMask(b,self.cells((0,0),(1,1),(2,2)))

    def test_empty(self):
        a,b = self.build()
        self.assertMask(a,self.blank())
        self.assertMask(b,self.blank())

    def test_all_blocked(self):
        self.osm["lake_mask"][:] = True
        self.sync_unions()
        a,b = self.build()
        self.assertMask(b,self.valid)

    def test_all_linear(self):
        self.osm["trail_mask"][:] = True
        a,b = self.build()
        self.assertMask(a,self.valid)

    def test_full_overlap(self):
        self.osm["trail_mask"][:] = True
        self.osm["lake_mask"][:] = True
        self.sync_unions()
        a,b = self.build()
        self.assertMask(a,self.valid)
        self.assertMask(b,self.valid)

    def test_invalid_osm(self):
        self.valid[0,0] = False
        self.osm["trail_mask"][0,0] = True
        a,b = self.build()
        self.assertMask(a,self.blank())
        self.assertMask(b,self.cells((0,0)))

    def test_all_invalid(self):
        self.valid[:] = False
        with self.assertRaisesRegex(ValueError, 'No valid terrain'):
            self.build()

    def test_one_cell(self):
        self.grid = GridSpec(grid_id="one",crs="EPSG:32611",origin_x=500000,origin_y=4180050,cell_size_m=10,rows=1,columns=1)
        self.osm = {n:self.blank() for n in MASK_NAMES}
        self.valid = ~self.blank()
        self.elevation = self.blank()
        a,b = self.build()
        self.assertMask(a,self.blank())
        self.assertMask(b,self.blank())

    def test_road_subtype(self):
        self.osm["road_local_mask"][2,2] = True
        self.sync_unions()
        a,b = self.build()
        self.assertMask(a,self.cells((2,2)))

    def test_cross_policy(self):
        self.osm["river_area_mask"][1,1] = True
        self.osm["lake_boundary_mask"][1,1] = True
        self.sync_unions()
        a,b = self.build()
        self.assertMask(a,self.cells((1,1)))
        self.assertMask(b,self.cells((1,1)))


class TestModelMaskValidation(MaskFixture):
    def test_linear_shape(self):
        a,b = self.blank(),self.blank()
        a = a.T
        with self.assertRaisesRegex(ValueError, 'shape'):
            mb.validate_model_masks(self.grid, a, b, self.valid)

    def test_blocked_shape(self):
        a,b = self.blank(),self.blank()
        b = b.T
        with self.assertRaisesRegex(ValueError, 'shape'):
            mb.validate_model_masks(self.grid, a, b, self.valid)

    def test_valid_shape(self):
        a,b = self.blank(),self.blank()
        self.valid = self.valid.T
        with self.assertRaisesRegex(ValueError, 'shape'):
            mb.validate_model_masks(self.grid, a, b, self.valid)

    def test_linear_dtype(self):
        a,b = self.blank(),self.blank()
        a = a.astype(int)
        with self.assertRaisesRegex(ValueError, 'boolean dtype'):
            mb.validate_model_masks(self.grid, a, b, self.valid)

    def test_blocked_dtype(self):
        a,b = self.blank(),self.blank()
        b = b.astype(int)
        with self.assertRaisesRegex(ValueError, 'boolean dtype'):
            mb.validate_model_masks(self.grid, a, b, self.valid)

    def test_valid_dtype(self):
        a,b = self.blank(),self.blank()
        self.valid = self.valid.astype(int)
        with self.assertRaisesRegex(ValueError, 'boolean dtype'):
            mb.validate_model_masks(self.grid, a, b, self.valid)

    def test_all_invalid(self):
        a,b = self.blank(),self.blank()
        self.valid[:] = False
        with self.assertRaisesRegex(ValueError, 'No valid terrain'):
            mb.validate_model_masks(self.grid, a, b, self.valid)

    def test_invalid_linear(self):
        a,b = self.blank(),self.blank()
        self.valid[0,0] = False
        a[0,0] = b[0,0] = True
        with self.assertRaisesRegex(ValueError, 'Linear features overlap'):
            mb.validate_model_masks(self.grid, a, b, self.valid)

    def test_invalid_accessible(self):
        a,b = self.blank(),self.blank()
        self.valid[0,0] = False
        with self.assertRaisesRegex(ValueError, 'Invalid terrain must be inaccessible'):
            mb.validate_model_masks(self.grid, a, b, self.valid)

    def test_normal(self):
        a,b = self.blank(),self.blank()
        a[0,0] = True
        self.assertIsNone(mb.validate_model_masks(self.grid, a, b, self.valid))

    def test_overlap(self):
        a,b = self.blank(),self.blank()
        a[0,0] = b[0,0] = True
        self.assertIsNone(mb.validate_model_masks(self.grid, a, b, self.valid))

    def test_all_blocked(self):
        a,b = self.blank(),self.blank()
        b[:] = True
        self.assertIsNone(mb.validate_model_masks(self.grid, a, b, self.valid))


class TestModelMaskIndependence(MaskFixture):
    def test_input_values(self):
        self.example()
        inputs = [*self.osm.values(),self.valid,self.elevation]
        copies = [a.copy() for a in inputs]
        self.build()
        for a,b in zip(inputs,copies):
            np.testing.assert_array_equal(a,b)

    def test_no_input_alias(self):
        self.example()
        a,b = self.build()
        for source in [*self.osm.values(),self.valid,self.elevation]:
            self.assertFalse(np.shares_memory(a,source))
            self.assertFalse(np.shares_memory(b,source))

    def test_output_alias(self):
        a,b = self.build()
        self.assertFalse(np.shares_memory(a,b))

    def test_repeat(self):
        self.example()
        a,b = self.build()
        c,d = self.build()
        self.assertMask(a,c)
        self.assertMask(b,d)
        self.assertFalse(np.shares_memory(a,c))
        self.assertFalse(np.shares_memory(b,d))

    def test_output_mutation(self):
        a,b = self.build()
        a[:] = b[:] = True
        c,d = self.build()
        self.assertMask(c,self.blank())
        self.assertMask(d,self.blank())

    def test_readonly(self):
        self.example()
        for a in [*self.osm.values(),self.valid,self.elevation]:
            a.setflags(write=False)
        a,b = self.build()
        self.assertMask(a,self.cells((1,0),(1,1),(1,2),(3,3)))
        self.assertMask(b,self.cells((0,0),(1,1),(2,2)))

    def test_noncontiguous(self):
        self.osm = {n:np.zeros((5,4),bool).T for n in MASK_NAMES}
        self.osm["trail_mask"][1,1] = True
        a,b = self.build()
        self.assertMask(a,self.cells((1,1)))

    def test_input_mutation_after_build(self):
        a,b = self.build()
        self.osm["trail_mask"][:] = True
        self.valid[:] = False
        self.assertMask(a,self.blank())
        self.assertMask(b,self.blank())


class TestModelMapStatistics(MaskFixture):
    def test_all_fields(self):
        self.example()
        a,b = self.build()
        self.assertEqual(mb.calculate_model_map_statistics(self.grid,a,b,self.valid), {'cell_count': 20, 'valid_cell_count': 19, 'invalid_cell_count': 1, 'linear_feature_cell_count': 4, 'inaccessible_cell_count': 3, 'accessible_cell_count': 17, 'linear_inaccessible_overlap_cell_count': 1, 'accessible_linear_feature_cell_count': 3, 'valid_inaccessible_cell_count': 2, 'linear_feature_coverage_ratio': 0.2, 'inaccessible_coverage_ratio': 0.15, 'accessible_coverage_ratio': 0.85, 'valid_linear_feature_coverage_ratio': 0.21052631578947367, 'valid_inaccessible_coverage_ratio': 0.10526315789473684, 'blocked_linear_feature_ratio': 0.25})

    def test_types(self):
        self.example()
        a,b = self.build()
        for key,value in mb.calculate_model_map_statistics(self.grid,a,b,self.valid).items():
            self.assertIs(type(value), float if key.endswith("ratio") else int)

    def test_empty(self):
        a,b = self.blank(),self.blank()
        self.assertEqual(mb.calculate_model_map_statistics(self.grid,a,b,self.valid)["blocked_linear_feature_ratio"],0.0)

    def test_all_linear(self):
        a,b = self.blank(),self.blank()
        a[:] = True
        self.assertEqual(mb.calculate_model_map_statistics(self.grid,a,b,self.valid)["linear_feature_coverage_ratio"],1.0)

    def test_all_blocked(self):
        a,b = self.blank(),self.blank()
        b[:] = True
        self.assertEqual(mb.calculate_model_map_statistics(self.grid,a,b,self.valid)["accessible_cell_count"],0)

    def test_full_overlap(self):
        a,b = self.blank(),self.blank()
        a[:] = b[:] = True
        self.assertEqual(mb.calculate_model_map_statistics(self.grid,a,b,self.valid)["blocked_linear_feature_ratio"],1.0)

    def test_valid_denominator(self):
        a,b = self.blank(),self.blank()
        self.valid[0,0] = False
        b[0,0] = True
        a[1,1] = True
        self.assertEqual(mb.calculate_model_map_statistics(self.grid,a,b,self.valid)["valid_linear_feature_coverage_ratio"],1/19)

    def test_invalid_not_valid_blocked(self):
        a,b = self.blank(),self.blank()
        self.valid[0,0] = False
        b[0,0] = True
        self.assertEqual(mb.calculate_model_map_statistics(self.grid,a,b,self.valid)["valid_inaccessible_cell_count"],0)

    def test_invalid_linear(self):
        a,b = self.blank(),self.blank()
        self.valid[0,0] = False
        a[0,0] = b[0,0] = True
        with self.assertRaisesRegex(ValueError, 'Linear features overlap'):
            mb.calculate_model_map_statistics(self.grid,a,b,self.valid)

    def test_all_invalid(self):
        a,b = self.blank(),self.blank()
        self.valid[:] = False
        b[:] = True
        with self.assertRaisesRegex(ValueError, 'No valid terrain'):
            mb.calculate_model_map_statistics(self.grid,a,b,self.valid)

    def test_partition(self):
        self.example()
        a,b = self.build()
        s = mb.calculate_model_map_statistics(self.grid,a,b,self.valid)
        self.assertEqual(s["accessible_cell_count"]+s["inaccessible_cell_count"],20)
        self.assertEqual(s["accessible_linear_feature_cell_count"]+s["linear_inaccessible_overlap_cell_count"],4)

    def test_independent_cell_reference(self):
        rng = np.random.default_rng(2022)
        for _ in range(30):
            self.valid = rng.random(self.grid.shape) > .3
            self.valid[0,0] = True
            a = (rng.random(self.grid.shape) > .5) & self.valid
            b = (rng.random(self.grid.shape) > .5) | ~self.valid
            rows = [(bool(v),bool(l),bool(k)) for v,l,k in zip(self.valid.flat,a.flat,b.flat)]
            s = mb.calculate_model_map_statistics(self.grid,a,b,self.valid)
            self.assertEqual(s["valid_cell_count"],sum(v for v,l,k in rows))
            self.assertEqual(s["linear_inaccessible_overlap_cell_count"],sum(l and k for v,l,k in rows))
            self.assertEqual(s["valid_inaccessible_cell_count"],sum(v and k for v,l,k in rows))
            self.assertEqual(s["accessible_linear_feature_cell_count"],sum(l and not k for v,l,k in rows))


if __name__ == "__main__":
    unittest.main()
