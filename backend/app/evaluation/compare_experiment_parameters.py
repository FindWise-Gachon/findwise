"""Small paired parameter study; run from repository root with PYTHONPATH=backend."""
import argparse
import hashlib
import json
import time
from pathlib import Path
import numpy as np
from app.evaluation.run_experiment import (ROOT, PMF, hours_for, load_case, assess,
    digest, FILES, TERRAIN_REVISION, validate_saved_terrain, rows, read_json)
from app.abm_reproduction.ensemble_runner import run_ensemble, generate_agent_seeds
from app.evaluation.evaluate_experiment import frame_metrics, write_csv

CASES = ('YOSAR-2001-20011458','YOSAR-2008-20084101','YOSAR-2000-20003861')
SIZES = (100,250,500,1000)


def distribution(points, grid, bin_m):
    # Shared projected coordinate bins, independent of native grid resolution.
    x = grid.origin_x + (points[:,0]+.5)*grid.cell_size_m
    y = grid.origin_y - (points[:,1]+.5)*grid.cell_size_m
    keys, counts = np.unique(np.floor(np.column_stack((x,y))/bin_m).astype(np.int64),axis=0,return_counts=True)
    return {tuple(k):int(c)/len(points) for k,c in zip(keys,counts)}


def compare(p,q,area_km2,bin_m):
    keys=sorted(p.keys() | q.keys())
    a=np.array([p.get(k,0.) for k in keys]); b=np.array([q.get(k,0.) for k in keys]); m=(a+b)/2
    def kl(x):
        positive=x>0
        return float(np.sum(x[positive]*np.log2(x[positive]/m[positive])))
    # Deterministic tie break; only occupied bins are included.
    k=max(1,int(area_km2*1e6/bin_m**2))
    def top(d): return set(sorted(d,key=lambda x:(-d[x],x))[:k])
    u,v=top(p),top(q)
    return dict(jsd_bits=(kl(a)+kl(b))/2,tv=float(np.abs(a-b).sum()/2),top_area_jaccard=len(u&v)/len(u|v))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--stage',choices=['agents','resolution','seed','long'],required=True)
    p.add_argument('--agents',type=int,choices=SIZES,default=500); p.add_argument('--resolution',choices=['eval-10m','paper-6.67m'],default='eval-10m')
    p.add_argument('--hours',type=float,default=6); p.add_argument('--case-id',action='append'); p.add_argument('--bin-m',type=float,default=100)
    a=p.parse_args(); hours=hours_for(a.hours,1)
    if not np.isfinite(a.bin_m) or a.bin_m<=0: p.error('Positive finite bin size required')
    ids=list(dict.fromkeys(a.case_id or (CASES[:1] if a.stage in ('seed','long') else CASES)))
    base=a.root/'data/evaluation/yosemite/experiment-v2'; maps=a.root/'data/processed/yosemite/experiment-terrain/case-maps'
    inputs={r['case_id']:r for r in rows(base/'cases_input.csv')}; truth={r['case_id']:r for r in rows(base/'cases_ground_truth.csv')}
    if set(inputs)!=set(truth) or any(i not in inputs for i in ids): p.error('Invalid cohort or case IDs')
    app=Path(__file__).resolve().parents[1]
    code={str(f.relative_to(app)):digest(f) for f in sorted((app/'abm_reproduction').rglob('*.py')) if not f.name.startswith('test_')}
    for name in ('compare_experiment_parameters.py','run_experiment.py','build_experiment_maps.py','evaluate_experiment.py'):
        code[name]=digest(Path(__file__).with_name(name))
    out=base/'parameter-study'; cache=out/'cache'; cache.mkdir(parents=True,exist_ok=True)
    timings=[]; metrics=[]; comparisons=[]
    def get(case,res,seed,n):
        folder=maps/res/case; manifest=read_json(folder/'manifest.json')
        if manifest['signature'].get('terrain_revision')!=TERRAIN_REVISION or any(digest(folder/f)!=manifest['files'][f] for f in FILES): raise ValueError(f'Invalid map: {folder}')
        validate_saved_terrain(folder/'terrain.npz'); terrain=load_case(folder); assessment=assess(terrain,inputs[case],truth[case])
        if not assessment['runnable'] or not assessment['found_accessible']: raise ValueError(f'Case not eligible: {case} {res}')
        grid=terrain.grid_spec; signature=dict(case=case,res=res,seed=seed,hours=hours,pmf=PMF,map=digest(folder/'manifest.json'),input=inputs[case],code=code,numpy=np.__version__)
        key=hashlib.sha256(json.dumps(signature,sort_keys=True).encode()).hexdigest()[:24]
        start=time.perf_counter(); reused=False
        for size in sorted(set([n]+[s for s in SIZES if s>=n])):
            path=cache/f'{key}-{size}.npz'; meta=path.with_suffix('.json')
            if path.exists() and meta.exists():
                info=read_json(meta)
                if digest(path)!=info['sha256']: raise ValueError(f'Corrupt cache {path}')
                with np.load(path,allow_pickle=False) as z:
                    pos=z['positions']; seeds=z['seeds']; boundary=z['boundary']
                if pos.shape!=(len(hours),size,2) or boundary.shape!=(len(hours),size) or tuple(seeds)!=generate_agent_seeds(seed,size): raise ValueError('Cache structure mismatch')
                reused=True; break
        else:
            size=n; path=cache/f'{key}-{size}.npz'; meta=path.with_suffix('.json')
            result=run_ensemble(terrain,ipp=tuple(assessment['ipp_xy']),pmf=PMF,master_seed=seed,num_agents=n,hours=hours)
            pos=result.positions; boundary=result.boundary_reached
            tmp=path.with_suffix('.tmp.npz'); np.savez_compressed(tmp,positions=pos,boundary=boundary,seeds=np.array(result.agent_seeds,dtype=np.uint64)); tmp.replace(path)
            meta.write_text(json.dumps(dict(sha256=digest(path),signature=signature)),encoding='utf-8')
        elapsed=time.perf_counter()-start
        timings.append(dict(case_id=case,resolution=res,seed=seed,requested_agents=n,cached_agents=size,reused=reused,wall_s=elapsed))
        print(f'{case} {res} seed={seed} n={n} cache={reused} {elapsed:.1f}s',flush=True)
        found=np.array(grid.to_projected(float(truth[case]['found_lon']),float(truth[case]['found_lat'])))
        return pos[:,:n],boundary[:,:n],grid,found,assessment['found_xy']
    for case in ids:
        if a.stage=='agents':
            pos,b,g,f,fc=get(case,'eval-10m',42,1000)
            conditions=[(f'n{n}',pos[:,:n],b[:,:n],g,f,fc) for n in SIZES]
            reference=conditions[-1]
        elif a.stage=='resolution':
            conditions=[(r,*get(case,r,42,a.agents)) for r in ('eval-10m','paper-6.67m')]; reference=conditions[0]
        elif a.stage=='seed':
            conditions=[(str(s),*get(case,a.resolution,s,a.agents)) for s in (42,43,44)]; reference=conditions[0]
        else:
            pos,b,g,f,fc=get(case,a.resolution,42,1000)
            conditions=[(f'n{n}',pos[:,:n],b[:,:n],g,f,fc) for n in sorted(set((a.agents,1000)))]; reference=conditions[-1]
        for label,pos,b,g,f,fc in conditions:
            for j,h in enumerate(hours):
                xy=pos[j]; n=len(xy); ix,ct=np.unique(xy[:,1]*g.columns+xy[:,0],return_counts=True)
                metrics.append(dict(case_id=case,condition=label,hour=h,agents=n,boundary_fraction=float(b[j].mean()),**frame_metrics(ix,ct,n,g,f,fc)))
                for bin_m in sorted(set((a.bin_m,250.))):
                    d=distribution(xy,g,bin_m); ref=distribution(reference[1][j],reference[3],bin_m)
                    comparisons.append(dict(case_id=case,condition=label,reference=reference[0],hour=h,bin_m=bin_m,top_area_km2=1.,**compare(d,ref,1.,bin_m)))
    from datetime import datetime,timezone
    dest=out/(a.stage+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')); dest.mkdir()
    for name,data in [('frame_metrics',metrics),('distribution_comparison',comparisons),('timings',timings)]: write_csv(dest/(name+'.csv'),data)
    (dest/'settings.json').write_text(json.dumps(dict(stage=a.stage,cases=ids,hours=hours,agents=a.agents,resolution=a.resolution,pmf=PMF,code=code,numpy=np.__version__,note='Nested samples; 1000 agents is a reference, not truth. Native-cell metrics are resolution dependent.'),indent=2),encoding='utf-8')
    print(f'PARAMETER STUDY PASS: {dest}',flush=True)

if __name__=='__main__': main()
