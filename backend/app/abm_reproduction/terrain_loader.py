"""Terrain data interface for the 2022 ABM reproduction."""

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from app.map_module.grid_spec import GridSpec
from app.map_module.elevation_features import (
    load_elevation_feature_terrain,
)

from .config import ABMConfig
from .grid import TerrainGrid
from .map_builder import load_model_map

from numbers import Integral, Real


# Spatial consistency tolerance in meters.
SPATIAL_ABS_TOL_M = 1e-9


@dataclass(frozen=True)
class ABMTerrain:
    """Container for spatial terrain data used by the ABM.

    GridSpec uses (row, column) coordinates.
    ABM agents use (x, y) coordinates.

    Terrain arrays are indexed as [y, x].

    Arrays returned by load_abm_terrain are read-only.
    """

    grid_spec: GridSpec
    config: ABMConfig
    terrain_grid: TerrainGrid

    elevation: np.ndarray
    linear_feature_mask: np.ndarray

    metadata: dict[str, Any]


def config_from_grid_spec(
    grid_spec: GridSpec,
) -> ABMConfig:
    """Create an ABM configuration from a spatial grid.

    GridSpec is the source of truth for spatial geometry.
    The current ABM requires a square grid.

    No resampling or modification of the input grid
    is performed.
    """

    # 1. Validate the input type.
    if not isinstance(grid_spec, GridSpec):
        raise TypeError(
            "grid_spec must be a GridSpec instance"
        )

    # 2. Validate the square-grid requirement.
    if grid_spec.rows != grid_spec.columns:
        raise ValueError(
            "The current ABM requires a square grid"
        )

    # 3. Validate the physical map dimensions.
    width_m = grid_spec.width_m
    height_m = grid_spec.height_m

    if not all(
        math.isfinite(value) and value > 0
        for value in (width_m, height_m)
    ):
        raise ValueError(
            "Grid dimensions must be finite and positive"
        )

    if not math.isclose(
        width_m,
        height_m,
        rel_tol=0.0,
        abs_tol=SPATIAL_ABS_TOL_M,
    ):
        raise ValueError(
            "Grid width and height must match"
        )

    # 4. Create the ABM configuration.
    config = ABMConfig(
        map_size_m=width_m,
        grid_rows=grid_spec.rows,
        grid_cols=grid_spec.columns,
    )

    # 5. Validate spatial consistency.
    if config.grid_shape != grid_spec.shape:
        raise ValueError(
            "ABMConfig shape does not match GridSpec"
        )

    if not math.isclose(
        config.cell_size_m,
        grid_spec.cell_size_m,
        rel_tol=0.0,
        abs_tol=SPATIAL_ABS_TOL_M,
    ):
        raise ValueError(
            "ABMConfig cell size does not match GridSpec"
        )

    return config


def load_abm_terrain(
    *,
    grid_path: str | Path,
    terrain_path: str | Path,
    model_map_path: str | Path,
    osm_grid_path: str | Path,
    elevation_features_path: str | Path,
) -> ABMTerrain:
    """Load spatial terrain data for the 2022 ABM.

    All three model-map source files are required
    for strict source provenance validation.

    Terrain arrays returned by this function are
    read-only to support sharing across simulations.

    This function does not resample terrain arrays,
    rebuild model maps, or modify source files.
    """

    # 1. Normalize input paths.
    grid_path = Path(grid_path)
    terrain_path = Path(terrain_path)
    model_map_path = Path(model_map_path)
    osm_grid_path = Path(osm_grid_path)
    elevation_features_path = Path(
        elevation_features_path
    )

    # 2. Load the spatial grid specification.
    grid_spec = GridSpec.load(grid_path)

    # 3. Derive the ABM configuration.
    config = config_from_grid_spec(grid_spec)

    # 4. Load elevation and valid-cell data.
    elevation, valid_mask = (
        load_elevation_feature_terrain(
            terrain_path,
            grid_spec,
        )
    )

    # 5. Load and strictly validate the model map.
    (
        linear_feature_mask,
        inaccessible_mask,
        metadata,
    ) = load_model_map(
        model_map_path,
        valid_mask=valid_mask,
        expected_grid=grid_spec,
        terrain_path=terrain_path,
        osm_grid_path=osm_grid_path,
        elevation_features_path=elevation_features_path,
    )

    # 6. Create the ABM movement grid.
    terrain_grid = TerrainGrid(
        config=config,
        valid_mask=valid_mask,
        inaccessible_mask=inaccessible_mask,
    )

    # 7. Protect shared terrain arrays.
    elevation.setflags(write=False)
    linear_feature_mask.setflags(write=False)

    terrain_grid.valid_mask.setflags(write=False)
    terrain_grid.inaccessible_mask.setflags(write=False)

    # 8. Return the integrated terrain container.
    return ABMTerrain(
        grid_spec=grid_spec,
        config=config,
        terrain_grid=terrain_grid,
        elevation=elevation,
        linear_feature_mask=linear_feature_mask,
        metadata=metadata,
    )


def _validate_coordinate(
    value: Real,
    name: str,
) -> float:
    """Validate a finite real-valued coordinate."""

    if isinstance(value, bool) or not isinstance(
        value, Real
    ):
        raise TypeError(
            f"{name} must be a real number"
        )

    try:
        result = float(value)

    except OverflowError as error:
        raise ValueError(
            f"{name} must be finite"
        ) from error

    if not math.isfinite(result):
        raise ValueError(
            f"{name} must be finite"
        )

    return result


def _validate_agent_coordinate(
    value: Integral,
    name: str,
) -> int:
    """Validate an integer ABM cell coordinate."""

    if isinstance(value, bool) or not isinstance(
        value, Integral
    ):
        raise TypeError(
            f"{name} must be an integer"
        )

    return int(value)


def lonlat_to_agent_xy(
    terrain: ABMTerrain,
    lon: float,
    lat: float,
) -> tuple[int, int] | None:
    """Convert longitude and latitude to ABM coordinates.

    Returns (x, y), where x is the column index
    and y is the row index.

    Returns None when the location is outside the grid.

    Cell accessibility is not checked.
    """

    # 1. Validate the terrain container.
    if not isinstance(terrain, ABMTerrain):
        raise TypeError(
            "terrain must be an ABMTerrain instance"
        )

    # 2. Validate geographic coordinates.
    lon = _validate_coordinate(lon, "longitude")
    lat = _validate_coordinate(lat, "latitude")

    if not -180.0 <= lon <= 180.0:
        raise ValueError(
            "longitude must be between -180 and 180"
        )

    if not -90.0 <= lat <= 90.0:
        raise ValueError(
            "latitude must be between -90 and 90"
        )

    # 3. Convert geographic coordinates to a grid cell.
    cell = terrain.grid_spec.lonlat_to_cell(
        lon,
        lat,
    )

    # 4. Handle locations outside the grid.
    if cell is None:
        return None

    # 5. Convert (row, column) to (x, y).
    row, column = cell

    return int(column), int(row)


def agent_xy_to_lonlat(
    terrain: ABMTerrain,
    x: int,
    y: int,
) -> tuple[float, float]:
    """Convert ABM coordinates to cell-center lon/lat.

    Returns (longitude, latitude).

    Cell accessibility is not checked.
    """

    # 1. Validate the terrain container.
    if not isinstance(terrain, ABMTerrain):
        raise TypeError(
            "terrain must be an ABMTerrain instance"
        )

    # 2. Validate ABM coordinates.
    x = _validate_agent_coordinate(x, "x")
    y = _validate_agent_coordinate(y, "y")

    # 3. Validate grid bounds.
    if not terrain.terrain_grid.is_inside(x, y):
        raise ValueError(
            "Agent coordinates are outside the grid"
        )

    # 4. Convert (x, y) to projected cell-center coordinates.
    projected_x, projected_y = (
        terrain.grid_spec.cell_center(
            row=y,
            column=x,
        )
    )

    # 5. Convert projected coordinates to lon/lat.
    lon, lat = terrain.grid_spec.to_lonlat(
        projected_x,
        projected_y,
    )

    return float(lon), float(lat)
