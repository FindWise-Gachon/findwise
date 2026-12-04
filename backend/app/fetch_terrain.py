"""Fetch OSM ways for the geographic bounds of an exported grid."""
import argparse
import json
import math
import time
import hashlib
import os
import platform
import sys
import tempfile

from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from rasterio.warp import transform_bounds
from collections import Counter

if __package__:
    from .osm import water_geometry

    from .map_module.osm_extract import (
        get_grid_bbox,
        normalize_osm_features,
    )

    from .map_module.grid_spec import GridSpec

    from .map_module.osm_schema import (
        OSM_SCHEMA_VERSION,
        OSM_CLASSIFICATION_VERSION,
        OSM_VECTOR_CRS,
    )

else:
    from osm import water_geometry


OVERPASS_ENDPOINT = (
    "https://overpass.kumi.systems/api/interpreter"
)

OVERPASS_QUERY_TIMEOUT = 120
OVERPASS_HTTP_TIMEOUT = 180
OVERPASS_MAX_ATTEMPTS = 3
OVERPASS_RETRY_DELAY = 10
OVERPASS_TILE_DIVISIONS = 2

OVERPASS_SELECTORS = (
    'way["highway"]',
    'way["waterway"]',
    'way["natural"="water"]',
    'way["landuse"="reservoir"]',
    'way["railway"]',
    'way["power"~"^(line|minor_line)$"]',
    'relation["natural"="water"]',
    'relation["waterway"="riverbank"]',
    'relation["landuse"="reservoir"]',
)


# BBOX 검증 함수
def validate_overpass_bbox(bbox):
    """Validate a WGS84 bbox in west, south, east, north order."""

    if not isinstance(bbox, (tuple, list)):
        raise ValueError("BBOX must be a tuple or list")

    if len(bbox) != 4:
        raise ValueError("BBOX must contain four coordinates")

    for value in bbox:
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError(
                "BBOX coordinates must be finite numbers"
            )

    west, south, east, north = bbox

    if not -180 <= west < east <= 180:
        raise ValueError("Invalid longitude bounds")

    if not -90 <= south < north <= 90:
        raise ValueError("Invalid latitude bounds")

    return tuple(float(value) for value in bbox)


# 타일 분할 함수
def split_overpass_bbox(
    bbox,
    divisions=OVERPASS_TILE_DIVISIONS,
):
    """Split a WGS84 bbox into equally spaced geographic tiles."""

    west, south, east, north = (
        validate_overpass_bbox(bbox)
    )

    if (
        isinstance(divisions, bool)
        or not isinstance(divisions, int)
        or divisions < 1
    ):
        raise ValueError(
            "divisions must be a positive integer"
        )

    lon_step = (east - west) / divisions
    lat_step = (north - south) / divisions

    tiles = []

    for row in range(divisions):
        for col in range(divisions):

            tile_west = west + col * lon_step
            tile_south = south + row * lat_step

            tile_east = (
                east
                if col == divisions - 1
                else west + (col + 1) * lon_step
            )

            tile_north = (
                north
                if row == divisions - 1
                else south + (row + 1) * lat_step
            )

            tiles.append((
                tile_west,
                tile_south,
                tile_east,
                tile_north,
            ))

    return tiles


# Overpass 쿼리 생성 함수
def build_overpass_query(bbox):
    """Build an Overpass QL query for common OSM features."""

    west, south, east, north = (
        validate_overpass_bbox(bbox)
    )

    # Overpass requires south, west, north, east.
    box = f"{south},{west},{north},{east}"

    statements = "".join(
        f"{selector}({box});"
        for selector in OVERPASS_SELECTORS
    )

    return (
        f"[out:json][timeout:{OVERPASS_QUERY_TIMEOUT}];"
        f"({statements});"
        "out geom;"
    )


# 개별 타일 API 요청 함수
def request_overpass_tile(
    bbox,
    *,
    endpoint=OVERPASS_ENDPOINT,
):
    """Request one Overpass tile with bounded retries."""

    query = build_overpass_query(bbox)

    for attempt in range(
        1,
        OVERPASS_MAX_ATTEMPTS + 1,
    ):

        try:
            request = Request(
                endpoint,
                data=urlencode({
                    "data": query,
                }).encode("utf-8"),
                headers={
                    "User-Agent": "FindWise-research/0.1",
                    "Content-Type": (
                        "application/x-www-form-urlencoded"
                    ),
                },
            )

            with urlopen(
                request,
                timeout=OVERPASS_HTTP_TIMEOUT,
            ) as response:

                data = json.load(response)

            if not isinstance(data, dict):
                raise ValueError(
                    "Invalid Overpass response"
                )

            if data.get("remark"):
                raise RuntimeError(
                    f"Overpass remark: {data['remark']}"
                )

            if not isinstance(
                data.get("elements"),
                list,
            ):
                raise ValueError(
                    "Overpass response has no valid elements list"
                )

            return data

        except HTTPError as error:

            # Retry temporary server and rate-limit errors.
            if error.code not in (
                408, 429, 500, 502, 503, 504,
            ):
                raise

            last_error = error

        except (
            URLError,
            TimeoutError,
            json.JSONDecodeError,
            RuntimeError,
        ) as error:

            last_error = error

        print(
            f"  Attempt {attempt}/"
            f"{OVERPASS_MAX_ATTEMPTS} failed: "
            f"{last_error}",
            flush=True,
        )

        if attempt == OVERPASS_MAX_ATTEMPTS:
            raise RuntimeError(
                "Overpass tile request failed "
                f"after {OVERPASS_MAX_ATTEMPTS} attempts"
            ) from last_error

        time.sleep(
            OVERPASS_RETRY_DELAY * attempt
        )


# 전체 타일 수집 및 중복 제거 함수
def collect_overpass_elements(
    bbox,
    *,
    divisions=OVERPASS_TILE_DIVISIONS,
    endpoint=OVERPASS_ENDPOINT,
):
    """Collect and deduplicate OSM elements across tiles."""

    tiles = split_overpass_bbox(
        bbox,
        divisions=divisions,
    )

    elements_by_id = {}
    tile_metadata = []
    timestamps = []

    raw_element_count = 0
    duplicate_count = 0

    for index, tile in enumerate(
        tiles,
        start=1,
    ):

        print(
            f"Fetching OSM tile "
            f"{index}/{len(tiles)}...",
            flush=True,
        )

        data = request_overpass_tile(
            tile,
            endpoint=endpoint,
        )

        elements = data["elements"]

        timestamp = data.get(
            "osm3s", {}
        ).get("timestamp_osm_base")

        if timestamp is not None:
            if (
                not isinstance(timestamp, str)
                or not timestamp.strip()
            ):
                raise ValueError(
                    "Invalid Overpass timestamp"
                )

            timestamps.append(timestamp)

        raw_element_count += len(elements)

        for element in elements:

            if not isinstance(element, dict):
                raise ValueError(
                    "Invalid OSM element"
                )

            osm_type = element.get("type")
            osm_id = element.get("id")

            if osm_type not in (
                "node",
                "way",
                "relation",
            ):
                raise ValueError(
                    f"Invalid OSM object type: {osm_type}"
                )

            if (
                isinstance(osm_id, bool)
                or not isinstance(osm_id, int)
                or osm_id <= 0
            ):
                raise ValueError(
                    f"Invalid OSM object ID: {osm_id}"
                )

            key = (osm_type, osm_id)

            if key in elements_by_id:

                if elements_by_id[key] != element:
                    raise ValueError(
                        "Conflicting OSM element: "
                        f"{osm_type}/{osm_id}"
                    )

                duplicate_count += 1
                continue

            elements_by_id[key] = element

        tile_metadata.append({
            "tile_index": index,
            "bbox_wgs84": list(tile),
            "element_count": len(elements),
            "timestamp_osm_base": timestamp,
        })

        print(
            f"  Tile {index} completed. "
            f"Total unique elements: "
            f"{len(elements_by_id)}",
            flush=True,
        )

    unique_elements = [
        elements_by_id[key]
        for key in sorted(elements_by_id)
    ]

    return {
        "elements": unique_elements,

        "osm3s": {
            "timestamp_osm_base": (
                min(timestamps)
                if timestamps else None
            ),
            "timestamp_osm_base_latest": (
                max(timestamps)
                if timestamps else None
            ),
        },

        "collection": {
            "endpoint": endpoint,
            "bbox_wgs84": list(
                validate_overpass_bbox(bbox)
            ),
            "tile_divisions": divisions,
            "tile_count": len(tiles),
            "tiles": tile_metadata,
            "raw_element_count": raw_element_count,
            "unique_element_count": len(
                unique_elements
            ),
            "duplicate_element_count": duplicate_count,
            "all_tiles_completed": True,
        },
    }


def is_waterbody_candidate(tags):
    """Identify tags that may represent a water area."""

    return (
        tags.get("natural") == "water"
        or tags.get("waterway") == "riverbank"
        or tags.get("landuse") == "reservoir"
    )


def overpass_coordinates(geometry):
    """Convert Overpass geometry into WGS84 coordinate pairs."""

    if not isinstance(geometry, list):
        raise ValueError(
            "Overpass geometry must be a list"
        )

    if len(geometry) < 2:
        raise ValueError(
            "Overpass way has insufficient coordinates"
        )

    coordinates = []

    for point in geometry:

        if not isinstance(point, dict):
            raise ValueError(
                "Invalid Overpass geometry point"
            )

        lon = point.get("lon")
        lat = point.get("lat")

        for value in (lon, lat):

            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise ValueError(
                    "Invalid Overpass coordinate"
                )

        if not -180 <= lon <= 180:
            raise ValueError(
                "Longitude outside WGS84 bounds"
            )

        if not -90 <= lat <= 90:
            raise ValueError(
                "Latitude outside WGS84 bounds"
            )

        coordinates.append([
            float(lon),
            float(lat),
        ])

    return coordinates


def make_overpass_raw_feature(element, geometry):
    """Create an Osmium-compatible intermediate feature."""

    osm_type = element.get("type")
    osm_id = element.get("id")
    tags = element.get("tags", {})

    if osm_type not in (
        "node",
        "way",
        "relation",
    ):
        raise ValueError(
            f"Invalid OSM object type: {osm_type}"
        )

    if (
        isinstance(osm_id, bool)
        or not isinstance(osm_id, int)
        or osm_id <= 0
    ):
        raise ValueError(
            f"Invalid OSM object ID: {osm_id}"
        )

    if not isinstance(tags, dict):
        raise ValueError(
            "OSM tags must be a dictionary"
        )

    if "@type" in tags or "@id" in tags:
        raise ValueError(
            "OSM tags conflict with reserved attributes"
        )

    return {
        "type": "Feature",
        "properties": {
            "@type": osm_type,
            "@id": osm_id,
            **tags,
        },
        "geometry": geometry,
    }

def overpass_way_to_raw_features(element):
    """Convert an Overpass way into intermediate features."""

    if element.get("type") != "way":
        raise ValueError(
            "Expected an OSM way"
        )

    tags = element.get("tags", {})

    if not isinstance(tags, dict):
        raise ValueError(
            "OSM tags must be a dictionary"
        )

    coordinates = overpass_coordinates(
        element.get("geometry")
    )

    features = []

    # Preserve the original linear representation.
    line_geometry = {
        "type": "LineString",
        "coordinates": coordinates,
    }

    features.append(
        make_overpass_raw_feature(
            element,
            line_geometry,
        )
    )

    is_closed = (
        coordinates[0] == coordinates[-1]
    )

    is_waterbody = is_waterbody_candidate(
        tags
    )

    # Create an area only for a closed waterbody candidate.
    if (
        is_waterbody
        and is_closed
        and tags.get("area") != "no"
    ):

        if len(coordinates) < 4:
            raise ValueError(
                "Waterbody ring has insufficient coordinates"
            )

        polygon_geometry = {
            "type": "MultiPolygon",
            "coordinates": [
                [coordinates]
            ],
        }

        features.append(
            make_overpass_raw_feature(
                element,
                polygon_geometry,
            )
        )

    return features


def overpass_relation_to_raw_features(element):
    """Convert a waterbody relation into intermediate features."""

    if element.get("type") != "relation":
        raise ValueError(
            "Expected an OSM relation"
        )

    tags = element.get("tags", {})

    if not isinstance(tags, dict):
        raise ValueError(
            "OSM tags must be a dictionary"
        )

    if not is_waterbody_candidate(tags):
        return []

    if tags.get("type") not in (
        "multipolygon",
        "boundary",
    ):
        raise ValueError(
            "Unsupported waterbody relation type"
        )

    geometry = water_geometry(element)

    return [
        make_overpass_raw_feature(
            element,
            geometry,
        )
    ]


def overpass_to_raw_geojson(data):
    """Convert collected Overpass elements into raw GeoJSON."""

    if not isinstance(data, dict):
        raise ValueError(
            "Invalid Overpass data"
        )

    if data.get("remark"):
        raise RuntimeError(
            f"Overpass remark: {data['remark']}"
        )

    elements = data.get("elements")

    if not isinstance(elements, list):
        raise ValueError(
            "Overpass data has no valid elements list"
        )

    raw_features = []

    element_counts = Counter()
    skipped_elements = Counter()

    for element in elements:

        if not isinstance(element, dict):
            raise ValueError(
                "Invalid OSM element"
            )

        osm_type = element.get("type")

        element_counts[osm_type] += 1

        if osm_type == "way":

            features = (
                overpass_way_to_raw_features(
                    element
                )
            )

        elif osm_type == "relation":

            features = (
                overpass_relation_to_raw_features(
                    element
                )
            )

            if not features:
                skipped_elements[
                    "unsupported_relation"
                ] += 1

        elif osm_type == "node":

            skipped_elements["node"] += 1
            continue

        else:

            raise ValueError(
                f"Unsupported OSM object type: {osm_type}"
            )

        raw_features.extend(features)

    collection = {
        "type": "FeatureCollection",
        "features": raw_features,
    }

    statistics = {
        "input_element_count": len(elements),
        "element_type_counts": dict(
            element_counts
        ),
        "raw_feature_count": len(
            raw_features
        ),
        "skipped_elements": dict(
            skipped_elements
        ),
    }

    return collection, statistics


def normalize_overpass_features(data):
    """Normalize Overpass data using the common OSM schema."""

    raw_geojson, conversion_stats = (
        overpass_to_raw_geojson(data)
    )

    features, normalization_stats = (
        normalize_osm_features(raw_geojson)
    )

    statistics = {
        "conversion": conversion_stats,
        "normalization": normalization_stats,
    }

    return features, statistics


def calculate_overpass_sha256(data):
    """Calculate a deterministic hash of collected OSM elements."""

    elements = data.get("elements")

    if not isinstance(elements, list):
        raise ValueError(
            "Overpass data has no valid elements list"
        )

    ordered_elements = sorted(
        elements,
        key=lambda element: (
            element["type"],
            element["id"],
        ),
    )

    payload = json.dumps(
        ordered_elements,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")

    return hashlib.sha256(payload).hexdigest()


def build_overpass_metadata(
    *,
    grid,
    bbox,
    buffer_m,
    data,
    statistics,
):
    """Build metadata for common Overpass OSM output."""

    collection = data["collection"]

    if collection.get("all_tiles_completed") is not True:
        raise ValueError(
            "Overpass collection is incomplete"
        )

    timestamps = data.get("osm3s", {})

    return {
        "osm_schema_version": OSM_SCHEMA_VERSION,

        "grid": grid.to_dict(),

        "coordinate_reference_system": OSM_VECTOR_CRS,

        "source": {
            "provider": "OpenStreetMap",
            "method": "overpass",

            "endpoint": collection["endpoint"],

            "version": timestamps.get(
                "timestamp_osm_base"
            ),

            "timestamp_osm_base_latest": timestamps.get(
                "timestamp_osm_base_latest"
            ),

            "sha256": calculate_overpass_sha256(data),

            "sha256_scope": (
                "canonical deduplicated OSM elements JSON"
            ),

            "license": "ODbL-1.0",

            "attribution": (
                "© OpenStreetMap contributors"
            ),
        },

        "extraction": {
            "strategy": "overpass_bbox_tiles",

            "buffer_m": float(buffer_m),

            "bbox_wgs84": list(bbox),

            "filters": list(OVERPASS_SELECTORS),

            "geometry_clipped": False,

            "tile_divisions": collection[
                "tile_divisions"
            ],

            "tile_count": collection[
                "tile_count"
            ],

            "tiles": collection["tiles"],

            "raw_element_count": collection[
                "raw_element_count"
            ],

            "unique_element_count": collection[
                "unique_element_count"
            ],

            "duplicate_element_count": collection[
                "duplicate_element_count"
            ],

            "all_tiles_completed": True,
        },

        "classification_version": (
            OSM_CLASSIFICATION_VERSION
        ),

        "software": {
            "python": platform.python_version(),
        },

        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "statistics": statistics["normalization"],

        "conversion_statistics": (
            statistics["conversion"]
        ),
    }


def save_overpass_geojson(data, output_path):
    """Publish a complete GeoJSON without overwriting a file."""

    output_path = Path(output_path)

    if output_path.suffix.lower() != ".geojson":
        raise ValueError(
            "Output must end in .geojson"
        )

    if output_path.exists():
        raise FileExistsError(
            f"Output already exists: {output_path}"
        )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=output_path.parent,
            prefix=".overpass-",
            suffix=".tmp",
            delete=False,
        ) as file:

            temp_path = Path(file.name)

            json.dump(
                data,
                file,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )

            file.write("\n")
            file.flush()

            os.fsync(file.fileno())

        os.link(temp_path, output_path)

    finally:

        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def extract_common_overpass(
    *,
    grid,
    output_path,
    buffer_m=100,
    divisions=OVERPASS_TILE_DIVISIONS,
    endpoint=OVERPASS_ENDPOINT,
):
    """Collect Overpass data and export common OSM GeoJSON."""

    if not isinstance(grid, GridSpec):
        grid = GridSpec.from_dict(grid)

    output_path = Path(output_path)

    if output_path.suffix.lower() != ".geojson":
        raise ValueError(
            "Output must end in .geojson"
        )

    if output_path.exists():
        raise FileExistsError(
            f"Output already exists: {output_path}"
        )

    bbox = get_grid_bbox(
        grid,
        buffer_m=buffer_m,
    )

    bbox = validate_overpass_bbox(bbox)

    print("\n===== COMMON OVERPASS EXTRACTION =====")

    print("Grid:", grid.grid_id)
    print("CRS:", grid.crs)
    print("BBOX:", bbox)
    print("Buffer (m):", buffer_m)
    print("Endpoint:", endpoint)

    # 1. Collect OSM elements.
    data = collect_overpass_elements(
        bbox,
        divisions=divisions,
        endpoint=endpoint,
    )

    if data["collection"].get(
        "all_tiles_completed"
    ) is not True:

        raise RuntimeError(
            "Overpass collection is incomplete"
        )

    # 2. Convert to common OSM features.
    features, statistics = (
        normalize_overpass_features(data)
    )

    # 3. Build common metadata.
    metadata = build_overpass_metadata(
        grid=grid,
        bbox=bbox,
        buffer_m=buffer_m,
        data=data,
        statistics=statistics,
    )

    # 4. Build the output FeatureCollection.
    result = {
        "type": "FeatureCollection",
        "metadata": metadata,
        "features": features,
    }

    # 5. Save the complete output.
    save_overpass_geojson(
        result,
        output_path,
    )

    # 6. Print extraction statistics.
    collection = data["collection"]

    print("\n===== EXTRACTION SUMMARY =====")

    print(
        "Raw elements:",
        collection["raw_element_count"],
    )

    print(
        "Unique elements:",
        collection["unique_element_count"],
    )

    print(
        "Duplicate elements:",
        collection["duplicate_element_count"],
    )

    print(
        "Raw features:",
        statistics["conversion"][
            "raw_feature_count"
        ],
    )

    print("Common features:", len(features))

    print(
        "Skipped:",
        statistics["normalization"]["skipped"],
    )

    print("Output:", output_path)

    return result

def common_main():
    """Command-line interface for common Overpass extraction."""

    parser = argparse.ArgumentParser(
        description=(
            "Collect common OSM features "
            "using the Overpass API."
        )
    )

    parser.add_argument(
        "--common",
        action="store_true",
        required=True,
        help="Use the common OSM extraction pipeline",
    )

    parser.add_argument(
        "--grid",
        required=True,
        type=Path,
        help="Input GridSpec JSON",
    )

    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Output common features.geojson",
    )

    parser.add_argument(
        "--buffer-m",
        type=float,
        default=100,
        help="Extraction buffer in metres",
    )

    parser.add_argument(
        "--divisions",
        type=int,
        default=OVERPASS_TILE_DIVISIONS,
        help="Number of tiles per geographic axis",
    )

    parser.add_argument(
        "--endpoint",
        default=OVERPASS_ENDPOINT,
        help="Overpass API endpoint",
    )

    args = parser.parse_args()

    if not args.grid.is_file():
        parser.error(
            f"Grid file not found: {args.grid}"
        )

    grid = GridSpec.load(args.grid)

    extract_common_overpass(
        grid=grid,
        output_path=args.output,
        buffer_m=args.buffer_m,
        divisions=args.divisions,
        endpoint=args.endpoint,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--grid", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    with open(args.grid, encoding="utf-8") as source:
        grid = json.load(source)
    west, south, east, north = transform_bounds(grid["crs"], "EPSG:4326", *grid["projected_extent"], densify_pts=21)
   
    # Divide the geographic extent into four tiles.
    mid_lat = (south + north) / 2
    mid_lon = (west + east) / 2

    boxes = [
        (south, west, mid_lat, mid_lon),
        (south, mid_lon, mid_lat, east),
        (mid_lat, west, north, mid_lon),
        (mid_lat, mid_lon, north, east),
    ]

    endpoint = "https://overpass.kumi.systems/api/interpreter"
    elements_by_id = {}
    timestamps = []

    for index, (s, w, n, e) in enumerate(boxes, start=1):
        box = f"{s},{w},{n},{e}"

        query = (
            f'[out:json][timeout:120];('
            f'way["highway"]({box});'
            f'way["waterway"]({box});'
            f'way["natural"="water"]({box});'
            f'relation["type"="multipolygon"]["natural"="water"]({box});'
            f'relation["type"="multipolygon"]["waterway"="riverbank"]({box});'
            f');out geom;'
        )

        print(f"Fetching OSM tile {index}/{len(boxes)}...", flush=True)

        for attempt in range(1, 4):
            try:
                request = Request(
                    endpoint,
                    data=urlencode({"data": query}).encode(),
                    headers={"User-Agent": "FindWise-research/0.1"},
                )

                with urlopen(request, timeout=180) as response:
                    tile_data = json.load(response)

                if tile_data.get("remark"):
                    raise RuntimeError(tile_data["remark"])

                break

            except (HTTPError, URLError, TimeoutError) as error:
                print(f"  Attempt {attempt}/3 failed: {error}", flush=True)

                if attempt == 3:
                    raise

                time.sleep(10 * attempt)

        for element in tile_data["elements"]:
            key = (element["type"], element["id"])
            elements_by_id[key] = element

        timestamp = tile_data.get("osm3s", {}).get("timestamp_osm_base")
        if timestamp:
            timestamps.append(timestamp)

        print(
            f"  Tile {index} completed. "
            f"Total unique elements: {len(elements_by_id)}",
            flush=True,
        )

    data = {
        "elements": list(elements_by_id.values()),
        "osm3s": {
            "timestamp_osm_base": min(timestamps) if timestamps else None
        },
    }
    if data.get("remark"):
        raise RuntimeError(data["remark"])
    features = []
    water_members = set()
    for relation in data["elements"]:
        if relation["type"] != "relation":
            continue
        geometry = water_geometry(relation)
        tags = relation.get("tags", {})
        features.append({"type": "Feature", "geometry": geometry, "properties": {
            "id": f'osm-relation-{relation["id"]}', "name": tags.get("name", f'water {relation["id"]}'),
            "kind": "water", "status": "blocked", "reason": "복합 수역 내부 기준",
            "source": "OpenStreetMap contributors / ODbL", "osm_tags": tags}})
        water_members.update(m["ref"] for m in relation["members"] if m["type"] == "way")
    for way in data["elements"]:
        if way["type"] != "way":
            continue
        tags = way.get("tags", {})
        if way["id"] in water_members and "highway" not in tags:
            continue
        points = [[p["lon"], p["lat"]] for p in way.get("geometry", [])]
        if len(points) < 2:
            continue
        water = tags.get("natural") == "water" or tags.get("waterway") == "riverbank"
        polygon = water and len(points) >= 4 and points[0] == points[-1]
        kind = "water" if polygon else "river" if "waterway" in tags else "trail" if tags.get("highway") in ("path", "footway", "track", "steps", "bridleway") else "road"
        # OSM presence alone does not establish passability for a particular subject.
        status = "blocked" if polygon else "unknown"
        features.append({"type": "Feature", "geometry": {"type": "Polygon" if polygon else "LineString", "coordinates": [points] if polygon else points},
                         "properties": {"id": f'osm-way-{way["id"]}', "name": tags.get("name", f'{kind} {way["id"]}'),
                         "kind": kind, "status": status, "reason": "수역 내부 기준" if polygon else "통행 조건 확인 필요",
                         "source": "OpenStreetMap contributors / ODbL", "osm_tags": tags}})
    result = {"type": "FeatureCollection", "source_timestamp": data.get("osm3s", {}).get("timestamp_osm_base"),
              "coverage": "OSM highway/waterway ways and natural=water/waterway=riverbank multipolygons", "features": features}
    with open(args.output, "x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False)
    print(f'Saved {len(features)} features')


if __name__ == "__main__":

    if "--common" in sys.argv[1:]:

        if not __package__:
            raise SystemExit(
                "Common mode requires package execution. "
                "Use: python -m app.fetch_terrain --common"
            )

        common_main()

    else:

        main()
