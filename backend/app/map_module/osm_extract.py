import argparse
import shutil
import subprocess
from pathlib import Path

import rasterio
from rasterio.warp import transform_bounds

import hashlib
import json
import math

from collections import Counter
from datetime import datetime, timezone
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OSM = ROOT / "data/raw/south-korea-261107.osm.pbf"

COMMON_OSM_FILTERS = (
    "w/highway",
    "w/waterway",
    "wr/natural=water",
    "wr/waterway=riverbank",
    "wr/landuse=reservoir",
    "w/railway",
    "w/power=line,minor_line",
)


def get_dem_bbox(dem_path):
    with rasterio.open(dem_path) as dem:
        if dem.crs is None:
            raise ValueError("DEM has no CRS.")

        west, south, east, north = transform_bounds(
            dem.crs,
            "EPSG:4326",
            *dem.bounds,
            densify_pts=21,
        )

    return west, south, east, north


def extract_osm(dem_path, osm_path, output_path):
    if shutil.which("osmium") is None:
        raise RuntimeError(
            "osmium executable not found. Check osmium installation."
        )

    if not Path(osm_path).is_file():
        raise FileNotFoundError(f"OSM file not found: {osm_path}")

    bbox = get_dem_bbox(dem_path)
    bbox_text = ",".join(f"{value:.8f}" for value in bbox)

    output_path = Path(output_path)

    if output_path.exists():
        raise FileExistsError(
            f"Output already exists: {output_path}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)

    command = [
        "osmium",
        "extract",
        "--bbox",
        bbox_text,
        str(osm_path),
        "-o",
        str(output_path),
    ]

    print("=== OSM EXTRACTION ===", flush=True)
    print("DEM:", dem_path, flush=True)
    print("OSM:", osm_path, flush=True)
    print("BBOX:", bbox_text, flush=True)
    print("Output:", output_path, flush=True)

    subprocess.run(command, check=True)

    print("OSM extraction complete!")


def extract_osm_layers(osm_path, output_dir):
    osm_path = Path(osm_path)
    output_dir = Path(output_dir)

    if not osm_path.is_file():
        raise FileNotFoundError(f"OSM file not found: {osm_path}")

    output_dir.mkdir(parents=True, exist_ok=True)

    layers = {
        "trails": [
            "w/highway=path,footway,track,steps,bridleway",
        ],
        "waterways": [
            "w/waterway=stream,river,canal,ditch,drain",
        ],
    }

    for layer_name, filters in layers.items():
        filtered_pbf = output_dir / f"{layer_name}.osm.pbf"
        geojson_path = output_dir / f"{layer_name}.geojson"

        if filtered_pbf.exists() or geojson_path.exists():
            raise FileExistsError(
                f"Output already exists for layer: {layer_name}"
            )

        print(f"\nProcessing {layer_name}...", flush=True)

        subprocess.run(
            [
                "osmium",
                "tags-filter",
                str(osm_path),
                *filters,
                "-o",
                str(filtered_pbf),
            ],
            check=True,
        )

        subprocess.run(
            [
                "osmium",
                "export",
                str(filtered_pbf),
                "-o",
                str(geojson_path),
            ],
            check=True,
        )

        print(f"Created: {geojson_path}", flush=True)


def main():
    parser = argparse.ArgumentParser(
        description="Extract regional OSM data using a DEM bounding box."
    )

    parser.add_argument("--dem", required=True, type=Path)
    parser.add_argument("--osm", type=Path, default=DEFAULT_OSM)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
    "--layers-dir",
    type=Path,
    help="Directory for extracted trail and waterway GeoJSON files",
)

    args = parser.parse_args()

    if not args.dem.is_file():
        parser.error(f"DEM file not found: {args.dem}")

    extract_osm(args.dem, args.osm, args.output)
    if args.layers_dir is not None:
        extract_osm_layers(args.output, args.layers_dir)


def get_grid_bbox(grid, *, buffer_m=100):
    """Calculate a WGS84 bounding box from GridSpec."""

    from .grid_spec import GridSpec

    if not isinstance(grid, GridSpec):
        grid = GridSpec.from_dict(grid)

    if (
        isinstance(buffer_m, bool)
        or not isinstance(buffer_m, (int, float))
        or not math.isfinite(buffer_m)
        or buffer_m < 0
    ):
        raise ValueError(
            "buffer_m must be finite and non-negative"
        )

    west, south, east, north = grid.extent

    return transform_bounds(
        grid.crs,
        "EPSG:4326",
        west - buffer_m,
        south - buffer_m,
        east + buffer_m,
        north + buffer_m,
        densify_pts=21,
    )


def run_osmium(*args):
    """Execute an Osmium command."""

    executable = shutil.which("osmium")

    if executable is None:
        raise RuntimeError(
            "osmium executable not found in PATH"
        )

    command = [
        "osmium",
        *[str(arg) for arg in args],
    ]

    print(
        "Running:",
        subprocess.list2cmdline(command),
        flush=True,
    )

    return subprocess.run(
        command,
        check=True,
    )


def calculate_sha256(path):
    """Calculate the SHA256 hash of a source file."""

    digest = hashlib.sha256()

    with Path(path).open("rb") as file:
        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)

    return digest.hexdigest()


def normalize_osm_features(data):
    """Convert Osmium GeoJSON into common OSM features."""

    from ..osm import build_osm_features

    if data.get("type") != "FeatureCollection":
        raise ValueError(
            "Expected a GeoJSON FeatureCollection"
        )

    raw_features = data.get("features")

    if not isinstance(raw_features, list):
        raise ValueError("Invalid feature list")

    generated = {}
    skipped = Counter()
    skipped_tags = Counter()

    for raw in raw_features:

        properties = raw["properties"]
        geometry = raw["geometry"]

        geometry_type = geometry["type"]

        if geometry_type == "Point":
            skipped["point"] += 1
            continue

        osm_type = properties.get("@type")
        osm_id = properties.get("@id")

        if osm_type not in {"way", "relation"}:
            raise ValueError(
                f"Unsupported OSM object type: {osm_type}"
            )

        if type(osm_id) is not int or osm_id <= 0:
            raise ValueError(
                f"Invalid OSM ID: {osm_id}"
            )

        tags = {
            key: value
            for key, value in properties.items()
            if not key.startswith("@")
        }

        features = build_osm_features(
            osm_type=osm_type,
            osm_id=osm_id,
            tags=tags,
            geometry=geometry,
        )

        if not features:

            skipped["unsupported_classification"] += 1

            for key in (
                "highway",
                "waterway",
                "natural",
                "water",
                "landuse",
                "railway",
                "power",
            ):
                if key in tags:
                    skipped_tags[
                        f"{geometry_type}:{key}={tags[key]}"
                    ] += 1

            continue

        for feature in features:

            feature_id = feature["id"]

            if feature_id in generated:

                if generated[feature_id] != feature:
                    raise ValueError(
                        f"Conflicting feature ID: {feature_id}"
                    )

                skipped["identical_duplicate"] += 1
                continue

            generated[feature_id] = feature

    features = [
        generated[key]
        for key in sorted(generated)
    ]

    kind_counts = Counter(
        feature["properties"]["kind"]
        for feature in features
    )

    subtype_counts = Counter(
        (
            feature["properties"]["kind"]
            + "/"
            + feature["properties"]["subtype"]
        )
        for feature in features
    )

    statistics = {
        "raw_feature_count": len(raw_features),
        "feature_count": len(features),
        "skipped": dict(skipped),
        "skipped_tags": dict(skipped_tags),
        "kind_counts": dict(kind_counts),
        "subtype_counts": dict(subtype_counts),
    }

    return features, statistics


def extract_common_osm(
    grid,
    osm_path,
    output_path,
    *,
    buffer_m=100,
    source_version,
):
    """Extract common OSM features for a spatial grid."""

    from .grid_spec import GridSpec

    if not isinstance(grid, GridSpec):
        grid = GridSpec.from_dict(grid)

    osm_path = Path(osm_path)
    output_path = Path(output_path)

    if not osm_path.is_file():
        raise FileNotFoundError(
            f"OSM file not found: {osm_path}"
        )

    if output_path.exists():
        raise FileExistsError(
            f"Output already exists: {output_path}"
        )

    if output_path.suffix.lower() != ".geojson":
        raise ValueError(
            "Output must be a .geojson file"
        )

    if (
        not isinstance(source_version, str)
        or not source_version.strip()
    ):
        raise ValueError(
            "source_version is required"
        )

    bbox = get_grid_bbox(
        grid,
        buffer_m=buffer_m,
    )

    bbox_text = ",".join(
        f"{value:.8f}"
        for value in bbox
    )

    executable = shutil.which("osmium")

    if executable is None:
        raise RuntimeError(
            "osmium executable not found in PATH"
        )

    version_result = subprocess.run(
        ["osmium", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )

    osmium_version = (
        version_result.stdout.splitlines()[0]
    )

    print("\n===== COMMON OSM EXTRACTION =====")
    print("Grid:", grid.grid_id)
    print("Source:", osm_path)
    print("BBOX:", bbox_text)
    print("Buffer (m):", buffer_m)
    print("Osmium:", osmium_version)

    source_hash = calculate_sha256(osm_path)

    with TemporaryDirectory(
        prefix="findwise-osm-"
    ) as temp_dir:

        temp_dir = Path(temp_dir)

        regional_pbf = (
            temp_dir / "regional.osm.pbf"
        )

        filtered_pbf = (
            temp_dir / "filtered.osm.pbf"
        )

        raw_geojson = (
            temp_dir / "raw-features.geojson"
        )

        # 1. Extract the regional PBF
        run_osmium(
            "extract",
            "--bbox",
            bbox_text,
            "--strategy",
            "smart",
            osm_path,
            "-o",
            regional_pbf,
        )

        # 2. Filter relevant OSM tags
        run_osmium(
            "tags-filter",
            regional_pbf,
            *COMMON_OSM_FILTERS,
            "-o",
            filtered_pbf,
        )

        # 3. Validate object references
        run_osmium(
            "check-refs",
            "-r",
            filtered_pbf,
        )

        # 4. Export raw GeoJSON
        run_osmium(
            "export",
            filtered_pbf,
            "--attributes=type,id",
            "--show-errors",
            "--stop-on-error",
            "-o",
            raw_geojson,
        )

        # 5. Normalize the exported features
        with raw_geojson.open(
            encoding="utf-8"
        ) as file:
            raw_data = json.load(file)

        features, statistics = (
            normalize_osm_features(raw_data)
        )

    # 6. Build the common feature collection
    result = {
        "type": "FeatureCollection",
        "metadata": {
            "osm_schema_version": 1,
            "grid": grid.to_dict(),
            "coordinate_reference_system": (
                "EPSG:4326"
            ),
            "source": {
                "provider": "OpenStreetMap",
                "method": "pbf",
                "filename": osm_path.name,
                "version": source_version,
                "sha256": source_hash,
                "license": "ODbL-1.0",
                "attribution": (
                    "© OpenStreetMap contributors"
                ),
            },
            "extraction": {
                "strategy": "smart",
                "buffer_m": buffer_m,
                "bbox_wgs84": list(bbox),
                "filters": list(
                    COMMON_OSM_FILTERS
                ),
                "geometry_clipped": False,
            },
            "classification_version": 1,
            "software": {
                "osmium": osmium_version,
            },
            "created_at": (
                datetime.now(timezone.utc)
                .isoformat()
            ),
            "statistics": statistics,
        },
        "features": features,
    }

    # 7. Save without overwriting existing data
    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with output_path.open(
        "x",
        encoding="utf-8",
    ) as file:

        json.dump(
            result,
            file,
            ensure_ascii=False,
            allow_nan=False,
        )

    print("\n===== EXTRACTION SUMMARY =====")
    print("Raw features:",
          statistics["raw_feature_count"])
    print("Common features:",
          statistics["feature_count"])
    print("Skipped:",
          statistics["skipped"])
    print("Output:", output_path)

    return result


def common_main():
    """CLI for GridSpec-based OSM extraction."""

    from .grid_spec import GridSpec

    parser = argparse.ArgumentParser(
        description=(
            "Extract common OSM features "
            "using GridSpec"
        )
    )

    parser.add_argument(
        "--grid",
        required=True,
    )

    parser.add_argument(
        "--osm",
        required=True,
    )

    parser.add_argument(
        "--output",
        required=True,
    )

    parser.add_argument(
        "--buffer-m",
        type=float,
        default=100,
    )

    parser.add_argument(
        "--source-version",
        required=True,
    )

    args = parser.parse_args()

    grid = GridSpec.load(args.grid)

    extract_common_osm(
        grid=grid,
        osm_path=args.osm,
        output_path=args.output,
        buffer_m=args.buffer_m,
        source_version=args.source_version,
    )


if __name__ == "__main__":

    import sys

    if "--grid" in sys.argv[1:]:
        common_main()
    else:
        main()
