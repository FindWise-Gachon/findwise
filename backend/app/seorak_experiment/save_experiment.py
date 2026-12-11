"""Seorak case serialization; reuse legacy simulator and preserve its artifact contract."""
import argparse
import hashlib
import json
import tempfile
import time
from pathlib import Path
import numpy as np
from app.evaluation.run_experiment import OUTPUTS, read_frame, peak_process_rss_bytes
from app.evaluation.build_experiment_maps import digest, read_json, write_json
from app.experiments.grid_metadata import write_run_metadata
from app.experiments.paths import atomic_json
from app.experiments.simulate import select_cases
from app.seorak_experiment.experiment_paths import ROOT, CASE_ID, SeorakExperimentPaths
from app.seorak_experiment.experiment_worker import config_for, worker_settings, prepare_case, simulate_case


def validate_saved(folder, signature):
    m = read_json(folder/'manifest.json')
    if m['signature'] != signature or set(m['files']) != set(OUTPUTS) or any(digest(folder/f) != m['files'][f] for f in OUTPUTS):
        raise ValueError('Existing run mismatch; preserve before retry')
    for j in range(len(signature['settings']['hours'])):
        read_frame(folder/'probability_map.npz', j)


def run(paths, name):
    start = time.perf_counter()
    config = config_for(name)
    settings = worker_settings(config)
    ids, inputs, truths = select_cases(paths, case_ids=[CASE_ID])
    case = CASE_ID
    row, truth = inputs[case], truths[case]
    folder = paths.case_map(config.resolution, case)
    app = Path(__file__).resolve().parents[1]
    files = [f for f in (app/'abm_reproduction').rglob('*.py') if not f.name.startswith('test_')]
    files += [app/'evaluation'/n for n in ('run_experiment.py','build_experiment_maps.py')]
    files += [app/'experiments'/n for n in ('config.py','grid_metadata.py','paths.py','simulate.py')]
    files += list((app/'seorak_experiment').glob('*.py'))
    code = {f.relative_to(app).as_posix():digest(f) for f in sorted(set(files))}
    signature = dict(settings=settings,map=digest(folder/'manifest.json'),input=row,truth=truth,code=code,numpy=np.__version__)
    run_id = hashlib.sha256(json.dumps(signature,sort_keys=True).encode()).hexdigest()[:24]
    out = paths.run(name)
    dest = out/'cases'/case/run_id
    contract = dict(settings=settings,case_ids=ids,code=code,numpy=np.__version__,inputs=inputs,truth=truths,maps={case:signature['map']})
    contract = json.loads(json.dumps(contract))
    signature = json.loads(json.dumps(signature))
    if (out/'config.json').exists() and read_json(out/'config.json') != contract:
        raise ValueError('Output configuration differs; preserve existing run')
    prepared = prepare_case(paths)
    terrain, assessment, found = prepared
    if digest(folder/'manifest.json') != signature['map']:
        raise ValueError('Map changed during preflight')
    if dest.exists():
        validate_saved(dest, signature)
        status = 'reused'
    else:
        if not (out/'config.json').exists(): atomic_json(out/'config.json',contract)
        simulation_start = time.perf_counter()
        sparse, nearest, boundary = simulate_case(prepared, settings)
        simulation_seconds = time.perf_counter()-simulation_start
        dest.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            work=Path(tmp)/'run'; work.mkdir()
            np.savez_compressed(work/'probability_map.npz',**sparse)
            np.savez_compressed(work/'nearest.npz',**nearest)
            terrain.grid_spec.save(work/'grid.json')
            write_json(work/'timeline.json',{'schema':'experiment-v1','case_id':case,'run_id':run_id,'ipp_xy':assessment['ipp_xy'],'hours':sparse['requested_hours'].tolist(),'steps':sparse['target_steps'].tolist(),'elapsed_seconds':sparse['elapsed_seconds'].tolist(),'num_agents':settings['agents']})
            stats={'assessment':assessment,'runtime_seconds':time.perf_counter()-start,'boundary_agents':boundary.tolist(),'occupied_cells':np.diff(sparse['frame_offsets']).tolist(),'nearest_mean_m':float(nearest['distance_m'].mean())}
            if settings.get('collect_telemetry',False):
                distance=nearest['cumulative_distance_m']
                stats['telemetry']={'schema':'movement-telemetry-v1','distance_policy':'completed step displacement only; zero-time initialization excluded', 'behavior_names':nearest['behavior_names'].tolist(),'outcome_names':nearest['outcome_names'].tolist(),'cumulative_behavior_counts':nearest['cumulative_behavior_counts'].tolist(),'cumulative_outcome_counts':nearest['cumulative_outcome_counts'].tolist(),'mean_cumulative_distance_m':distance.mean(axis=1).tolist(),'final_distance_m_summary':{'mean':float(distance[-1].mean()),'median':float(np.median(distance[-1])),'min':float(distance[-1].min()),'max':float(distance[-1].max())}}
                stats['timing']={'prepare_seconds':simulation_start-start,'simulation_seconds':simulation_seconds,'serialization_before_statistics_seconds':time.perf_counter()-simulation_start-simulation_seconds}
                try:
                    stats['resource_usage']={'process_lifetime_peak_rss_bytes':peak_process_rss_bytes(),'scope':'worker process lifetime through pre-statistics serialization; not isolated case or total pool peak'}
                except (OSError,ImportError,AttributeError) as exc:
                    stats['resource_usage']={'process_lifetime_peak_rss_bytes':None,'warning':str(exc)}
            write_json(work/'statistics.json',stats)
            for j in range(len(settings['hours'])): read_frame(work/'probability_map.npz',j)
            write_json(work/'manifest.json',{'signature':signature,'files':{f:digest(work/f) for f in OUTPUTS}})
            write_run_metadata(work, folder, case, run_id)
            validate_saved(work, signature)
            work.rename(dest)
        status = 'built'
    metadata = write_run_metadata(dest, folder, case, run_id)
    result = dict(case_id=case,status=status,run_id=run_id,grid_id=metadata['grid_id'])
    atomic_json(out/'cases'/'summary.json',[result])
    atomic_json(out/'summary.json',dict(settings=settings,results=[result],complete=True,successful=True))
    print('Case:',case,'Status:',status,'Run ID:',run_id)
    print('Output:',dest)
    print('PASS: simulation artifacts and integration metadata; evaluation/export pending')
    return dest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--name',choices=('smoke-15m','radio-24h-15m'),required=True)
    args=p.parse_args()
    run(SeorakExperimentPaths(args.root.resolve()),args.name)

if __name__=='__main__': main()
