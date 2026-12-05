"""Unit tests for the common OSM schema."""

import unittest

from app.map_module.osm_schema import (
    FEATURE_KINDS,
    MASK_NAMES,
    PRIMARY_MASK_NAMES,
    ROAD_HIGHWAYS,
    TRAIL_HIGHWAYS,
    WATERWAY_TYPES,
    FeatureClass,
    classify_osm_tags,
    classify_shoreline,
    get_mask_names,
    build_feature_properties,
)


class TestOSMSchema(unittest.TestCase):

    def test_feature_kinds(self):
        self.assertEqual(len(FEATURE_KINDS), 7)

    def test_trail_classification(self):
        for highway in TRAIL_HIGHWAYS:
            with self.subTest(highway=highway):
                result = classify_osm_tags(
                    {"highway": highway},
                    "LineString",
                )

                self.assertEqual(
                    result,
                    (FeatureClass("trail", highway),),
                )

    def test_road_classification(self):
        for highway, subtype in ROAD_HIGHWAYS.items():
            with self.subTest(highway=highway):
                result = classify_osm_tags(
                    {"highway": highway},
                    "LineString",
                )

                self.assertEqual(
                    result,
                    (FeatureClass("road", subtype),),
                )

    def test_waterway_classification(self):
        for waterway in WATERWAY_TYPES:
            with self.subTest(waterway=waterway):
                result = classify_osm_tags(
                    {"waterway": waterway},
                    "LineString",
                )

                self.assertEqual(
                    result,
                    (FeatureClass("waterway", waterway),),
                )

    def test_river_area(self):
        result = classify_osm_tags(
            {"waterway": "riverbank"},
            "Polygon",
        )

        self.assertEqual(
            result,
            (FeatureClass("waterbody", "river_area"),),
        )

    def test_natural_water_river(self):
        result = classify_osm_tags(
            {"natural": "water", "water": "river"},
            "Polygon",
        )

        self.assertEqual(
            result,
            (FeatureClass("waterbody", "river_area"),),
        )

    def test_lake(self):
        result = classify_osm_tags(
            {"natural": "water", "water": "lake"},
            "Polygon",
        )

        self.assertEqual(
            result,
            (FeatureClass("waterbody", "lake"),),
        )

    def test_reservoir(self):
        result = classify_osm_tags(
            {"natural": "water", "water": "reservoir"},
            "Polygon",
        )

        self.assertEqual(
            result,
            (FeatureClass("waterbody", "reservoir"),),
        )

    def test_legacy_reservoir(self):
        result = classify_osm_tags(
            {"landuse": "reservoir"},
            "Polygon",
        )

        self.assertEqual(
            result,
            (FeatureClass("waterbody", "reservoir"),),
        )

    def test_unknown_waterbody(self):
        result = classify_osm_tags(
            {"natural": "water"},
            "Polygon",
        )

        self.assertEqual(
            result,
            (FeatureClass("waterbody", "other"),),
        )

    def test_railway(self):
        result = classify_osm_tags(
            {"railway": "rail"},
            "LineString",
        )

        self.assertEqual(
            result,
            (FeatureClass("railway", "rail"),),
        )

    def test_powerline(self):
        result = classify_osm_tags(
            {"power": "line"},
            "LineString",
        )

        self.assertEqual(
            result,
            (FeatureClass("powerline", "line"),),
        )

    def test_multiple_classifications(self):
        result = classify_osm_tags(
            {"highway": "path", "railway": "rail"},
            "LineString",
        )

        self.assertEqual(
            result,
            (
                FeatureClass("trail", "path"),
                FeatureClass("railway", "rail"),
            ),
        )

    def test_multilinestring(self):
        result = classify_osm_tags(
            {"highway": "path"},
            "MultiLineString",
        )

        self.assertEqual(
            result,
            (FeatureClass("trail", "path"),),
        )

    def test_multipolygon(self):
        result = classify_osm_tags(
            {"natural": "water", "water": "lake"},
            "MultiPolygon",
        )

        self.assertEqual(
            result,
            (FeatureClass("waterbody", "lake"),),
        )

    def test_unsupported_tags(self):
        result = classify_osm_tags(
            {"building": "yes"},
            "Polygon",
        )

        self.assertEqual(result, ())

    def test_unsupported_geometry(self):
        result = classify_osm_tags(
            {"highway": "path"},
            "Point",
        )

        self.assertEqual(result, ())

    def test_waterbody_requires_polygon(self):
        result = classify_osm_tags(
            {"natural": "water", "water": "lake"},
            "LineString",
        )

        self.assertEqual(result, ())

    def test_invalid_kind(self):
        with self.assertRaises(ValueError):
            FeatureClass("unknown", "unknown")

    def test_invalid_subtype(self):
        with self.assertRaises(ValueError):
            FeatureClass("trail", "lake")

    def test_shoreline_classification(self):
        result = classify_shoreline(
            FeatureClass("waterbody", "lake")
        )

        self.assertEqual(
            result,
            FeatureClass("shoreline", "lake_boundary"),
        )

    def test_invalid_shoreline_source(self):
        with self.assertRaises(ValueError):
            classify_shoreline(
                FeatureClass("trail", "path")
            )

    def test_primary_masks(self):
        self.assertEqual(len(PRIMARY_MASK_NAMES), 7)

    def test_mask_names_unique(self):
        self.assertEqual(
            len(MASK_NAMES),
            len(set(MASK_NAMES)),
        )

    def test_road_masks(self):
        self.assertEqual(
            get_mask_names(
                FeatureClass("road", "major")
            ),
            ("road_mask", "road_major_mask"),
        )

    def test_waterbody_masks(self):
        self.assertEqual(
            get_mask_names(
                FeatureClass("waterbody", "lake")
            ),
            ("waterbody_mask", "lake_mask"),
        )

    def test_shoreline_masks(self):
        self.assertEqual(
            get_mask_names(
                FeatureClass(
                    "shoreline",
                    "river_boundary",
                )
            ),
            ("shoreline_mask", "river_boundary_mask"),
        )

    def test_other_waterbody_masks(self):
        self.assertEqual(
            get_mask_names(
                FeatureClass("waterbody", "other")
            ),
            ("waterbody_mask", "waterbody_other_mask"),
        )

    def test_other_shoreline_masks(self):
        self.assertEqual(
            get_mask_names(
                FeatureClass("shoreline", "other")
            ),
            ("shoreline_mask", "shoreline_other_mask"),
        )

    def test_trail_masks(self):
        self.assertEqual(
            get_mask_names(
                FeatureClass("trail", "path")
            ),
            ("trail_mask",),
        )

    def test_feature_properties(self):
        tags = {
            "highway": "path",
            "name": "Test Trail",
            "surface": "ground",
            "bridge": "yes",
            "access": "private",
        }

        result = build_feature_properties(
            FeatureClass("trail", "path"),
            osm_type="way",
            osm_id=123456,
            tags=tags,
        )

        self.assertEqual(result["kind"], "trail")
        self.assertEqual(result["subtype"], "path")
        self.assertEqual(result["name"], "Test Trail")
        self.assertEqual(result["osm_type"], "way")
        self.assertEqual(result["osm_id"], 123456)
        self.assertEqual(result["osm_tags"], tags)
        self.assertIsNot(result["osm_tags"], tags)
        self.assertNotIn("status", result)

    def test_invalid_osm_type(self):
        with self.assertRaises(ValueError):
            build_feature_properties(
                FeatureClass("trail", "path"),
                osm_type="unknown",
                osm_id=123456,
                tags={},
            )

    def test_invalid_osm_id(self):
        with self.assertRaises(ValueError):
            build_feature_properties(
                FeatureClass("trail", "path"),
                osm_type="way",
                osm_id=-1,
                tags={},
            )


if __name__ == "__main__":
    unittest.main()
