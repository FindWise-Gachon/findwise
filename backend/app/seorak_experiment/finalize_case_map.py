"""validate and publish Seorak map without modifying staging or Yosemite."""
import argparse
import json
import shutil
import tempfile
from pathlib import Path
import numpy as np
import rasterio
from app.seorak_experiment.prepare_terrain import ROOT, CASE, validate, read_case
from app.seorak_experiment.prepare_osm import EXPECTED_HASH
from app.evaluation.build_experiment_maps import FILES, digest, read_json, write_json, load_case, assess
from app.map_module.grid_spec import GridSpec
from app.map_module.osm_grid import load_common_osm_grid
from app.map_module.elevation_features import load_elevation_features
from app.abm_reproduction.map_builder import build_model_masks


def require(ok, message):
    if not ok:
        raise ValueError(message)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=ROOT)
    root = p.parse_args().root.resolve()
    base = root/'data/processed/seorak/experiment-terrain'
    stage = base/'staging/eval-10m'/CASE
    coast = stage/'ocean-diagnostic'
    model = stage/'model-diagnostic'
    out = base/'case-maps/eval-10m'/CASE
    sources = {n: (model if n in ('model-map.npz','elevation-features.npz') else stage)/n for n in FILES}
    audit = read_json(model/'model-audit.json')
    for name, expected in audit['input_sha256'].items():
        require(digest(stage/name)==expected, f'Input hash mismatch: {name}')
    for name, expected in audit['output_sha256'].items():
        require(digest(model/name)==expected, f'Output hash mismatch: {name}')
    hashes = {n:digest(f) for n,f in sources.items()}
    grid = GridSpec.load(stage/'grid.json')
    require(grid.crs=='EPSG:5179' and grid.shape==(2000,2000) and grid.cell_size_m==10,'Grid mismatch')
    _,_,valid = validate(stage,grid)
    osm,_ = load_common_osm_grid(stage/'osm-grid.npz',expected_grid=grid)
    elevation,_ = load_elevation_features(model/'elevation-features.npz',expected_grid=grid,valid_mask=valid,terrain_path=stage/'terrain.npz')
    linear,blocked = build_model_masks(grid,osm,elevation,valid)
    with np.load(coast/'ocean-mask.npz',allow_pickle=False) as z:
        ocean=z['ocean_mask']
    require(ocean.dtype==np.bool_ and ocean.shape==grid.shape,'Ocean schema mismatch')
    with np.load(model/'model-map.npz',allow_pickle=False) as z:
        require(np.array_equal(z['linear_feature_mask'],linear),'Linear mismatch')
        require(np.array_equal(z['inaccessible_mask'],blocked|ocean),'Blocked mismatch')
        extension=json.loads(z['metadata'].item())['regional_extension']
    require(extension==audit['regional_extension'],'Extension metadata mismatch')
    require(extension['ocean_sha256']==digest(coast/'ocean-mask.npz') and extension['ocean_audit_sha256']==digest(coast/'ocean-audit.json'),'Ocean hash mismatch')
    counts=tuple(int(a.sum()) for a in (valid,elevation,linear,blocked,ocean,blocked|ocean))
    require(counts==(4000000,132283,304436,4110,45028,49138),f'Counts mismatch: {counts}')
    for r in (0,1,999,1000,1998,1999):
        for c in (0,1,999,1000,1998,1999):
            xy=grid.cell_center(r,c)
            require(grid.projected_to_cell(*xy)==(r,c) and grid.lonlat_to_cell(*grid.to_lonlat(*xy))==(r,c),'Round trip failed')
    w,s,e,n=grid.extent
    require(grid.projected_to_cell(w,n)==(0,0) and grid.projected_to_cell(e,n) is None and grid.projected_to_cell(w,s) is None,'Boundary mismatch')
    cohort=root/'data/evaluation/seorak/experiment-v1'
    row=read_case(cohort/'cases_input.csv'); truth=read_case(cohort/'cases_ground_truth.csv')
    dem=root/'data/raw/seoraksan_srtm.tif'; pbf=root/'data/raw/south-korea-261107.osm.pbf'
    dem_hash=digest(dem); pbf_hash=digest(pbf)
    require(dem_hash=='3c249602066c8550741f71a587c65481cb5d9229661a00fdca38d5dce768dab6' and pbf_hash==EXPECTED_HASH,'Raw hash mismatch')
    app=Path(__file__).resolve().parents[1]
    code_files=[app/'terrain.py',app/'osm.py',app/'evaluation/build_experiment_maps.py']+[app/'map_module'/f for f in ('grid_generator.py','grid_spec.py','osm_grid.py','osm_schema.py','osm_extract.py','elevation_features.py')]+[app/'abm_reproduction'/f for f in ('map_builder.py','terrain_loader.py','grid.py','config.py')]+[app/'seorak_experiment'/f for f in ('prepare_terrain.py','prepare_osm.py','prepare_ocean.py','prepare_model_map.py','finalize_case_map.py')]
    signature={'terrain_revision':'seorak-srtm-ocean-v1','grid':grid.to_dict(),'dem':{dem.name:dem_hash},'osm':hashes['features.geojson'],'code':{f.relative_to(app).as_posix():digest(f) for f in code_files},'numpy':np.__version__,'rasterio':rasterio.__version__,'regional_extension':extension,'pbf_sha256':pbf_hash}
    manifest={'signature':signature,'files':hashes}
    def check(folder):
        require(all(digest(folder/f)==h for f,h in hashes.items()),'Published hash mismatch')
        terrain=load_case(folder)
        require(np.array_equal(terrain.terrain_grid.inaccessible_mask,blocked|ocean),'Loaded blocked mismatch')
        require(np.array_equal(terrain.linear_feature_mask,linear),'Loaded linear mismatch')
        spatial=assess(terrain,row,truth)
        require(spatial['runnable'] and spatial['found_accessible'] and spatial['paper_exclusion_reasons']==['distance_under_1km'],'Spatial mismatch')
        require(json.loads(json.dumps(spatial))==audit['spatial'],'Spatial audit changed')
        return spatial
    out.parent.mkdir(parents=True,exist_ok=True)
    if out.exists():
        require(read_json(out/'manifest.json')==manifest,'Existing manifest differs; preserve existing map')
        status='reused'
    else:
        with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
            work=Path(tmp)/'map'; work.mkdir()
            for name,source in sources.items(): shutil.copy2(source,work/name)
            check(work)
            write_json(work/'manifest.json',manifest)
            require(not out.exists(),'Destination exists')
            work.rename(out)
        status='built'
    spatial=check(out)
    require(read_json(out/'manifest.json')==manifest,'Manifest mismatch')
    require(all(digest(f)==hashes[n] for n,f in sources.items()),'Staging changed')
    report={'case_id':CASE,'status':status,'dem_tiles':[dem.name],**spatial}
    print('Counts (valid, elevation, linear, baseline blocked, ocean, extended blocked):',counts)
    print('Coordinate round trips: 36 PASS; boundaries: PASS')
    print('Linear / blocked overlap:',int((linear & (blocked|ocean)).sum()))
    print('Manifest files:',len(hashes))
    print('Spatial:',json.dumps(report))
    print('Output:',out)
    print('PASS: published case map and common loader; terrain plan/cohort status PENDING')

if __name__=='__main__': main()
