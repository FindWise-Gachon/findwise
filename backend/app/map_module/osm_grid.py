import argparse
import json
from pathlib import Path

import hashlib
import os
import platform
import tempfile

from datetime import datetime, timezone

import pyproj
import shapely

import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.transform import Affine
from shapely.geometry import shape
from shapely.ops import transform
from pyproj import Transformer

import math
from functools import partial

import sys


def load_grid(grid_path):
    with open(grid_path, "r", encoding="utf-8") as f:
        grid = json.load(f)

    rows = grid["rows"]
    cols = grid["columns"]
    geo_transform = grid["geo_transform"]

    affine = Affine.from_gdal(*geo_transform)

    print(f"Grid size: {rows} x {cols}")
    print(f"Grid CRS: {grid['crs']}")
    print(f"Cell size: {grid['cell_size_m']}m")

    return grid, (rows, cols), affine


def load_lines(geojson_path, target_crs):
    with open(geojson_path, "r", encoding="utf-8") as f:
        geojson = json.load(f)

    # Osmium export GeoJSON 좌표는 WGS84 경위도
    transformer = Transformer.from_crs(
        "EPSG:4326",
        target_crs,
        always_xy=True,
    )

    lines = []

    for feature in geojson["features"]:
        geometry_data = feature.get("geometry")

        if not geometry_data:
            continue

        geometry = shape(geometry_data)

        # 이번 단계에서는 선형 지형만 사용
        if geometry.geom_type not in (
            "LineString",
            "MultiLineString",
        ):
            continue

        if geometry.is_empty:
            continue

        projected = transform(
            transformer.transform,
            geometry,
        )

        if not projected.is_empty:
            lines.append(projected)

    return lines


def create_mask(lines, grid_shape, affine):
    if not lines:
        return np.zeros(grid_shape, dtype=bool)

    mask = rasterize(
        [(line, 1) for line in lines],
        out_shape=grid_shape,
        transform=affine,
        fill=0,
        dtype=np.uint8,
        all_touched=True,
    )

    return mask.astype(bool)


# ============================================================
# Common OSM rasterization pipeline
# ============================================================


# 1. Validate common OSM metadata

def validate_common_osm_metadata(metadata, grid):
    """Validate schema versions and spatial grid consistency."""

    from .grid_spec import GridSpec
    from .osm_schema import (
        OSM_SCHEMA_VERSION,
        OSM_CLASSIFICATION_VERSION,
        OSM_VECTOR_CRS,
    )

    if not isinstance(grid, GridSpec):
        raise TypeError("grid must be a GridSpec")

    if not isinstance(metadata, dict):
        raise ValueError("Missing or invalid OSM metadata")

    if metadata.get("osm_schema_version") != OSM_SCHEMA_VERSION:
        raise ValueError("Unsupported OSM schema version")

    if (
        metadata.get("classification_version")
        != OSM_CLASSIFICATION_VERSION
    ):
        raise ValueError("Unsupported OSM classification version")

    if (
        metadata.get("coordinate_reference_system")
        != OSM_VECTOR_CRS
    ):
        raise ValueError("OSM coordinates must use EPSG:4326")

    source_grid_data = metadata.get("grid")

    if not isinstance(source_grid_data, dict):
        raise ValueError("Missing OSM source grid")

    source_grid = GridSpec.from_dict(source_grid_data)

    if source_grid != grid:
        raise ValueError(
            "OSM source grid does not match the target grid"
        )

    source = metadata.get("source")

    if not isinstance(source, dict):
        raise ValueError("Missing OSM source metadata")

    if source.get("provider") != "OpenStreetMap":
        raise ValueError("Unsupported OSM data provider")

    if source.get("method") not in {"pbf", "overpass"}:
        raise ValueError("Unsupported OSM acquisition method")

    extraction = metadata.get("extraction")

    if not isinstance(extraction, dict):
        raise ValueError("Missing OSM extraction metadata")

    if extraction.get("geometry_clipped") is not False:
        raise ValueError(
            "Common OSM geometries must not be spatially clipped"
        )

    return metadata


# 2. Validate a common OSM feature

def validate_common_osm_feature(feature):
    """Validate a common GeoJSON feature and its classification."""

    from ..osm import validate_geometry
    from .osm_schema import (
        FeatureClass,
        classify_osm_tags,
        classify_shoreline,
        build_feature_properties,
    )

    if not isinstance(feature, dict):
        raise ValueError("OSM feature must be a dictionary")

    if feature.get("type") != "Feature":
        raise ValueError("Invalid GeoJSON feature type")

    feature_id = feature.get("id")

    if not isinstance(feature_id, str) or not feature_id:
        raise ValueError("Missing OSM feature ID")

    properties = feature.get("properties")

    if not isinstance(properties, dict):
        raise ValueError("Missing OSM feature properties")

    required_properties = {
        "kind",
        "subtype",
        "name",
        "osm_type",
        "osm_id",
        "osm_tags",
    }

    if not required_properties.issubset(properties):
        raise ValueError("Missing required OSM properties")

    kind = properties["kind"]
    subtype = properties["subtype"]
    osm_type = properties["osm_type"]
    osm_id = properties["osm_id"]
    tags = properties["osm_tags"]

    if not isinstance(kind, str):
        raise ValueError("Invalid OSM feature kind")

    if not isinstance(subtype, str):
        raise ValueError("Invalid OSM feature subtype")

    feature_class = FeatureClass(
        kind=kind,
        subtype=subtype,
    )

    if osm_type not in {"way", "relation"}:
        raise ValueError("Unsupported OSM geometry object type")

    if not isinstance(tags, dict):
        raise ValueError("OSM tags must be a dictionary")

    if not all(
        isinstance(key, str)
        and isinstance(value, str)
        for key, value in tags.items()
    ):
        raise ValueError("OSM tags must contain string pairs")

    expected_properties = build_feature_properties(
        feature_class,
        osm_type=osm_type,
        osm_id=osm_id,
        tags=tags,
    )

    for key, expected in expected_properties.items():
        if properties[key] != expected:
            raise ValueError(
                f"Inconsistent OSM property: {key}"
            )

    expected_id = (
        f"osm-{osm_type}-{osm_id}-"
        f"{kind}-{subtype}"
    )

    if feature_id != expected_id:
        raise ValueError("Inconsistent OSM feature ID")

    geometry = validate_geometry(
        feature.get("geometry")
    )

    line_types = {
        "LineString",
        "MultiLineString",
    }

    polygon_types = {
        "Polygon",
        "MultiPolygon",
    }

    if kind == "waterbody":

        if geometry.geom_type not in polygon_types:
            raise ValueError(
                "Waterbody must use polygon geometry"
            )

    elif geometry.geom_type not in line_types:
        raise ValueError(
            f"{kind} must use linear geometry"
        )

    # Shorelines are derived from waterbody classifications.
    if kind == "shoreline":

        waterbody_classes = classify_osm_tags(
            tags,
            "Polygon",
        )

        expected_classes = tuple(
            classify_shoreline(item)
            for item in waterbody_classes
            if item.kind == "waterbody"
        )

    else:

        expected_classes = classify_osm_tags(
            tags,
            geometry.geom_type,
        )

    if feature_class not in expected_classes:
        raise ValueError(
            "OSM classification does not match its tags"
        )

    return feature_class, geometry


# 3. Load common OSM features

def load_common_osm_features(features_path, grid):
    """Load and validate a common OSM FeatureCollection."""

    features_path = Path(features_path)

    if not features_path.is_file():
        raise FileNotFoundError(
            f"OSM features file not found: {features_path}"
        )

    with features_path.open(
        "r",
        encoding="utf-8",
    ) as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError("Invalid OSM GeoJSON document")

    if data.get("type") != "FeatureCollection":
        raise ValueError(
            "OSM data must be a FeatureCollection"
        )

    metadata = validate_common_osm_metadata(
        data.get("metadata"),
        grid,
    )

    features = data.get("features")

    if not isinstance(features, list):
        raise ValueError("OSM features must be a list")

    validated = []
    seen_ids = set()

    for feature in features:

        feature_class, geometry = (
            validate_common_osm_feature(feature)
        )

        feature_id = feature["id"]

        if feature_id in seen_ids:
            raise ValueError(
                f"Duplicate OSM feature ID: {feature_id}"
            )

        seen_ids.add(feature_id)

        validated.append({
            "id": feature_id,
            "feature_class": feature_class,
            "geometry": geometry,
        })

    # Validate the declared feature count.
    statistics = metadata.get("statistics")

    if not isinstance(statistics, dict):
        raise ValueError("Missing OSM statistics")

    if statistics.get("feature_count") != len(validated):
        raise ValueError("Inconsistent OSM feature count")

    validated.sort(
        key=lambda item: item["id"]
    )

    return validated, metadata


# 4. Project a common OSM geometry

def project_common_geometry(geometry, transformer):
    """Transform a validated WGS84 geometry to a projected CRS."""

    projected = transform(
        partial(
            transformer.transform,
            errcheck=True,
        ),
        geometry,
    )

    if projected.is_empty:
        raise ValueError("Empty projected OSM geometry")

    if not all(
        math.isfinite(value)
        for value in projected.bounds
    ):
        raise ValueError(
            "Nonfinite projected OSM coordinates"
        )

    if not projected.is_valid:
        raise ValueError("Invalid projected OSM geometry")

    if projected.geom_type != geometry.geom_type:
        raise ValueError(
            "Geometry type changed during projection"
        )

    if projected.geom_type in {
        "Polygon",
        "MultiPolygon",
    }:

        if (
            not math.isfinite(projected.area)
            or projected.area <= 0
        ):
            raise ValueError(
                "Invalid projected polygon area"
            )

    else:

        if (
            not math.isfinite(projected.length)
            or projected.length <= 0
        ):
            raise ValueError(
                "Invalid projected line length"
            )

    return projected


# 5. Prepare geometries for common raster masks

def prepare_common_osm_geometries(features_path, grid):
    """Prepare projected geometries grouped by raster mask."""

    from .osm_schema import (
        MASK_NAMES,
        OSM_VECTOR_CRS,
        get_mask_names,
    )

    features, metadata = load_common_osm_features(
        features_path,
        grid,
    )

    transformer = Transformer.from_crs(
        OSM_VECTOR_CRS,
        grid.crs,
        always_xy=True,
    )

    geometries = {
        mask_name: []
        for mask_name in MASK_NAMES
    }

    for feature in features:

        projected = project_common_geometry(
            feature["geometry"],
            transformer,
        )

        mask_names = get_mask_names(
            feature["feature_class"]
        )

        for mask_name in mask_names:

            geometries[mask_name].append(
                projected
            )

    statistics = {
        "feature_count": len(features),
        "geometry_counts": {
            mask_name: len(items)
            for mask_name, items in geometries.items()
        },
    }

    return geometries, metadata, statistics


# 6. Common rasterization policies

POLYGON_MASK_NAMES = frozenset({
    "waterbody_mask",
    "river_area_mask",
    "lake_mask",
    "reservoir_mask",
    "waterbody_other_mask",
})


MASK_UNION_GROUPS = {
    "road_mask": (
        "road_major_mask",
        "road_secondary_mask",
        "road_connecting_mask",
        "road_local_mask",
    ),
    "waterbody_mask": (
        "river_area_mask",
        "lake_mask",
        "reservoir_mask",
        "waterbody_other_mask",
    ),
    "shoreline_mask": (
        "river_boundary_mask",
        "lake_boundary_mask",
        "reservoir_boundary_mask",
        "shoreline_other_mask",
    ),
}


# 7. Rasterize one common OSM mask

def rasterize_common_mask(
    geometries,
    grid,
    mask_name,
):
    """Rasterize projected geometries into a Boolean mask."""

    from .grid_spec import GridSpec
    from .osm_schema import MASK_NAMES

    if not isinstance(grid, GridSpec):
        raise TypeError("grid must be a GridSpec")

    if mask_name not in MASK_NAMES:
        raise ValueError(
            f"Unsupported mask name: {mask_name}"
        )

    if not isinstance(geometries, (list, tuple)):
        raise TypeError(
            "geometries must be a list or tuple"
        )

    is_polygon = mask_name in POLYGON_MASK_NAMES

    if is_polygon:

        supported_types = {
            "Polygon",
            "MultiPolygon",
        }

    else:

        supported_types = {
            "LineString",
            "MultiLineString",
        }

    for geometry in geometries:

        if geometry.geom_type not in supported_types:
            raise ValueError(
                f"Invalid geometry type for {mask_name}: "
                f"{geometry.geom_type}"
            )

        if geometry.is_empty:
            raise ValueError(
                f"Empty geometry in {mask_name}"
            )

        if not geometry.is_valid:
            raise ValueError(
                f"Invalid geometry in {mask_name}"
            )

        if not all(
            math.isfinite(value)
            for value in geometry.bounds
        ):
            raise ValueError(
                f"Nonfinite geometry in {mask_name}"
            )

    # A collected layer may contain no matching features.
    if not geometries:

        return np.zeros(
            grid.shape,
            dtype=bool,
        )

    mask = rasterize(
        [
            (geometry, 1)
            for geometry in geometries
        ],
        out_shape=grid.shape,
        transform=grid.transform,
        fill=0,
        dtype=np.uint8,
        all_touched=not is_polygon,
        skip_invalid=False,
    )

    return mask.astype(bool)


# 8. Validate common OSM raster masks

def validate_common_osm_masks(masks, grid):
    """Validate mask names, shapes, types and union relations."""

    from .grid_spec import GridSpec
    from .osm_schema import MASK_NAMES

    if not isinstance(grid, GridSpec):
        raise TypeError("grid must be a GridSpec")

    if not isinstance(masks, dict):
        raise TypeError("masks must be a dictionary")

    expected_names = set(MASK_NAMES)
    actual_names = set(masks)

    if actual_names != expected_names:

        missing = sorted(
            expected_names - actual_names
        )

        unexpected = sorted(
            actual_names - expected_names
        )

        raise ValueError(
            f"Invalid mask names. "
            f"Missing: {missing}, "
            f"Unexpected: {unexpected}"
        )

    for mask_name in MASK_NAMES:

        mask = masks[mask_name]

        if not isinstance(mask, np.ndarray):
            raise TypeError(
                f"{mask_name} must be a NumPy array"
            )

        if mask.shape != grid.shape:
            raise ValueError(
                f"Invalid shape for {mask_name}: "
                f"{mask.shape}"
            )

        if mask.dtype != np.dtype(bool):
            raise ValueError(
                f"Invalid dtype for {mask_name}: "
                f"{mask.dtype}"
            )

    # Primary masks must equal the union of their subtypes.
    for primary, subtypes in MASK_UNION_GROUPS.items():

        combined = np.zeros(
            grid.shape,
            dtype=bool,
        )

        for subtype in subtypes:

            np.logical_or(
                combined,
                masks[subtype],
                out=combined,
            )

        if not np.array_equal(
            masks[primary],
            combined,
        ):
            raise ValueError(
                f"Inconsistent subtype union: {primary}"
            )

    return True


# 9. Calculate common OSM mask statistics

def calculate_common_mask_statistics(masks, grid):
    """Calculate cell counts and coverage ratios."""

    from .osm_schema import MASK_NAMES

    validate_common_osm_masks(
        masks,
        grid,
    )

    cell_counts = {
        mask_name: int(
            np.count_nonzero(masks[mask_name])
        )
        for mask_name in MASK_NAMES
    }

    coverage_ratios = {
        mask_name: (
            cell_counts[mask_name]
            / grid.cell_count
        )
        for mask_name in MASK_NAMES
    }

    return {
        "cell_count": grid.cell_count,
        "mask_count": len(MASK_NAMES),
        "cell_counts": cell_counts,
        "coverage_ratios": coverage_ratios,
    }


# 10. Rasterize all common OSM masks

def rasterize_common_osm(features_path, grid):
    """Generate all common OSM raster masks."""

    from .osm_schema import MASK_NAMES

    geometries, metadata, geometry_stats = (
        prepare_common_osm_geometries(
            features_path,
            grid,
        )
    )

    masks = {}

    for mask_name in MASK_NAMES:

        # Primary masks with subtypes are derived below.
        if mask_name in MASK_UNION_GROUPS:
            continue

        masks[mask_name] = rasterize_common_mask(
            geometries[mask_name],
            grid,
            mask_name,
        )

    # Derive primary masks from their subtype masks.
    for primary, subtypes in MASK_UNION_GROUPS.items():

        combined = np.zeros(
            grid.shape,
            dtype=bool,
        )

        for subtype in subtypes:

            np.logical_or(
                combined,
                masks[subtype],
                out=combined,
            )

        masks[primary] = combined

    # Preserve the canonical mask order.
    masks = {
        mask_name: masks[mask_name]
        for mask_name in MASK_NAMES
    }

    mask_stats = calculate_common_mask_statistics(
        masks,
        grid,
    )

    statistics = {
        **geometry_stats,
        **mask_stats,
    }

    return masks, metadata, statistics


# ============================================================
# Common OSM grid storage
# ============================================================

OSM_GRID_SCHEMA_VERSION = 1


# 11. Build common OSM grid metadata

def build_common_osm_grid_metadata(
    grid,
    source_metadata,
    statistics,
    *,
    features_path,
):
    """Build metadata for a common OSM raster grid."""

    from .osm_schema import MASK_NAMES

    validate_common_osm_metadata(
        source_metadata,
        grid,
    )

    features_path = Path(features_path)

    # Record the exact vector input used for rasterization.
    digest = hashlib.sha256()

    with features_path.open("rb") as file:

        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)

    return {
        "osm_grid_schema_version": (
            OSM_GRID_SCHEMA_VERSION
        ),

        "osm_schema_version": (
            source_metadata["osm_schema_version"]
        ),

        "classification_version": (
            source_metadata["classification_version"]
        ),

        "grid": grid.to_dict(),

        "coordinate_reference_system": grid.crs,

        "source": source_metadata["source"],

        "vector_input": {
            "filename": features_path.name,
            "sha256": digest.hexdigest(),
            "coordinate_reference_system": (
                source_metadata[
                    "coordinate_reference_system"
                ]
            ),
        },

        "extraction": source_metadata["extraction"],

        "rasterization": {
            "method": "rasterio.features.rasterize",
            "linear_all_touched": True,
            "polygon_all_touched": False,
            "dtype": "bool",
            "array_order": "row,column",
            "mask_names": list(MASK_NAMES),
            "polygon_masks": sorted(
                POLYGON_MASK_NAMES
            ),
            "primary_mask_unions": {
                primary: list(subtypes)
                for primary, subtypes
                in MASK_UNION_GROUPS.items()
            },
            "overlaps_preserved": True,
            "terrain_validity_applied": False,
            "accessibility_applied": False,
            "false_cell_meaning": (
                "feature not detected in raster cell"
            ),
        },

        "statistics": statistics,

        "software": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "rasterio": rasterio.__version__,
            "pyproj": pyproj.__version__,
            "shapely": shapely.__version__,
        },

        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }


# 12. Save a common OSM grid

def save_common_osm_grid(
    masks,
    metadata,
    output_path,
):
    """Save common OSM masks without overwriting existing files."""

    from .grid_spec import GridSpec

    output_path = Path(output_path)

    if output_path.suffix.lower() != ".npz":
        raise ValueError(
            "OSM grid output must use .npz"
        )

    if output_path.exists():
        raise FileExistsError(
            f"Output already exists: {output_path}"
        )

    if (
        metadata.get("osm_grid_schema_version")
        != OSM_GRID_SCHEMA_VERSION
    ):
        raise ValueError(
            "Unsupported OSM grid schema version"
        )

    grid = GridSpec.from_dict(
        metadata["grid"]
    )

    # Validate masks and verify metadata statistics before saving.
    actual_stats = calculate_common_mask_statistics(
        masks,
        grid,
    )

    saved_stats = metadata.get("statistics")

    if not isinstance(saved_stats, dict):
        raise ValueError(
            "Missing OSM grid statistics"
        )

    for key, value in actual_stats.items():

        if saved_stats.get(key) != value:
            raise ValueError(
                f"Inconsistent saved statistic: {key}"
            )

    metadata_json = json.dumps(
        metadata,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
    )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temp_path = None

    try:

        with tempfile.NamedTemporaryFile(
            mode="wb",
            suffix=".npz",
            prefix=".osm-grid-",
            dir=output_path.parent,
            delete=False,
        ) as file:

            temp_path = Path(file.name)

            np.savez_compressed(
                file,
                **masks,
                metadata=np.array(metadata_json),
            )

            file.flush()
            os.fsync(file.fileno())

        # Publish the completed file without overwriting.
        os.link(
            temp_path,
            output_path,
        )

    finally:

        if temp_path is not None:
            temp_path.unlink(
                missing_ok=True
            )

    return output_path


# 13. Load a common OSM grid

def load_common_osm_grid(
    input_path,
    *,
    expected_grid=None,
):
    """Load and validate a saved common OSM raster grid."""

    from .grid_spec import GridSpec
    from .osm_schema import MASK_NAMES

    input_path = Path(input_path)

    if not input_path.is_file():
        raise FileNotFoundError(
            f"OSM grid not found: {input_path}"
        )

    expected_keys = {
        *MASK_NAMES,
        "metadata",
    }

    with np.load(
        input_path,
        allow_pickle=False,
    ) as data:

        if (
            set(data.files) != expected_keys
            or len(data.files) != len(expected_keys)
        ):
            raise ValueError(
                "Invalid OSM grid NPZ keys"
            )

        metadata_array = data["metadata"]

        if (
            metadata_array.shape != ()
            or metadata_array.dtype.kind != "U"
        ):
            raise ValueError(
                "Invalid OSM grid metadata array"
            )

        metadata = json.loads(
            metadata_array.item()
        )

        masks = {
            name: data[name]
            for name in MASK_NAMES
        }

    if not isinstance(metadata, dict):
        raise ValueError(
            "Invalid OSM grid metadata"
        )

    if (
        metadata.get("osm_grid_schema_version")
        != OSM_GRID_SCHEMA_VERSION
    ):
        raise ValueError(
            "Unsupported OSM grid schema version"
        )

    grid = GridSpec.from_dict(
        metadata["grid"]
    )

    validate_common_osm_metadata(
        {
            **metadata,
            "coordinate_reference_system": (
                metadata["vector_input"][
                    "coordinate_reference_system"
                ]
            ),
        },
        grid,
    )

    if (
        metadata.get("coordinate_reference_system")
        != grid.crs
    ):
        raise ValueError(
            "Inconsistent OSM grid CRS"
        )

    if expected_grid is not None:

        if not isinstance(expected_grid, GridSpec):
            raise TypeError(
                "expected_grid must be a GridSpec"
            )

        if grid != expected_grid:
            raise ValueError(
                "Saved OSM grid does not match expected grid"
            )

    validate_common_osm_masks(
        masks,
        grid,
    )

    actual_stats = (
        calculate_common_mask_statistics(
            masks,
            grid,
        )
    )

    saved_stats = metadata.get("statistics")

    if not isinstance(saved_stats, dict):
        raise ValueError(
            "Missing OSM grid statistics"
        )

    for key, value in actual_stats.items():

        if saved_stats.get(key) != value:
            raise ValueError(
                f"Inconsistent saved statistic: {key}"
            )

    return masks, metadata


# 14. Build and save a common OSM grid

def build_common_osm_grid(
    *,
    grid,
    features_path,
    output_path,
):
    """Rasterize, save and validate a common OSM grid."""

    from .grid_spec import GridSpec

    if not isinstance(grid, GridSpec):
        grid = GridSpec.from_dict(grid)

    features_path = Path(features_path)
    output_path = Path(output_path)

    if output_path.suffix.lower() != ".npz":
        raise ValueError(
            "OSM grid output must use .npz"
        )

    if output_path.exists():
        raise FileExistsError(
            f"Output already exists: {output_path}"
        )

    masks, source_metadata, statistics = (
        rasterize_common_osm(
            features_path,
            grid,
        )
    )

    metadata = build_common_osm_grid_metadata(
        grid,
        source_metadata,
        statistics,
        features_path=features_path,
    )

    save_common_osm_grid(
        masks,
        metadata,
        output_path,
    )

    return masks, metadata


# 15. Common OSM grid CLI

def common_main():
    """CLI for common OSM rasterization."""

    from .grid_spec import GridSpec
    from .osm_schema import MASK_NAMES

    parser = argparse.ArgumentParser(
        description=(
            "Rasterize common OSM features "
            "onto a GridSpec."
        )
    )

    parser.add_argument(
        "--common",
        action="store_true",
        required=True,
        help="Use the common OSM rasterization pipeline",
    )

    parser.add_argument(
        "--grid",
        type=Path,
        required=True,
        help="Input GridSpec JSON",
    )

    parser.add_argument(
        "--features",
        type=Path,
        required=True,
        help="Input common features.geojson",
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output common osm-grid.npz",
    )

    args = parser.parse_args()

    if not args.grid.is_file():
        raise FileNotFoundError(
            f"Grid not found: {args.grid}"
        )

    if not args.features.is_file():
        raise FileNotFoundError(
            f"Features not found: {args.features}"
        )

    grid = GridSpec.load(args.grid)

    print("\n===== COMMON OSM RASTERIZATION =====")

    print("Grid:", grid.grid_id)
    print("CRS:", grid.crs)
    print("Shape:", grid.shape)
    print("Cell size (m):", grid.cell_size_m)
    print("Total cells:", grid.cell_count)
    print("Features:", args.features)
    print("Output:", args.output)

    masks, metadata = build_common_osm_grid(
        grid=grid,
        features_path=args.features,
        output_path=args.output,
    )

    statistics = metadata["statistics"]

    print("\nSource:", metadata["source"]["method"])
    print("Feature count:", statistics["feature_count"])
    print("Mask count:", len(masks))

    print("\nMASK STATISTICS")

    print(
        f"{'Mask':28s}"
        f"{'Geometry':>10s}"
        f"{'Cells':>12s}"
        f"{'Coverage':>12s}"
    )

    for name in MASK_NAMES:

        print(
            f"{name:28s}"
            f"{statistics['geometry_counts'][name]:10,d}"
            f"{statistics['cell_counts'][name]:12,d}"
            f"{statistics['coverage_ratios'][name]:12.4%}"
        )

    print(
        "\nFile size (KiB):",
        round(
            args.output.stat().st_size / 1024,
            3,
        ),
    )

    print("Saved:", args.output)

    print("\nCOMMON OSM RASTERIZATION COMPLETED")


def main():
    parser = argparse.ArgumentParser(
        description="Rasterize OSM trails and waterways onto a terrain grid."
    )

    parser.add_argument("--grid", required=True, type=Path)
    parser.add_argument("--trails", required=True, type=Path)
    parser.add_argument("--waterways", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)

    args = parser.parse_args()

    # 입력 파일 확인
    for path in (args.grid, args.trails, args.waterways):
        if not path.is_file():
            parser.error(f"Input file not found: {path}")

    if args.output.suffix.lower() != ".npz":
        parser.error("--output must end in .npz")

    if args.output.exists():
        parser.error(f"Output already exists: {args.output}")

    grid, grid_shape, affine = load_grid(args.grid)

    print("\nLoading trail geometries...")
    trails = load_lines(args.trails, grid["crs"])
    print("Trail lines:", len(trails))

    print("\nLoading waterway geometries...")
    waterways = load_lines(args.waterways, grid["crs"])
    print("Waterway lines:", len(waterways))

    print("\nRasterizing trails...")
    trail_mask = create_mask(
        trails, grid_shape, affine
    )

    print("Rasterizing waterways...")
    waterway_mask = create_mask(
        waterways, grid_shape, affine
    )

    print("\n=== RESULT ===")
    print("Trail mask shape:", trail_mask.shape)
    print("Waterway mask shape:", waterway_mask.shape)
    print("Trail cells:", np.count_nonzero(trail_mask))
    print("Waterway cells:", np.count_nonzero(waterway_mask))
    print(
        "Overlapping cells:",
        np.count_nonzero(trail_mask & waterway_mask),
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)

    np.savez_compressed(
        args.output,
        trail_mask=trail_mask,
        waterway_mask=waterway_mask,
        crs=grid["crs"],
        geo_transform=np.array(grid["geo_transform"]),
    )

    print("\nSaved to:", args.output)


if __name__ == "__main__":

    if "--common" in sys.argv[1:]:

        if not __package__:
            raise SystemExit(
                "Common mode requires package execution. "
                "Use: python -m app.map_module.osm_grid --common"
            )

        common_main()

    else:

        main()
