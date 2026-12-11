"""Finalize Seorak planning and spatial status; no map rebuilding."""
import argparse
import csv
import io
import json
from pathlib import Path
from app.seorak_experiment.prepare_terrain import ROOT, CASE, read_case
from app.evaluation.build_experiment_maps import FILES, digest, load_case, assess
from app.experiments.paths import atomic_json
from rasterio.warp import transform_bounds
import os
import tempfile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def publish(root):
    base = root/'data/processed/seorak/experiment-terrain'
    cohort = root/'data/evaluation/seorak/experiment-v1'
    folder = base/'case-maps/eval-10m'/CASE
    manifest = read_json(folder/'manifest.json')
    require(set(manifest['files']) == set(FILES), 'Manifest file set mismatch')
    protected = {folder/name: h for name,h in manifest['files'].items()}
    protected[folder/'manifest.json'] = digest(folder/'manifest.json')
    for name in ('cases_input.csv','cases_ground_truth.csv','time_audit.csv','excluded_cases.csv'):
        protected[cohort/name] = digest(cohort/name)
    require(all(digest(p)==h for p,h in protected.items()), 'Input hash mismatch')
    terrain = load_case(folder)
    grid = terrain.grid_spec
    spatial = json.loads(json.dumps(assess(terrain,read_case(cohort/'cases_input.csv'),read_case(cohort/'cases_ground_truth.csv'))))
    require(spatial['runnable'] and spatial['found_accessible'] and spatial['found_xy'] is not None and not spatial['paper_compatible'] and spatial['paper_exclusion_reasons']==['distance_under_1km'], 'Unexpected spatial status')
    require(grid.shape==(2000,2000) and grid.to_dict()==manifest['signature']['grid'], 'Grid mismatch')
    dem = root/'data/raw/seoraksan_srtm.tif'
    pbf = root/'data/raw/south-korea-261107.osm.pbf'
    require(digest(dem)==manifest['signature']['dem'][dem.name] and digest(pbf)==manifest['signature']['pbf_sha256'], 'Raw hash mismatch')
    w,s,e,n = grid.extent
    bbox = transform_bounds('EPSG:5179','EPSG:4326',w-1000,s-1000,e+1000,n+1000,densify_pts=41)
    # Single case: shared feature collection is byte-identical to the case collection.
    features = base/'features.geojson'
    feature_bytes = (folder/'features.geojson').read_bytes()
    plan = dict(crs='EPSG:5179',buffer_m=1000,cases=[dict(case_id=CASE,extent_utm=list(grid.extent),buffered_bbox_wgs84=list(bbox),dem_tiles=[dem.name])],dem_status={dem.name:'present'},shared_grid=grid.to_dict(),osm_source=str(pbf),osm_source_exists=True,osm_output_exists=True,extent_coordinate_note='extent_utm is a legacy field name; coordinates are EPSG:5179, not UTM',regional_extension=manifest['signature']['regional_extension'])
    report = [dict(case_id=CASE,status='built',dem_tiles=[dem.name],**spatial)]
    cp = cohort/'cohort.csv'
    with cp.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f); fields=reader.fieldnames; rows=list(reader)
    require(len(rows)==1 and rows[0]['case_id']==CASE and rows[0]['split']=='not_assigned','Unexpected cohort')
    require(rows[0]['paper_spatial_status'] in ('pending','incompatible'),'Unexpected prior spatial status')
    rows[0]['paper_spatial_status']='incompatible'
    stream=io.StringIO(newline=''); writer=csv.DictWriter(stream,fieldnames=fields); writer.writeheader(); writer.writerows(rows)
    summary_path=cohort/'cohort_summary.json'; summary=read_json(summary_path)
    require(summary['candidate_cases']==1 and summary['verified_elapsed_cases']==0 and summary['split_status']=='not_assigned','Unexpected summary')
    require(summary['status'] in ('data_validated_spatial_pending','data_validated_spatial_complete'),'Unexpected summary status')
    summary['status']='data_validated_spatial_complete'
    summary['spatial_summary']=dict(built=1,runnable=1,found_in_grid=1,found_accessible=1,paper_compatible=0,paper_exclusion_reasons={'distance_under_1km':1},scenario_only=True)
    outputs={features:feature_bytes,base/'terrain_plan.json':encode(plan),folder.parent/'map-summary-all.json':encode(report)}
    # Check conflicts before writing. Preserve original cohort bytes in separate backups.
    for path,data in outputs.items():
        require(not path.exists() or path.read_bytes()==data,f'Existing output differs: {path}')
    backups={cp.with_name('cohort.pre-spatial.csv'):cp,summary_path.with_name('cohort_summary.pre-spatial.json'):summary_path}
    for backup,source in backups.items():
        if not backup.exists():
            require((source==cp and read_case(cp)['paper_spatial_status']=='pending') or (source==summary_path and read_json(summary_path)['status']=='data_validated_spatial_pending'),'Original backup missing')
            with backup.open('xb') as f: f.write(source.read_bytes())
    outputs[cp]=stream.getvalue().encode('utf-8')
    outputs[summary_path]=encode(summary)
    for path,data in outputs.items():
        if not path.exists() or path.read_bytes()!=data:
            fd,tmp=tempfile.mkstemp(dir=path.parent,suffix='.tmp')
            try:
                with os.fdopen(fd,'wb') as f: f.write(data)
                os.replace(tmp,path)
            finally: Path(tmp).unlink(missing_ok=True)
    require(all(p.read_bytes()==v for p,v in outputs.items()),'Output verification failed')
    require(all(digest(p)==h for p,h in protected.items()),'Protected input changed')
    print('Cases: 1; built: 1; runnable: 1; paper-compatible: 0')
    print('Paper spatial status: incompatible; split: not_assigned')
    print('Verified elapsed cases: 0')
    print('Shared features: identical to case features')
    print('Protected files unchanged:',len(protected))
    print('Terrain plan:',base/'terrain_plan.json')
    print('PASS: Seorak terrain plan and cohort finalized')


def encode(value):
    return (json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    publish(parser.parse_args().root.resolve())
