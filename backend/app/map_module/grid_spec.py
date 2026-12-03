"""Common spatial grid specification for FindWise."""

import json
import math
from dataclasses import dataclass
from pathlib import Path

from pyproj import CRS, Transformer
from rasterio.transform import Affine


@dataclass(frozen=True)
class GridSpec:
    """Define the geometry of a projected spatial grid."""

    grid_id: str
    crs: str
    origin_x: float
    origin_y: float
    cell_size_m: float
    rows: int
    columns: int

    # 1. Validate grid parameters
    def __post_init__(self):
        if not isinstance(self.grid_id, str) or not self.grid_id.strip():
            raise ValueError("Grid ID must not be empty.")

        crs = CRS.from_user_input(self.crs)

        if not crs.is_projected:
            raise ValueError("Grid CRS must be projected.")

        if not all(
            math.isclose(axis.unit_conversion_factor, 1.0)
            for axis in crs.axis_info[:2]
        ):
            raise ValueError("Grid CRS must use meters.")

        if not all(
            math.isfinite(value)
            for value in (
                self.origin_x,
                self.origin_y,
                self.cell_size_m,
            )
        ):
            raise ValueError("Grid values must be finite.")

        if self.cell_size_m <= 0:
            raise ValueError("Cell size must be positive.")

        if type(self.rows) is not int or self.rows <= 0:
            raise ValueError("Rows must be a positive integer.")

        if type(self.columns) is not int or self.columns <= 0:
            raise ValueError("Columns must be a positive integer.")

    # 2. Grid geometry
    @property
    def shape(self):
        return self.rows, self.columns

    @property
    def cell_count(self):
        return self.rows * self.columns

    @property
    def width_m(self):
        return self.columns * self.cell_size_m

    @property
    def height_m(self):
        return self.rows * self.cell_size_m

    @property
    def extent(self):
        return (
            self.origin_x,
            self.origin_y - self.height_m,
            self.origin_x + self.width_m,
            self.origin_y,
        )

    @property
    def transform(self):
        return Affine(
            self.cell_size_m,
            0,
            self.origin_x,
            0,
            -self.cell_size_m,
            self.origin_y,
        )

    # 3. Coordinate transformation
    def to_projected(self, lon, lat):
        transformer = Transformer.from_crs(
            "EPSG:4326",
            self.crs,
            always_xy=True,
        )

        return transformer.transform(lon, lat, errcheck=True)

    def to_lonlat(self, x, y):
        transformer = Transformer.from_crs(
            self.crs,
            "EPSG:4326",
            always_xy=True,
        )

        return transformer.transform(x, y, errcheck=True)

    # 4. Coordinate-to-cell conversion
    def projected_to_cell(self, x, y):
        """Convert projected coordinates to grid indices."""

        if not math.isfinite(x) or not math.isfinite(y):
            return None

        west, south, east, north = self.extent

        # Preserve the outer boundary policy.
        if not (west <= x < east and south < y <= north):
            return None

        column_value = (
            (x - self.origin_x) / self.cell_size_m
        )

        row_value = (
            (self.origin_y - y) / self.cell_size_m
        )

        # Correct floating-point errors near internal boundaries.
        tolerance = 1e-9

        nearest_column = round(column_value)
        nearest_row = round(row_value)

        if (
            0 < nearest_column < self.columns
            and math.isclose(
                column_value,
                nearest_column,
                rel_tol=0.0,
                abs_tol=tolerance,
            )
        ):
            column_value = float(nearest_column)

        if (
            0 < nearest_row < self.rows
            and math.isclose(
                row_value,
                nearest_row,
                rel_tol=0.0,
                abs_tol=tolerance,
            )
        ):
            row_value = float(nearest_row)

        column = math.floor(column_value)
        row = math.floor(row_value)

        if not (
            0 <= row < self.rows
            and 0 <= column < self.columns
        ):
            return None

        return row, column


    def lonlat_to_cell(self, lon, lat):
        x, y = self.to_projected(lon, lat)
        return self.projected_to_cell(x, y)

    # 5. Cell-to-coordinate conversion
    def cell_center(self, row, column):
        if type(row) is not int or type(column) is not int:
            raise ValueError("Cell indices must be integers.")

        if not (
            0 <= row < self.rows
            and 0 <= column < self.columns
        ):
            raise ValueError("Cell is outside the grid.")

        x = self.origin_x + (column + 0.5) * self.cell_size_m
        y = self.origin_y - (row + 0.5) * self.cell_size_m

        return x, y

    # 6. Convert GridSpec to a dictionary
    def to_dict(self):
        return {
            "schema_version": 1,
            "grid_id": self.grid_id,
            "crs": self.crs,
            "proj4": CRS.from_user_input(self.crs).to_proj4(),
            "origin_north_west": [
                self.origin_x,
                self.origin_y,
            ],
            "cell_size_m": self.cell_size_m,
            "rows": self.rows,
            "columns": self.columns,
            "cell_count": self.cell_count,
            "projected_extent": list(self.extent),
            "geo_transform": list(self.transform.to_gdal()),
            "array_order": "row-major; west to east, north to south",
            "coordinate_order": "longitude, latitude",
            "boundary_policy": "west/north included; east/south excluded",
            "status": "geometry-only",
            "elevation_resampled": False,
            "validity_mask": None,
            "probabilities": None,
            "purpose": "FindWise analysis grid",
        }

    # 7. Create GridSpec from a dictionary
    @classmethod
    def from_dict(cls, data):
        if data["schema_version"] != 1:
            raise ValueError("Unsupported grid schema version.")

        grid = cls(
            grid_id=data["grid_id"],
            crs=data["crs"],
            origin_x=data["origin_north_west"][0],
            origin_y=data["origin_north_west"][1],
            cell_size_m=data["cell_size_m"],
            rows=data["rows"],
            columns=data["columns"],
        )

        if data["cell_count"] != grid.cell_count:
            raise ValueError("Inconsistent cell count.")

        for key, expected in (
            ("projected_extent", grid.extent),
            ("geo_transform", grid.transform.to_gdal()),
        ):
            actual = data[key]

            if len(actual) != len(expected) or not all(
                math.isclose(a, b, rel_tol=0, abs_tol=1e-7)
                for a, b in zip(actual, expected)
            ):
                raise ValueError(f"Inconsistent {key}.")

        return grid

    # 8. Save grid specification
    def save(self, output_path):
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with output_path.open("x", encoding="utf-8") as file:
            json.dump(
                self.to_dict(),
                file,
                indent=2,
                ensure_ascii=False,
                allow_nan=False,
            )

    # 9. Load grid specification
    @classmethod
    def load(cls, input_path):
        with Path(input_path).open("r", encoding="utf-8") as file:
            return cls.from_dict(json.load(file))
