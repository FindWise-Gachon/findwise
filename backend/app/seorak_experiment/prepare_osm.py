"""extract and rasterize Seorak OSM using the common schema."""
import argparse
import hashlib
import tempfile
from pathlib import Path
import numpy as np
from app.map_module.grid_spec import GridSpec
from app.map_module.osm_extract import extract_common_osm
from app.map_module.osm_grid import (build_common_osm_grid, load_common_osm_grid,
                                     validate_common_osm_metadata)
from app.map_module.osm_schema import MASK_NAMES
from app.seorak_experiment.prepare_terrain import validate

ROOT = Path(__file__).resolve().parents[3]
CASE = 'SEORAK-2023-0526-01'
EXPECTED_HASH = '495210dbd704a0047967d3ac9ea85375aa29b1d62b73b8b273625ee3b20079d5'

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=ROOT)
    root = p.parse_args().root.resolve()
    stage = root/'data/processed/seorak/experiment-terrain/staging/eval-10m'/CASE
    source = root/'data/raw/south-korea-261107.osm.pbf'
    names = ('features.geojson', 'osm-grid.npz')
    if any((stage/n).exists() for n in names):
        raise FileExistsError('Preserve existing OSM staging outputs; inspect before retrying')
    grid = GridSpec.load(stage/'grid.json')
    if grid.shape != (2000, 2000) or grid.crs != 'EPSG:5179':
        raise ValueError('Unexpected grid')
    e, s, v = validate(stage, grid)
    del s
    before = {n: digest(stage/n) for n in ('grid.json','terrain.npz','dem-audit.json')}
    with tempfile.TemporaryDirectory(dir=stage.parent) as tmp:
        work = Path(tmp)
        result = extract_common_osm(grid, source, work/names[0], buffer_m=1000,
                                    source_version='2026-11-07')
        validate_common_osm_metadata(result['metadata'], grid)
        if result['metadata']['source']['sha256'] != EXPECTED_HASH:
            raise ValueError('Unexpected PBF SHA256')
        if not result['features']:
            raise ValueError('No common OSM features')
        masks, _ = build_common_osm_grid(grid=grid, features_path=work/names[0], output_path=work/names[1])
        saved, meta = load_common_osm_grid(work/names[1], expected_grid=grid)
        if set(saved) != set(MASK_NAMES) or any(not np.array_equal(saved[k], masks[k]) for k in MASK_NAMES):
            raise ValueError('OSM round-trip mismatch')
        if not saved['trail_mask'].any() or not saved['road_mask'].any():
            raise ValueError('Expected trail and road coverage missing')
        print('\n========== SEORAK OSM AUDIT ==========')
        print('Grid:', grid.shape, grid.crs)
        print('PBF SHA256:', result['metadata']['source']['sha256'])
        print('Common features:', len(result['features']))
        print('Masks:', len(saved))
        for k in MASK_NAMES:
            print(f'{k}: {np.count_nonzero(saved[k]):,}')
        print('Zero elevation cells (not a sea mask):', np.count_nonzero(v & (e == 0)))
        print('Ocean accessibility: PENDING')
        if before != {n: digest(stage/n) for n in before}:
            raise ValueError('Existing staging inputs changed')
        # Exclusive creation prevents overwriting; roll back only our new files on failure.
        created = []
        try:
            for n in names:
                with (stage/n).open('xb') as dst:
                    created.append(stage/n)
                    with (work/n).open('rb') as src:
                        import shutil
                        shutil.copyfileobj(src, dst)
                if digest(stage/n) != digest(work/n):
                    raise ValueError('Published file hash mismatch')
        except BaseException:
            for path in created:
                path.unlink()
            raise
    print('Existing DEM files unchanged: PASS')
    print('Staging:', stage)
    print('PASS: OSM extraction and rasterization; complete map and ocean accessibility PENDING')

if __name__ == '__main__':
    main()
