import hashlib
import json
import subprocess
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.map_module.grid_spec import GridSpec

from app.map_module.osm_extract import (
    COMMON_OSM_FILTERS,
    get_grid_bbox,
    run_osmium,
    calculate_sha256,
    normalize_osm_features,
    extract_common_osm,
)


MODULE = "app.map_module.osm_extract"


def make_grid():
    """Create a small projected test grid."""

    return GridSpec(
        grid_id="osm-test-grid",
        crs="EPSG:32611",
        origin_x=270000,
        origin_y=4182000,
        cell_size_m=10,
        rows=100,
        columns=100,
    )


def make_raw_feature(
    osm_id=1,
    osm_type="way",
    tags=None,
    geometry=None,
):
    """Create an Osmium-style raw GeoJSON feature."""

    if tags is None:
        tags = {"highway": "path"}

    if geometry is None:
        geometry = {
            "type": "LineString",
            "coordinates": [
                [-119.59, 37.74],
                [-119.58, 37.75],
            ],
        }

    return {
        "type": "Feature",
        "properties": {
            "@type": osm_type,
            "@id": osm_id,
            **tags,
        },
        "geometry": geometry,
    }


def make_collection(*features):
    """Create a raw GeoJSON FeatureCollection."""

    return {
        "type": "FeatureCollection",
        "features": list(features),
    }


def make_polygon():
    """Create a valid test polygon."""

    return {
        "type": "Polygon",
        "coordinates": [[
            [-119.59, 37.74],
            [-119.58, 37.74],
            [-119.58, 37.75],
            [-119.59, 37.75],
            [-119.59, 37.74],
        ]],
    }


class TestGridBBox(unittest.TestCase):

    def setUp(self):
        self.grid = make_grid()

    def test_bbox_order(self):

        west, south, east, north = get_grid_bbox(
            self.grid,
            buffer_m=0,
        )

        self.assertLess(west, east)
        self.assertLess(south, north)

    def test_bbox_wgs84_bounds(self):

        west, south, east, north = get_grid_bbox(
            self.grid
        )

        self.assertTrue(-180 <= west <= east <= 180)
        self.assertTrue(-90 <= south <= north <= 90)

    def test_buffer_expands_bbox(self):

        original = get_grid_bbox(
            self.grid,
            buffer_m=0,
        )

        expanded = get_grid_bbox(
            self.grid,
            buffer_m=100,
        )

        self.assertLess(expanded[0], original[0])
        self.assertLess(expanded[1], original[1])
        self.assertGreater(expanded[2], original[2])
        self.assertGreater(expanded[3], original[3])

    def test_grid_dictionary(self):

        expected = get_grid_bbox(self.grid)

        actual = get_grid_bbox(
            self.grid.to_dict()
        )

        self.assertEqual(actual, expected)

    def test_negative_buffer(self):

        with self.assertRaises(ValueError):
            get_grid_bbox(
                self.grid,
                buffer_m=-1,
            )

    def test_invalid_buffer(self):

        for value in (
            float("nan"),
            float("inf"),
            True,
            "100",
            None,
        ):

            with self.subTest(value=value):

                with self.assertRaises(ValueError):
                    get_grid_bbox(
                        self.grid,
                        buffer_m=value,
                    )


class TestRunOsmium(unittest.TestCase):

    @patch(f"{MODULE}.subprocess.run")
    @patch(f"{MODULE}.shutil.which")
    def test_command_uses_executable_name(
        self,
        mock_which,
        mock_run,
    ):

        mock_which.return_value = (
            r"C:\tools\osmium.EXE"
        )

        run_osmium("--version")

        mock_which.assert_called_once_with(
            "osmium"
        )

        mock_run.assert_called_once_with(
            ["osmium", "--version"],
            check=True,
        )

    @patch(f"{MODULE}.subprocess.run")
    @patch(f"{MODULE}.shutil.which")
    def test_missing_osmium(
        self,
        mock_which,
        mock_run,
    ):

        mock_which.return_value = None

        with self.assertRaises(RuntimeError):
            run_osmium("--version")

        mock_run.assert_not_called()

    @patch(f"{MODULE}.subprocess.run")
    @patch(f"{MODULE}.shutil.which")
    def test_command_failure(
        self,
        mock_which,
        mock_run,
    ):

        mock_which.return_value = "osmium"

        mock_run.side_effect = (
            subprocess.CalledProcessError(
                2,
                ["osmium", "extract"],
            )
        )

        with self.assertRaises(
            subprocess.CalledProcessError
        ):
            run_osmium("extract")


class TestSHA256(unittest.TestCase):

    def test_known_hash(self):

        with TemporaryDirectory() as directory:

            path = Path(directory) / "sample.pbf"

            path.write_bytes(b"abc")

            expected = (
                "ba7816bf8f01cfea414140de5dae2223"
                "b00361a396177a9cb410ff61f20015ad"
            )

            self.assertEqual(
                calculate_sha256(path),
                expected,
            )

    def test_large_file_hash(self):

        with TemporaryDirectory() as directory:

            path = Path(directory) / "large.pbf"

            content = b"abc" * 500000

            path.write_bytes(content)

            expected = hashlib.sha256(
                content
            ).hexdigest()

            self.assertEqual(
                calculate_sha256(path),
                expected,
            )

    def test_missing_file(self):

        with TemporaryDirectory() as directory:

            path = Path(directory) / "missing.pbf"

            with self.assertRaises(FileNotFoundError):
                calculate_sha256(path)


class TestNormalizeOSMFeatures(unittest.TestCase):

    def test_empty_collection(self):

        features, stats = normalize_osm_features(
            make_collection()
        )

        self.assertEqual(features, [])
        self.assertEqual(stats["raw_feature_count"], 0)
        self.assertEqual(stats["feature_count"], 0)

    def test_trail_feature(self):

        features, stats = normalize_osm_features(
            make_collection(make_raw_feature())
        )

        self.assertEqual(len(features), 1)

        properties = features[0]["properties"]

        self.assertEqual(properties["kind"], "trail")
        self.assertEqual(properties["subtype"], "path")
        self.assertEqual(properties["osm_id"], 1)
        self.assertEqual(properties["osm_type"], "way")

        self.assertEqual(
            stats["kind_counts"],
            {"trail": 1},
        )

    def test_road_feature(self):

        raw = make_raw_feature(
            tags={"highway": "secondary"}
        )

        features, _ = normalize_osm_features(
            make_collection(raw)
        )

        self.assertEqual(len(features), 1)

        properties = features[0]["properties"]

        self.assertEqual(properties["kind"], "road")
        self.assertEqual(
            properties["subtype"],
            "secondary",
        )

    def test_point_skipped(self):

        raw = make_raw_feature(
            osm_type="node",
            tags={"power": "tower"},
            geometry={
                "type": "Point",
                "coordinates": [-119.59, 37.74],
            },
        )

        features, stats = normalize_osm_features(
            make_collection(raw)
        )

        self.assertEqual(features, [])
        self.assertEqual(
            stats["skipped"]["point"],
            1,
        )

    def test_unsupported_tag_skipped(self):

        raw = make_raw_feature(
            tags={"highway": "cycleway"}
        )

        features, stats = normalize_osm_features(
            make_collection(raw)
        )

        self.assertEqual(features, [])

        self.assertEqual(
            stats["skipped"]["unsupported_classification"],
            1,
        )

        self.assertEqual(
            stats["skipped_tags"][
                "LineString:highway=cycleway"
            ],
            1,
        )

    def test_waterbody_and_shoreline(self):

        raw = make_raw_feature(
            tags={
                "natural": "water",
                "water": "lake",
            },
            geometry=make_polygon(),
        )

        features, stats = normalize_osm_features(
            make_collection(raw)
        )

        self.assertEqual(len(features), 2)

        self.assertEqual(
            stats["kind_counts"],
            {
                "waterbody": 1,
                "shoreline": 1,
            },
        )

        self.assertEqual(
            stats["subtype_counts"],
            {
                "waterbody/lake": 1,
                "shoreline/lake_boundary": 1,
            },
        )

    def test_relation_multipolygon(self):

        first = make_polygon()["coordinates"]

        second = [[
            [-119.57, 37.74],
            [-119.56, 37.74],
            [-119.56, 37.75],
            [-119.57, 37.75],
            [-119.57, 37.74],
        ]]

        raw = make_raw_feature(
            osm_id=100,
            osm_type="relation",
            tags={
                "type": "multipolygon",
                "natural": "water",
                "water": "river",
            },
            geometry={
                "type": "MultiPolygon",
                "coordinates": [first, second],
            },
        )

        features, stats = normalize_osm_features(
            make_collection(raw)
        )

        self.assertEqual(len(features), 2)

        self.assertEqual(
            stats["subtype_counts"],
            {
                "waterbody/river_area": 1,
                "shoreline/river_boundary": 1,
            },
        )

        for feature in features:

            self.assertEqual(
                feature["properties"]["osm_type"],
                "relation",
            )

            self.assertEqual(
                feature["properties"]["osm_id"],
                100,
            )

    def test_identical_duplicate(self):

        raw = make_raw_feature()

        features, stats = normalize_osm_features(
            make_collection(raw, raw)
        )

        self.assertEqual(len(features), 1)

        self.assertEqual(
            stats["skipped"]["identical_duplicate"],
            1,
        )

    def test_conflicting_duplicate(self):

        first = make_raw_feature(osm_id=1)

        second = make_raw_feature(
            osm_id=1,
            geometry={
                "type": "LineString",
                "coordinates": [
                    [-119.59, 37.74],
                    [-119.57, 37.76],
                ],
            },
        )

        with self.assertRaisesRegex(
            ValueError,
            "Conflicting feature ID",
        ):
            normalize_osm_features(
                make_collection(first, second)
            )

    def test_same_way_line_and_polygon(self):

        tags = {
            "natural": "water",
            "water": "pond",
        }

        line = make_raw_feature(
            osm_id=10,
            tags=tags,
            geometry={
                "type": "LineString",
                "coordinates": (
                    make_polygon()["coordinates"][0]
                ),
            },
        )

        polygon = make_raw_feature(
            osm_id=10,
            tags=tags,
            geometry=make_polygon(),
        )

        features, stats = normalize_osm_features(
            make_collection(line, polygon)
        )

        self.assertEqual(len(features), 2)

        self.assertEqual(
            stats["skipped"]["unsupported_classification"],
            1,
        )

        ids = [
            feature["id"]
            for feature in features
        ]

        self.assertEqual(len(ids), len(set(ids)))

    def test_invalid_collection(self):

        with self.assertRaises(ValueError):
            normalize_osm_features({
                "type": "Feature",
                "features": [],
            })

    def test_invalid_feature_list(self):

        with self.assertRaises(ValueError):
            normalize_osm_features({
                "type": "FeatureCollection",
                "features": None,
            })

    def test_invalid_osm_type(self):

        raw = make_raw_feature(
            osm_type="unknown"
        )

        with self.assertRaises(ValueError):
            normalize_osm_features(
                make_collection(raw)
            )

    def test_invalid_osm_id(self):

        for osm_id in (
            0,
            -1,
            True,
            "123",
            None,
        ):

            with self.subTest(osm_id=osm_id):

                raw = make_raw_feature(
                    osm_id=osm_id
                )

                with self.assertRaises(ValueError):
                    normalize_osm_features(
                        make_collection(raw)
                    )

    def test_deterministic_order(self):

        first = make_raw_feature(osm_id=2)
        second = make_raw_feature(osm_id=1)

        result_a, _ = normalize_osm_features(
            make_collection(first, second)
        )

        result_b, _ = normalize_osm_features(
            make_collection(second, first)
        )

        self.assertEqual(result_a, result_b)


class TestExtractCommonOSM(unittest.TestCase):

    def setUp(self):

        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.directory = Path(self.temp.name)

        self.osm_path = (
            self.directory / "source.osm.pbf"
        )

        self.osm_path.write_bytes(b"abc")

        self.output_path = (
            self.directory / "features.geojson"
        )

        self.grid = make_grid()

    def fake_osmium(self, *args):

        command = args[0]

        if command == "export":

            output_index = args.index("-o") + 1

            path = Path(args[output_index])

            data = make_collection(
                make_raw_feature()
            )

            path.write_text(
                json.dumps(data),
                encoding="utf-8",
            )

        elif command in {
            "extract",
            "tags-filter",
        }:

            output_index = args.index("-o") + 1

            path = Path(args[output_index])

            path.write_bytes(b"mock-pbf")

        return subprocess.CompletedProcess(
            args=args,
            returncode=0,
        )

    def execute_mock_extraction(self):

        with (
            patch(
                f"{MODULE}.shutil.which",
                return_value=r"C:\tools\osmium.EXE",
            ),
            patch(
                f"{MODULE}.subprocess.run",
                return_value=subprocess.CompletedProcess(
                    args=["osmium", "--version"],
                    returncode=0,
                    stdout="osmium version 1.19.0\n",
                    stderr="",
                ),
            ) as mock_version,
            patch(
                f"{MODULE}.run_osmium",
                side_effect=self.fake_osmium,
            ) as mock_osmium,
        ):

            result = extract_common_osm(
                grid=self.grid,
                osm_path=self.osm_path,
                output_path=self.output_path,
                buffer_m=100,
                source_version="test-version",
            )

        return result, mock_version, mock_osmium

    def test_missing_source(self):

        self.osm_path.unlink()

        with self.assertRaises(FileNotFoundError):

            extract_common_osm(
                grid=self.grid,
                osm_path=self.osm_path,
                output_path=self.output_path,
                source_version="test-version",
            )

    def test_existing_output(self):

        self.output_path.write_text(
            "existing",
            encoding="utf-8",
        )

        with self.assertRaises(FileExistsError):

            extract_common_osm(
                grid=self.grid,
                osm_path=self.osm_path,
                output_path=self.output_path,
                source_version="test-version",
            )

        self.assertEqual(
            self.output_path.read_text(
                encoding="utf-8"
            ),
            "existing",
        )

    def test_invalid_output_extension(self):

        with self.assertRaises(ValueError):

            extract_common_osm(
                grid=self.grid,
                osm_path=self.osm_path,
                output_path=(
                    self.directory / "output.txt"
                ),
                source_version="test-version",
            )

    def test_invalid_source_version(self):

        for version in ("", "   ", None):

            with self.subTest(version=version):

                with self.assertRaises(ValueError):

                    extract_common_osm(
                        grid=self.grid,
                        osm_path=self.osm_path,
                        output_path=self.output_path,
                        source_version=version,
                    )

    def test_missing_osmium(self):

        with patch(
            f"{MODULE}.shutil.which",
            return_value=None,
        ):

            with self.assertRaises(RuntimeError):

                extract_common_osm(
                    grid=self.grid,
                    osm_path=self.osm_path,
                    output_path=self.output_path,
                    source_version="test-version",
                )

        self.assertFalse(self.output_path.exists())

    def test_successful_extraction(self):

        result, mock_version, mock_osmium = (
            self.execute_mock_extraction()
        )

        self.assertTrue(self.output_path.is_file())

        with self.output_path.open(
            encoding="utf-8"
        ) as file:

            saved = json.load(file)

        expected = json.loads(
            json.dumps(result)
        )

        self.assertEqual(saved, expected)

        self.assertEqual(
            saved["type"],
            "FeatureCollection",
        )

        self.assertEqual(
            len(saved["features"]),
            1,
        )

        mock_version.assert_called_once_with(
            ["osmium", "--version"],
            capture_output=True,
            text=True,
            check=True,
        )

        commands = [
            call.args[0]
            for call in mock_osmium.call_args_list
        ]

        self.assertEqual(
            commands,
            [
                "extract",
                "tags-filter",
                "check-refs",
                "export",
            ],
        )

        filter_args = (
            mock_osmium.call_args_list[1].args
        )

        for expression in COMMON_OSM_FILTERS:
            self.assertIn(expression, filter_args)

        export_args = (
            mock_osmium.call_args_list[3].args
        )

        self.assertIn(
            "--attributes=type,id",
            export_args,
        )

        self.assertIn(
            "--stop-on-error",
            export_args,
        )

    def test_metadata(self):

        result, _, _ = (
            self.execute_mock_extraction()
        )

        metadata = result["metadata"]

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

        restored_grid = GridSpec.from_dict(
            metadata["grid"]
        )

        self.assertEqual(
            restored_grid,
            self.grid,
        )

        source = metadata["source"]

        self.assertEqual(
            source["provider"],
            "OpenStreetMap",
        )

        self.assertEqual(source["method"], "pbf")

        self.assertEqual(
            source["filename"],
            self.osm_path.name,
        )

        self.assertEqual(
            source["version"],
            "test-version",
        )

        self.assertEqual(
            source["sha256"],
            hashlib.sha256(b"abc").hexdigest(),
        )

        self.assertEqual(
            source["license"],
            "ODbL-1.0",
        )

        self.assertEqual(
            metadata["extraction"]["buffer_m"],
            100,
        )

        self.assertFalse(
            metadata["extraction"]["geometry_clipped"]
        )

        self.assertEqual(
            metadata["statistics"]["feature_count"],
            1,
        )

        self.assertEqual(
            metadata["software"]["osmium"],
            "osmium version 1.19.0",
        )

    def test_extraction_failure(self):

        with (
            patch(
                f"{MODULE}.shutil.which",
                return_value="osmium",
            ),
            patch(
                f"{MODULE}.subprocess.run",
                return_value=subprocess.CompletedProcess(
                    args=["osmium", "--version"],
                    returncode=0,
                    stdout="osmium version 1.19.0\n",
                    stderr="",
                ),
            ),
            patch(
                f"{MODULE}.run_osmium",
                side_effect=subprocess.CalledProcessError(
                    2,
                    ["osmium", "extract"],
                ),
            ) as mock_osmium,
        ):

            with self.assertRaises(
                subprocess.CalledProcessError
            ):

                extract_common_osm(
                    grid=self.grid,
                    osm_path=self.osm_path,
                    output_path=self.output_path,
                    source_version="test-version",
                )

        self.assertEqual(
            mock_osmium.call_count,
            1,
        )

        self.assertFalse(
            self.output_path.exists()
        )


if __name__ == "__main__":
    unittest.main()


