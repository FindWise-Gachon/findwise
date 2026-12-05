"""Elevation-based linear feature extraction for lost person models."""

import numpy as np
from scipy.ndimage import gaussian_filter
from skimage.feature import canny

import hashlib
import platform
from datetime import datetime, timezone
from pathlib import Path

import scipy
import skimage

from .grid_spec import GridSpec

import json
import os
import tempfile
import argparse
import time


# Parameters reported in the 2022 paper.
PAPER_2022_GAUSSIAN_SIGMA = 2.0
PAPER_2022_CANNY_LOW_THRESHOLD = 0.01
PAPER_2022_CANNY_HIGH_THRESHOLD = 0.3

# Python implementation choices.
PAPER_2022_CANNY_SIGMA = 1.0

ELEVATION_FEATURE_SCHEMA_VERSION = 2
ELEVATION_FEATURE_ALGORITHM_VERSION = 1


def validate_elevation(elevation, valid_mask=None):
    """Validate elevation data for feature extraction."""

    elevation = np.asarray(elevation)

    if elevation.ndim != 2:
        raise ValueError("Elevation must be a 2D array")

    if min(elevation.shape) < 3:
        raise ValueError("Elevation must be at least 3 x 3")

    if elevation.dtype.kind not in "iuf":
        raise ValueError("Elevation must contain real numeric values")

    if valid_mask is not None:
        valid_mask = np.asarray(valid_mask)

        if valid_mask.shape != elevation.shape:
            raise ValueError("Valid mask shape does not match elevation")

        if valid_mask.dtype != np.dtype(bool):
            raise ValueError("Valid mask must have boolean dtype")

        if not np.all(valid_mask):
            raise ValueError(
                "Elevation feature extraction currently requires "
                "a fully valid DEM"
            )

    if not np.all(np.isfinite(elevation)):
        raise ValueError("Elevation contains non-finite values")

    return elevation.astype(np.float64, copy=False)


def smooth_elevation(
    elevation,
    *,
    sigma=PAPER_2022_GAUSSIAN_SIGMA,
):
    """Apply Gaussian smoothing to an elevation array."""

    elevation = validate_elevation(elevation)

    if not np.isfinite(sigma) or sigma <= 0:
        raise ValueError("Gaussian sigma must be positive and finite")

    radius = int(np.ceil(2 * sigma))

    return gaussian_filter(
        elevation,
        sigma=sigma,
        radius=radius,
        mode="nearest",
    )


def calculate_gradient_magnitude(elevation):
    """Calculate gradient magnitude using central differences."""

    elevation = validate_elevation(elevation)

    padded = np.pad(
        elevation,
        pad_width=1,
        mode="edge",
    )

    gradient_x = (
        padded[1:-1, 2:] - padded[1:-1, :-2]
    ) / 2.0

    gradient_y = (
        padded[2:, 1:-1] - padded[:-2, 1:-1]
    ) / 2.0

    return np.hypot(gradient_x, gradient_y)


def normalize_gradient(gradient):
    """Normalize gradient magnitude to the range [0, 1]."""

    gradient = validate_elevation(gradient)

    if np.any(gradient < 0):
        raise ValueError("Gradient magnitude cannot be negative")

    minimum = float(np.min(gradient))
    maximum = float(np.max(gradient))

    if maximum == minimum:
        return np.zeros_like(gradient)

    return (gradient - minimum) / (maximum - minimum)


def extract_paper_2022_elevation_features(
    elevation,
    *,
    valid_mask=None,
    gaussian_sigma=PAPER_2022_GAUSSIAN_SIGMA,
    canny_sigma=PAPER_2022_CANNY_SIGMA,
    low_threshold=PAPER_2022_CANNY_LOW_THRESHOLD,
    high_threshold=PAPER_2022_CANNY_HIGH_THRESHOLD,
):
    """
    Extract elevation-based linear features for the 2022 ABM.

    This is a Python adaptation of the paper's Gaussian smoothing,
    central-difference gradient, and Canny edge detection pipeline.

    Returns
    -------
    numpy.ndarray
        Boolean feature mask with the same shape as elevation.
    """

    elevation = validate_elevation(elevation, valid_mask)

    if not np.isfinite(canny_sigma) or canny_sigma < 0:
        raise ValueError("Canny sigma must be non-negative and finite")

    if not 0 <= low_threshold < high_threshold <= 1:
        raise ValueError(
            "Thresholds must satisfy "
            "0 <= low_threshold < high_threshold <= 1"
        )

    smoothed = smooth_elevation(
        elevation,
        sigma=gaussian_sigma,
    )

    gradient = calculate_gradient_magnitude(smoothed)

    normalized = normalize_gradient(gradient)

    feature_mask = canny(
        normalized,
        sigma=canny_sigma,
        low_threshold=low_threshold,
        high_threshold=high_threshold,
        use_quantiles=False,
        mode="nearest",
    )

    return feature_mask


def validate_elevation_feature_mask(
    feature_mask: np.ndarray,
    grid: GridSpec,
    *,
    valid_mask: np.ndarray | None = None,
) -> None:
    """Validate an elevation feature mask against a common grid."""

    if not isinstance(grid, GridSpec):
        raise TypeError("grid must be a GridSpec")

    if not isinstance(feature_mask, np.ndarray):
        raise TypeError("feature_mask must be a NumPy array")

    if feature_mask.shape != grid.shape:
        raise ValueError(
            f"Feature mask shape mismatch: "
            f"expected {grid.shape}, got {feature_mask.shape}"
        )

    if feature_mask.dtype != np.dtype(bool):
        raise ValueError("feature_mask must have bool dtype")

    if valid_mask is not None:
        if not isinstance(valid_mask, np.ndarray):
            raise TypeError("valid_mask must be a NumPy array")

        if valid_mask.shape != grid.shape:
            raise ValueError("Valid mask shape mismatch")

        if valid_mask.dtype != np.dtype(bool):
            raise ValueError("valid_mask must have bool dtype")

        if np.any(feature_mask & ~valid_mask):
            raise ValueError(
                "Elevation features overlap invalid terrain cells"
            )


def calculate_elevation_feature_statistics(
    feature_mask: np.ndarray,
    valid_mask: np.ndarray,
    grid: GridSpec,
) -> dict:
    """Calculate statistics for an elevation feature mask."""

    validate_elevation_feature_mask(
        feature_mask,
        grid,
        valid_mask=valid_mask,
    )

    cell_count = grid.cell_count
    valid_cell_count = int(np.count_nonzero(valid_mask))
    feature_cell_count = int(np.count_nonzero(feature_mask))

    return {
        "cell_count": cell_count,
        "valid_cell_count": valid_cell_count,
        "invalid_cell_count": cell_count - valid_cell_count,
        "feature_cell_count": feature_cell_count,
        "non_feature_cell_count": cell_count - feature_cell_count,
        "coverage_ratio": feature_cell_count / cell_count,
        "valid_coverage_ratio": (
            feature_cell_count / valid_cell_count
            if valid_cell_count > 0
            else 0.0
        ),
    }


def calculate_terrain_sha256(
    terrain_path: str | Path,
) -> str:
    """Calculate the SHA-256 hash of a terrain input file."""

    terrain_path = Path(terrain_path)

    if not terrain_path.is_file():
        raise FileNotFoundError(
            f"Terrain file not found: {terrain_path}"
        )

    digest = hashlib.sha256()

    with terrain_path.open("rb") as file:
        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)

    return digest.hexdigest()


def build_elevation_feature_metadata(
    grid: GridSpec,
    feature_mask: np.ndarray,
    valid_mask: np.ndarray,
    *,
    terrain_path: str | Path,
    sigma: float = 2.0,
    canny_sigma: float = 1.0,
    low_threshold: float = 0.01,
    high_threshold: float = 0.3,
) -> dict:
    """Build metadata for the 2022 elevation feature mask."""

    if not isinstance(grid, GridSpec):
        raise TypeError("grid must be a GridSpec")

    for name, value in (
        ("sigma", sigma),
        ("canny_sigma", canny_sigma),
        ("low_threshold", low_threshold),
        ("high_threshold", high_threshold),
    ):
        if (
            isinstance(value, (bool, np.bool_))
            or not isinstance(
                value,
                (int, float, np.integer, np.floating),
            )
            or not np.isfinite(value)
        ):
            raise ValueError(f"Invalid parameter: {name}")

    if sigma <= 0:
        raise ValueError("sigma must be positive")

    if canny_sigma < 0:
        raise ValueError("canny_sigma must be non-negative")

    if not 0 <= low_threshold < high_threshold <= 1:
        raise ValueError("Invalid Canny thresholds")

    terrain_path = Path(terrain_path)

    statistics = calculate_elevation_feature_statistics(
        feature_mask,
        valid_mask,
        grid,
    )

    terrain_sha256 = calculate_terrain_sha256(
        terrain_path
    )

    return {
        "elevation_feature_schema_version":
            ELEVATION_FEATURE_SCHEMA_VERSION,

        "algorithm_version":
            ELEVATION_FEATURE_ALGORITHM_VERSION,

        "grid": grid.to_dict(),

        "coordinate_reference_system": grid.crs,

        "source": {
            "type": "common_terrain_npz",
            "filename": terrain_path.name,
            "sha256": terrain_sha256,
        },

        "algorithm": {
            "name": "elevation_features_2022",
            "reference_year": 2022,
            "processing_order": [
                "gaussian_smoothing",
                "central_difference_gradient",
                "gradient_normalization",
                "canny_edge_detection",
            ],
            "output_dtype": "bool",
            "array_order": "row,column",
            "terrain_validity_applied": True,
            "accessibility_applied": False,
            "false_cell_meaning":
                "elevation feature not detected in raster cell",
        },

        "parameters": {
            "sigma": float(sigma),
            "sigma_unit": "cells",
            "sigma_m": float(
                sigma * grid.cell_size_m
            ),
            "canny_sigma": float(canny_sigma),
            "canny_sigma_unit": "cells",
            "canny_sigma_m": float(
                canny_sigma * grid.cell_size_m
            ),
            "low_threshold": float(low_threshold),
            "high_threshold": float(high_threshold),
        },

        "statistics": statistics,

        "software": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "scikit_image": skimage.__version__,
        },

        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }


def validate_elevation_feature_metadata(
    metadata: dict,
    feature_mask: np.ndarray,
    *,
    expected_grid: GridSpec | None = None,
    valid_mask: np.ndarray | None = None,
) -> GridSpec:
    """Validate stored elevation feature metadata and mask."""

    if not isinstance(metadata, dict):
        raise TypeError("metadata must be a dictionary")

    for key, expected_version in (
        (
            "elevation_feature_schema_version",
            ELEVATION_FEATURE_SCHEMA_VERSION,
        ),
        (
            "algorithm_version",
            ELEVATION_FEATURE_ALGORITHM_VERSION,
        ),
    ):
        version = metadata.get(key)

        if type(version) is not int or version != expected_version:
            raise ValueError(f"Unsupported version: {key}")

    grid_data = metadata.get("grid")

    if not isinstance(grid_data, dict):
        raise ValueError("Missing or invalid grid metadata")

    grid = GridSpec.from_dict(grid_data)

    if metadata.get("coordinate_reference_system") != grid.crs:
        raise ValueError("Coordinate reference system mismatch")

    if expected_grid is not None:
        if not isinstance(expected_grid, GridSpec):
            raise TypeError("expected_grid must be a GridSpec")

        if grid != expected_grid:
            raise ValueError("Elevation feature grid mismatch")

    validate_elevation_feature_mask(
        feature_mask,
        grid,
        valid_mask=valid_mask,
    )

    source = metadata.get("source")

    if not isinstance(source, dict):
        raise ValueError("Missing source metadata")

    if source.get("type") != "common_terrain_npz":
        raise ValueError("Invalid terrain source type")

    filename = source.get("filename")

    if not isinstance(filename, str) or not filename:
        raise ValueError("Invalid terrain source filename")

    sha256 = source.get("sha256")

    if (
        not isinstance(sha256, str)
        or len(sha256) != 64
        or any(c not in "0123456789abcdef" for c in sha256)
    ):
        raise ValueError("Invalid terrain SHA-256")

    algorithm = metadata.get("algorithm")

    if not isinstance(algorithm, dict):
        raise ValueError("Missing algorithm metadata")

    if algorithm.get("name") != "elevation_features_2022":
        raise ValueError("Invalid elevation feature algorithm")

    if algorithm.get("output_dtype") != "bool":
        raise ValueError("Invalid algorithm output dtype")

    if algorithm.get("array_order") != "row,column":
        raise ValueError("Invalid array order")

    if algorithm.get("terrain_validity_applied") is not True:
        raise ValueError("Terrain validity must be applied")

    if algorithm.get("accessibility_applied") is not False:
        raise ValueError("Accessibility must not be applied")

    parameters = metadata.get("parameters")

    if not isinstance(parameters, dict):
        raise ValueError("Missing algorithm parameters")

    for key in (
        "sigma",
        "sigma_m",
        "canny_sigma",
        "canny_sigma_m",
        "low_threshold",
        "high_threshold",
    ):
        value = parameters.get(key)

        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not np.isfinite(value)
        ):
            raise ValueError(f"Invalid parameter: {key}")

    sigma = parameters["sigma"]
    sigma_m = parameters["sigma_m"]

    canny_sigma = parameters["canny_sigma"]
    canny_sigma_m = parameters["canny_sigma_m"]

    low = parameters["low_threshold"]
    high = parameters["high_threshold"]

    if sigma <= 0:
        raise ValueError("sigma must be positive")

    if canny_sigma < 0:
        raise ValueError(
            "canny_sigma must be non-negative"
        )

    if parameters.get("sigma_unit") != "cells":
        raise ValueError("Invalid sigma unit")

    if parameters.get("canny_sigma_unit") != "cells":
        raise ValueError("Invalid Canny sigma unit")

    if not np.isclose(
        sigma_m,
        sigma * grid.cell_size_m,
        rtol=1e-9,
        atol=1e-9,
    ):
        raise ValueError("Inconsistent sigma_m")

    if not np.isclose(
        canny_sigma_m,
        canny_sigma * grid.cell_size_m,
        rtol=1e-9,
        atol=1e-9,
    ):
        raise ValueError("Inconsistent canny_sigma_m")

    if not 0 <= low < high <= 1:
        raise ValueError("Invalid Canny thresholds")

    statistics = metadata.get("statistics")

    if not isinstance(statistics, dict):
        raise ValueError("Missing feature statistics")

    cell_count = grid.cell_count
    feature_count = int(np.count_nonzero(feature_mask))

    valid_count = statistics.get("valid_cell_count")

    if (
        type(valid_count) is not int
        or not feature_count <= valid_count <= cell_count
    ):
        raise ValueError("Invalid valid cell count")

    expected_statistics = {
        "cell_count": cell_count,
        "valid_cell_count": valid_count,
        "invalid_cell_count": cell_count - valid_count,
        "feature_cell_count": feature_count,
        "non_feature_cell_count": cell_count - feature_count,
        "coverage_ratio": feature_count / cell_count,
        "valid_coverage_ratio": (
            feature_count / valid_count
            if valid_count > 0
            else 0.0
        ),
    }

    if valid_mask is not None:
        expected_statistics = (
            calculate_elevation_feature_statistics(
                feature_mask,
                valid_mask,
                grid,
            )
        )

    for key, expected_value in expected_statistics.items():
        actual_value = statistics.get(key)

        if type(expected_value) is int:
            if (
                type(actual_value) is not int
                or actual_value != expected_value
            ):
                raise ValueError(
                    f"Inconsistent statistic: {key}"
                )

        else:
            if (
                isinstance(actual_value, bool)
                or not isinstance(actual_value, (int, float))
                or not np.isfinite(actual_value)
                or not np.isclose(
                    actual_value,
                    expected_value,
                    rtol=1e-9,
                    atol=1e-12,
                )
            ):
                raise ValueError(
                    f"Inconsistent statistic: {key}"
                )

    return grid


def save_elevation_features(
    feature_mask: np.ndarray,
    metadata: dict,
    output_path: str | Path,
    *,
    valid_mask: np.ndarray | None = None,
) -> Path:
    """Save an elevation feature mask and metadata safely."""

    output_path = Path(output_path)

    if output_path.suffix.lower() != ".npz":
        raise ValueError("Output file must have .npz extension")

    if output_path.exists():
        raise FileExistsError(
            f"Output file already exists: {output_path}"
        )

    validate_elevation_feature_metadata(
        metadata,
        feature_mask,
        valid_mask=valid_mask,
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
            prefix=".elevation-features-",
            dir=output_path.parent,
            delete=False,
        ) as temp_file:

            temp_path = Path(temp_file.name)

            np.savez_compressed(
                temp_file,
                elevation_feature_mask=feature_mask,
                metadata=np.array(metadata_json),
            )

            temp_file.flush()
            os.fsync(temp_file.fileno())

        os.link(temp_path, output_path)

    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

    return output_path


def load_elevation_features(
    input_path: str | Path,
    *,
    expected_grid: GridSpec | None = None,
    valid_mask: np.ndarray | None = None,
    terrain_path: str | Path | None = None,
) -> tuple[np.ndarray, dict]:
    """Load and validate stored elevation features."""

    input_path = Path(input_path)

    if input_path.suffix.lower() != ".npz":
        raise ValueError("Input file must have .npz extension")

    if not input_path.is_file():
        raise FileNotFoundError(
            f"Elevation feature file not found: {input_path}"
        )

    expected_keys = {
        "elevation_feature_mask",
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
                "Invalid elevation feature NPZ keys"
            )

        feature_mask = data["elevation_feature_mask"]
        metadata_array = data["metadata"]

        if (
            metadata_array.shape != ()
            or metadata_array.dtype.kind != "U"
        ):
            raise ValueError(
                "Metadata must be a scalar Unicode array"
            )

        metadata = json.loads(
            metadata_array.item()
        )

    validate_elevation_feature_metadata(
        metadata,
        feature_mask,
        expected_grid=expected_grid,
        valid_mask=valid_mask,
    )

    if terrain_path is not None:
        actual_sha256 = calculate_terrain_sha256(
            terrain_path
        )

        expected_sha256 = metadata["source"]["sha256"]

        if actual_sha256 != expected_sha256:
            raise ValueError("Terrain source SHA-256 mismatch")

    return feature_mask, metadata


def load_elevation_feature_terrain(
    terrain_path: str | Path,
    grid: GridSpec,
) -> tuple[np.ndarray, np.ndarray]:
    """Load elevation and validity data from common terrain."""

    if not isinstance(grid, GridSpec):
        raise TypeError("grid must be a GridSpec")

    terrain_path = Path(terrain_path)

    if terrain_path.suffix.lower() != ".npz":
        raise ValueError("Terrain file must have .npz extension")

    if not terrain_path.is_file():
        raise FileNotFoundError(
            f"Terrain file not found: {terrain_path}"
        )

    required_keys = {
        "elevation_m",
        "slope_deg",
        "valid",
        "metadata",
    }

    with np.load(
        terrain_path,
        allow_pickle=False,
    ) as data:

        if (
            set(data.files) != required_keys
            or len(data.files) != len(required_keys)
        ):
            raise ValueError("Invalid common terrain NPZ keys")

        elevation = data["elevation_m"]
        valid_mask = data["valid"]
        metadata_array = data["metadata"]

        if (
            metadata_array.shape != ()
            or metadata_array.dtype.kind != "U"
        ):
            raise ValueError(
                "Terrain metadata must be a scalar Unicode array"
            )

        metadata = json.loads(metadata_array.item())

    if not isinstance(metadata, dict):
        raise ValueError("Invalid terrain metadata")

    grid_data = metadata.get("grid")

    if not isinstance(grid_data, dict):
        raise ValueError("Missing terrain grid metadata")

    terrain_grid = GridSpec.from_dict(grid_data)

    if terrain_grid != grid:
        raise ValueError("Terrain grid mismatch")

    if elevation.shape != grid.shape:
        raise ValueError("Elevation shape mismatch")

    if elevation.dtype.kind != "f":
        raise ValueError("Elevation must have floating-point dtype")

    if valid_mask.shape != grid.shape:
        raise ValueError("Terrain validity shape mismatch")

    if valid_mask.dtype != np.dtype(bool):
        raise ValueError("Terrain validity must have bool dtype")

    if not np.any(valid_mask):
        raise ValueError("Terrain contains no valid cells")

    if not np.all(np.isfinite(elevation[valid_mask])):
        raise ValueError(
            "Valid elevation cells must contain finite values"
        )

    return elevation, valid_mask


def build_elevation_features(
    *,
    grid: GridSpec,
    terrain_path: str | Path,
    output_path: str | Path,
) -> tuple[np.ndarray, dict]:
    """Build and save elevation features for the 2022 ABM."""

    if not isinstance(grid, GridSpec):
        raise TypeError("grid must be a GridSpec")

    terrain_path = Path(terrain_path)
    output_path = Path(output_path)

    if output_path.suffix.lower() != ".npz":
        raise ValueError(
            "Output file must have .npz extension"
        )

    if output_path.exists():
        raise FileExistsError(
            f"Output file already exists: {output_path}"
        )

    # 1. Record the terrain source hash.
    source_hash = calculate_terrain_sha256(terrain_path)

    # 2. Load common terrain data.
    elevation, valid_mask = load_elevation_feature_terrain(
        terrain_path,
        grid,
    )

    # 3. Extract elevation features.
    feature_mask = extract_paper_2022_elevation_features(
        elevation,
        valid_mask=valid_mask,
        gaussian_sigma=2.0,
        canny_sigma=1.0,
        low_threshold=0.01,
        high_threshold=0.3,
    )

    # 4. Validate the generated mask.
    validate_elevation_feature_mask(
        feature_mask,
        grid,
        valid_mask=valid_mask,
    )

    # 5. Build metadata.
    metadata = build_elevation_feature_metadata(
        grid,
        feature_mask,
        valid_mask,
        terrain_path=terrain_path,
        sigma=2.0,
        canny_sigma=1.0,
        low_threshold=0.01,
        high_threshold=0.3,
    )

    # 6. Check that the terrain source has not changed.
    if (
        metadata["source"]["sha256"] != source_hash
        or calculate_terrain_sha256(terrain_path) != source_hash
    ):
        raise ValueError(
            "Terrain source changed during feature extraction"
        )

    # 7. Save the generated mask and metadata.
    save_elevation_features(
        feature_mask,
        metadata,
        output_path,
        valid_mask=valid_mask,
    )

    return feature_mask, metadata


def main() -> None:
    """Command-line interface for 2022 elevation features."""

    parser = argparse.ArgumentParser(
        description=(
            "Extract elevation features for the 2022 ABM "
            "from common terrain data."
        )
    )

    parser.add_argument(
        "--grid",
        type=Path,
        required=True,
        help="Path to the GridSpec JSON file.",
    )

    parser.add_argument(
        "--terrain",
        type=Path,
        required=True,
        help="Path to the common terrain NPZ file.",
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Path to the output elevation feature NPZ file.",
    )

    args = parser.parse_args()

    if not args.grid.is_file():
        raise FileNotFoundError(
            f"Grid file not found: {args.grid}"
        )

    if not args.terrain.is_file():
        raise FileNotFoundError(
            f"Terrain file not found: {args.terrain}"
        )

    grid = GridSpec.load(args.grid)

    print("=" * 65)
    print("2022 ELEVATION FEATURE EXTRACTION")
    print("=" * 65)

    print("Grid file:", args.grid)
    print("Terrain file:", args.terrain)
    print("Output file:", args.output)

    print()
    print("GRID")
    print("  Grid ID:", grid.grid_id)
    print("  CRS:", grid.crs)
    print("  Shape:", grid.shape)
    print("  Cell size (m):", grid.cell_size_m)
    print(f"  Total cells: {grid.cell_count:,}")

    print()
    print("ALGORITHM")
    print("  Gaussian sigma: 2.0")
    print("  Canny sigma: 1.0")
    print("  Low threshold: 0.01")
    print("  High threshold: 0.3")

    start = time.perf_counter()

    feature_mask, metadata = build_elevation_features(
        grid=grid,
        terrain_path=args.terrain,
        output_path=args.output,
    )

    elapsed = time.perf_counter() - start

    feature_count = int(np.count_nonzero(feature_mask))
    coverage = feature_count / grid.cell_count * 100
    size_mib = args.output.stat().st_size / (1024 ** 2)

    print()
    print("RESULT")
    print("  Mask shape:", feature_mask.shape)
    print("  Mask dtype:", feature_mask.dtype)
    print(f"  Feature cells: {feature_count:,}")
    print(f"  Grid coverage: {coverage:.6f}%")
    print(f"  Output size: {size_mib:.3f} MiB")
    print(f"  Total processing time: {elapsed:.3f}s")

    print()
    print("Saved:", args.output)
    print("ELEVATION FEATURE EXTRACTION COMPLETED")


if __name__ == "__main__":
    main()
