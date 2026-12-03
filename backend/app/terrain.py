import argparse
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import rasterio
# from rasterio.crs import CRS
from rasterio.enums import Resampling, MaskFlags
from rasterio.transform import Affine
from rasterio.warp import reproject

if __package__:
    from .map_module.grid_spec import GridSpec
else:
    from map_module.grid_spec import GridSpec


def align_terrain(dem, grid, *, halo_cells=0):
    """Align a DEM to a common spatial grid."""

    # 1. Load and validate the common grid specification
    if isinstance(grid, GridSpec):
        spec = grid
    else:
        spec = GridSpec.from_dict(grid)

    
    rows, columns = spec.shape
    cell = spec.cell_size_m

    if rows < 3 or columns < 3:
        raise ValueError(
            "Terrain grid requires at least three rows and columns"
        )

    # Validate the halo option
    if type(halo_cells) is not int or halo_cells not in (0, 1):
        raise ValueError("halo_cells must be 0 or 1")

    # Define a temporary expanded grid
    work_rows = rows + 2 * halo_cells
    work_columns = columns + 2 * halo_cells

    work_transform = (
        spec.transform
        @ Affine.translation(-halo_cells, -halo_cells)
    )

    # 2. Read and validate the source DEM
    with rasterio.open(dem) as source:

        if source.count != 1 or source.crs is None:
            raise ValueError(
                "DEM must have one elevation band and a CRS"
            )

        if source.scales[0] != 1 or source.offsets[0] != 0:
            raise ValueError(
                "Convert scaled DEM values to metres before alignment"
            )

        source_metadata = {
            "crs": source.crs.to_string(),
            "pixel_size": list(source.res),
            "nodata": (
                source.nodata
                if source.nodata is None
                or math.isfinite(source.nodata)
                else str(source.nodata)
            ),
        }

            # 3. Align elevation values to the target grid
        elevation = np.full(
            (work_rows, work_columns),
            np.nan,
            dtype=np.float32,
        )

        # Check whether the DEM contains an explicit mask
        mask_flags = source.mask_flag_enums[0]

        source_metadata["mask_flags"] = [
        flag.name for flag in mask_flags
        ]

        has_explicit_mask = (
            MaskFlags.per_dataset in mask_flags
            or MaskFlags.alpha in mask_flags
        )

        source_metadata["mask_handling"] = (
            "explicit_mask_and_nodata_to_nan"
            if has_explicit_mask
            else "dataset_band"
        )
        
        if has_explicit_mask:

            # Read elevation values and the source mask
            source_values = source.read(
                1,
                out_dtype="float32",
            )

            source_mask = source.read_masks(1)

            # Convert masked cells to NaN
            source_values[source_mask == 0] = np.nan

            # Preserve the source NoData definition
            if source.nodata is not None:
                source_values[
                    source_values == source.nodata
                ] = np.nan

            # Remove non-finite elevation values
            source_values[
                ~np.isfinite(source_values)
            ] = np.nan

            warp_source = source_values
            warp_nodata = np.nan

        else:

            # Keep the dataset-band approach for ordinary DEMs
            warp_source = rasterio.band(source, 1)
            warp_nodata = source.nodata

        reproject(
            source=warp_source,
            destination=elevation,
            src_transform=source.transform,
            src_crs=source.crs,
            src_nodata=warp_nodata,
            dst_transform=work_transform,
            dst_crs=spec.crs,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
            num_threads=1,
            init_dest_nodata=True,
        ) 

    # 4. Handle missing elevation values
    elevation[~np.isfinite(elevation)] = np.nan

    # 5. Calculate slope using centered differences
    slope = np.full_like(elevation, np.nan)

    dx = (
        elevation[1:-1, 2:]
        - elevation[1:-1, :-2]
    ) / (2 * cell)

    dy = (
        elevation[2:, 1:-1]
        - elevation[:-2, 1:-1]
    ) / (2 * cell)

    interior = np.degrees(
        np.arctan(
            np.hypot(dx, dy)
        )
    )

    slope[1:-1, 1:-1] = np.where(
        np.isfinite(elevation[1:-1, 1:-1]),
        interior,
        np.nan,
    )

    # 6. Remove the temporary halo
    if halo_cells > 0:
        elevation = elevation[
            halo_cells:-halo_cells,
            halo_cells:-halo_cells,
        ].copy()

        slope = slope[
            halo_cells:-halo_cells,
            halo_cells:-halo_cells,
        ].copy()

    # 7. Create the validity mask
    valid = (
        np.isfinite(elevation)
        & np.isfinite(slope)
    )

    if not valid.any():
        raise ValueError(
            "DEM and grid overlap does not contain any valid slope cells"
        )

    return elevation, slope, valid, source_metadata


def main():
    parser = argparse.ArgumentParser(description="Align a metre-valued DEM to a FindWise grid manifest.")
    parser.add_argument("--dem", required=True, help="Single-band GeoTIFF path or HTTPS URL")
    parser.add_argument("--grid", required=True, type=Path, help="Exported grid JSON")
    parser.add_argument("--vertical-datum", required=True, help="Source datum, recorded without conversion")
    parser.add_argument("--source-version", required=True, help="Source release, checksum or ETag")
    parser.add_argument("--output", required=True, type=Path, help="New .npz file")
    parser.add_argument(
        "--halo-cells",
        type=int,
        choices=[0, 1],
        default=0,
        help="Number of temporary boundary cells for slope calculation",
    )
    args = parser.parse_args()
    if args.output.suffix != ".npz":
        parser.error("--output must end in .npz")
    if args.output.exists():
        parser.error("--output already exists")

    grid = json.loads(args.grid.read_text(encoding="utf-8"))

    elevation, slope, valid, source = align_terrain(
        args.dem,
        grid,
        halo_cells=args.halo_cells,
    )

    metadata = {
        "terrain_schema_version": 1,
        "grid": grid,
        "source": {
            **source,
            "location": args.dem,
            "version": args.source_version,
            "vertical_datum": args.vertical_datum,
            "elevation_unit": "m",
        },
        "reprojection_method": "rasterio.warp.reproject",
        "resampling": "bilinear",
        "resampling_scale": "automatic",
        "warp_num_threads": 1,
        "slope_method": "centered differences, degrees",
        "halo_cells": args.halo_cells,
        "software": {
            "numpy": np.__version__,
            "rasterio": rasterio.__version__,
            "gdal": rasterio.__gdal_version__,
        },
    }

    # Publish the completed archive without replacing an existing result.
    with NamedTemporaryFile(dir=args.output.parent) as temp:
        np.savez_compressed(
            temp, elevation_m=elevation, slope_deg=slope, valid=valid,
            metadata=json.dumps(metadata, allow_nan=False),
        )
        temp.flush()
        os.link(temp.name, args.output)
    print(f"{args.output}: {valid.sum():,} / {valid.size:,} cells with elevation and slope")


if __name__ == "__main__":
    main()
