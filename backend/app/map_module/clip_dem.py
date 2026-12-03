import argparse
import math
from pathlib import Path

import rasterio

from pyproj import CRS
from rasterio.errors import WindowError
from rasterio.windows import from_bounds, Window
from rasterio.warp import transform, transform_bounds

if __package__:
    from .grid_spec import GridSpec
else:
    from grid_spec import GridSpec


DEFAULT_CRS = "EPSG:5179"


def validate_projected_crs(crs):
    """Validate a projected CRS with metre-based units."""

    parsed = CRS.from_user_input(crs)

    if not parsed.is_projected:
        raise ValueError("Target CRS must be projected")

    if not all(
        axis.unit_conversion_factor == 1.0
        for axis in parsed.axis_info[:2]
    ):
        raise ValueError("Target CRS must use metres")

    return parsed.to_string()


def clip_dem_bounds(
    input_path,
    output_path,
    bounds,
    bounds_crs,
    *,
    padding_pixels=0,
):
    """Clip a DEM while preserving its native grid."""

    input_path = Path(input_path)
    output_path = Path(output_path)

    if not input_path.is_file():
        raise FileNotFoundError(f"DEM not found: {input_path}")

    if output_path.exists():
        raise FileExistsError(
            f"Output already exists: {output_path}"
        )

    if (
        type(padding_pixels) is not int
        or padding_pixels < 0
    ):
        raise ValueError(
            "padding_pixels must be a non-negative integer"
        )

    left, bottom, right, top = bounds

    if not all(math.isfinite(v) for v in bounds):
        raise ValueError("Bounds must be finite")

    if left >= right or bottom >= top:
        raise ValueError("Invalid bounds")

    with rasterio.open(input_path) as src:

        if src.crs is None:
            raise ValueError("DEM has no CRS")

        if src.count != 1:
            raise ValueError("DEM must have one band")

        if (
            src.transform.b != 0
            or src.transform.d != 0
            or src.transform.a <= 0
            or src.transform.e >= 0
        ):
            raise ValueError(
                "DEM must use a north-up raster grid"
            )

        # Transform the requested bounds to the source CRS
        source_bounds = transform_bounds(
            bounds_crs,
            src.crs,
            left,
            bottom,
            right,
            top,
            densify_pts=21,
        )

        if not all(
            math.isfinite(v) for v in source_bounds
        ):
            raise ValueError(
                "Transformed bounds must be finite"
            )

        # Calculate the source pixel window
        window = from_bounds(
            *source_bounds,
            transform=src.transform,
        )

        col_start = (
            math.floor(window.col_off)
            - padding_pixels
        )

        row_start = (
            math.floor(window.row_off)
            - padding_pixels
        )

        col_end = (
            math.ceil(window.col_off + window.width)
            + padding_pixels
        )

        row_end = (
            math.ceil(window.row_off + window.height)
            + padding_pixels
        )

        window = Window(
            col_start,
            row_start,
            col_end - col_start,
            row_end - row_start,
        )

        full_window = Window(
            0, 0, src.width, src.height
        )

        # Validate source DEM coverage
        try:
            overlap = window.intersection(full_window)

        except WindowError as exc:
            raise ValueError(
                "Requested area does not overlap the DEM"
            ) from exc

        if overlap != window:
            raise ValueError(
                "Requested area extends outside the DEM. "
                "Use a smaller size or another DEM."
            )

        # Read the original elevation values
        data = src.read(1, window=window)
        mask = src.read_masks(1, window=window)

        profile = src.profile.copy()

        profile.update(
            height=data.shape[0],
            width=data.shape[1],
            transform=src.window_transform(window),
        )

        output_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        # Preserve elevation values and validity information
        with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):

            with rasterio.open(
                output_path, "w", **profile
            ) as dst:

                dst.write(data, 1)
                dst.write_mask(mask)

                dst.scales = src.scales
                dst.offsets = src.offsets

                if src.units[0] is not None:
                    dst.set_band_unit(1, src.units[0])

                dst.update_tags(**src.tags())
                dst.update_tags(1, **src.tags(1))

    print(f"DEM clipped: {output_path}")
    print(f"Shape: {data.shape}")

    return output_path


def clip_dem(
    input_path,
    output_path,
    center_lon,
    center_lat,
    size_km,
    *,
    target_crs=DEFAULT_CRS,
):
    """Clip a square region around a geographic center."""

    if not all(math.isfinite(v) for v in (
        center_lon, center_lat, size_km
    )):
        raise ValueError(
            "Coordinates and size must be finite"
        )

    if not (-180 <= center_lon <= 180):
        raise ValueError("Invalid longitude")

    if not (-90 <= center_lat <= 90):
        raise ValueError("Invalid latitude")

    if size_km <= 0:
        raise ValueError("size_km must be positive")

    target_crs = validate_projected_crs(target_crs)

    x, y = transform(
        "EPSG:4326",
        target_crs,
        [center_lon],
        [center_lat],
    )

    half_size = size_km * 1000 / 2

    bounds = (
        x[0] - half_size,
        y[0] - half_size,
        x[0] + half_size,
        y[0] + half_size,
    )

    return clip_dem_bounds(
        input_path,
        output_path,
        bounds,
        target_crs,
    )


def clip_dem_to_grid(
    input_path,
    output_path,
    grid,
    *,
    halo_cells=0,
    buffer_m=0,
    padding_pixels=1,
):
    """Clip a DEM to a GridSpec with optional margins."""

    if isinstance(grid, GridSpec):
        spec = grid
    else:
        spec = GridSpec.from_dict(grid)

    if (
        type(halo_cells) is not int
        or halo_cells not in (0, 1)
    ):
        raise ValueError(
            "halo_cells must be 0 or 1"
        )

    if not math.isfinite(buffer_m) or buffer_m < 0:
        raise ValueError(
            "buffer_m must be finite and non-negative"
        )

    margin = (
        halo_cells * spec.cell_size_m
        + buffer_m
    )

    left, bottom, right, top = spec.extent

    bounds = (
        left - margin,
        bottom - margin,
        right + margin,
        top + margin,
    )

    return clip_dem_bounds(
        input_path,
        output_path,
        bounds,
        spec.crs,
        padding_pixels=padding_pixels,
    )


def main():
    parser = argparse.ArgumentParser(
        description="Clip a DEM using a center or GridSpec."
    )

    parser.add_argument("--dem", required=True)
    parser.add_argument("--output", required=True)

    parser.add_argument(
        "--grid",
        type=Path,
        default=None,
    )

    parser.add_argument("--center-lon", type=float)
    parser.add_argument("--center-lat", type=float)
    parser.add_argument("--size-km", type=float)

    parser.add_argument("--crs", default=None)

    parser.add_argument(
        "--halo-cells",
        type=int,
        choices=[0, 1],
        default=None,
    )

    parser.add_argument(
        "--buffer-m",
        type=float,
        default=None,
    )

    parser.add_argument(
        "--padding-pixels",
        type=int,
        default=None,
    )

    args = parser.parse_args()

    center_options = [
        args.center_lon,
        args.center_lat,
        args.size_km,
    ]

    if args.grid is not None:

        if (
            any(v is not None for v in center_options)
            or args.crs is not None
        ):
            parser.error(
                "--grid cannot be combined with "
                "center coordinates, size or CRS"
            )

        spec = GridSpec.load(args.grid)

        clip_dem_to_grid(
            args.dem,
            args.output,
            spec,
            halo_cells=(
                0 if args.halo_cells is None
                else args.halo_cells
            ),
            buffer_m=(
                0 if args.buffer_m is None
                else args.buffer_m
            ),
            padding_pixels=(
                1 if args.padding_pixels is None
                else args.padding_pixels
            ),
        )

    else:

        if not all(
            v is not None for v in center_options
        ):
            parser.error(
                "Provide --grid or all of "
                "--center-lon, --center-lat, --size-km"
            )

        if any(v is not None for v in (
            args.halo_cells,
            args.buffer_m,
            args.padding_pixels,
        )):
            parser.error(
                "Halo and padding options require --grid"
            )

        clip_dem(
            args.dem,
            args.output,
            args.center_lon,
            args.center_lat,
            args.size_km,
            target_crs=args.crs or DEFAULT_CRS,
        )


if __name__ == "__main__":
    main()
