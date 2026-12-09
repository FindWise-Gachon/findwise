"""Read-only evaluation of experiment-v1 runs; fixed-time, not observed find-time."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scipy.spatial.distance import cdist
from app.evaluation.build_experiment_maps import ROOT, digest, read_json
from app.map_module.grid_spec import GridSpec

AREAS = (0.1, 0.5, 1, 5, 10, 25)
RADII = (100, 250, 500, 1000)

def energy(xy, found):
    a = np.linalg.norm(xy-found, axis=1).mean()
    b = sum(cdist(xy[i:i+256], xy).sum() for i in range(0,len(xy),256))/len(xy)**2
    return float(max(0, 2*a-b))

def centers(grid, ix):
    return np.column_stack((grid.origin_x+(ix%grid.columns+.5)*grid.cell_size_m, grid.origin_y-(ix//grid.columns+.5)*grid.cell_size_m))

def frame_metrics(ix, counts, n, grid, found, found_cell):
    # Zero-probability cells are not prioritized. Ties use fractional inclusion.
    area = grid.cell_size_m**2/1e6
    dist = np.linalg.norm(centers(grid,ix)-found,axis=1)
    result = {'occupied_cells':len(ix),'mass':float(counts.sum()/n),'expected_distance_m':float(np.dot(counts,dist)/n),'min_distance_m':float(dist.min())}
    for r in RADII: result[f'mass_within_{r}m']=float(counts[dist<=r].sum()/n)
    target = None if found_cell is None else found_cell[1]*grid.columns+found_cell[0]
    matches = np.flatnonzero(ix==target) if target is not None else []
    c = int(counts[matches[0]]) if len(matches) else 0
    higher = int(np.sum(counts>c)); tied = int(np.sum(counts==c))
    result.update(found_probability=None if target is None else c/n, rank_best=higher+1 if c else None, rank_worst=higher+tied if c else None, required_area_km2=(higher+tied)*area if c else None)
    for budget in AREAS:
        k=math.floor(budget/area+1e-9)
        result[f'recall_at_{budget:g}km2']=None if target is None else float(np.clip((k-higher)/tied,0,1)) if c else 0.0
    return result

def evaluate(folder):
    m=read_json(folder/'manifest.json'); sig=m['signature']; settings=sig['settings']
    for name in ('grid.json','timeline.json','probability_map.npz','nearest.npz','statistics.json'):
        if digest(folder/name)!=m['files'][name]: raise ValueError(f'Hash mismatch: {name}')
    grid=GridSpec.load(folder/'grid.json'); stats=read_json(folder/'statistics.json'); assess=stats['assessment']; truth=sig['truth']
    found=np.array(grid.to_projected(float(truth['found_lon']),float(truth['found_lat'])))
    key=hashlib.sha256(json.dumps({'settings':settings,'code':sig['code'],'numpy':sig['numpy']},sort_keys=True).encode()).hexdigest()[:16]
    base={'case_id':folder.parent.name,'run_id':folder.name,'condition_id':key,'resolution':settings['resolution'],'seed':settings['seed'],'agents':settings['agents'],'paper_compatible':assess['paper_compatible'],'found_in_grid':assess['found_xy'] is not None,'found_accessible':assess['found_accessible']}
    frames=[]
    with np.load(folder/'probability_map.npz',allow_pickle=False) as z:
        n=int(z['num_agents']); offsets=z['frame_offsets']; hours=z['requested_hours']; ix=z['cell_indices']; ct=z['counts']
        if n!=settings['agents'] or n<=0 or tuple(z['grid_shape'])!=grid.shape or list(hours)!=settings['hours'] or len(offsets)!=len(hours)+1 or offsets[0]!=0 or offsets[-1]!=len(ix) or len(ix)!=len(ct) or np.any(np.diff(offsets)<=0): raise ValueError('Invalid frame structure')
        for j,h in enumerate(hours):
            a,b=offsets[j:j+2]; i,c=ix[a:b],ct[a:b]
            if c.sum()!=n or np.any(c<=0) or np.any(i<0) or np.any(i>=grid.cell_count) or np.any(np.diff(i)<=0): raise ValueError('Invalid frame')
            frames.append(dict(base,hour=float(h),boundary_agents=stats['boundary_agents'][j],**frame_metrics(i,c,n,grid,found,assess['found_xy'])))
    with np.load(folder/'nearest.npz',allow_pickle=False) as z:
        xy=z['xy']; d=z['distance_m']; steps=z['steps']
        if xy.shape!=(n,2) or d.shape!=(n,) or steps.shape!=(n,) or np.any(xy<0) or np.any(xy[:,0]>=grid.columns) or np.any(xy[:,1]>=grid.rows) or np.any(steps<0): raise ValueError('Invalid nearest structure')
        points=centers(grid,xy[:,1]*grid.columns+xy[:,0]); expected=np.linalg.norm(points-found,axis=1)
        if not np.allclose(d,expected,rtol=0,atol=1e-6): raise ValueError('Nearest distance mismatch')
        case=dict(base,energy_m=energy(points,found),nearest_mean_m=float(d.mean()),nearest_median_m=float(np.median(d)),nearest_min_m=float(d.min()),ipp_distance_m=assess['distance_m'],runtime_seconds=stats['runtime_seconds'])
    return case,frames

def write_csv(path, rows):
    if not rows: return
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def aggregate(rows, timed):
    groups={}
    for r in rows:
        for cohort in ('all_runnable','paper_compatible'):
            if cohort=='paper_compatible' and not r['paper_compatible']: continue
            key=(r['condition_id'],cohort,r.get('hour') if timed else None)
            groups.setdefault(key,[]).append(r)
    output=[]
    for (condition,cohort,h), rs in sorted(groups.items()):
        if len({r['case_id'] for r in rs})!=len(rs): raise ValueError('Duplicate case within condition; select one run per case')
        for metric in rs[0]:
            if metric in ('hour','seed','agents','paper_compatible','found_in_grid','found_accessible'): continue
            vals=[r[metric] for r in rs if isinstance(r[metric],(float,int)) and not isinstance(r[metric],bool)]
            if not vals: continue
            output.append(dict(condition_id=condition,cohort=cohort,hour=h,metric=metric,cases_total=len(rs),cases_valid=len(vals),mean=float(np.mean(vals)),median=float(np.median(vals)),std=float(np.std(vals)),minimum=float(min(vals)),maximum=float(max(vals))))
    return output

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--summary',type=Path,action='append'); p.add_argument('--output',type=Path); a=p.parse_args()
    base=a.root/'data/evaluation/yosemite/experiment-v2'; runs=base/'runs'; out=a.output or base/'analysis'; out.mkdir(parents=True,exist_ok=True)
    folders=sorted({s.parent/r['case_id']/r['run_id'] for s in a.summary for r in read_json(s) if r['status'] in ('built','reused')}) if a.summary else sorted(p.parent for p in runs.glob('*/*/*/manifest.json'))
    cases=[]; frames=[]; failures=[]
    for folder in folders:
        try:
            c,f=evaluate(folder); cases.append(c); frames.extend(f)
        except Exception as e: failures.append({'path':str(folder),'error':str(e)})
    if not cases: raise ValueError(f'No valid runs: {failures}')
    ca=aggregate(cases,False); fa=aggregate(frames,True)
    for name,rs in [('case_metrics',cases),('frame_metrics',frames),('case_aggregate',ca),('frame_aggregate',fa)]: write_csv(out/(name+'.csv'),rs)
    (out/'evaluation.json').write_text(json.dumps({'cases':cases,'frames':frames,'case_aggregate':ca,'frame_aggregate':fa,'failures':failures,'time_basis':'fixed simulation hours; observed elapsed time unverified','tie_policy':'fractional positive-probability ties; zero cells not searched'},indent=2,allow_nan=False),encoding='utf-8')
    print(f'EVALUATION: {len(cases)} runs; {len(frames)} frames; {len(failures)} failed')
    if failures: raise SystemExit(1)

if __name__=='__main__': main()
