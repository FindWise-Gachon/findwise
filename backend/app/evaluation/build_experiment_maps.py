"""Build reusable case maps from the E-2 shared terrain. Run as app.evaluation.build_experiment_maps."""
import argparse
import csv
import hashlib
import json
import math
import re
import shutil
import tempfile
from contextlib import ExitStack
from pathlib import Path

import numpy as np
import rasterio
from rasterio.merge import merge
from rasterio.warp import transform_bounds, transform as warp_transform
from shapely.geometry import shape, box
from app.terrain import align_terrain
from app.map_module.grid_generator import build_grid_from_ipp
from app.map_module.grid_spec import GridSpec
from app.map_module.osm_grid import build_common_osm_grid, validate_common_osm_metadata
from app.map_module.elevation_features import build_elevation_features
from app.abm_reproduction.map_builder import build_model_map
from app.abm_reproduction.terrain_loader import load_abm_terrain, lonlat_to_agent_xy

ROOT = Path(__file__).resolve().parents[3]
FILES = ('grid.json', 'terrain.npz', 'osm-grid.npz', 'elevation-features.npz', 'model-map.npz', 'features.geojson', 'dem-audit.json')


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, allow_nan=False), encoding='utf-8')


def rows(path):
    with path.open(newline='', encoding='utf-8-sig') as f:
        result = list(csv.DictReader(f))
    if len({r['case_id'] for r in result}) != len(result):
        raise ValueError(f'Duplicate case IDs: {path}')
    return result


def contains(outer, inner):
    return all((outer[0] <= inner[0], outer[1] <= inner[1], outer[2] >= inner[2], outer[3] >= inner[3]))


def subset_osm(shared, indexed, grid, bbox, output):
    meta = json.loads(json.dumps(shared['metadata']))
    if not contains(meta['extraction']['bbox_wgs84'], bbox):
        raise ValueError('Case exceeds shared OSM extraction bounds')
    region = box(*bbox)
    selected = [f for f, geom in indexed if geom.intersects(region)]
    meta['grid'] = grid.to_dict()
    meta['shared_extraction'] = meta['extraction'].copy()
    meta['extraction']['bbox_wgs84'] = list(bbox)
    meta['statistics'] = {'feature_count': len(selected)}
    write_json(output, {'type': 'FeatureCollection', 'metadata': meta, 'features': selected})


TERRAIN_REVISION = 'dem-float-nodata-v2'
DEM_NODATA = -999999.0


def validate_elevation(values, label):
    values = np.asarray(values)
    if not values.size or not np.isfinite(values).all():
        raise ValueError(f'{label}: empty or nonfinite elevation')
    if np.any(values == DEM_NODATA) or np.any((values < -500) | (values > 9000)):
        raise ValueError(f'{label}: invalid elevation range')
    if np.ptp(values) <= 0 or np.mean(values == 0) >= .01:
        raise ValueError(f'{label}: constant or suspicious zero elevation (Yosemite)')
    return {'min':float(values.min()), 'max':float(values.max()), 'std':float(values.std(dtype=np.float64))}


def validate_saved_terrain(path):
    with np.load(path, allow_pickle=False) as z:
        elevation, slope, valid = z['elevation_m'], z['slope_deg'], z['valid']
        if elevation.shape != slope.shape or elevation.shape != valid.shape or not valid.all():
            raise ValueError('Terrain shape or coverage mismatch')
        stats = validate_elevation(elevation, 'Aligned DEM')
        if not np.isfinite(slope).all() or np.any((slope < 0) | (slope > 90)) or np.ptp(slope) <= 0:
            raise ValueError('Invalid or constant slope')
        return stats


def audit_source_samples(grid, paths, elevation):
    # Independent nearest-pixel sampling from original tiles; bilinear alignment
    # need not equal nearest-pixel elevation on steep slopes.
    rows = np.linspace(1, grid.rows-2, 17, dtype=int)
    cols = np.linspace(1, grid.columns-2, 17, dtype=int)
    rc = [(int(r),int(c)) for r in rows for c in cols]
    xy = [grid.cell_center(r,c) for r,c in rc]
    errors = []
    with ExitStack() as stack:
        sources = [stack.enter_context(rasterio.open(p)) for p in paths]
        xs,ys = warp_transform(grid.crs, sources[0].crs, [p[0] for p in xy], [p[1] for p in xy])
        for (r,c),x,y in zip(rc,xs,ys):
            for src in sources:
                if src.bounds.left <= x < src.bounds.right and src.bounds.bottom < y <= src.bounds.top:
                    v = next(src.sample([(x,y)], masked=True))[0]
                    if not np.ma.is_masked(v) and np.isfinite(v) and v != src.nodata:
                        errors.append(abs(float(elevation[r,c])-float(v)))
                        break
    if len(errors) != len(rc):
        raise ValueError('Original DEM sample coverage incomplete')
    stats = {'samples':len(errors), 'mae_m':float(np.mean(errors)), 'max_error_m':float(max(errors))}
    # Broad corruption guard, not a claim of survey-grade accuracy.
    if stats['mae_m'] > 30 or stats['max_error_m'] > 150:
        raise ValueError(f'Original DEM sample mismatch: {stats}')
    return stats


def make_terrain(grid, paths, bbox, output, work):
    with ExitStack() as stack:
        sources = [stack.enter_context(rasterio.open(p)) for p in paths]
        first = sources[0]
        if any(s.crs != first.crs or s.count != 1 or s.scales[0] != 1 or s.offsets[0] != 0 for s in sources):
            raise ValueError('Incompatible DEM sources')
        bounds = transform_bounds('EPSG:4326', first.crs, *bbox, densify_pts=41)
        mosaic, transform = merge(sources, bounds=bounds, nodata=DEM_NODATA, dtype='float32', method='first')
        validate_elevation(mosaic[mosaic != DEM_NODATA], 'Merged DEM')
        temp = work/'mosaic.tif'
        with rasterio.open(temp, 'w', driver='GTiff', width=mosaic.shape[2], height=mosaic.shape[1], count=1, dtype='float32', crs=first.crs, transform=transform, nodata=DEM_NODATA) as dst:
            dst.write(mosaic)
    del mosaic
    elevation, slope, valid, source = align_terrain(temp, grid, halo_cells=1)
    if not valid.all():
        raise ValueError(f'DEM coverage incomplete: {int(valid.sum())}/{valid.size}')
    metadata = {'terrain_schema_version': 1, 'grid': grid.to_dict(), 'source': {**source, 'tiles': [p.name for p in paths], 'elevation_unit': 'm'}, 'halo_cells': 1, 'resampling': 'bilinear', 'slope_method': 'centered differences, degrees'}
    np.savez_compressed(output, elevation_m=elevation, slope_deg=slope, valid=valid, metadata=json.dumps(metadata))
    validate_saved_terrain(output)
    audit = audit_source_samples(grid, paths, elevation)
    write_json(work/'dem-audit.json', audit)
    temp.unlink()


def load_case(folder):
    return load_abm_terrain(grid_path=folder/'grid.json', terrain_path=folder/'terrain.npz', model_map_path=folder/'model-map.npz', osm_grid_path=folder/'osm-grid.npz', elevation_features_path=folder/'elevation-features.npz')


def assess(terrain, row, truth):
    g = terrain.grid_spec
    ipp = lonlat_to_agent_xy(terrain, float(row['ipp_lon']), float(row['ipp_lat']))
    found = lonlat_to_agent_xy(terrain, float(truth['found_lon']), float(truth['found_lat']))
    a = g.to_projected(float(row['ipp_lon']), float(row['ipp_lat']))
    b = g.to_projected(float(truth['found_lon']), float(truth['found_lat']))
    distance = math.dist(a,b)
    ipp_ok = ipp is not None and terrain.terrain_grid.is_accessible(*ipp)
    found_ok = found is not None and terrain.terrain_grid.is_accessible(*found)
    edge = None if found is None else min(found[0], found[1], g.columns-1-found[0], g.rows-1-found[1])
    reasons = []
    if distance < 1000: reasons.append('distance_under_1km')
    if found is None: reasons.append('found_outside')
    elif not found_ok: reasons.append('found_inaccessible')
    if edge is not None and edge <= 100: reasons.append('found_within_100_cells_of_edge')
    if not ipp_ok: reasons.append('ipp_inaccessible_or_outside')
    return {'ipp_xy': ipp, 'found_xy': found, 'ipp_accessible': ipp_ok, 'found_accessible': found_ok, 'distance_m': distance, 'found_edge_cells': edge, 'paper_compatible': not reasons, 'paper_exclusion_reasons': reasons, 'runnable': ipp_ok}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=ROOT)
    p.add_argument('--resolution', choices=['eval-10m','paper-6.67m'], default='eval-10m')
    p.add_argument('--case-id', action='append')
    p.add_argument('--smoke', action='store_true', help='One single-tile and one multi-tile case')
    p.add_argument('--all', action='store_true')
    a = p.parse_args()
    if sum([bool(a.case_id), a.smoke, a.all]) != 1: p.error('Choose --case-id, --smoke or --all')
    root = a.root
    base = root/'data/processed/yosemite/experiment-terrain'
    cohort = root/'data/evaluation/yosemite/experiment-v2'
    plan = read_json(base/'terrain_plan.json')
    shared = read_json(base/'features.geojson')
    validate_common_osm_metadata(shared['metadata'], GridSpec.from_dict(plan['shared_grid']))
    indexed = [(f, shape(f['geometry'])) for f in shared['features']]
    inputs = {r['case_id']:r for r in rows(cohort/'cases_input.csv')}
    truth = {r['case_id']:r for r in rows(cohort/'cases_ground_truth.csv')}
    plans = {r['case_id']:r for r in plan['cases']}
    if set(inputs) != set(truth) or set(inputs) != set(plans): raise ValueError('Cohort/plan mismatch')
    ids = sorted(inputs)
    if a.smoke:
        ids = [next(i for i in ids if len(plans[i]['dem_tiles']) == 1), next(i for i in ids if len(plans[i]['dem_tiles']) > 1)]
    elif a.case_id: ids = list(dict.fromkeys(a.case_id))
    if any(i not in inputs or not re.fullmatch(r'YOSAR-\d+-\d+',i) for i in ids): raise ValueError('Unknown or unsafe case ID')
    dem = root/'data/raw/yosemite/dem'
    tile_hashes = {t:digest(dem/f'USGS_13_{t}.tif') for t in sorted({t for i in ids for t in plans[i]['dem_tiles']})}
    osm_hash = digest(base/'features.geojson')
    code_root = Path(__file__).resolve().parents[1]
    code_files = [Path(__file__), code_root/'terrain.py', code_root/'osm.py'] + [code_root/'map_module'/f for f in ('grid_generator.py','grid_spec.py','osm_grid.py','osm_schema.py','elevation_features.py')] + [code_root/'abm_reproduction'/f for f in ('map_builder.py','terrain_loader.py','grid.py','config.py')]
    code_hashes = {str(f.relative_to(code_root)):digest(f) for f in code_files}
    out = base/'case-maps'/a.resolution
    out.mkdir(parents=True, exist_ok=True)
    n = 2000 if a.resolution == 'eval-10m' else 3000
    results = []
    for i in ids:
        folder = out/i
        row = inputs[i]
        try:
            grid = build_grid_from_ipp(float(row['ipp_lon']),float(row['ipp_lat']),i,target_crs='EPSG:32611',cell_size_m=20000/n,rows=n,columns=n)
            if not np.allclose(grid.extent, plans[i]['extent_utm'], atol=1e-6, rtol=0): raise ValueError('Grid differs from plan')
            tiles = plans[i]['dem_tiles']
            signature = {'terrain_revision':TERRAIN_REVISION,'grid':grid.to_dict(),'dem':{t:tile_hashes[t] for t in tiles},'osm':osm_hash,'code':code_hashes,'numpy':np.__version__,'rasterio':rasterio.__version__}
            if folder.exists():
                manifest = read_json(folder/'manifest.json')
                if manifest['signature'] != signature or any(digest(folder/f) != manifest['files'][f] for f in FILES): raise ValueError('Existing map mismatch; preserve or move it before rebuilding')
                validate_saved_terrain(folder/'terrain.npz')
                status = 'reused'
            else:
                with tempfile.TemporaryDirectory(dir=out) as tmp:
                    work = Path(tmp)/'map'; work.mkdir()
                    grid.save(work/'grid.json')
                    bbox = plans[i]['buffered_bbox_wgs84']
                    make_terrain(grid,[dem/f'USGS_13_{t}.tif' for t in tiles],bbox,work/'terrain.npz',work)
                    # Select whole geometries; never clip river/lake boundaries.
                    case_bbox = transform_bounds(grid.crs,'EPSG:4326',*grid.extent,densify_pts=41)
                    subset_osm(shared,indexed,grid,case_bbox,work/'features.geojson')
                    build_common_osm_grid(grid=grid,features_path=work/'features.geojson',output_path=work/'osm-grid.npz')
                    build_elevation_features(grid=grid,terrain_path=work/'terrain.npz',output_path=work/'elevation-features.npz')
                    build_model_map(grid=grid,terrain_path=work/'terrain.npz',osm_grid_path=work/'osm-grid.npz',elevation_features_path=work/'elevation-features.npz',output_path=work/'model-map.npz')
                    load_case(work)
                    write_json(work/'manifest.json',{'signature':signature,'files':{f:digest(work/f) for f in FILES}})
                    work.rename(folder)
                status = 'built'
            terrain = load_case(folder)
            result = {'case_id':i,'status':status,'dem_tiles':tiles,**assess(terrain,row,truth[i])}
            del terrain
        except Exception as exc:
            result = {'case_id':i,'status':'failed','error':f'{type(exc).__name__}: {exc}'}
        results.append(result)
        print(i,result['status'],result.get('error',f"runnable={result.get('runnable')} paper={result.get('paper_compatible')}"),flush=True)
    # Separate reports for different selections; do not overwrite full-cohort report with smoke results.
    tag = 'all' if a.all else 'smoke' if a.smoke else hashlib.sha256(','.join(ids).encode()).hexdigest()[:12]
    write_json(out/f'map-summary-{tag}.json',results)
    failed = sum(r['status']=='failed' for r in results)
    print(f'MAP BUILD: {len(results)-failed}/{len(results)} successful; {failed} failed')
    if failed: raise SystemExit(1)


if __name__ == '__main__':
    main()
