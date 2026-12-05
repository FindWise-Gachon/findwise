"""Model-specific map construction for the 2022 lost person ABM."""

import numpy as np

from app.map_module.grid_spec import GridSpec
from app.map_module.osm_grid import validate_common_osm_masks

import hashlib
import platform

from datetime import datetime, timezone
from pathlib import Path

import json
import os
import tempfile

import argparse
import time

from app.map_module.osm_grid import (
    load_common_osm_grid,
)

from app.map_module.elevation_features import (
    load_elevation_feature_terrain,
    load_elevation_features,
)


MODEL_MAP_SCHEMA_VERSION = 1
MODEL_MAP_ALGORITHM_VERSION = 1


# GIS-derived linear features used by the 2022 ABM.
LINEAR_OSM_MASK_NAMES = (
    "trail_mask",
    "road_mask",
    "railway_mask",
    "powerline_mask",
    "waterway_mask",
    "river_boundary_mask",
    "lake_boundary_mask",
)


# Water areas and their corresponding boundaries.
WATER_INTERIOR_MASK_PAIRS = (
    ("river_area_mask", "river_boundary_mask"),
    ("lake_mask", "lake_boundary_mask"),
)


def validate_boolean_mask(
    mask: np.ndarray,
    grid: GridSpec,
    *,
    name: str,
) -> None:
    """Validate a boolean raster against the common grid."""

    if not isinstance(grid, GridSpec):
        raise TypeError("grid must be a GridSpec")

    if not isinstance(mask, np.ndarray):
        raise TypeError(f"{name} must be a numpy array")

    if mask.shape != grid.shape:
        raise ValueError(
            f"Invalid {name} shape: "
            f"expected {grid.shape}, got {mask.shape}"
        )

    if mask.dtype != np.dtype(bool):
        raise ValueError(f"{name} must have boolean dtype")


def validate_model_map_inputs(
    grid: GridSpec,
    osm_masks: dict[str, np.ndarray],
    elevation_feature_mask: np.ndarray,
    valid_mask: np.ndarray,
) -> None:
    """Validate common map inputs for the 2022 model."""

    if not isinstance(grid, GridSpec):
        raise TypeError("grid must be a GridSpec")

    validate_common_osm_masks(osm_masks, grid)

    validate_boolean_mask(
        valid_mask,
        grid,
        name="valid_mask",
    )

    validate_boolean_mask(
        elevation_feature_mask,
        grid,
        name="elevation_feature_mask",
    )

    if not np.any(valid_mask):
        raise ValueError("No valid terrain cells")

    if np.any(elevation_feature_mask & ~valid_mask):
        raise ValueError(
            "Elevation features overlap invalid terrain"
        )


def build_linear_feature_mask(
    grid: GridSpec,
    osm_masks: dict[str, np.ndarray],
    elevation_feature_mask: np.ndarray,
    valid_mask: np.ndarray,
) -> np.ndarray:
    """Combine GIS and elevation-derived linear features."""

    validate_boolean_mask(
        valid_mask,
        grid,
        name="valid_mask",
    )

    validate_boolean_mask(
        elevation_feature_mask,
        grid,
        name="elevation_feature_mask",
    )

    if np.any(elevation_feature_mask & ~valid_mask):
        raise ValueError(
            "Elevation features overlap invalid terrain"
        )

    linear_feature_mask = np.zeros(
        grid.shape,
        dtype=bool,
    )

    for name in LINEAR_OSM_MASK_NAMES:

        if name not in osm_masks:
            raise ValueError(
                f"Missing OSM mask: {name}"
            )

        mask = osm_masks[name]

        validate_boolean_mask(
            mask,
            grid,
            name=name,
        )

        linear_feature_mask |= mask

    linear_feature_mask |= elevation_feature_mask

    # Exclude cells without valid terrain data.
    linear_feature_mask &= valid_mask

    return linear_feature_mask


def build_water_interior_mask(
    grid: GridSpec,
    osm_masks: dict[str, np.ndarray],
) -> np.ndarray:
    """Approximate river and lake interiors on the raster grid."""

    if not isinstance(grid, GridSpec):
        raise TypeError("grid must be a GridSpec")

    water_interior_mask = np.zeros(
        grid.shape,
        dtype=bool,
    )

    for area_name, boundary_name in WATER_INTERIOR_MASK_PAIRS:

        for name in (area_name, boundary_name):

            if name not in osm_masks:
                raise ValueError(
                    f"Missing OSM mask: {name}"
                )

            validate_boolean_mask(
                osm_masks[name],
                grid,
                name=name,
            )

        area_mask = osm_masks[area_name]
        boundary_mask = osm_masks[boundary_name]

        interior_mask = area_mask & ~boundary_mask

        water_interior_mask |= interior_mask

    return water_interior_mask


def build_inaccessible_mask(
    grid: GridSpec,
    osm_masks: dict[str, np.ndarray],
    valid_mask: np.ndarray,
) -> np.ndarray:
    """Build inaccessible areas for the 2022 model."""

    validate_boolean_mask(
        valid_mask,
        grid,
        name="valid_mask",
    )

    water_interior_mask = build_water_interior_mask(
        grid,
        osm_masks,
    )

    # Invalid terrain is also unavailable for movement.
    inaccessible_mask = (
        water_interior_mask | ~valid_mask
    )

    # No slope-based restriction in the 2022 model.
    return inaccessible_mask


def build_model_masks(
    grid: GridSpec,
    osm_masks: dict[str, np.ndarray],
    elevation_feature_mask: np.ndarray,
    valid_mask: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Build the two model-specific masks for the 2022 ABM."""

    validate_model_map_inputs(
        grid,
        osm_masks,
        elevation_feature_mask,
        valid_mask,
    )

    linear_feature_mask = build_linear_feature_mask(
        grid,
        osm_masks,
        elevation_feature_mask,
        valid_mask,
    )

    inaccessible_mask = build_inaccessible_mask(
        grid,
        osm_masks,
        valid_mask,
    )

    validate_boolean_mask(
        linear_feature_mask,
        grid,
        name="linear_feature_mask",
    )

    validate_boolean_mask(
        inaccessible_mask,
        grid,
        name="inaccessible_mask",
    )

    if np.any(linear_feature_mask & ~valid_mask):
        raise ValueError(
            "Linear features overlap invalid terrain"
        )

    if np.any(~valid_mask & ~inaccessible_mask):
        raise ValueError(
            "Invalid terrain must be inaccessible"
        )

    # Preserve overlaps between linear features and
    # inaccessible areas. Movement checks are separate.

    return linear_feature_mask, inaccessible_mask



# ---------------------------------------------------------
# Model map output validation
# ---------------------------------------------------------

def validate_model_masks(
    grid: GridSpec,
    linear_feature_mask: np.ndarray,
    inaccessible_mask: np.ndarray,
    valid_mask: np.ndarray,
) -> None:
    """Validate the generated 2022 ABM model masks."""

    if not isinstance(grid, GridSpec):
        raise TypeError("grid must be a GridSpec")

    validate_boolean_mask(
        linear_feature_mask,
        grid,
        name="linear_feature_mask",
    )

    validate_boolean_mask(
        inaccessible_mask,
        grid,
        name="inaccessible_mask",
    )

    validate_boolean_mask(
        valid_mask,
        grid,
        name="valid_mask",
    )

    if not np.any(valid_mask):
        raise ValueError("No valid terrain cells")

    # Linear features must not occupy invalid terrain.
    if np.any(linear_feature_mask & ~valid_mask):
        raise ValueError(
            "Linear features overlap invalid terrain"
        )

    # All invalid terrain must be inaccessible.
    if np.any(~valid_mask & ~inaccessible_mask):
        raise ValueError(
            "Invalid terrain must be inaccessible"
        )

    # Linear-inaccessible overlaps are intentionally allowed.


# ---------------------------------------------------------
# Model map statistics
# ---------------------------------------------------------

def calculate_model_map_statistics(
    grid: GridSpec,
    linear_feature_mask: np.ndarray,
    inaccessible_mask: np.ndarray,
    valid_mask: np.ndarray,
) -> dict:
    """Calculate model mask counts and coverage ratios."""

    validate_model_masks(
        grid,
        linear_feature_mask,
        inaccessible_mask,
        valid_mask,
    )

    cell_count = int(grid.cell_count)

    valid_count = int(
        np.count_nonzero(valid_mask)
    )

    invalid_count = cell_count - valid_count

    linear_count = int(
        np.count_nonzero(linear_feature_mask)
    )

    inaccessible_count = int(
        np.count_nonzero(inaccessible_mask)
    )

    accessible_count = (
        cell_count - inaccessible_count
    )

    overlap_count = int(
        np.count_nonzero(
            linear_feature_mask & inaccessible_mask
        )
    )

    accessible_linear_count = (
        linear_count - overlap_count
    )

    valid_inaccessible_count = (
        inaccessible_count - invalid_count
    )

    return {
        "cell_count": cell_count,
        "valid_cell_count": valid_count,
        "invalid_cell_count": invalid_count,

        "linear_feature_cell_count": linear_count,
        "inaccessible_cell_count": inaccessible_count,
        "accessible_cell_count": accessible_count,

        "linear_inaccessible_overlap_cell_count": (
            overlap_count
        ),

        "accessible_linear_feature_cell_count": (
            accessible_linear_count
        ),

        "valid_inaccessible_cell_count": (
            valid_inaccessible_count
        ),

        "linear_feature_coverage_ratio": (
            linear_count / cell_count
        ),

        "inaccessible_coverage_ratio": (
            inaccessible_count / cell_count
        ),

        "accessible_coverage_ratio": (
            accessible_count / cell_count
        ),

        "valid_linear_feature_coverage_ratio": (
            linear_count / valid_count
        ),

        "valid_inaccessible_coverage_ratio": (
            valid_inaccessible_count / valid_count
        ),

        "blocked_linear_feature_ratio": (
            overlap_count / linear_count
            if linear_count > 0
            else 0.0
        ),
    }


# ---------------------------------------------------------
# Source file hashing
# ---------------------------------------------------------

def calculate_model_map_source_sha256(
    source_path: str | Path,
) -> str:
    """Calculate the SHA-256 hash of an input file."""

    source_path = Path(source_path)

    if not source_path.is_file():
        raise FileNotFoundError(
            f"Source file not found: {source_path}"
        )

    digest = hashlib.sha256()

    with source_path.open("rb") as source:

        while chunk := source.read(1024 * 1024):
            digest.update(chunk)

    return digest.hexdigest()


# ---------------------------------------------------------
# Model map metadata
# ---------------------------------------------------------

def build_model_map_metadata(
    grid: GridSpec,
    linear_feature_mask: np.ndarray,
    inaccessible_mask: np.ndarray,
    valid_mask: np.ndarray,
    *,
    terrain_path: str | Path,
    osm_grid_path: str | Path,
    elevation_features_path: str | Path,
) -> dict:
    """Build metadata for a 2022 ABM model map."""

    statistics = calculate_model_map_statistics(
        grid,
        linear_feature_mask,
        inaccessible_mask,
        valid_mask,
    )

    source_paths = {
        "terrain": (
            "common_terrain_npz",
            Path(terrain_path),
        ),

        "osm_grid": (
            "common_osm_grid_npz",
            Path(osm_grid_path),
        ),

        "elevation_features": (
            "elevation_features_2022_npz",
            Path(elevation_features_path),
        ),
    }

    sources = {}

    for name, (source_type, path) in source_paths.items():

        sources[name] = {
            "type": source_type,
            "filename": path.name,
            "sha256": (
                calculate_model_map_source_sha256(path)
            ),
        }

    return {
        "model_map_schema_version": (
            MODEL_MAP_SCHEMA_VERSION
        ),

        "algorithm_version": (
            MODEL_MAP_ALGORITHM_VERSION
        ),

        "model": {
            "name": "abm_reproduction_2022",
            "reference_year": 2022,
        },

        "grid": grid.to_dict(),

        "coordinate_reference_system": grid.crs,

        "sources": sources,

        "policy": {
            "linear_features": {
                "osm_mask_names": list(
                    LINEAR_OSM_MASK_NAMES
                ),

                "elevation_feature_mask_included": True,

                "combination": "logical_or",

                "terrain_validity_applied": True,
            },

            "inaccessible_areas": {
                "water_interior_pairs": [
                    list(pair)
                    for pair in WATER_INTERIOR_MASK_PAIRS
                ],

                "water_interior_method": (
                    "area_and_not_boundary"
                ),

                "invalid_terrain_blocked": True,

                "slope_restriction_applied": False,

                "reservoir_interior_included": False,

                "other_waterbody_interior_included": False,

                "linear_features_override_inaccessible": False,
            },

            "linear_inaccessible_overlap_preserved": True,

            "output_dtype": "bool",

            "array_order": "row,column",

            "linear_feature_false_meaning": (
                "linear feature not detected "
                "or terrain invalid"
            ),

            "inaccessible_false_meaning": (
                "not blocked by the implemented model policy"
            ),
        },

        "statistics": statistics,

        "software": {
            "python": platform.python_version(),
            "numpy": np.__version__,
        },

        "created_at": (
            datetime.now(timezone.utc).isoformat()
        ),
    }


# ---------------------------------------------------------
# Model map metadata validation
# ---------------------------------------------------------

def validate_model_map_metadata(
    metadata: dict,
    linear_feature_mask: np.ndarray,
    inaccessible_mask: np.ndarray,
    valid_mask: np.ndarray,
    *,
    expected_grid: GridSpec | None = None,
) -> GridSpec:
    """Validate model map metadata and output masks."""

    if not isinstance(metadata, dict):
        raise TypeError("metadata must be a dictionary")

    # 1. Version validation

    versions = {
        "model_map_schema_version": MODEL_MAP_SCHEMA_VERSION,
        "algorithm_version": MODEL_MAP_ALGORITHM_VERSION,
    }

    for name, expected in versions.items():

        actual = metadata.get(name)

        if type(actual) is not int or actual != expected:
            raise ValueError(
                f"Unsupported {name}: {actual}"
            )

    # 2. Model identity validation

    model = metadata.get("model")

    if not isinstance(model, dict):
        raise ValueError("Invalid model metadata")

    if model.get("name") != "abm_reproduction_2022":
        raise ValueError("Invalid model name")

    if (
        type(model.get("reference_year")) is not int
        or model["reference_year"] != 2022
    ):
        raise ValueError("Invalid model reference year")

    # 3. Grid validation

    grid_data = metadata.get("grid")

    if not isinstance(grid_data, dict):
        raise ValueError("Invalid grid metadata")

    grid = GridSpec.from_dict(grid_data)

    if metadata.get(
        "coordinate_reference_system"
    ) != grid.crs:
        raise ValueError(
            "Coordinate reference system mismatch"
        )

    if expected_grid is not None:

        if not isinstance(expected_grid, GridSpec):
            raise TypeError(
                "expected_grid must be a GridSpec"
            )

        if grid != expected_grid:
            raise ValueError("Model map grid mismatch")

    # 4. Output mask validation

    validate_model_masks(
        grid,
        linear_feature_mask,
        inaccessible_mask,
        valid_mask,
    )

    # 5. Source metadata validation

    expected_source_types = {
        "terrain": "common_terrain_npz",
        "osm_grid": "common_osm_grid_npz",
        "elevation_features": (
            "elevation_features_2022_npz"
        ),
    }

    sources = metadata.get("sources")

    if not isinstance(sources, dict):
        raise ValueError("Invalid sources metadata")

    if set(sources) != set(expected_source_types):
        raise ValueError("Invalid model map source names")

    for name, expected_type in expected_source_types.items():

        source = sources[name]

        if not isinstance(source, dict):
            raise ValueError(
                f"Invalid source metadata: {name}"
            )

        if source.get("type") != expected_type:
            raise ValueError(
                f"Invalid source type: {name}"
            )

        filename = source.get("filename")

        if (
            not isinstance(filename, str)
            or not filename.strip()
        ):
            raise ValueError(
                f"Invalid source filename: {name}"
            )

        sha256 = source.get("sha256")

        if (
            not isinstance(sha256, str)
            or len(sha256) != 64
            or any(
                character not in "0123456789abcdef"
                for character in sha256
            )
        ):
            raise ValueError(
                f"Invalid source SHA-256: {name}"
            )

    # 6. Model policy validation

    policy = metadata.get("policy")

    if not isinstance(policy, dict):
        raise ValueError("Invalid model policy")

    linear_policy = policy.get("linear_features")

    if not isinstance(linear_policy, dict):
        raise ValueError("Invalid linear feature policy")

    if linear_policy.get("osm_mask_names") != list(
        LINEAR_OSM_MASK_NAMES
    ):
        raise ValueError(
            "Linear OSM mask policy mismatch"
        )

    if linear_policy.get("combination") != "logical_or":
        raise ValueError(
            "Linear feature combination policy mismatch"
        )

    for name in (
        "elevation_feature_mask_included",
        "terrain_validity_applied",
    ):

        if linear_policy.get(name) is not True:
            raise ValueError(
                f"Linear feature policy mismatch: {name}"
            )

    blocked_policy = policy.get("inaccessible_areas")

    if not isinstance(blocked_policy, dict):
        raise ValueError(
            "Invalid inaccessible area policy"
        )

    if blocked_policy.get("water_interior_pairs") != [
        list(pair)
        for pair in WATER_INTERIOR_MASK_PAIRS
    ]:
        raise ValueError(
            "Water interior mask policy mismatch"
        )

    if blocked_policy.get("water_interior_method") != (
        "area_and_not_boundary"
    ):
        raise ValueError(
            "Water interior method mismatch"
        )

    expected_blocked_flags = {
        "invalid_terrain_blocked": True,
        "slope_restriction_applied": False,
        "reservoir_interior_included": False,
        "other_waterbody_interior_included": False,
        "linear_features_override_inaccessible": False,
    }

    for name, expected in expected_blocked_flags.items():

        if blocked_policy.get(name) is not expected:
            raise ValueError(
                f"Inaccessible area policy mismatch: {name}"
            )

    if policy.get(
        "linear_inaccessible_overlap_preserved"
    ) is not True:
        raise ValueError(
            "Linear-inaccessible overlap policy mismatch"
        )

    if policy.get("output_dtype") != "bool":
        raise ValueError("Invalid output dtype policy")

    if policy.get("array_order") != "row,column":
        raise ValueError("Invalid array order policy")

    # 7. Statistics validation

    saved_statistics = metadata.get("statistics")

    if not isinstance(saved_statistics, dict):
        raise ValueError("Invalid model map statistics")

    actual_statistics = calculate_model_map_statistics(
        grid,
        linear_feature_mask,
        inaccessible_mask,
        valid_mask,
    )

    if set(saved_statistics) != set(actual_statistics):
        raise ValueError("Invalid statistics keys")

    for name, expected in actual_statistics.items():

        actual = saved_statistics[name]

        if type(expected) is int:

            if type(actual) is not int or actual != expected:
                raise ValueError(
                    f"Inconsistent statistics: {name}"
                )

        else:

            if (
                type(actual) not in (int, float)
                or not np.isfinite(actual)
                or not np.isclose(
                    actual,
                    expected,
                    rtol=1e-9,
                    atol=1e-12,
                )
            ):
                raise ValueError(
                    f"Inconsistent statistics: {name}"
                )

    return grid


# ---------------------------------------------------------
# Model map source validation
# ---------------------------------------------------------

def validate_model_map_sources(
    metadata: dict,
    *,
    terrain_path: str | Path,
    osm_grid_path: str | Path,
    elevation_features_path: str | Path,
) -> None:
    """Verify source files against recorded SHA-256 hashes."""

    if not isinstance(metadata, dict):
        raise TypeError("metadata must be a dictionary")

    sources = metadata.get("sources")

    if not isinstance(sources, dict):
        raise ValueError("Invalid sources metadata")

    source_paths = {
        "terrain": Path(terrain_path),
        "osm_grid": Path(osm_grid_path),
        "elevation_features": Path(
            elevation_features_path
        ),
    }

    for name, path in source_paths.items():

        source = sources.get(name)

        if not isinstance(source, dict):
            raise ValueError(
                f"Missing source metadata: {name}"
            )

        expected_hash = source.get("sha256")

        actual_hash = calculate_model_map_source_sha256(
            path
        )

        if actual_hash != expected_hash:
            raise ValueError(
                f"Model map source SHA-256 mismatch: {name}"
            )


# ---------------------------------------------------------
# Model map storage
# ---------------------------------------------------------

def save_model_map(
    linear_feature_mask: np.ndarray,
    inaccessible_mask: np.ndarray,
    metadata: dict,
    output_path: str | Path,
    *,
    valid_mask: np.ndarray,
) -> Path:
    """Save a validated model map without overwriting files."""

    output_path = Path(output_path)

    if output_path.suffix.lower() != ".npz":
        raise ValueError(
            "Model map output must be an NPZ file"
        )

    if output_path.exists():
        raise FileExistsError(
            f"Output already exists: {output_path}"
        )

    validate_model_map_metadata(
        metadata,
        linear_feature_mask,
        inaccessible_mask,
        valid_mask,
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
            prefix=".model-map-",
            dir=output_path.parent,
            delete=False,
        ) as temp_file:

            temp_path = Path(temp_file.name)

            np.savez_compressed(
                temp_file,
                linear_feature_mask=linear_feature_mask,
                inaccessible_mask=inaccessible_mask,
                metadata=np.array(metadata_json),
            )

            temp_file.flush()

            os.fsync(temp_file.fileno())

        # Publish the completed file without overwriting
        # an existing output.
        os.link(temp_path, output_path)

    finally:

        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

    return output_path


# ---------------------------------------------------------
# Model map loading
# ---------------------------------------------------------

def load_model_map(
    input_path: str | Path,
    *,
    valid_mask: np.ndarray,
    expected_grid: GridSpec | None = None,
    terrain_path: str | Path | None = None,
    osm_grid_path: str | Path | None = None,
    elevation_features_path: str | Path | None = None,
) -> tuple[np.ndarray, np.ndarray, dict]:
    """Load and validate a stored 2022 ABM model map."""

    input_path = Path(input_path)

    if input_path.suffix.lower() != ".npz":
        raise ValueError(
            "Model map input must be an NPZ file"
        )

    if not input_path.is_file():
        raise FileNotFoundError(
            f"Model map not found: {input_path}"
        )

    expected_keys = {
        "linear_feature_mask",
        "inaccessible_mask",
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
                "Invalid model map NPZ keys"
            )

        linear_feature_mask = data[
            "linear_feature_mask"
        ]

        inaccessible_mask = data[
            "inaccessible_mask"
        ]

        metadata_array = data["metadata"]

        if (
            metadata_array.shape != ()
            or metadata_array.dtype.kind != "U"
        ):
            raise ValueError(
                "Metadata must be a scalar Unicode string"
            )

        metadata_json = metadata_array.item()

    def reject_json_constant(value):

        raise ValueError(
            f"Invalid JSON constant: {value}"
        )

    try:

        metadata = json.loads(
            metadata_json,
            parse_constant=reject_json_constant,
        )

    except json.JSONDecodeError as error:

        raise ValueError(
            "Invalid model map metadata JSON"
        ) from error

    validate_model_map_metadata(
        metadata,
        linear_feature_mask,
        inaccessible_mask,
        valid_mask,
        expected_grid=expected_grid,
    )

    # Source validation is optional, but all three
    # source paths must be provided together.

    source_paths = (
        terrain_path,
        osm_grid_path,
        elevation_features_path,
    )

    provided_count = sum(
        path is not None
        for path in source_paths
    )

    if provided_count not in (0, 3):
        raise ValueError(
            "Provide all three model map source paths "
            "or none"
        )

    if provided_count == 3:

        validate_model_map_sources(
            metadata,
            terrain_path=terrain_path,
            osm_grid_path=osm_grid_path,
            elevation_features_path=elevation_features_path,
        )

    return (
        linear_feature_mask,
        inaccessible_mask,
        metadata,
    )



# ---------------------------------------------------------
# Complete model map construction pipeline
# ---------------------------------------------------------

def build_model_map(
    *,
    grid: GridSpec,
    terrain_path: str | Path,
    osm_grid_path: str | Path,
    elevation_features_path: str | Path,
    output_path: str | Path,
) -> tuple[np.ndarray, np.ndarray, dict]:
    """Build and save a complete 2022 ABM model map."""

    if not isinstance(grid, GridSpec):
        raise TypeError("grid must be a GridSpec")

    terrain_path = Path(terrain_path)
    osm_grid_path = Path(osm_grid_path)

    elevation_features_path = Path(
        elevation_features_path
    )

    output_path = Path(output_path)

    # 1. Validate output path before expensive processing.

    if output_path.suffix.lower() != ".npz":
        raise ValueError(
            "Model map output must be an NPZ file"
        )

    if output_path.exists():
        raise FileExistsError(
            f"Output already exists: {output_path}"
        )

    # 2. Validate source paths.

    source_paths = {
        "terrain": terrain_path,
        "osm_grid": osm_grid_path,
        "elevation_features": elevation_features_path,
    }

    for name, path in source_paths.items():

        if path.suffix.lower() != ".npz":
            raise ValueError(
                f"Source must be an NPZ file: {name}"
            )

        if not path.is_file():
            raise FileNotFoundError(
                f"Source file not found: {path}"
            )

    # 3. Record source hashes before loading.

    initial_hashes = {
        name: calculate_model_map_source_sha256(path)
        for name, path in source_paths.items()
    }

    # 4. Load common terrain data.

    elevation, valid_mask = (
        load_elevation_feature_terrain(
            terrain_path,
            grid,
        )
    )

    # Elevation values are not directly required for
    # model mask construction.
    del elevation

    # 5. Load common OSM masks.

    osm_masks, _ = load_common_osm_grid(
        osm_grid_path,
        expected_grid=grid,
    )

    # 6. Load 2022 elevation features.

    elevation_feature_mask, _ = (
        load_elevation_features(
            elevation_features_path,
            expected_grid=grid,
            valid_mask=valid_mask,
            terrain_path=terrain_path,
        )
    )

    # 7. Build model-specific masks.

    linear_feature_mask, inaccessible_mask = (
        build_model_masks(
            grid,
            osm_masks,
            elevation_feature_mask,
            valid_mask,
        )
    )

    # Release intermediate input arrays.

    del osm_masks
    del elevation_feature_mask

    # 8. Validate generated model masks.

    validate_model_masks(
        grid,
        linear_feature_mask,
        inaccessible_mask,
        valid_mask,
    )

    # 9. Build model map metadata.

    metadata = build_model_map_metadata(
        grid,
        linear_feature_mask,
        inaccessible_mask,
        valid_mask,
        terrain_path=terrain_path,
        osm_grid_path=osm_grid_path,
        elevation_features_path=elevation_features_path,
    )

    # 10. Detect source changes during construction.

    for name, path in source_paths.items():

        recorded_hash = metadata["sources"][name][
            "sha256"
        ]

        current_hash = (
            calculate_model_map_source_sha256(path)
        )

        if (
            recorded_hash != initial_hashes[name]
            or current_hash != initial_hashes[name]
        ):
            raise ValueError(
                "Model map source changed during "
                f"construction: {name}"
            )

    # 11. Save the completed model map.

    save_model_map(
        linear_feature_mask,
        inaccessible_mask,
        metadata,
        output_path,
        valid_mask=valid_mask,
    )

    return (
        linear_feature_mask,
        inaccessible_mask,
        metadata,
    )



# ---------------------------------------------------------
# Command-line interface
# ---------------------------------------------------------

def main() -> None:
    """Build a 2022 ABM model map from common map inputs."""

    parser = argparse.ArgumentParser(
        description=(
            "Build a model-specific map for "
            "the 2022 lost-person ABM."
        )
    )

    parser.add_argument(
        "--grid",
        type=Path,
        required=True,
        help="Common GridSpec JSON file.",
    )

    parser.add_argument(
        "--terrain",
        type=Path,
        required=True,
        help="Common terrain NPZ file.",
    )

    parser.add_argument(
        "--osm-grid",
        type=Path,
        required=True,
        help="Common OSM grid NPZ file.",
    )

    parser.add_argument(
        "--elevation-features",
        type=Path,
        required=True,
        help="2022 elevation feature NPZ file.",
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output model map NPZ file.",
    )

    args = parser.parse_args()

    if not args.grid.is_file():
        raise FileNotFoundError(
            f"Grid file not found: {args.grid}"
        )

    grid = GridSpec.load(args.grid)

    print()
    print("=" * 65)
    print("2022 ABM MODEL MAP CONSTRUCTION")
    print("=" * 65)

    print("Grid ID:", grid.grid_id)
    print("CRS:", grid.crs)
    print("Grid shape:", grid.shape)
    print("Cell size (m):", grid.cell_size_m)
    print("Total cells:", grid.cell_count)

    print()
    print("INPUT FILES")
    print("Grid:", args.grid)
    print("Terrain:", args.terrain)
    print("OSM grid:", args.osm_grid)
    print(
        "Elevation features:",
        args.elevation_features,
    )

    print()
    print("MODEL POLICY")

    print(
        "Linear OSM components:",
        len(LINEAR_OSM_MASK_NAMES),
    )

    print("Elevation features included: True")
    print("Water interiors: river and lake")
    print("Invalid terrain blocked: True")
    print("Slope restriction: False")
    print("Linear-inaccessible overlap preserved: True")

    started_at = time.perf_counter()

    linear, inaccessible, metadata = build_model_map(
        grid=grid,
        terrain_path=args.terrain,
        osm_grid_path=args.osm_grid,
        elevation_features_path=args.elevation_features,
        output_path=args.output,
    )

    elapsed = time.perf_counter() - started_at

    stats = metadata["statistics"]

    print()
    print("MODEL MAP STATISTICS")

    print(
        "Valid cells:",
        stats["valid_cell_count"],
    )

    print(
        "Invalid cells:",
        stats["invalid_cell_count"],
    )

    print(
        "Linear feature cells:",
        stats["linear_feature_cell_count"],
    )

    print(
        "Inaccessible cells:",
        stats["inaccessible_cell_count"],
    )

    print(
        "Accessible cells:",
        stats["accessible_cell_count"],
    )

    print(
        "Linear-inaccessible overlap:",
        stats["linear_inaccessible_overlap_cell_count"],
    )

    print(
        "Accessible linear feature cells:",
        stats["accessible_linear_feature_cell_count"],
    )

    print(
        "Linear coverage:",
        f"{stats['linear_feature_coverage_ratio'] * 100:.6f}%",
    )

    print(
        "Inaccessible coverage:",
        f"{stats['inaccessible_coverage_ratio'] * 100:.6f}%",
    )

    print()
    print("OUTPUT")

    print(
        "Schema version:",
        metadata["model_map_schema_version"],
    )

    print(
        "Algorithm version:",
        metadata["algorithm_version"],
    )

    output_memory_mib = (
        linear.nbytes + inaccessible.nbytes
    ) / (1024 ** 2)

    output_size_mib = (
        args.output.stat().st_size
        / (1024 ** 2)
    )

    print(
        "Output mask memory:",
        f"{output_memory_mib:.3f} MiB",
    )

    print(
        "Output file size:",
        f"{output_size_mib:.3f} MiB",
    )

    print(
        "Elapsed time:",
        f"{elapsed:.3f}s",
    )

    print("Saved:", args.output)

    print()
    print("MODEL MAP CONSTRUCTION COMPLETED")


if __name__ == "__main__":
    main()
