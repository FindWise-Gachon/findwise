"""build a Seorak model map with explicit ocean extension."""
import argparse
import json
import shutil
import tempfile
from pathlib import Path
import numpy as np
from app.seorak_experiment.prepare_terrain import ROOT, CASE, validate, read_case
from app.seorak_experiment.prepare_osm import digest, EXPECTED_HASH
from app.map_module.grid_spec import GridSpec
from app.map_module.elevation_features import build_elevation_features
from app.abm_reproduction.map_builder import build_model_map, build_model_map_metadata, save_model_map
from app.evaluation.build_experiment_maps import load_case, assess

NAMES = ('grid.json','terrain.npz','dem-audit.json','features.geojson','osm-grid.npz')

def require(condition, message):
    if not condition:
        raise ValueError(message)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT)
    root=p.parse_args().root.resolve()
    base=root/'data/processed/seorak/experiment-terrain'
    stage=base/'staging/eval-10m'/CASE
    coast=stage/'ocean-diagnostic'
    out=stage/'model-diagnostic'
    if out.exists(): raise FileExistsError(out)
    inputs=[stage/n for n in NAMES]+[coast/'ocean-mask.npz',coast/'ocean-audit.json']
    before={f.relative_to(stage).as_posix():digest(f) for f in inputs}
    grid=GridSpec.load(stage/'grid.json')
    _,_,valid=validate(stage,grid)
    with np.load(coast/'ocean-mask.npz',allow_pickle=False) as z:
        ocean=z['ocean_mask']; meta=json.loads(z['metadata'].item())
    require(meta==json.loads((coast/'ocean-audit.json').read_text(encoding='utf-8')), 'Ocean metadata mismatch')
    require(meta['grid']==grid.to_dict() and meta['source_sha256']==EXPECTED_HASH, 'Ocean provenance mismatch')
    require(meta['input_sha256']=={n:before[n] for n in NAMES}, 'Ocean inputs changed')
    require(ocean.dtype==np.bool_ and ocean.shape==grid.shape and int(ocean.sum())==45028, 'Unexpected ocean mask')
    cohort=root/'data/evaluation/seorak/experiment-v1'
    row=read_case(cohort/'cases_input.csv'); truth=read_case(cohort/'cases_ground_truth.csv')
    with tempfile.TemporaryDirectory(dir=stage.parent) as tmp:
        work=Path(tmp)/'model'; work.mkdir()
        for n in NAMES: shutil.copy2(stage/n,work/n)
        paths=dict(terrain_path=work/'terrain.npz',osm_grid_path=work/'osm-grid.npz',elevation_features_path=work/'elevation-features.npz')
        features,_=build_elevation_features(grid=grid,terrain_path=paths['terrain_path'],output_path=paths['elevation_features_path'])
        linear,blocked,_=build_model_map(grid=grid,**paths,output_path=work/'baseline.npz')
        require(int(blocked.sum())==4110,'Baseline policy mismatch')
        extended=blocked|ocean
        require(int(extended.sum())==49138,'Extended policy mismatch')
        metadata=build_model_map_metadata(grid,linear,extended,valid,**paths)
        metadata['regional_extension']={'name':'seorak_osm_ocean_v1','operation':'baseline inaccessible OR ocean_mask','ocean_sha256':before['ocean-diagnostic/ocean-mask.npz'],'ocean_audit_sha256':before['ocean-diagnostic/ocean-audit.json'],'baseline_blocked':int(blocked.sum()),'ocean_cells':int(ocean.sum())}
        save_model_map(linear,extended,metadata,work/'model-map.npz',valid_mask=valid)
        terrain=load_case(work)
        require(np.array_equal(terrain.terrain_grid.inaccessible_mask,extended),'Loader blocked mask mismatch')
        require(np.array_equal(terrain.linear_feature_mask,linear),'Loader linear mask mismatch')
        require(np.array_equal(terrain.terrain_grid.valid_mask,valid),'Loader valid mask mismatch')
        result=assess(terrain,row,truth)
        require(result['ipp_accessible'] and result['found_accessible'],'Representative point inaccessible')
        require(before=={f.relative_to(stage).as_posix():digest(f) for f in inputs},'Staging inputs changed')
        publish=Path(tmp)/'publish'; publish.mkdir()
        for n in ('elevation-features.npz','model-map.npz'): shutil.copy2(work/n,publish/n)
        audit={'regional_extension':metadata['regional_extension'],'statistics':metadata['statistics'],'spatial':result,'input_sha256':before,'output_sha256':{n:digest(publish/n) for n in ('elevation-features.npz','model-map.npz')}}
        (publish/'model-audit.json').write_text(json.dumps(audit,indent=2,allow_nan=False),encoding='utf-8')
        if out.exists(): raise FileExistsError(out)
        publish.rename(out)
        print('Elevation feature cells:',int(features.sum()))
        print('Linear cells:',int(linear.sum()))
        print('Baseline blocked:',int(blocked.sum()))
        print('Ocean cells:',int(ocean.sum()))
        print('Extended blocked:',int(extended.sum()))
        print('Accessible:',int((~extended).sum()))
        print('Spatial:',json.dumps(result))
    print('Output:',out)
    print('PASS: model map and common loader; final publication PENDING')

if __name__=='__main__': main()
