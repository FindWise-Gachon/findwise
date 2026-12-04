"""Generate spatial grids from DEM bounds or an IPP."""

import argparse
import math
from pathlib import Path

import rasterio
from pyproj import CRS, Transformer
from rasterio.warp import transform_bounds

if __package__:
    from .grid_spec import GridSpec
else:
    from grid_spec import GridSpec


# Default settings for Korean mountain regions
TARGET_CRS = "EPSG:5179"
CELL_SIZE_M = 10


# --------------------------------------------------
# 1. Generate a grid from DEM bounds
# --------------------------------------------------

def build_grid_from_dem(
    dem_path,
    grid_id,
    *,
    target_crs=TARGET_CRS,
    cell_size_m=CELL_SIZE_M,
):
    """Create a grid covering the full DEM extent."""

    if not math.isfinite(cell_size_m) or cell_size_m <= 0:
        raise ValueError("Cell size must be positive and finite.")

    with rasterio.open(dem_path) as dem:
        if dem.count != 1:
            raise ValueError("DEM must have exactly one band.")

        if dem.crs is None:
            raise ValueError("DEM has no CRS.")

        west, south, east, north = transform_bounds(
            dem.crs,
            target_crs,
            *dem.bounds,
            densify_pts=21,
        )

    if not all(
        math.isfinite(value)
        for value in (west, south, east, north)
    ):
        raise ValueError("Invalid transformed DEM bounds.")

    if west >= east or south >= north:
        raise ValueError("Invalid DEM extent.")

    # Align grid boundaries to the cell size
    west_index = math.floor(west / cell_size_m)
    south_index = math.floor(south / cell_size_m)
    east_index = math.ceil(east / cell_size_m)
    north_index = math.ceil(north / cell_size_m)

    rows = north_index - south_index
    columns = east_index - west_index

    return GridSpec(
        grid_id=grid_id,
        crs=target_crs,
        origin_x=west_index * cell_size_m,
        origin_y=north_index * cell_size_m,
        cell_size_m=cell_size_m,
        rows=rows,
        columns=columns,
    )


# --------------------------------------------------
# 2. Generate a grid centered on an IPP
# --------------------------------------------------

def build_grid_from_ipp(
    ipp_lon,
    ipp_lat,
    grid_id,
    *,
    target_crs,
    cell_size_m,
    rows,
    columns,
):
    """Create a grid centered on the projected IPP."""

    if not (
        math.isfinite(ipp_lon)
        and -180 <= ipp_lon <= 180
    ):
        raise ValueError("Invalid IPP longitude.")

    if not (
        math.isfinite(ipp_lat)
        and -90 <= ipp_lat <= 90
    ):
        raise ValueError("Invalid IPP latitude.")

    if not math.isfinite(cell_size_m) or cell_size_m <= 0:
        raise ValueError("Cell size must be positive and finite.")

    if type(rows) is not int or rows <= 0:
        raise ValueError("Rows must be a positive integer.")

    if type(columns) is not int or columns <= 0:
        raise ValueError("Columns must be a positive integer.")

    crs = CRS.from_user_input(target_crs)

    if not crs.is_projected:
        raise ValueError("Grid CRS must be projected.")

    transformer = Transformer.from_crs(
        "EPSG:4326",
        target_crs,
        always_xy=True,
    )

    ipp_x, ipp_y = transformer.transform(
        ipp_lon,
        ipp_lat,
        errcheck=True,
    )

    width_m = columns * cell_size_m
    height_m = rows * cell_size_m

    origin_x = ipp_x - width_m / 2
    origin_y = ipp_y + height_m / 2

    return GridSpec(
        grid_id=grid_id,
        crs=target_crs,
        origin_x=origin_x,
        origin_y=origin_y,
        cell_size_m=cell_size_m,
        rows=rows,
        columns=columns,
    )


# --------------------------------------------------
# 3. Print grid information
# --------------------------------------------------

def print_grid_summary(grid, output_path):
    """Print a summary of the generated grid."""

    print("Grid generated successfully!")
    print("Grid ID:", grid.grid_id)
    print("CRS:", grid.crs)
    print("Cell size:", grid.cell_size_m, "m")
    print("Rows:", grid.rows)
    print("Columns:", grid.columns)
    print("Width:", grid.width_m, "m")
    print("Height:", grid.height_m, "m")
    print("Total cells:", grid.cell_count)
    print("Extent:", grid.extent)
    print("Output:", output_path)


# --------------------------------------------------
# 4. Existing DEM-based interface
# --------------------------------------------------

def generate_grid(
    dem_path,
    output_path,
    grid_id,
    *,
    target_crs=TARGET_CRS,
    cell_size_m=CELL_SIZE_M,
):
    """Generate and save a DEM-based grid."""

    grid = build_grid_from_dem(
        dem_path=dem_path,
        grid_id=grid_id,
        target_crs=target_crs,
        cell_size_m=cell_size_m,
    )

    grid.save(output_path)
    print_grid_summary(grid, output_path)

    return grid


# --------------------------------------------------
# 5. IPP-based interface
# --------------------------------------------------

def generate_ipp_grid(
    ipp_lon,
    ipp_lat,
    output_path,
    grid_id,
    *,
    target_crs,
    cell_size_m,
    rows,
    columns,
):
    """Generate and save an IPP-centered grid."""

    grid = build_grid_from_ipp(
        ipp_lon=ipp_lon,
        ipp_lat=ipp_lat,
        grid_id=grid_id,
        target_crs=target_crs,
        cell_size_m=cell_size_m,
        rows=rows,
        columns=columns,
    )

    grid.save(output_path)
    print_grid_summary(grid, output_path)

    return grid


# --------------------------------------------------
# 6. Command-line interface
# --------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Generate a spatial grid from DEM bounds or an IPP."
    )

    parser.add_argument(
        "--mode",
        choices=["dem", "ipp"],
        default="dem",
    )

    parser.add_argument("--dem", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--grid-id", required=True)

    parser.add_argument("--crs")
    parser.add_argument("--cell-size", type=float)

    parser.add_argument("--ipp-lon", type=float)
    parser.add_argument("--ipp-lat", type=float)
    parser.add_argument("--rows", type=int)
    parser.add_argument("--columns", type=int)

    args = parser.parse_args()

    if args.mode == "dem":

        if args.dem is None:
            parser.error("--dem is required in DEM mode.")

        if any(
            value is not None
            for value in (
                args.ipp_lon,
                args.ipp_lat,
                args.rows,
                args.columns,
            )
        ):
            parser.error(
                "IPP coordinates, rows and columns "
                "cannot be used in DEM mode."
            )

        generate_grid(
            dem_path=args.dem,
            output_path=args.output,
            grid_id=args.grid_id,
            target_crs=(
                args.crs
                if args.crs is not None
                else TARGET_CRS
            ),
            cell_size_m=(
                args.cell_size
                if args.cell_size is not None
                else CELL_SIZE_M
            ),
        )

    elif args.mode == "ipp":

        if args.dem is not None:
            parser.error("--dem cannot be used in IPP mode.")

        required_options = {
            "--ipp-lon": args.ipp_lon,
            "--ipp-lat": args.ipp_lat,
            "--crs": args.crs,
            "--cell-size": args.cell_size,
            "--rows": args.rows,
            "--columns": args.columns,
        }

        missing = [
            name
            for name, value in required_options.items()
            if value is None
        ]

        if missing:
            parser.error(
                "IPP mode requires: " + ", ".join(missing)
            )

        generate_ipp_grid(
            ipp_lon=args.ipp_lon,
            ipp_lat=args.ipp_lat,
            output_path=args.output,
            grid_id=args.grid_id,
            target_crs=args.crs,
            cell_size_m=args.cell_size,
            rows=args.rows,
            columns=args.columns,
        )


if __name__ == "__main__":
    main()
