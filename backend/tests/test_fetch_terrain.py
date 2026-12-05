"""Unit tests for the common Overpass extraction pipeline."""

import io
import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs

from shapely.geometry import shape

from app.map_module.grid_spec import GridSpec

from app.fetch_terrain import (
    OVERPASS_ENDPOINT,
    OVERPASS_SELECTORS,
    OVERPASS_HTTP_TIMEOUT,
    validate_overpass_bbox,
    split_overpass_bbox,
    build_overpass_query,
    request_overpass_tile,
    collect_overpass_elements,
    overpass_coordinates,
    overpass_way_to_raw_features,
    overpass_relation_to_raw_features,
    overpass_to_raw_geojson,
    normalize_overpass_features,
    calculate_overpass_sha256,
    save_overpass_geojson,
    extract_common_overpass,
)


# ============================================================
# Test fixtures
# ============================================================

BBOX = (126.96, 37.63, 127.01, 37.68)

TIMESTAMP = "2026-12-04T00:00:00Z"

LINE = [
    (126.980, 37.650),
    (126.985, 37.655),
]

OUTER = [
    (126.980, 37.650),
    (126.990, 37.650),
    (126.990, 37.660),
    (126.980, 37.660),
    (126.980, 37.650),
]

INNER = [
    (126.982, 37.652),
    (126.984, 37.652),
    (126.984, 37.654),
    (126.982, 37.654),
    (126.982, 37.652),
]


def points(coordinates):
    return [
        {"lon": lon, "lat": lat}
        for lon, lat in coordinates
    ]


def make_way(osm_id, tags, coordinates=LINE):
    return {
        "type": "way",
        "id": osm_id,
        "tags": tags,
        "geometry": points(coordinates),
    }


def make_relation():
    return {
        "type": "relation",
        "id": 300,
        "tags": {
            "type": "multipolygon",
            "natural": "water",
            "water": "river",
        },
        "members": [
            {
                "type": "way",
                "ref": 301,
                "role": "outer",
                "geometry": points(OUTER[:3]),
            },
            {
                "type": "way",
                "ref": 302,
                "role": "outer",
                "geometry": points(OUTER[2:]),
            },
            {
                "type": "way",
                "ref": 303,
                "role": "inner",
                "geometry": points(INNER),
            },
        ],
    }


def make_response(elements, timestamp=TIMESTAMP):
    return {
        "elements": elements,
        "osm3s": {
            "timestamp_osm_base": timestamp,
        },
    }


def mock_http_response(data):
    return io.BytesIO(
        json.dumps(data).encode("utf-8")
    )


def make_grid():
    return GridSpec(
        grid_id="overpass-test",
        crs="EPSG:5179",
        origin_x=952575.0,
        origin_y=1964180.0,
        cell_size_m=10,
        rows=400,
        columns=400,
    )


# ============================================================
# 1. BBOX validation and tile division
# ============================================================

class TestOverpassBBox(unittest.TestCase):

    def test_valid_bbox(self):
        self.assertEqual(
            validate_overpass_bbox(BBOX),
            BBOX,
        )

    def test_invalid_bbox_length(self):
        with self.assertRaises(ValueError):
            validate_overpass_bbox(
                (126.9, 37.6, 127.0)
            )

    def test_invalid_coordinate_bounds(self):
        invalid = [
            (127, 37, 126, 38),
            (126, 38, 127, 37),
            (-181, 37, 127, 38),
            (126, -91, 127, 38),
        ]

        for bbox in invalid:
            with self.subTest(bbox=bbox):
                with self.assertRaises(ValueError):
                    validate_overpass_bbox(bbox)

    def test_nonfinite_and_invalid_coordinates(self):
        for value in (
            float("nan"),
            float("inf"),
            True,
            "126.9",
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_overpass_bbox(
                        (value, 37, 127, 38)
                    )

    def test_four_tiles(self):
        tiles = split_overpass_bbox(
            BBOX,
            divisions=2,
        )

        self.assertEqual(len(tiles), 4)
        self.assertEqual(tiles[0][:2], BBOX[:2])
        self.assertEqual(tiles[-1][2:], BBOX[2:])

        # Adjacent tiles share their boundaries.
        self.assertEqual(
            tiles[0][2],
            tiles[1][0],
        )

        self.assertEqual(
            tiles[0][3],
            tiles[2][1],
        )

    def test_single_tile(self):
        self.assertEqual(
            split_overpass_bbox(
                BBOX,
                divisions=1,
            ),
            [BBOX],
        )

    def test_invalid_divisions(self):
        for divisions in (0, -1, 1.5, True):
            with self.subTest(divisions=divisions):
                with self.assertRaises(ValueError):
                    split_overpass_bbox(
                        BBOX,
                        divisions=divisions,
                    )


# ============================================================
# 2. Overpass query generation
# ============================================================

class TestOverpassQuery(unittest.TestCase):

    def test_query_coordinate_order(self):
        query = build_overpass_query(BBOX)

        self.assertIn(
            "(37.63,126.96,37.68,127.01)",
            query,
        )

    def test_all_selectors_included(self):
        query = build_overpass_query(BBOX)

        self.assertEqual(
            len(OVERPASS_SELECTORS),
            9,
        )

        for selector in OVERPASS_SELECTORS:
            with self.subTest(selector=selector):
                self.assertIn(selector, query)

    def test_query_output_format(self):
        query = build_overpass_query(BBOX)

        self.assertTrue(
            query.startswith("[out:json]")
        )

        self.assertTrue(
            query.endswith("out geom;")
        )


# ============================================================
# 3. API request and retry handling
# ============================================================

class TestOverpassRequest(unittest.TestCase):

    @patch("app.fetch_terrain.urlopen")
    def test_successful_request(self, mock_urlopen):
        expected = make_response([])

        mock_urlopen.return_value = (
            mock_http_response(expected)
        )

        result = request_overpass_tile(BBOX)

        self.assertEqual(result, expected)

        mock_urlopen.assert_called_once()

        args, kwargs = mock_urlopen.call_args

        request = args[0]

        self.assertEqual(
            request.full_url,
            OVERPASS_ENDPOINT,
        )

        self.assertEqual(
            request.get_method(),
            "POST",
        )

        self.assertEqual(
            kwargs["timeout"],
            OVERPASS_HTTP_TIMEOUT,
        )

        payload = parse_qs(
            request.data.decode("utf-8")
        )

        self.assertEqual(
            payload["data"][0],
            build_overpass_query(BBOX),
        )

    @patch("app.fetch_terrain.time.sleep")
    @patch("app.fetch_terrain.urlopen")
    def test_network_retry(
        self,
        mock_urlopen,
        mock_sleep,
    ):
        mock_urlopen.side_effect = [
            URLError("Temporary failure"),
            mock_http_response(
                make_response([])
            ),
        ]

        result = request_overpass_tile(BBOX)

        self.assertEqual(
            result["elements"],
            [],
        )

        self.assertEqual(
            mock_urlopen.call_count,
            2,
        )

        mock_sleep.assert_called_once_with(10)

    @patch("app.fetch_terrain.time.sleep")
    @patch("app.fetch_terrain.urlopen")
    def test_rate_limit_retry(
        self,
        mock_urlopen,
        mock_sleep,
    ):
        mock_urlopen.side_effect = [
            HTTPError(
                OVERPASS_ENDPOINT,
                429,
                "Too Many Requests",
                None,
                None,
            ),
            mock_http_response(
                make_response([])
            ),
        ]

        request_overpass_tile(BBOX)

        self.assertEqual(
            mock_urlopen.call_count,
            2,
        )

        mock_sleep.assert_called_once_with(10)

    @patch("app.fetch_terrain.time.sleep")
    @patch("app.fetch_terrain.urlopen")
    def test_nonretryable_http_error(
        self,
        mock_urlopen,
        mock_sleep,
    ):
        mock_urlopen.side_effect = HTTPError(
            OVERPASS_ENDPOINT,
            400,
            "Bad Request",
            None,
            None,
        )

        with self.assertRaises(HTTPError):
            request_overpass_tile(BBOX)

        mock_urlopen.assert_called_once()
        mock_sleep.assert_not_called()

    @patch("app.fetch_terrain.time.sleep")
    @patch("app.fetch_terrain.urlopen")
    def test_invalid_json_retry(
        self,
        mock_urlopen,
        mock_sleep,
    ):
        mock_urlopen.side_effect = [
            io.BytesIO(b"<html>Error</html>"),
            mock_http_response(
                make_response([])
            ),
        ]

        result = request_overpass_tile(BBOX)

        self.assertEqual(
            result["elements"],
            [],
        )

        self.assertEqual(
            mock_urlopen.call_count,
            2,
        )

        mock_sleep.assert_called_once_with(10)

    @patch("app.fetch_terrain.time.sleep")
    @patch("app.fetch_terrain.urlopen")
    def test_remark_retry(
        self,
        mock_urlopen,
        mock_sleep,
    ):
        mock_urlopen.side_effect = [
            mock_http_response({
                "remark": "Runtime error",
                "elements": [],
            }),
            mock_http_response(
                make_response([])
            ),
        ]

        request_overpass_tile(BBOX)

        self.assertEqual(
            mock_urlopen.call_count,
            2,
        )

        mock_sleep.assert_called_once_with(10)

    @patch("app.fetch_terrain.time.sleep")
    @patch("app.fetch_terrain.urlopen")
    def test_retry_exhaustion(
        self,
        mock_urlopen,
        mock_sleep,
    ):
        mock_urlopen.side_effect = [
            io.BytesIO(b""),
            io.BytesIO(b""),
            io.BytesIO(b""),
        ]

        with self.assertRaises(RuntimeError):
            request_overpass_tile(BBOX)

        self.assertEqual(
            mock_urlopen.call_count,
            3,
        )

        self.assertEqual(
            mock_sleep.call_count,
            2,
        )

        self.assertEqual(
            [
                call.args[0]
                for call in mock_sleep.call_args_list
            ],
            [10, 20],
        )

    @patch("app.fetch_terrain.time.sleep")
    @patch("app.fetch_terrain.urlopen")
    def test_invalid_elements_structure(
        self,
        mock_urlopen,
        mock_sleep,
    ):
        mock_urlopen.return_value = (
            mock_http_response({
                "elements": {},
            })
        )

        with self.assertRaises(ValueError):
            request_overpass_tile(BBOX)

        mock_urlopen.assert_called_once()
        mock_sleep.assert_not_called()


# ============================================================
# 4. Collection and deduplication
# ============================================================

class TestOverpassCollection(unittest.TestCase):

    @patch("app.fetch_terrain.request_overpass_tile")
    def test_identical_duplicates(
        self,
        mock_request,
    ):
        a = make_way(
            100,
            {"highway": "path"},
        )

        b = make_way(
            200,
            {"waterway": "stream"},
        )

        mock_request.side_effect = [
            make_response([a, b]),
            make_response([a]),
            make_response([b]),
            make_response([]),
        ]

        result = collect_overpass_elements(BBOX)

        stats = result["collection"]

        self.assertEqual(
            mock_request.call_count,
            4,
        )

        self.assertEqual(
            stats["raw_element_count"],
            4,
        )

        self.assertEqual(
            stats["unique_element_count"],
            2,
        )

        self.assertEqual(
            stats["duplicate_element_count"],
            2,
        )

        self.assertTrue(
            stats["all_tiles_completed"]
        )

    @patch("app.fetch_terrain.request_overpass_tile")
    def test_conflicting_duplicates(
        self,
        mock_request,
    ):
        mock_request.side_effect = [
            make_response([
                make_way(
                    100,
                    {"highway": "path"},
                )
            ]),
            make_response([
                make_way(
                    100,
                    {"highway": "track"},
                )
            ]),
        ]

        with self.assertRaises(ValueError):
            collect_overpass_elements(BBOX)

    @patch("app.fetch_terrain.request_overpass_tile")
    def test_timestamp_range(
        self,
        mock_request,
    ):
        timestamps = [
            "2026-12-04T00:00:00Z",
            "2026-12-04T00:01:00Z",
            "2026-12-04T00:02:00Z",
            "2026-12-04T00:03:00Z",
        ]

        mock_request.side_effect = [
            make_response([], timestamp)
            for timestamp in timestamps
        ]

        result = collect_overpass_elements(BBOX)

        self.assertEqual(
            result["osm3s"]["timestamp_osm_base"],
            timestamps[0],
        )

        self.assertEqual(
            result["osm3s"][
                "timestamp_osm_base_latest"
            ],
            timestamps[-1],
        )

    @patch("app.fetch_terrain.request_overpass_tile")
    def test_deterministic_element_order(
        self,
        mock_request,
    ):
        mock_request.return_value = make_response([
            make_way(200, {"highway": "path"}),
            make_way(100, {"highway": "path"}),
        ])

        result = collect_overpass_elements(
            BBOX,
            divisions=1,
        )

        self.assertEqual(
            [
                element["id"]
                for element in result["elements"]
            ],
            [100, 200],
        )

    @patch("app.fetch_terrain.request_overpass_tile")
    def test_invalid_element_id(
        self,
        mock_request,
    ):
        mock_request.return_value = make_response([
            make_way(
                True,
                {"highway": "path"},
            )
        ])

        with self.assertRaises(ValueError):
            collect_overpass_elements(
                BBOX,
                divisions=1,
            )

    @patch("app.fetch_terrain.request_overpass_tile")
    def test_tile_failure(
        self,
        mock_request,
    ):
        mock_request.side_effect = [
            make_response([]),
            RuntimeError("API failure"),
        ]

        with self.assertRaises(RuntimeError):
            collect_overpass_elements(BBOX)

        self.assertEqual(
            mock_request.call_count,
            2,
        )


# ============================================================
# 5. Geometry conversion and normalization
# ============================================================

class TestOverpassGeometry(unittest.TestCase):

    def test_coordinate_conversion(self):
        result = overpass_coordinates(
            points(LINE)
        )

        self.assertEqual(
            result,
            [list(point) for point in LINE],
        )

    def test_invalid_geometry(self):
        invalid = [
            None,
            [],
            [{"lon": 127, "lat": 37}],
            [
                {"lon": 181, "lat": 37},
                {"lon": 127, "lat": 37},
            ],
            [
                {"lon": 127, "lat": 91},
                {"lon": 127, "lat": 37},
            ],
            [
                {"lon": float("nan"), "lat": 37},
                {"lon": 127, "lat": 37},
            ],
        ]

        for geometry in invalid:
            with self.subTest(geometry=geometry):
                with self.assertRaises(ValueError):
                    overpass_coordinates(geometry)

    def test_open_way(self):
        features = overpass_way_to_raw_features(
            make_way(
                100,
                {"highway": "path"},
            )
        )

        self.assertEqual(len(features), 1)

        self.assertEqual(
            features[0]["geometry"]["type"],
            "LineString",
        )

    def test_closed_waterbody(self):
        features = overpass_way_to_raw_features(
            make_way(
                100,
                {
                    "natural": "water",
                    "water": "lake",
                },
                OUTER,
            )
        )

        self.assertEqual(len(features), 2)

        self.assertEqual(
            {
                feature["geometry"]["type"]
                for feature in features
            },
            {"LineString", "MultiPolygon"},
        )

    def test_area_no(self):
        features = overpass_way_to_raw_features(
            make_way(
                100,
                {
                    "natural": "water",
                    "area": "no",
                },
                OUTER,
            )
        )

        self.assertEqual(len(features), 1)

        self.assertEqual(
            features[0]["geometry"]["type"],
            "LineString",
        )

    def test_closed_road(self):
        features = overpass_way_to_raw_features(
            make_way(
                100,
                {"highway": "residential"},
                OUTER,
            )
        )

        self.assertEqual(len(features), 1)

        self.assertEqual(
            features[0]["geometry"]["type"],
            "LineString",
        )

    def test_relation_with_island(self):
        features = (
            overpass_relation_to_raw_features(
                make_relation()
            )
        )

        self.assertEqual(len(features), 1)

        geometry = shape(
            features[0]["geometry"]
        )

        self.assertTrue(geometry.is_valid)

        self.assertEqual(
            geometry.geom_type,
            "MultiPolygon",
        )

        self.assertEqual(
            sum(
                len(polygon.interiors)
                for polygon in geometry.geoms
            ),
            1,
        )

    def test_invalid_relation(self):
        relation = make_relation()

        # Remove one outer segment.
        del relation["members"][1]

        with self.assertRaises(ValueError):
            overpass_relation_to_raw_features(
                relation
            )

    def test_node_exclusion(self):
        data = {
            "elements": [
                {
                    "type": "node",
                    "id": 100,
                    "tags": {"power": "tower"},
                }
            ]
        }

        raw, stats = overpass_to_raw_geojson(
            data
        )

        self.assertEqual(raw["features"], [])

        self.assertEqual(
            stats["skipped_elements"]["node"],
            1,
        )

    def test_common_normalization(self):
        data = {
            "elements": [
                make_way(
                    100,
                    {"highway": "path"},
                ),
                make_way(
                    200,
                    {
                        "natural": "water",
                        "water": "lake",
                    },
                    OUTER,
                ),
                make_relation(),
            ]
        }

        features, stats = (
            normalize_overpass_features(data)
        )

        self.assertEqual(len(features), 5)

        self.assertEqual(
            stats["normalization"]["kind_counts"],
            {
                "trail": 1,
                "waterbody": 2,
                "shoreline": 2,
            },
        )

        ids = [
            feature["id"]
            for feature in features
        ]

        self.assertEqual(
            len(ids),
            len(set(ids)),
        )

        for feature in features:
            self.assertTrue(
                shape(feature["geometry"]).is_valid
            )

    def test_empty_collection(self):
        features, stats = (
            normalize_overpass_features({
                "elements": [],
            })
        )

        self.assertEqual(features, [])

        self.assertEqual(
            stats["normalization"]["feature_count"],
            0,
        )


# ============================================================
# 6. Deterministic SHA256
# ============================================================

class TestOverpassHash(unittest.TestCase):

    def test_order_independence(self):
        a = make_way(
            100,
            {"highway": "path"},
        )

        b = make_way(
            200,
            {"waterway": "stream"},
        )

        hash1 = calculate_overpass_sha256({
            "elements": [a, b],
        })

        hash2 = calculate_overpass_sha256({
            "elements": [b, a],
        })

        self.assertEqual(len(hash1), 64)
        self.assertEqual(hash1, hash2)

    def test_content_change(self):
        a = make_way(
            100,
            {"highway": "path"},
        )

        b = make_way(
            100,
            {"highway": "track"},
        )

        self.assertNotEqual(
            calculate_overpass_sha256({
                "elements": [a],
            }),
            calculate_overpass_sha256({
                "elements": [b],
            }),
        )


# ============================================================
# 7. Safe GeoJSON output
# ============================================================

class TestOverpassSave(unittest.TestCase):

    def test_save_geojson(self):
        data = {
            "type": "FeatureCollection",
            "features": [],
        }

        with tempfile.TemporaryDirectory() as directory:
            output = (
                Path(directory)
                / "nested"
                / "features.geojson"
            )

            save_overpass_geojson(data, output)

            self.assertTrue(output.is_file())

            saved = json.loads(
                output.read_text(encoding="utf-8")
            )

            self.assertEqual(saved, data)

            self.assertEqual(
                list(output.parent.glob(".overpass-*.tmp")),
                [],
            )

    def test_overwrite_protection(self):
        with tempfile.TemporaryDirectory() as directory:
            output = (
                Path(directory)
                / "features.geojson"
            )

            output.write_text(
                "original",
                encoding="utf-8",
            )

            with self.assertRaises(FileExistsError):
                save_overpass_geojson({}, output)

            self.assertEqual(
                output.read_text(encoding="utf-8"),
                "original",
            )

    def test_invalid_extension(self):
        with tempfile.TemporaryDirectory() as directory:
            output = (
                Path(directory)
                / "features.json"
            )

            with self.assertRaises(ValueError):
                save_overpass_geojson({}, output)

            self.assertFalse(output.exists())

    def test_serialization_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            output = (
                Path(directory)
                / "features.geojson"
            )

            with self.assertRaises(ValueError):
                save_overpass_geojson(
                    {"value": float("nan")},
                    output,
                )

            self.assertFalse(output.exists())

            self.assertEqual(
                list(Path(directory).iterdir()),
                [],
            )


# ============================================================
# 8. Complete extraction pipeline
# ============================================================

class TestOverpassPipeline(unittest.TestCase):

    @patch("app.fetch_terrain.request_overpass_tile")
    def test_complete_pipeline(
        self,
        mock_request,
    ):
        grid = make_grid()

        trail = make_way(
            100,
            {"highway": "path"},
        )

        lake = make_way(
            200,
            {
                "natural": "water",
                "water": "lake",
            },
            OUTER,
        )

        mock_request.side_effect = [
            make_response([trail, lake]),
            make_response([trail]),
            make_response([lake]),
            make_response([]),
        ]

        with tempfile.TemporaryDirectory() as directory:
            output = (
                Path(directory)
                / "features.geojson"
            )

            result = extract_common_overpass(
                grid=grid,
                output_path=output,
            )

            self.assertTrue(output.is_file())

            self.assertEqual(
                mock_request.call_count,
                4,
            )

            metadata = result["metadata"]

            self.assertEqual(
                metadata["grid"],
                grid.to_dict(),
            )

            self.assertEqual(
                metadata["osm_schema_version"],
                1,
            )

            self.assertEqual(
                metadata["classification_version"],
                1,
            )

            self.assertEqual(
                metadata["coordinate_reference_system"],
                "EPSG:4326",
            )

            self.assertEqual(
                metadata["source"]["method"],
                "overpass",
            )

            self.assertEqual(
                metadata["source"]["version"],
                TIMESTAMP,
            )

            self.assertEqual(
                len(metadata["source"]["sha256"]),
                64,
            )

            self.assertEqual(
                metadata["extraction"]["tile_count"],
                4,
            )

            self.assertEqual(
                metadata["extraction"][
                    "duplicate_element_count"
                ],
                2,
            )

            self.assertEqual(
                metadata["statistics"]["feature_count"],
                3,
            )

            self.assertEqual(
                len(result["features"]),
                3,
            )

            saved = json.loads(
                output.read_text(encoding="utf-8")
            )

            self.assertEqual(
                saved,
                json.loads(json.dumps(result)),
            )

    @patch("app.fetch_terrain.request_overpass_tile")
    def test_failed_pipeline_creates_no_output(
        self,
        mock_request,
    ):
        mock_request.side_effect = [
            make_response([]),
            RuntimeError("API failure"),
        ]

        with tempfile.TemporaryDirectory() as directory:
            output = (
                Path(directory)
                / "features.geojson"
            )

            with self.assertRaises(RuntimeError):
                extract_common_overpass(
                    grid=make_grid(),
                    output_path=output,
                )

            self.assertFalse(output.exists())

            self.assertEqual(
                list(Path(directory).iterdir()),
                [],
            )

    @patch(
        "app.fetch_terrain.collect_overpass_elements"
    )
    def test_existing_output_prevents_collection(
        self,
        mock_collect,
    ):
        with tempfile.TemporaryDirectory() as directory:
            output = (
                Path(directory)
                / "features.geojson"
            )

            output.write_text(
                "original",
                encoding="utf-8",
            )

            with self.assertRaises(FileExistsError):
                extract_common_overpass(
                    grid=make_grid(),
                    output_path=output,
                )

            mock_collect.assert_not_called()

    @patch(
        "app.fetch_terrain.collect_overpass_elements"
    )
    def test_invalid_buffer_prevents_collection(
        self,
        mock_collect,
    ):
        with tempfile.TemporaryDirectory() as directory:
            output = (
                Path(directory)
                / "features.geojson"
            )

            with self.assertRaises(ValueError):
                extract_common_overpass(
                    grid=make_grid(),
                    output_path=output,
                    buffer_m=-1,
                )

            mock_collect.assert_not_called()

            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()