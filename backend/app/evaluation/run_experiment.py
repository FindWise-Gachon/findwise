"""Case-level ABM experiments; immutable sparse endpoint counts (experiment-v1)."""
import argparse
import hashlib
import json
import math
import tempfile
import time
import traceback
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from fractions import Fraction
import numpy as np
from app.evaluation.build_experiment_maps import ROOT, FILES, TERRAIN_REVISION, validate_saved_terrain, digest, read_json, write_json, rows, load_case, assess
from app.abm_reproduction.ensemble_runner import generate_agent_seeds, _prepare_hours
from app.abm_reproduction.simulation_runner import create_simulation_context, run_simulation_steps, _prepare_pmf
from app.abm_reproduction.time_policy import TimePolicy

PMF = dict(zip(('RW','RT','DT','SP','VE','BT'), (.055,.377,.559,.003,.006,0.)))
PRESETS = {'smoke':('eval-10m',10,1,.5), 'pilot':('eval-10m',100,6,.5), 'paper-like':('paper-6.67m',500,100,.5)}
OUTPUTS = ('probability_map.npz','grid.json','timeline.json','nearest.npz','statistics.json')

def hours_for(end, interval):
    end, interval = Fraction(str(end)), Fraction(str(interval))
    if end <= 0 or interval <= 0: raise ValueError('Positive hours and interval required')
    n = end // interval
    if n > 100000: raise ValueError('Too many frames')
    return [float(i*interval) for i in range(n+1)] + ([float(end)] if end % interval else [])

def peak_process_rss_bytes():
    """OS process lifetime peak, not an isolated per-case or pool peak."""
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [(name, ctypes.c_size_t) for name in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
        counters = Counters(); counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL('psapi', use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(counters.PeakWorkingSetSize)
    import resource
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if sys.platform == 'darwin' else value * 1024)


def simulate(terrain, ipp, found_projected, settings):
    policy = TimePolicy.from_config(terrain.config)
    hours, targets = _prepare_hours(settings['hours'], policy)
    seeds = generate_agent_seeds(settings['seed'], settings['agents'])
    pmf = _prepare_pmf(settings['pmf'])
    g = terrain.grid_spec
    nr,nc = terrain.config.grid_shape
    positions = np.empty((len(hours),len(seeds),2), dtype=np.int32)
    boundary = np.zeros((len(hours),len(seeds)),dtype=bool)
    nearest = np.empty((len(seeds),2),dtype=np.int32)
    nearest_steps = np.zeros(len(seeds),dtype=np.int64)
    nearest_distance = np.empty(len(seeds))
    x0,y0 = g.cell_center(0,0)
    cell = g.cell_size_m
    fx,fy = found_projected
    def d2(p): return (x0+p[0]*cell-fx)**2+(y0-p[1]*cell-fy)**2
    def edge(p): return p[0] in (0,nc-1) or p[1] in (0,nr-1)
    telemetry = settings.get('collect_telemetry', False)
    if telemetry:
        behavior_names = tuple(PMF)
        outcome_names = ('success_move','success_stay','failure_move','failure_stay')
        behavior_counts = np.zeros((len(hours),len(behavior_names)),dtype=np.int64)
        outcome_counts = np.zeros((len(hours),len(outcome_names)),dtype=np.int64)
        distances = np.zeros((len(hours),len(seeds)),dtype=np.float64)
        initial_offsets = np.zeros(len(seeds),dtype=np.float64)
    for i,seed in enumerate(seeds):
        ctx = create_simulation_context(terrain,ipp=ipp,pmf=pmf,seed=seed)
        if telemetry:
            bc, oc = Counter(), Counter()
            traveled = 0.0
            initial_offsets[i] = math.hypot(ctx.initialized_position[0]-ipp[0],ctx.initialized_position[1]-ipp[1])*cell
        best, best_step, best_d = ipp,0,d2(ipp)
        reached = edge(ipp) or edge(ctx.initialized_position)
        # Initialization has zero elapsed time but is not the public zero-hour snapshot.
        if targets[-1] > 0 and d2(ctx.initialized_position) < best_d:
            best,best_d = ctx.initialized_position,d2(ctx.initialized_position)
        for j,target in enumerate(targets):
            while ctx.state.step_count < target:
                result = run_simulation_steps(ctx,min(256,target-ctx.state.step_count))
                for record in result.records:
                    p = record.position
                    if telemetry:
                        bc[record.behavior.value] += 1
                        oc[('success_' if record.success else 'failure_') + ('move' if record.moved else 'stay')] += 1
                        if record.moved:
                            traveled += math.hypot(p[0]-record.previous_position[0],p[1]-record.previous_position[1])*cell
                    reached = reached or edge(p)
                    d = d2(p)
                    if d < best_d: best,best_step,best_d = p,record.step,d
                del result
            if telemetry:
                behavior_counts[j] += [bc[k] for k in behavior_names]
                outcome_counts[j] += [oc[k] for k in outcome_names]
                distances[j,i] = traveled
            positions[j,i] = ipp if target == 0 else ctx.agent.position
            boundary[j,i] = edge(ipp) if target == 0 else reached
        nearest[i],nearest_steps[i],nearest_distance[i] = best,best_step,math.sqrt(best_d)
    offsets=[0]; indices=[]; counts=[]
    for frame in positions:
        x,y=frame.T
        if not np.all(terrain.terrain_grid.valid_mask[y,x]) or np.any(terrain.terrain_grid.inaccessible_mask[y,x]): raise ValueError('Inaccessible snapshot')
        ix,ct=np.unique(y.astype(np.int64)*nc+x,return_counts=True)
        indices.extend(ix); counts.extend(ct); offsets.append(len(indices))
    extra = {}
    if telemetry:
        expected = np.asarray(targets,dtype=np.int64)*len(seeds)
        if not np.array_equal(behavior_counts.sum(axis=1),expected) or not np.array_equal(outcome_counts.sum(axis=1),expected):
            raise ValueError('Telemetry step count mismatch')
        extra = dict(behavior_names=np.asarray(behavior_names), outcome_names=np.asarray(outcome_names), cumulative_behavior_counts=behavior_counts, cumulative_outcome_counts=outcome_counts, cumulative_distance_m=distances, initialization_offset_m=initial_offsets)
    return dict(requested_hours=np.array(hours),target_steps=np.array(targets),elapsed_seconds=np.array([policy.elapsed_seconds(t) for t in targets]),frame_offsets=np.array(offsets),cell_indices=np.array(indices,dtype=np.int64),counts=np.array(counts,dtype=np.int64),num_agents=np.array(len(seeds)),grid_shape=np.array([nr,nc])), dict(xy=nearest,steps=nearest_steps,distance_m=nearest_distance,agent_seeds=np.array(seeds,dtype=np.uint64),**extra), boundary.sum(axis=1)

def read_frame(path, index):
    with np.load(path,allow_pickle=False) as z:
        offsets=z['frame_offsets']; n=int(z['num_agents']); shape=tuple(z['grid_shape'])
        if not 0 <= index < len(offsets)-1: raise IndexError(index)
        a,b=offsets[index:index+2]; ix=z['cell_indices'][a:b]; counts=z['counts'][a:b]
        if counts.sum()!=n or np.any(counts<=0) or np.any(ix<0) or np.any(ix>=math.prod(shape)) or np.any(np.diff(ix)<=0): raise ValueError('Invalid sparse frame')
        return ix,counts/n,shape

def worker(task):
    folder,out,row,truth,settings,code=task
    case=row['case_id']; start=time.perf_counter()
    try:
        manifest=read_json(folder/'manifest.json')
        if manifest['signature'].get('terrain_revision') != TERRAIN_REVISION: raise ValueError('Obsolete terrain; rebuild case map first')
        if any(digest(folder/f)!=manifest['files'][f] for f in FILES): raise ValueError('Map hash mismatch')
        validate_saved_terrain(folder/'terrain.npz')
        signature={'settings':settings,'map':digest(folder/'manifest.json'),'input':row,'truth':truth,'code':code,'numpy':np.__version__}
        run_id=hashlib.sha256(json.dumps(signature,sort_keys=True).encode()).hexdigest()[:24]
        dest=out/case/run_id
        if dest.exists():
            m=read_json(dest/'manifest.json')
            if m['signature']!=signature or any(digest(dest/f)!=m['files'][f] for f in OUTPUTS): raise ValueError('Existing run mismatch; preserve before retry')
            return {'case_id':case,'status':'reused','run_id':run_id}
        terrain=load_case(folder); assessment=assess(terrain,row,truth)
        if not assessment['runnable']: return {'case_id':case,'status':'excluded','reason':'IPP inaccessible or outside'}
        found=terrain.grid_spec.to_projected(float(truth['found_lon']),float(truth['found_lat']))
        simulation_start=time.perf_counter()
        sparse,nearest,boundary=simulate(terrain,tuple(assessment['ipp_xy']),found,settings)
        simulation_seconds=time.perf_counter()-simulation_start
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
            work.rename(dest)
        return {'case_id':case,'status':'built','run_id':run_id}
    except Exception as exc: return {'case_id':case,'status':'failed','error':f'{type(exc).__name__}: {exc}','traceback':traceback.format_exc()}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--preset',choices=PRESETS,default='smoke')
    p.add_argument('--resolution',choices=['eval-10m','paper-6.67m']); p.add_argument('--agents',type=int); p.add_argument('--hours',type=float); p.add_argument('--interval',type=float); p.add_argument('--seed',type=int,default=42); p.add_argument('--workers',type=int,default=1); p.add_argument('--pmf',type=Path)
    group=p.add_mutually_exclusive_group(required=True); group.add_argument('--all',action='store_true'); group.add_argument('--smoke',action='store_true'); group.add_argument('--case-id',action='append')
    a=p.parse_args(); res,n,h,dt=PRESETS[a.preset]; res=a.resolution or res
    settings={'resolution':res,'agents':n if a.agents is None else a.agents,'hours':hours_for(h if a.hours is None else a.hours,dt if a.interval is None else a.interval),'seed':a.seed,'pmf':dict(_prepare_pmf(read_json(a.pmf) if a.pmf else PMF))}
    generate_agent_seeds(a.seed,settings['agents'])
    if a.workers<1: p.error('workers must be positive')
    base=a.root/'data/evaluation/yosemite/experiment-v2'; maps=a.root/'data/processed/yosemite/experiment-terrain/case-maps'/res; out=base/'runs'/res; out.mkdir(parents=True,exist_ok=True)
    inputs={r['case_id']:r for r in rows(base/'cases_input.csv')}; truth={r['case_id']:r for r in rows(base/'cases_ground_truth.csv')}
    if set(inputs)!=set(truth): raise ValueError('Cohort mismatch')
    ids=sorted(inputs) if a.all else ['YOSAR-2000-20000942','YOSAR-2000-20001009'] if a.smoke else list(dict.fromkeys(a.case_id))
    if any(i not in inputs for i in ids): p.error('Unknown case ID')
    app=Path(__file__).resolve().parents[1]; code={str(f.relative_to(app)):digest(f) for f in sorted((app/'abm_reproduction').rglob('*.py')) if not f.name.startswith('test_')}; code[Path(__file__).name]=digest(Path(__file__)); code['build_experiment_maps.py']=digest(Path(__file__).with_name('build_experiment_maps.py'))
    tasks=[(maps/i,out,inputs[i],truth[i],settings,code) for i in ids]; results=[]
    started=time.perf_counter()
    def consume(iterator):
        for r in iterator:
            results.append(r)
            elapsed=time.perf_counter()-started; done=len(results)
            eta=elapsed/done*(len(tasks)-done)
            print(f"PROGRESS: {done}/{len(tasks)} | {r['case_id']} | {r['status']} | elapsed {elapsed:.1f}s | ETA ~{eta:.1f}s",flush=True)
            if r['status']=='failed': print(r.get('traceback',r.get('error')),flush=True)
    if a.workers==1: consume(map(worker,tasks))
    else:
        with ProcessPoolExecutor(max_workers=a.workers) as pool:
            futures={pool.submit(worker,t):t[2]['case_id'] for t in tasks}
            def completed():
                for f in as_completed(futures):
                    try: yield f.result()
                    except Exception as exc: yield {'case_id':futures[f],'status':'failed','error':str(exc),'traceback':traceback.format_exc()}
            consume(completed())
    order={case:i for i,case in enumerate(ids)}
    results.sort(key=lambda r:order[r['case_id']])
    tag=hashlib.sha256(json.dumps([ids,settings],sort_keys=True).encode()).hexdigest()[:16]
    write_json(out/f'summary-{tag}.json',results)
    failed=sum(r['status']=='failed' for r in results); print(f'EXPERIMENT: {len(results)} cases; {failed} failed')
    if failed: raise SystemExit(1)

if __name__=='__main__': main()
