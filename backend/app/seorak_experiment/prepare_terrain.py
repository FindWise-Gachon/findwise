"""stage Seorak grid and terrain, without publishing a complete case map."""
import argparse
import csv
import json
import tempfile
from pathlib import Path

import numpy as np
from app.terrain import align_terrain
from app.map_module.grid_generator import build_grid_from_ipp
from app.map_module.grid_spec import GridSpec
from app.evaluation.build_experiment_maps import audit_source_samples, digest

ROOT = Path(__file__).resolve().parents[3]
CASE = 'SEORAK-2023-0526-01'


def read_case(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 1 or rows[0]['case_id'] != CASE:
        raise ValueError(f'Unexpected case data: {path}')
    return rows[0]


def validate(path, grid):
    if GridSpec.load(path/'grid.json').to_dict() != grid.to_dict():
        raise ValueError('Grid mismatch')
    with np.load(path/'terrain.npz', allow_pickle=False) as z:
        if set(z.files) != {'elevation_m', 'slope_deg', 'valid', 'metadata'}:
            raise ValueError('Unexpected terrain schema')
        e, s, v = z['elevation_m'], z['slope_deg'], z['valid']
        m = json.loads(z['metadata'].item())
        if m['grid'] != grid.to_dict() or m['halo_cells'] != 1:
            raise ValueError('Terrain metadata mismatch')
        if any(a.shape != (2000, 2000) for a in (e,s,v)) or e.dtype != np.float32 or s.dtype != np.float32 or v.dtype != np.bool_:
            raise ValueError('Unexpected array shape or dtype')
        if not v.all() or not np.isfinite(e).all() or not np.isfinite(s).all():
            raise ValueError('Incomplete terrain coverage')
        if np.any((e < -500) | (e > 9000)) or np.any((s < 0) | (s > 90)) or np.ptp(e) <= 0 or np.ptp(s) <= 0:
            raise ValueError('Invalid terrain values')
        return e,s,v


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=ROOT)
    a = p.parse_args()
    root = a.root.resolve()
    cohort = root/'data/evaluation/seorak/experiment-v1'
    row = read_case(cohort/'cases_input.csv')
    lon, lat = float(row['ipp_lon']), float(row['ipp_lat'])
    if (lon,lat) != (128.48930,38.14655):
        raise ValueError('Fixed IPP changed')
    dem = root/'data/raw/seoraksan_srtm.tif'
    grid = build_grid_from_ipp(lon,lat,CASE,target_crs='EPSG:5179',cell_size_m=10,rows=2000,columns=2000)
    out = root/'data/processed/seorak/experiment-terrain/staging/eval-10m'/CASE
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        raise FileExistsError(f'Preserve existing staging directory: {out}')
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work = Path(tmp)/'terrain'; work.mkdir()
        grid.save(work/'grid.json')
        e,s,v,source = align_terrain(dem,grid,halo_cells=1)
        metadata = {'terrain_schema_version':1,'grid':grid.to_dict(),'source':{**source,'tiles':[dem.name],'elevation_unit':'m'},'halo_cells':1,'resampling':'bilinear','slope_method':'centered differences, degrees'}
        np.savez_compressed(work/'terrain.npz',elevation_m=e,slope_deg=s,valid=v,metadata=json.dumps(metadata,allow_nan=False))
        del e,s,v
        e,s,v = validate(work,grid)
        audit = audit_source_samples(grid,[dem],e)
        (work/'dem-audit.json').write_text(json.dumps(audit,indent=2,allow_nan=False),encoding='utf-8')
        cell = grid.lonlat_to_cell(lon,lat)
        if cell is None or not v[cell]:
            raise ValueError('Invalid IPP cell')
        # Evaluation-only check; never used to construct terrain.
        truth = read_case(cohort/'cases_ground_truth.csv')
        found = grid.lonlat_to_cell(float(truth['found_lon']),float(truth['found_lat']))
        if found is None or not v[found]:
            raise ValueError('Invalid representative found cell')
        print(f'Grid: {grid.shape}, CRS: {grid.crs}')
        print(f'Valid: {v.sum():,} / {v.size:,}')
        print(f'Elevation: {e.min():.2f} to {e.max():.2f} m; zero cells: {np.count_nonzero(e == 0):,}')
        print(f'Slope: {s.min():.2f} to {s.max():.2f} deg')
        print(f'IPP cell (row, col): {cell}; found: {found}')
        print(f'DEM audit: {audit}')
        print(f'Source SHA256: {digest(dem)}')
        work.rename(out)
    print(f'Staging: {out}')
    print('PASS: grid and DEM only; complete map and accessibility PENDING')


if __name__ == '__main__':
    main()
