"""Versioned sparse storage for ABM endpoint probability maps."""

from collections.abc import Mapping
from dataclasses import dataclass
from numbers import Integral, Real
import math

import numpy as np

from app.map_module.grid_spec import GridSpec

from .probability_map import ProbabilityMap
from .time_policy import (
    TimePolicy,
    PAPER_CELL_SIZE_M,
    PAPER_STEPS_PER_HOUR,
)


# 1. Storage schema constants

SCHEMA_VERSION = 1

STORAGE_FORMAT = "sparse_counts"

PROBABILITY_KIND = "endpoint_occupancy"

CELL_INDEX_ORDER = "row-major"

NPZ_KEYS = frozenset({
    "frame_offsets",
    "cell_indices",
    "counts",
    "requested_hours",
    "target_steps",
    "elapsed_seconds",
    "metadata",
})

INT64_MAX = np.iinfo(np.int64).max

TIME_ATOL = 1e-8

PROBABILITY_ATOL = 1e-12


# 2. Sparse probability map representation

@dataclass(frozen=True)
class SparseProbabilityMap:
    """Store endpoint counts without dense probability arrays.

    Each frame occupies the half-open interval:

        frame_offsets[i]:frame_offsets[i + 1]

    Cell indices follow row-major ordering:

        cell_index = row * columns + column

    Probabilities are reconstructed from counts / num_agents.
    """

    grid_spec: GridSpec

    ipp: tuple[int, int]

    num_agents: int

    requested_hours: np.ndarray

    target_steps: np.ndarray

    elapsed_seconds: np.ndarray

    frame_offsets: np.ndarray

    cell_indices: np.ndarray

    counts: np.ndarray

    metadata: Mapping[str, object]

    @property
    def num_frames(self) -> int:
        """Return the number of stored time frames."""

        return len(self.requested_hours)

    @property
    def num_entries(self) -> int:
        """Return the total number of sparse entries."""

        return len(self.cell_indices)

    @property
    def grid_shape(self) -> tuple[int, int]:
        """Return the original spatial grid shape."""

        return self.grid_spec.shape


# 3. Common scalar validation

def _validate_integer(
    value,
    name: str,
    *,
    minimum: int = 0,
    maximum: int = INT64_MAX,
) -> int:
    """Validate an integer representable in the storage schema."""

    if (
        isinstance(value, (bool, np.bool_))
        or not isinstance(value, Integral)
    ):
        raise TypeError(
            f"{name} must be an integer"
        )

    value = int(value)

    if value < minimum or value > maximum:
        raise ValueError(
            f"{name} must be between "
            f"{minimum} and {maximum}"
        )

    return value


def _validate_nonnegative_real(
    value,
    name: str,
) -> float:
    """Validate a finite, nonnegative real number."""

    if (
        isinstance(value, (bool, np.bool_))
        or not isinstance(value, Real)
    ):
        raise TypeError(
            f"{name} must be a real number"
        )

    try:
        value = float(value)

    except OverflowError as exc:
        raise ValueError(
            f"{name} must be finite"
        ) from exc

    if not math.isfinite(value):
        raise ValueError(
            f"{name} must be finite"
        )

    if value < 0:
        raise ValueError(
            f"{name} must be nonnegative"
        )

    return value


# 4. Spatial validation

def _validate_grid(
    grid_spec,
) -> GridSpec:
    """Validate the grid used by the probability map."""

    if not isinstance(grid_spec, GridSpec):
        raise TypeError(
            "grid_spec must be a GridSpec instance"
        )

    rows = _validate_integer(
        grid_spec.rows,
        "grid rows",
        minimum=1,
    )

    columns = _validate_integer(
        grid_spec.columns,
        "grid columns",
        minimum=1,
    )

    if rows * columns > INT64_MAX:
        raise ValueError(
            "Grid cell count exceeds int64 capacity"
        )

    return grid_spec


def _validate_ipp(
    ipp,
    grid_spec: GridSpec,
) -> tuple[int, int]:
    """Validate IPP in ABM (x, y) coordinate order."""

    if not isinstance(ipp, tuple):
        raise TypeError(
            "ipp must be a tuple"
        )

    if len(ipp) != 2:
        raise ValueError(
            "ipp must contain two coordinates"
        )

    x = _validate_integer(
        ipp[0],
        "ipp x",
        maximum=grid_spec.columns - 1,
    )

    y = _validate_integer(
        ipp[1],
        "ipp y",
        maximum=grid_spec.rows - 1,
    )

    return x, y


# 5. Temporal validation

def _validate_time_information(
    requested_hours,
    target_steps,
    elapsed_seconds,
    grid_spec: GridSpec,
) -> None:
    """Validate snapshot times against the 2022 ABM time policy."""

    time_fields = (
        ("requested_hours", requested_hours),
        ("target_steps", target_steps),
        ("elapsed_seconds", elapsed_seconds),
    )

    for name, values in time_fields:

        if not isinstance(values, tuple):
            raise TypeError(
                f"{name} must be a tuple"
            )

    num_frames = len(requested_hours)

    if num_frames == 0:
        raise ValueError(
            "At least one time frame is required"
        )

    if (
        len(target_steps) != num_frames
        or len(elapsed_seconds) != num_frames
    ):
        raise ValueError(
            "Inconsistent time information lengths"
        )

    policy = TimePolicy(
        cell_size_m=grid_spec.cell_size_m,
        steps_per_hour=(
            PAPER_STEPS_PER_HOUR
            * (
                PAPER_CELL_SIZE_M
                / grid_spec.cell_size_m
            )
        ),
    )

    previous_hour = None
    previous_step = None
    previous_second = None

    for i in range(num_frames):

        hour = _validate_nonnegative_real(
            requested_hours[i],
            f"requested_hours[{i}]",
        )

        step = _validate_integer(
            target_steps[i],
            f"target_steps[{i}]",
        )

        second = _validate_nonnegative_real(
            elapsed_seconds[i],
            f"elapsed_seconds[{i}]",
        )

        if previous_hour is not None:

            if hour <= previous_hour:
                raise ValueError(
                    "Requested hours must be "
                    "strictly increasing"
                )

            if step < previous_step:
                raise ValueError(
                    "Target steps must be nondecreasing"
                )

            if second < previous_second:
                raise ValueError(
                    "Elapsed seconds must be nondecreasing"
                )

        try:
            expected_step = policy.steps_for_hours(
                hour
            )

            expected_second = policy.elapsed_seconds(
                expected_step
            )

        except OverflowError as exc:
            raise ValueError(
                f"Invalid time budget at frame {i}"
            ) from exc

        if step != expected_step:
            raise ValueError(
                f"Target step mismatch at frame {i}"
            )

        if not math.isclose(
            second,
            expected_second,
            rel_tol=0.0,
            abs_tol=TIME_ATOL,
        ):
            raise ValueError(
                f"Elapsed time mismatch at frame {i}"
            )

        previous_hour = hour
        previous_step = step
        previous_second = second


# 6. Dense probability map validation

def validate_probability_map(
    probability_map: ProbabilityMap,
) -> None:
    """Validate a dense endpoint probability map before storage.

    This function does not modify the input map.

    It validates spatial structure, temporal consistency,
    count conservation, and exact count/probability agreement.

    Terrain accessibility and source provenance require
    separate validation against the original input data.
    """

    if not isinstance(
        probability_map,
        ProbabilityMap,
    ):
        raise TypeError(
            "Expected a ProbabilityMap instance"
        )

    grid_spec = _validate_grid(
        probability_map.grid_spec
    )

    ipp_x, ipp_y = _validate_ipp(
        probability_map.ipp,
        grid_spec,
    )

    num_agents = _validate_integer(
        probability_map.num_agents,
        "num_agents",
        minimum=1,
    )

    _validate_time_information(
        probability_map.requested_hours,
        probability_map.target_steps,
        probability_map.elapsed_seconds,
        grid_spec,
    )

    num_frames = len(
        probability_map.requested_hours
    )

    expected_shape = (
        num_frames,
        grid_spec.rows,
        grid_spec.columns,
    )

    counts = probability_map.counts

    probabilities = probability_map.probabilities

    if not isinstance(counts, np.ndarray):
        raise TypeError(
            "counts must be a NumPy array"
        )

    if not isinstance(probabilities, np.ndarray):
        raise TypeError(
            "probabilities must be a NumPy array"
        )

    if counts.dtype != np.dtype(np.int64):
        raise TypeError(
            "counts must have int64 dtype"
        )

    if probabilities.dtype != np.dtype(np.float64):
        raise TypeError(
            "probabilities must have float64 dtype"
        )

    if counts.shape != expected_shape:
        raise ValueError(
            "Invalid counts shape"
        )

    if probabilities.shape != expected_shape:
        raise ValueError(
            "Invalid probabilities shape"
        )

    # Validate one frame at a time to avoid constructing
    # an additional full temporal probability array.

    for i in range(num_frames):

        count_frame = counts[i]

        probability_frame = probabilities[i]

        if np.any(count_frame < 0):
            raise ValueError(
                f"Negative counts at frame {i}"
            )

        if np.any(count_frame > num_agents):
            raise ValueError(
                f"Count exceeds num_agents at frame {i}"
            )

        # Python integers prevent int64 overflow
        # when validating malformed count arrays.

        count_sum = sum(
            int(value)
            for value in count_frame[count_frame != 0]
        )

        if count_sum != num_agents:
            raise ValueError(
                f"Count sum mismatch at frame {i}"
            )

        if not np.isfinite(probability_frame).all():
            raise ValueError(
                f"Non-finite probabilities at frame {i}"
            )

        if (
            np.any(probability_frame < 0)
            or np.any(probability_frame > 1)
        ):
            raise ValueError(
                f"Invalid probability range at frame {i}"
            )

        expected_probability = (
            count_frame.astype(np.float64)
            / num_agents
        )

        if not np.array_equal(
            probability_frame,
            expected_probability,
        ):
            raise ValueError(
                f"Count/probability mismatch at frame {i}"
            )

        if not math.isclose(
            float(probability_frame.sum()),
            1.0,
            rel_tol=0.0,
            abs_tol=PROBABILITY_ATOL,
        ):
            raise ValueError(
                f"Probability sum mismatch at frame {i}"
            )

        if probability_map.target_steps[i] == 0:

            if (
                int(count_frame[ipp_y, ipp_x])
                != num_agents
            ):
                raise ValueError(
                    "Zero-step frame must place "
                    "all agents at IPP"
                )


# 7. Sparse count encoding

def encode_sparse_counts(
    probability_map: ProbabilityMap,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Convert validated dense counts to row-major sparse counts."""

    validate_probability_map(probability_map)

    offsets = [0]
    index_parts = []
    count_parts = []

    for count_frame in probability_map.counts:

        flat_counts = count_frame.ravel(order="C")

        indices = np.flatnonzero(
            flat_counts
        ).astype(np.int64)

        values = flat_counts[indices].astype(
            np.int64,
            copy=True,
        )

        index_parts.append(indices)
        count_parts.append(values)

        offsets.append(
            offsets[-1] + len(indices)
        )

    frame_offsets = np.asarray(
        offsets,
        dtype=np.int64,
    )

    cell_indices = np.concatenate(index_parts)

    counts = np.concatenate(count_parts)

    for array in (
        frame_offsets,
        cell_indices,
        counts,
    ):
        array.setflags(write=False)

    return frame_offsets, cell_indices, counts


# 8. Metadata validation helpers

def _validate_text(value, name: str) -> str:
    """Validate a nonempty text field."""

    if not isinstance(value, str):
        raise TypeError(
            f"{name} must be a string"
        )

    if not value.strip():
        raise ValueError(
            f"{name} must not be empty"
        )

    return value


def _validate_hex_digest(
    value,
    name: str,
    length: int,
) -> str:
    """Validate a hexadecimal identifier."""

    value = _validate_text(value, name).lower()

    if (
        len(value) != length
        or any(
            char not in "0123456789abcdef"
            for char in value
        )
    ):
        raise ValueError(
            f"Invalid {name}"
        )

    return value


def _validate_source_files(
    source_files,
) -> list[dict]:
    """Validate portable source paths and hash descriptions."""

    from pathlib import PurePosixPath, PureWindowsPath

    if not isinstance(source_files, (list, tuple)):
        raise TypeError(
            "source_files must be a list or tuple"
        )

    if not source_files:
        raise ValueError(
            "At least one source file is required"
        )

    validated = []
    seen = set()

    required_keys = {
        "path",
        "sha256",
        "hash_mode",
    }

    for entry in source_files:

        if not isinstance(entry, Mapping):
            raise TypeError(
                "Source entry must be a mapping"
            )

        if set(entry) != required_keys:
            raise ValueError(
                "Invalid source entry keys"
            )

        path = _validate_text(
            entry["path"],
            "source path",
        )

        posix_path = PurePosixPath(path)
        windows_path = PureWindowsPath(path)

        if (
            posix_path.is_absolute()
            or windows_path.drive
            or windows_path.root
            or "\\" in path
            or "\x00" in path
            or ":" in path
            or any(
                part in ("", ".", "..")
                for part in path.split("/")
            )
        ):
            raise ValueError(
                f"Source path must be a canonical "
                f"relative POSIX path: {path}"
            )

        if path in seen:
            raise ValueError(
                f"Duplicate source path: {path}"
            )

        digest = _validate_hex_digest(
            entry["sha256"],
            "source SHA-256",
            64,
        )

        hash_mode = entry["hash_mode"]

        if hash_mode not in (
            "raw_bytes",
            "lf_normalized",
        ):
            raise ValueError(
                f"Unsupported hash mode: {hash_mode}"
            )

        seen.add(path)

        validated.append({
            "path": path,
            "sha256": digest,
            "hash_mode": hash_mode,
        })

    return validated


# 9. Probability metadata construction

def build_probability_metadata(
    probability_map: ProbabilityMap,
    *,
    case_id: str,
    run_id: str,
    model_version: str,
    master_seed: int,
    pmf: Mapping[str, float],
    source_commit: str,
    source_files,
) -> dict:
    """Build portable metadata for a validated probability map.

    Source descriptions are validated structurally.
    Their actual contents and historical provenance must
    be verified separately.
    """

    import json

    from .simulation_runner import _prepare_pmf

    if not isinstance(
        probability_map,
        ProbabilityMap,
    ):
        raise TypeError(
            "Expected a ProbabilityMap instance"
        )

    grid = _validate_grid(
        probability_map.grid_spec
    )

    ipp = _validate_ipp(
        probability_map.ipp,
        grid,
    )

    num_agents = _validate_integer(
        probability_map.num_agents,
        "num_agents",
        minimum=1,
    )

    case_id = _validate_text(
        case_id,
        "case_id",
    )

    run_id = _validate_text(
        run_id,
        "run_id",
    )

    model_version = _validate_text(
        model_version,
        "model_version",
    )

    master_seed = _validate_integer(
        master_seed,
        "master_seed",
        maximum=2**64 - 1,
    )

    source_commit = _validate_hex_digest(
        source_commit,
        "source_commit",
        40,
    )

    prepared_pmf = _prepare_pmf(pmf)

    validated_sources = _validate_source_files(
        source_files
    )

    policy = TimePolicy(
        cell_size_m=grid.cell_size_m,
        steps_per_hour=(
            PAPER_STEPS_PER_HOUR
            * (
                PAPER_CELL_SIZE_M
                / grid.cell_size_m
            )
        ),
    )

    metadata = {
        "schema_version": SCHEMA_VERSION,

        "storage_format": STORAGE_FORMAT,

        "probability_kind": PROBABILITY_KIND,

        "cell_index_order": CELL_INDEX_ORDER,

        "model_version": model_version,

        "case_id": case_id,

        "run_id": run_id,

        "grid": grid.to_dict(),

        "ipp": {
            "x": ipp[0],
            "y": ipp[1],
        },

        "num_agents": num_agents,

        "master_seed": master_seed,

        "pmf": {
            key: float(value)
            for key, value in prepared_pmf.items()
        },

        "time_policy": {
            "policy_id": "abm-2022-physical-time-v1",

            "cell_size_m": float(
                grid.cell_size_m
            ),

            "steps_per_hour": float(
                policy.steps_per_hour
            ),

            "seconds_per_step": float(
                policy.seconds_per_step
            ),
        },

        "source_commit": source_commit,

        "source_files": validated_sources,
    }

    # Reject non-JSON values and non-finite numbers.

    json.dumps(
        metadata,
        ensure_ascii=False,
        allow_nan=False,
    )

    return metadata


# 10. Prepare sparse storage representation

def prepare_sparse_probability_map(
    probability_map: ProbabilityMap,
    *,
    case_id: str,
    run_id: str,
    model_version: str,
    master_seed: int,
    pmf: Mapping[str, float],
    source_commit: str,
    source_files,
) -> SparseProbabilityMap:
    """Prepare a sparse probability map without writing files."""

    frame_offsets, cell_indices, counts = (
        encode_sparse_counts(probability_map)
    )

    metadata = build_probability_metadata(
        probability_map,
        case_id=case_id,
        run_id=run_id,
        model_version=model_version,
        master_seed=master_seed,
        pmf=pmf,
        source_commit=source_commit,
        source_files=source_files,
    )

    requested_hours = np.array(
        probability_map.requested_hours,
        dtype=np.float64,
    )

    target_steps = np.array(
        probability_map.target_steps,
        dtype=np.int64,
    )

    elapsed_seconds = np.array(
        probability_map.elapsed_seconds,
        dtype=np.float64,
    )

    for array in (
        requested_hours,
        target_steps,
        elapsed_seconds,
    ):
        array.setflags(write=False)

    sparse = SparseProbabilityMap(
        grid_spec=probability_map.grid_spec,

        ipp=tuple(
            int(value)
            for value in probability_map.ipp
        ),

        num_agents=int(
            probability_map.num_agents
        ),

        requested_hours=requested_hours,

        target_steps=target_steps,

        elapsed_seconds=elapsed_seconds,

        frame_offsets=frame_offsets,

        cell_indices=cell_indices,

        counts=counts,

        metadata=metadata,
    )
    validate_sparse_probability_map(sparse)
    return sparse


# 11. Safe NPZ storage

def save_probability_map(
    output_path,
    probability_map: ProbabilityMap,
    *,
    case_id: str,
    run_id: str,
    model_version: str,
    master_seed: int,
    pmf: Mapping[str, float],
    source_commit: str,
    source_files,
) -> SparseProbabilityMap:
    """Validate and save a sparse probability map.

    Existing output files are never overwritten.
    A temporary file is written before publication.
    """

    import json
    import os
    import tempfile

    from pathlib import Path

    output_path = Path(output_path)

    if output_path.suffix != ".npz":
        raise ValueError(
            "Output path must end with .npz"
        )

    if output_path.exists() or output_path.is_symlink():
        raise FileExistsError(output_path)

    sparse = prepare_sparse_probability_map(
        probability_map,
        case_id=case_id,
        run_id=run_id,
        model_version=model_version,
        master_seed=master_seed,
        pmf=pmf,
        source_commit=source_commit,
        source_files=source_files,
    )

    metadata_json = json.dumps(
        sparse.metadata,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = None

    try:

        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f".{output_path.stem}-",
            suffix=".tmp",
            dir=output_path.parent,
            delete=False,
        ) as file:

            temporary_path = Path(file.name)

            np.savez_compressed(
                file,

                frame_offsets=sparse.frame_offsets,

                cell_indices=sparse.cell_indices,

                counts=sparse.counts,

                requested_hours=sparse.requested_hours,

                target_steps=sparse.target_steps,

                elapsed_seconds=sparse.elapsed_seconds,

                metadata=np.asarray(metadata_json),
            )

            file.flush()

            os.fsync(file.fileno())

        # Publish without overwriting an existing destination.
        # The temporary file is on the same filesystem.

        os.link(
            temporary_path,
            output_path,
        )

    finally:

        if temporary_path is not None:
            temporary_path.unlink(
                missing_ok=True
            )

    return sparse


# 12. Stored metadata validation

def validate_probability_metadata(
    metadata,
) -> GridSpec:
    """Validate stored metadata and restore its grid."""

    from .simulation_runner import _prepare_pmf

    if not isinstance(metadata, Mapping):
        raise TypeError(
            "Metadata must be a mapping"
        )

    required_keys = {
        "schema_version",
        "storage_format",
        "probability_kind",
        "cell_index_order",
        "model_version",
        "case_id",
        "run_id",
        "grid",
        "ipp",
        "num_agents",
        "master_seed",
        "pmf",
        "time_policy",
        "source_commit",
        "source_files",
    }

    if set(metadata) != required_keys:
        raise ValueError(
            "Invalid metadata keys"
        )

    version = _validate_integer(
        metadata["schema_version"],
        "schema_version",
        minimum=1,
    )

    if version != SCHEMA_VERSION:
        raise ValueError(
            "Unsupported schema version"
        )

    expected_constants = {
        "storage_format": STORAGE_FORMAT,
        "probability_kind": PROBABILITY_KIND,
        "cell_index_order": CELL_INDEX_ORDER,
    }

    for name, expected in expected_constants.items():

        if metadata[name] != expected:
            raise ValueError(
                f"Invalid metadata field: {name}"
            )

    for name in (
        "model_version",
        "case_id",
        "run_id",
    ):
        _validate_text(metadata[name], name)

    if not isinstance(metadata["grid"], Mapping):
        raise TypeError(
            "Grid metadata must be a mapping"
        )

    grid = GridSpec.from_dict(
        metadata["grid"]
    )

    _validate_grid(grid)

    # Check derived grid information as well as
    # the fields used to construct GridSpec.

    if metadata["grid"] != grid.to_dict():
        raise ValueError(
            "Inconsistent grid metadata"
        )

    ipp = metadata["ipp"]

    if not isinstance(ipp, Mapping):
        raise TypeError(
            "IPP metadata must be a mapping"
        )

    if set(ipp) != {"x", "y"}:
        raise ValueError(
            "Invalid IPP metadata keys"
        )

    _validate_ipp(
        (ipp["x"], ipp["y"]),
        grid,
    )

    _validate_integer(
        metadata["num_agents"],
        "num_agents",
        minimum=1,
    )

    _validate_integer(
        metadata["master_seed"],
        "master_seed",
        maximum=2**64 - 1,
    )

    prepared_pmf = _prepare_pmf(
        metadata["pmf"]
    )

    if dict(prepared_pmf) != metadata["pmf"]:
        raise ValueError(
            "Noncanonical PMF metadata"
        )

    _validate_hex_digest(
        metadata["source_commit"],
        "source_commit",
        40,
    )

    _validate_source_files(
        metadata["source_files"]
    )

    time_metadata = metadata["time_policy"]

    if not isinstance(time_metadata, Mapping):
        raise TypeError(
            "Time policy must be a mapping"
        )

    if set(time_metadata) != {
        "policy_id",
        "cell_size_m",
        "steps_per_hour",
        "seconds_per_step",
    }:
        raise ValueError(
            "Invalid time policy keys"
        )

    if (
        time_metadata["policy_id"]
        != "abm-2022-physical-time-v1"
    ):
        raise ValueError(
            "Unsupported time policy"
        )

    policy = TimePolicy(
        cell_size_m=grid.cell_size_m,
        steps_per_hour=(
            PAPER_STEPS_PER_HOUR
            * (
                PAPER_CELL_SIZE_M
                / grid.cell_size_m
            )
        ),
    )

    expected_time_values = {
        "cell_size_m": grid.cell_size_m,
        "steps_per_hour": policy.steps_per_hour,
        "seconds_per_step": policy.seconds_per_step,
    }

    for name, expected in expected_time_values.items():

        actual = _validate_nonnegative_real(
            time_metadata[name],
            name,
        )

        if not math.isclose(
            actual,
            expected,
            rel_tol=0.0,
            abs_tol=TIME_ATOL,
        ):
            raise ValueError(
                f"Inconsistent time policy: {name}"
            )

    return grid


# 13. Sparse array validation

def _validate_storage_array(
    array,
    name: str,
    dtype,
) -> None:
    """Validate a one-dimensional storage array."""

    if not isinstance(array, np.ndarray):
        raise TypeError(
            f"{name} must be a NumPy array"
        )

    if array.dtype != np.dtype(dtype):
        raise TypeError(
            f"Invalid dtype for {name}"
        )

    if array.ndim != 1:
        raise ValueError(
            f"{name} must be one-dimensional"
        )


def validate_sparse_probability_map(
    sparse: SparseProbabilityMap,
) -> None:
    """Validate sparse storage without dense reconstruction."""

    if not isinstance(
        sparse,
        SparseProbabilityMap,
    ):
        raise TypeError(
            "Expected a SparseProbabilityMap instance"
        )

    grid = _validate_grid(
        sparse.grid_spec
    )

    metadata_grid = validate_probability_metadata(
        sparse.metadata
    )

    if metadata_grid != grid:
        raise ValueError(
            "Grid metadata mismatch"
        )

    ipp_x, ipp_y = _validate_ipp(
        sparse.ipp,
        grid,
    )

    if sparse.metadata["ipp"] != {
        "x": ipp_x,
        "y": ipp_y,
    }:
        raise ValueError(
            "IPP metadata mismatch"
        )

    num_agents = _validate_integer(
        sparse.num_agents,
        "num_agents",
        minimum=1,
    )

    if sparse.metadata["num_agents"] != num_agents:
        raise ValueError(
            "Agent count metadata mismatch"
        )

    array_types = {
        "requested_hours": np.float64,
        "target_steps": np.int64,
        "elapsed_seconds": np.float64,
        "frame_offsets": np.int64,
        "cell_indices": np.int64,
        "counts": np.int64,
    }

    for name, dtype in array_types.items():

        _validate_storage_array(
            getattr(sparse, name),
            name,
            dtype,
        )

    _validate_time_information(
        tuple(sparse.requested_hours),
        tuple(sparse.target_steps),
        tuple(sparse.elapsed_seconds),
        grid,
    )

    offsets = sparse.frame_offsets
    indices = sparse.cell_indices
    counts = sparse.counts

    num_frames = sparse.num_frames
    num_entries = sparse.num_entries

    if len(offsets) != num_frames + 1:
        raise ValueError(
            "Invalid frame offset length"
        )

    if len(counts) != num_entries:
        raise ValueError(
            "Sparse index/count length mismatch"
        )

    if int(offsets[0]) != 0:
        raise ValueError(
            "First frame offset must be zero"
        )

    if int(offsets[-1]) != num_entries:
        raise ValueError(
            "Last frame offset must equal entry count"
        )

    if (
        np.any(offsets < 0)
        or np.any(offsets > num_entries)
    ):
        raise ValueError(
            "Frame offsets outside valid range"
        )

    if np.any(offsets[1:] <= offsets[:-1]):
        raise ValueError(
            "Frame offsets must be strictly increasing"
        )

    cell_count = grid.rows * grid.columns

    if (
        np.any(indices < 0)
        or np.any(indices >= cell_count)
    ):
        raise ValueError(
            "Cell index outside grid"
        )

    if (
        np.any(counts <= 0)
        or np.any(counts > num_agents)
    ):
        raise ValueError(
            "Invalid sparse count"
        )

    ipp_index = (
        ipp_y * grid.columns + ipp_x
    )

    for i in range(num_frames):

        start = int(offsets[i])
        end = int(offsets[i + 1])

        frame_indices = indices[start:end]
        frame_counts = counts[start:end]

        if np.any(
            frame_indices[1:] <= frame_indices[:-1]
        ):
            raise ValueError(
                f"Unsorted or duplicate cell indices "
                f"at frame {i}"
            )

        count_sum = sum(
            int(value)
            for value in frame_counts
        )

        if count_sum != num_agents:
            raise ValueError(
                f"Count sum mismatch at frame {i}"
            )

        probabilities = (
            frame_counts.astype(np.float64)
            / num_agents
        )

        if not math.isclose(
            float(probabilities.sum()),
            1.0,
            rel_tol=0.0,
            abs_tol=PROBABILITY_ATOL,
        ):
            raise ValueError(
                f"Probability sum mismatch at frame {i}"
            )

        if int(sparse.target_steps[i]) == 0:

            if (
                len(frame_indices) != 1
                or int(frame_indices[0]) != ipp_index
                or int(frame_counts[0]) != num_agents
            ):
                raise ValueError(
                    "Zero-step frame must place "
                    "all agents at IPP"
                )

        # Equal simulation steps must describe
        # the same endpoint distribution.

        if (
            i > 0
            and sparse.target_steps[i]
            == sparse.target_steps[i - 1]
        ):

            previous_start = int(offsets[i - 1])

            if (
                not np.array_equal(
                    frame_indices,
                    indices[previous_start:start],
                )
                or not np.array_equal(
                    frame_counts,
                    counts[previous_start:start],
                )
            ):
                raise ValueError(
                    "Different distributions for "
                    "identical target steps"
                )


# 14. Strict JSON decoding

def _reject_json_constant(value):
    """Reject nonstandard JSON numerical constants."""

    raise ValueError(
        f"Invalid JSON constant: {value}"
    )


def _reject_duplicate_json_keys(pairs):
    """Reject duplicate keys in JSON objects."""

    result = {}

    for key, value in pairs:

        if key in result:
            raise ValueError(
                f"Duplicate JSON key: {key}"
            )

        result[key] = value

    return result


# 15. NPZ loading

def load_probability_map(
    input_path,
    *,
    expected_grid: GridSpec | None = None,
) -> SparseProbabilityMap:
    """Load and validate a stored sparse probability map."""

    import json

    from pathlib import Path
    from zipfile import BadZipFile

    input_path = Path(input_path)

    if input_path.suffix != ".npz":
        raise ValueError(
            "Input path must end with .npz"
        )

    if not input_path.is_file():
        raise FileNotFoundError(input_path)

    if expected_grid is not None:
        _validate_grid(expected_grid)

    try:

        with input_path.open("rb") as source:
            with np.load(
                source,
                allow_pickle=False,
            ) as data:

                if (
                    len(data.files) != len(NPZ_KEYS)
                    or set(data.files) != NPZ_KEYS
                ):
                    raise ValueError(
                        "Invalid NPZ storage keys"
                    )

                metadata_array = data["metadata"]

                if (
                    metadata_array.shape != ()
                    or metadata_array.dtype.kind != "U"
                ):
                    raise ValueError(
                        "Metadata must be a Unicode scalar"
                    )

                metadata = json.loads(
                    metadata_array.item(),
                    parse_constant=_reject_json_constant,
                    object_pairs_hook=(
                        _reject_duplicate_json_keys
                    ),
                )

                grid = validate_probability_metadata(
                    metadata
                )

                if (
                    expected_grid is not None
                    and grid != expected_grid
                ):
                    raise ValueError(
                        "Unexpected spatial grid"
                    )

                arrays = {
                    name: data[name]
                    for name in NPZ_KEYS
                    if name != "metadata"
                }

    except (BadZipFile, EOFError) as exc:
        raise ValueError(
            "Corrupted probability storage file"
        ) from exc

    sparse = SparseProbabilityMap(
        grid_spec=grid,

        ipp=(
            metadata["ipp"]["x"],
            metadata["ipp"]["y"],
        ),

        num_agents=metadata["num_agents"],

        requested_hours=arrays["requested_hours"],

        target_steps=arrays["target_steps"],

        elapsed_seconds=arrays["elapsed_seconds"],

        frame_offsets=arrays["frame_offsets"],

        cell_indices=arrays["cell_indices"],

        counts=arrays["counts"],

        metadata=metadata,
    )

    validate_sparse_probability_map(sparse)

    for array in arrays.values():
        array.setflags(write=False)

    return sparse


# 16. Frame selection

def _validate_frame_index(
    sparse: SparseProbabilityMap,
    frame_index,
) -> int:
    """Validate a zero-based frame index."""

    return _validate_integer(
        frame_index,
        "frame_index",
        maximum=sparse.num_frames - 1,
    )


def find_frame_index(
    sparse: SparseProbabilityMap,
    requested_hour,
) -> int:
    """Find an exactly matching requested hour."""

    validate_sparse_probability_map(sparse)

    hour = _validate_nonnegative_real(
        requested_hour,
        "requested_hour",
    )

    index = int(
        np.searchsorted(
            sparse.requested_hours,
            hour,
        )
    )

    if (
        index >= sparse.num_frames
        or float(sparse.requested_hours[index]) != hour
    ):
        raise ValueError(
            f"No stored frame for hour {hour}"
        )

    return index


# 17. Sparse frame representation

@dataclass(frozen=True)
class SparseProbabilityFrame:
    """Represent one endpoint probability frame."""

    frame_index: int

    requested_hour: float

    target_step: int

    elapsed_seconds: float

    cell_indices: np.ndarray

    counts: np.ndarray

    probabilities: np.ndarray

    @property
    def num_entries(self) -> int:
        """Return the number of occupied cells."""

        return len(self.cell_indices)


def get_sparse_frame(
    sparse: SparseProbabilityMap,
    frame_index: int,
) -> SparseProbabilityFrame:
    """Return sparse counts and probabilities for one frame."""

    validate_sparse_probability_map(sparse)

    index = _validate_frame_index(
        sparse,
        frame_index,
    )

    start = int(sparse.frame_offsets[index])
    end = int(sparse.frame_offsets[index + 1])

    indices = sparse.cell_indices[start:end].copy()

    counts = sparse.counts[start:end].copy()

    probabilities = (
        counts.astype(np.float64)
        / sparse.num_agents
    )

    for array in (
        indices,
        counts,
        probabilities,
    ):
        array.setflags(write=False)

    return SparseProbabilityFrame(
        frame_index=index,

        requested_hour=float(
            sparse.requested_hours[index]
        ),

        target_step=int(
            sparse.target_steps[index]
        ),

        elapsed_seconds=float(
            sparse.elapsed_seconds[index]
        ),

        cell_indices=indices,

        counts=counts,

        probabilities=probabilities,
    )


# 18. Dense frame reconstruction

def get_count_frame(
    sparse: SparseProbabilityMap,
    frame_index: int,
) -> np.ndarray:
    """Restore one dense int64 count frame."""

    frame = get_sparse_frame(
        sparse,
        frame_index,
    )

    dense = np.zeros(
        sparse.grid_shape,
        dtype=np.int64,
    )

    dense.ravel(order="C")[
        frame.cell_indices
    ] = frame.counts

    dense.setflags(write=False)

    return dense


def get_probability_frame(
    sparse: SparseProbabilityMap,
    frame_index: int,
) -> np.ndarray:
    """Restore one dense float64 probability frame."""

    frame = get_sparse_frame(
        sparse,
        frame_index,
    )

    dense = np.zeros(
        sparse.grid_shape,
        dtype=np.float64,
    )

    dense.ravel(order="C")[
        frame.cell_indices
    ] = frame.probabilities

    dense.setflags(write=False)

    return dense

# 19. External source and terrain verification

def verify_source_files(source_files, *, project_root):
    """Compare declared digests without changing historical provenance."""
    import hashlib
    from pathlib import Path

    root = Path(project_root).resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(root)
    results = []
    for entry in _validate_source_files(source_files):
        path = (root / entry["path"]).resolve()
        if not path.is_relative_to(root):
            raise ValueError(f"Source escapes project root: {entry['path']}")
        actual = None
        if path.is_file():
            digest = hashlib.sha256()
            if entry["hash_mode"] == "lf_normalized":
                digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
            else:
                with path.open("rb") as file:
                    for chunk in iter(lambda: file.read(1024 * 1024), b""):
                        digest.update(chunk)
            actual = digest.hexdigest()
        status = "missing" if actual is None else (
            "match" if actual == entry["sha256"] else "mismatch"
        )
        results.append({**entry, "actual_sha256": actual, "status": status})
    return results


def validate_probability_terrain(sparse, terrain):
    """Check occupied cells and IPP against the supplied terrain."""
    from .terrain_loader import ABMTerrain

    validate_sparse_probability_map(sparse)
    if not isinstance(terrain, ABMTerrain):
        raise TypeError("Expected ABMTerrain")
    if sparse.grid_spec != terrain.grid_spec:
        raise ValueError("Terrain grid mismatch")
    valid = terrain.terrain_grid.valid_mask
    blocked = terrain.terrain_grid.inaccessible_mask
    y, x = np.divmod(sparse.cell_indices, sparse.grid_spec.columns)
    ix, iy = sparse.ipp
    if not valid[iy, ix] or blocked[iy, ix]:
        raise ValueError("Inaccessible IPP")
    if not valid[y, x].all() or blocked[y, x].any():
        raise ValueError("Occupied inaccessible cell")
