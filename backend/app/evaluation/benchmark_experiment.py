"""Fresh ABM benchmark using the existing experiment simulation, without touching run caches."""
import argparse
import csv
import json
import math
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

CASES = ('YOSAR-2000-20000942', 'YOSAR-2000-20001009')
CONDITIONS = [('B1','eval-10m',10,1), ('B2','eval-10m',100,1),
              ('B3','eval-10m',500,1), ('B4','paper-6.67m',100,1),
              ('B5','paper-6.67m',500,1), ('B6','eval-10m',500,2),
              ('B7','paper-6.67m',500,2)]

def measure(task):
    import numpy as np
    from app.evaluation.run_experiment import (load_case, assess, simulate, PMF,
        hours_for, read_frame, digest, FILES, TERRAIN_REVISION, validate_saved_terrain)
    root, res, agents, hours, row, truth = task
    folder = root/'data/processed/yosemite/experiment-terrain/case-maps'/res/row['case_id']
    t = time.perf_counter()
    manifest = json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    if manifest['signature'].get('terrain_revision') != TERRAIN_REVISION:
        raise ValueError('Obsolete terrain')
    if any(digest(folder/f) != manifest['files'][f] for f in FILES):
        raise ValueError('Map hash mismatch')
    validate_saved_terrain(folder/'terrain.npz')
    terrain = load_case(folder)
    assessment = assess(terrain,row,truth)
    if not assessment['runnable']:
        raise ValueError('Case not runnable')
    found = terrain.grid_spec.to_projected(float(truth['found_lon']),float(truth['found_lat']))
    load_s = time.perf_counter()-t
    settings = dict(resolution=res,agents=agents,hours=hours_for(hours,.5),seed=42,pmf=PMF)
    t = time.perf_counter()
    sparse, nearest, boundary = simulate(terrain,tuple(assessment['ipp_xy']),found,settings)
    sim_s = time.perf_counter()-t
    t = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)/'probability_map.npz'; q = Path(tmp)/'nearest.npz'
        np.savez_compressed(p,**sparse); np.savez_compressed(q,**nearest)
        for j in range(len(settings['hours'])): read_frame(p,j)
        size = p.stat().st_size+q.stat().st_size
    return dict(case_id=row['case_id'],load_s=load_s,simulation_s=sim_s,
                storage_s=time.perf_counter()-t,bytes=size,
                agent_steps=int(sparse['target_steps'][-1])*agents)

def save_csv(path, records):
    if not records: return
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0])); w.writeheader(); w.writerows(records)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=Path.cwd())
    p.add_argument('--conditions',nargs='+',choices=[c[0] for c in CONDITIONS],default=[c[0] for c in CONDITIONS])
    p.add_argument('--hours',type=float,default=1)
    a=p.parse_args()
    if not math.isfinite(a.hours) or a.hours<=0: p.error('hours must be positive and finite')
    root=a.root.resolve(); base=root/'data/evaluation/yosemite/experiment-v2'
    def read(name):
        with (base/name).open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
    inputs={r['case_id']:r for r in read('cases_input.csv')}; truth={r['case_id']:r for r in read('cases_ground_truth.csv')}
    if set(inputs)!=set(truth): raise ValueError('Cohort mismatch')
    coverage={float(r['hours']):r for r in read('time_analysis/duration_coverage.csv') if r['group']=='all_consistent' and r['field']=='TotalTimeM'}
    out=base/'benchmark'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'); out.mkdir(parents=True)
    results=[]; estimates=[]
    for label,res,n,w in CONDITIONS:
        if label not in a.conditions: continue
        print(f'{label} | {res} | {n} agents | {a.hours:g}h | {w} workers',flush=True)
        tasks=[(root,res,n,a.hours,inputs[c],truth[c]) for c in CASES]
        t=time.perf_counter()
        if w==1: measured=list(map(measure,tasks))
        else:
            with ProcessPoolExecutor(max_workers=w) as pool: measured=list(pool.map(measure,tasks))
        wall=time.perf_counter()-t
        steps=sum(r['agent_steps'] for r in measured)
        rate=steps/wall
        for r in measured: results.append(dict(condition=label,resolution=res,agents=n,workers=w,hours=a.hours,condition_wall_s=wall,aggregate_steps_per_s=rate,**r))
        for h in (24,36,48,72,100):
            # Effective throughput includes map loading and snapshot compression; linear extrapolation only.
            projected=len(inputs)*n*h*(850 if res=='paper-6.67m' else 850*2/3)/rate/3600
            estimates.append(dict(condition=label,resolution=res,agents=n,workers=w,horizon_h=h,cases=len(inputs),seeds=1,estimated_wall_h=projected,proxy_covered_cases=coverage[h]['count'],proxy_denominator=coverage[h]['denominator']))
        save_csv(out/'benchmark_results.csv',results); save_csv(out/'runtime_estimates.csv',estimates)
        print(f'PASS | wall {wall:.2f}s | {rate:.1f} agent-steps/s',flush=True)
    print(f'BENCHMARK PASS: {out}')

if __name__=='__main__': main()
