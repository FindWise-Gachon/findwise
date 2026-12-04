"""Tests for common OSM geometry processing."""

import unittest

from shapely.geometry import Point, shape

from app.osm import (
    join_rings,
    water_geometry,
    validate_geometry,
    build_osm_features,
)


OUTER = [
    (0, 0),
    (4, 0),
    (4, 4),
    (0, 4),
    (0, 0),
]

INNER = [
    (1, 1),
    (2, 1),
    (2, 2),
    (1, 2),
    (1, 1),
]

LINE = {
    "type": "LineString",
    "coordinates": [(0, 0), (1, 1)],
}

LAKE = {
    "type": "Polygon",
    "coordinates": [OUTER],
}

LAKE_WITH_ISLAND = {
    "type": "Polygon",
    "coordinates": [OUTER, INNER],
}


def make_member(coordinates, role):
    return {
        "type": "way",
        "role": role,
        "geometry": [
            {"lon": lon, "lat": lat}
            for lon, lat in coordinates
        ],
    }


class TestOSMGeometry(unittest.TestCase):

    # Existing ring assembly

    def test_closed_ring(self):
        rings = join_rings([OUTER])
        self.assertEqual(len(rings), 1)

    def test_fragmented_ring(self):
        segments = [
            [(0, 0), (4, 0)],
            [(4, 0), (4, 4)],
            [(4, 4), (0, 4)],
            [(0, 4), (0, 0)],
        ]

        rings = join_rings(segments)

        self.assertEqual(len(rings), 1)
        self.assertEqual(rings[0][0], rings[0][-1])

    def test_reversed_segment(self):
        segments = [
            [(0, 0), (4, 0)],
            [(4, 4), (4, 0)],
            [(4, 4), (0, 4)],
            [(0, 4), (0, 0)],
        ]

        self.assertEqual(len(join_rings(segments)), 1)

    def test_open_ring(self):
        with self.assertRaises(ValueError):
            join_rings([[(0, 0), (1, 1)]])

    def test_empty_segment(self):
        with self.assertRaises(ValueError):
            join_rings([OUTER, []])

    def test_single_point_segment(self):
        with self.assertRaises(ValueError):
            join_rings([[(0, 0)]])

    # Existing water relation assembly

    def test_water_relation(self):
        relation = {
            "members": [
                make_member(OUTER, "outer"),
            ]
        }

        geom = shape(water_geometry(relation))

        self.assertTrue(geom.is_valid)
        self.assertAlmostEqual(geom.area, 16)

    def test_water_relation_with_island(self):
        relation = {
            "members": [
                make_member(OUTER, "outer"),
                make_member(INNER, "inner"),
            ]
        }

        geom = shape(water_geometry(relation))

        self.assertAlmostEqual(geom.area, 15)
        self.assertFalse(geom.contains(Point(1.5, 1.5)))
        self.assertTrue(geom.contains(Point(3, 3)))

    def test_water_relation_without_exterior(self):
        relation = {
            "members": [
                make_member(INNER, "inner"),
            ]
        }

        with self.assertRaises(ValueError):
            water_geometry(relation)

    def test_island_outside_exterior(self):
        outside = [
            (5, 5), (6, 5),
            (6, 6), (5, 6),
            (5, 5),
        ]

        relation = {
            "members": [
                make_member(OUTER, "outer"),
                make_member(outside, "inner"),
            ]
        }

        with self.assertRaises(ValueError):
            water_geometry(relation)

    # Geometry validation

    def test_valid_line(self):
        geom = validate_geometry(LINE)
        self.assertEqual(geom.geom_type, "LineString")

    def test_valid_polygon(self):
        geom = validate_geometry(LAKE)
        self.assertEqual(geom.geom_type, "Polygon")

    def test_valid_multipolygon(self):
        second = [
            (5, 5), (6, 5),
            (6, 6), (5, 6),
            (5, 5),
        ]

        geometry = {
            "type": "MultiPolygon",
            "coordinates": [[OUTER], [second]],
        }

        geom = validate_geometry(geometry)

        self.assertEqual(len(geom.geoms), 2)
        self.assertAlmostEqual(geom.area, 17)

    def test_empty_geometry(self):
        with self.assertRaises(ValueError):
            validate_geometry({
                "type": "LineString",
                "coordinates": [],
            })

    def test_unsupported_geometry(self):
        with self.assertRaises(ValueError):
            validate_geometry({
                "type": "Point",
                "coordinates": [0, 0],
            })

    def test_invalid_polygon(self):
        geometry = {
            "type": "Polygon",
            "coordinates": [[
                (0, 0), (2, 2),
                (0, 2), (2, 0),
                (0, 0),
            ]],
        }

        with self.assertRaises(ValueError):
            validate_geometry(geometry)

    def test_outside_longitude(self):
        with self.assertRaises(ValueError):
            validate_geometry({
                "type": "LineString",
                "coordinates": [
                    (181, 0), (182, 1),
                ],
            })

    def test_outside_latitude(self):
        with self.assertRaises(ValueError):
            validate_geometry({
                "type": "LineString",
                "coordinates": [
                    (0, 91), (1, 92),
                ],
            })

    def test_three_dimensional_geometry(self):
        with self.assertRaises(ValueError):
            validate_geometry({
                "type": "LineString",
                "coordinates": [
                    (0, 0, 10), (1, 1, 20),
                ],
            })

    # Common feature generation

    def test_trail_feature(self):
        features = build_osm_features(
            osm_type="way",
            osm_id=100,
            tags={"highway": "path"},
            geometry=LINE,
        )

        self.assertEqual(len(features), 1)
        self.assertEqual(
            features[0]["properties"]["kind"],
            "trail",
        )

        self.assertEqual(
            features[0]["id"],
            "osm-way-100-trail-path",
        )

    def test_waterbody_and_shoreline(self):
        features = build_osm_features(
            osm_type="way",
            osm_id=200,
            tags={
                "natural": "water",
                "water": "lake",
            },
            geometry=LAKE,
        )

        self.assertEqual(len(features), 2)

        self.assertEqual(
            features[0]["properties"]["kind"],
            "waterbody",
        )

        self.assertEqual(
            features[1]["properties"]["kind"],
            "shoreline",
        )

        self.assertEqual(
            features[1]["properties"]["subtype"],
            "lake_boundary",
        )

    def test_shoreline_preserves_island_boundary(self):
        features = build_osm_features(
            osm_type="relation",
            osm_id=300,
            tags={
                "natural": "water",
                "water": "lake",
            },
            geometry=LAKE_WITH_ISLAND,
        )

        waterbody = shape(features[0]["geometry"])
        shoreline = shape(features[1]["geometry"])

        self.assertAlmostEqual(waterbody.area, 15)
        self.assertFalse(
            waterbody.contains(Point(1.5, 1.5))
        )

        self.assertEqual(
            shoreline.geom_type,
            "MultiLineString",
        )

        self.assertEqual(len(shoreline.geoms), 2)
        self.assertAlmostEqual(shoreline.length, 20)

    def test_unique_feature_ids(self):
        features = build_osm_features(
            osm_type="way",
            osm_id=400,
            tags={
                "natural": "water",
                "water": "river",
            },
            geometry=LAKE,
        )

        ids = [feature["id"] for feature in features]

        self.assertEqual(len(ids), len(set(ids)))

    def test_original_tags_preserved(self):
        tags = {
            "highway": "path",
            "surface": "ground",
            "bridge": "yes",
            "access": "private",
        }

        features = build_osm_features(
            osm_type="way",
            osm_id=500,
            tags=tags,
            geometry=LINE,
        )

        properties = features[0]["properties"]

        self.assertEqual(properties["osm_tags"], tags)
        self.assertNotIn("status", properties)

    def test_multiple_feature_classes(self):
        features = build_osm_features(
            osm_type="way",
            osm_id=600,
            tags={
                "highway": "path",
                "railway": "rail",
            },
            geometry=LINE,
        )

        kinds = {
            feature["properties"]["kind"]
            for feature in features
        }

        self.assertEqual(kinds, {"trail", "railway"})

    def test_unsupported_tags(self):
        features = build_osm_features(
            osm_type="way",
            osm_id=700,
            tags={"building": "yes"},
            geometry=LAKE,
        )

        self.assertEqual(features, [])


if __name__ == "__main__":
    unittest.main()
