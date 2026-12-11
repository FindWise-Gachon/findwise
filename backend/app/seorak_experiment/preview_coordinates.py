"""diagnostic terrain preview, not an experiment artifact."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LightSource
from matplotlib.ticker import FuncFormatter
import numpy as np
from pyproj import Transformer
from app.map_module.grid_generator import build_grid_from_ipp
from app.terrain import align_terrain


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dem', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--point', nargs=2, type=float, metavar=('LON', 'LAT'), help='Inspect a proposed representative point')
    args = parser.parse_args()
    lon, lat = 128.48930, 38.14655
    grid = build_grid_from_ipp(lon, lat, 'seorak-preview-only',
                               target_crs='EPSG:5179', cell_size_m=10,
                               rows=400, columns=400)
    elevation, slope, valid, _ = align_terrain(args.dem, grid, halo_cells=1)
    if elevation.shape != grid.shape or not valid.all():
        raise ValueError('Preview grid has invalid cells or unexpected shape')
    west, south, east, north = grid.extent
    x = west + (np.arange(grid.columns) + .5) * grid.cell_size_m
    y = north - (np.arange(grid.rows) + .5) * grid.cell_size_m
    px, py = Transformer.from_crs(4326, 5179, always_xy=True).transform(lon, lat)
    inverse = Transformer.from_crs(5179, 4326, always_xy=True)
    if args.point is not None:
        qlon, qlat = args.point
        cell = grid.lonlat_to_cell(qlon, qlat)
        if cell is None or not valid[cell]:
            parser.error('Point outside valid preview grid')
        row, col = cell
        qx, qy = Transformer.from_crs(4326, 5179, always_xy=True).transform(qlon, qlat)
        print(f'Proposed point (lon, lat): {qlon:.8f}, {qlat:.8f}')
        print(f'Cell (row, col): {row}, {col}')
        print(f'Elevation: {elevation[cell]:.2f} m; slope: {slope[cell]:.2f} deg')
        print(f'Projected distance from IPP: {np.hypot(qx-px, qy-py):.2f} m')
    fig, ax = plt.subplots(figsize=(12, 11))
    rgb = LightSource(azdeg=315, altdeg=45).shade(elevation, cmap=plt.get_cmap('terrain'), dx=10, dy=10, blend_mode='soft')
    ax.imshow(rgb, extent=(west, east, south, north), origin='upper')
    contours = ax.contour(x, y, elevation, levels=np.arange(0, 1800, 50), colors='black', linewidths=.45, alpha=.65)
    ax.clabel(contours, contours.levels[::2], fontsize=7, fmt='%d m')
    ax.scatter(px, py, marker='x', color='red', s=100, label='Representative IPP')
    ax.set(xlabel='Easting (m), EPSG:5179', ylabel='Northing (m), EPSG:5179', title='Seorak terrain preview | 50 m contours | NOT ground truth', aspect='equal')
    ax.set_aspect('equal', adjustable='box')
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f'{v:.0f}'))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f'{v:.0f}'))
    ax.set_xticks(np.arange(np.ceil(west/250)*250, east, 250))
    ax.set_yticks(np.arange(np.ceil(south/250)*250, north, 250))
    ax.tick_params(axis='x', labelrotation=45, labelsize=8)
    ax.tick_params(axis='y', labelsize=8)
    # Approximate geographic labels along the central transects only.
    top = ax.secondary_xaxis('top')
    top.set_xticks(ax.get_xticks())
    top.set_xticklabels([f'{inverse.transform(v, py)[0]:.4f}' for v in ax.get_xticks()], rotation=45, fontsize=8)
    top.set_xlabel('Longitude at IPP northing (approx.)')
    right = ax.secondary_yaxis('right')
    right.set_yticks(ax.get_yticks())
    right.set_yticklabels([f'{inverse.transform(px, v)[1]:.4f}' for v in ax.get_yticks()], fontsize=8)
    right.set_ylabel('Latitude at IPP easting (approx.)')
    if args.point is not None:
        ax.scatter(qx, qy, marker='o', facecolors='none', edgecolors='magenta', s=100, label='Proposed discovery point')
    ax.grid(alpha=.25)
    ax.legend(loc='upper right')
    fig.tight_layout()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('xb') as f:
        fig.savefig(f, format='png', dpi=180)
    plt.close(fig)
    print(f'Grid: {grid.shape}, CRS: {grid.crs}')
    print(f'Valid: {valid.sum():,} / {valid.size:,}')
    print(f'Elevation range: {elevation.min():.2f} to {elevation.max():.2f} m')
    print(f'Representative IPP (lon, lat): {lon}, {lat}')
    print(f'Representative IPP (x, y): {px:.3f}, {py:.3f}')
    print(f'Preview: {args.output}')
    print('PASS: terrain preview only; discovery point NOT confirmed')


if __name__ == '__main__':
    main()
