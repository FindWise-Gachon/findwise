"""External grid identity without changing the legacy GridSpec or map cache."""
import hashlib
import json
from pathlib import Path
from app.map_module.grid_spec import GridSpec
from .paths import atomic_json, sha256


def describe_grid(grid, case_id):
    geometry = dict(crs=grid.crs, origin_north_west=[grid.origin_x, grid.origin_y],
                    cell_size_m=grid.cell_size_m, rows=grid.rows, columns=grid.columns)
    identity = hashlib.sha256(json.dumps(geometry, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    return dict(schema_version=1, case_id=case_id, grid_id='grid-'+identity,
                legacy_grid_id=grid.grid_id, **geometry,
                projected_extent=list(grid.extent), coordinate_crs='EPSG:4326',
                coordinate_order='lon,lat', cell_id_policy='row * columns + col',
                index_base=0, array_order='row-major; north to south, west to east',
                boundary_policy='west/north included; east/south excluded')


def cell_location(grid, row, col):
    x, y = grid.cell_center(row, col)
    lon, lat = grid.to_lonlat(x, y)
    return dict(row=row, col=col, cell_id=row*grid.columns+col, x=x, y=y, lon=lon, lat=lat)


def write_run_metadata(folder, map_folder, case_id, run_id):
    folder, map_folder = Path(folder), Path(map_folder)
    grid = GridSpec.load(folder/'grid.json')
    source = GridSpec.load(map_folder/'grid.json')
    if grid != source:
        raise ValueError('Run grid differs from source map')
    result = describe_grid(grid, case_id)
    result.update(run_id=run_id, grid_sha256=sha256(folder/'grid.json'),
                  map_manifest_sha256=sha256(map_folder/'manifest.json'),
                  timeline_sha256=sha256(folder/'timeline.json'),
                  probability_sha256=sha256(folder/'probability_map.npz'),
                  time_reference='elapsed_from_ipp', simulation_start_at=None,
                  probability_kind='point_in_time_prior', supported_ui_radius_m=[50,100,200,300])
    target = folder/'integration.json'
    if target.exists() and json.loads(target.read_text(encoding='utf-8')) != result:
        raise ValueError('Existing integration metadata mismatch')
    if not target.exists():
        atomic_json(target, result)
    return result
