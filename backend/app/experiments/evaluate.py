"""Evaluate completed experiment runs without rerunning simulation."""
import argparse
import json
from pathlib import Path
import numpy as np
from app.evaluation.evaluate_experiment import evaluate as legacy_evaluate, aggregate, write_csv
from app.map_module.grid_spec import GridSpec
from .paths import ROOT, ExperimentPaths, atomic_json, safe_name, sha256
from .metrics import additional_metrics
from .grid_metadata import write_run_metadata


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def evaluate_case(paths, out, config, r):
    cid, rid = safe_name(r['case_id']), safe_name(r['run_id'])
    folder = out/'cases'/cid/rid
    sig = read(folder/'manifest.json')['signature']
    if sig['settings'] != config['settings'] or sig['input'] != config['inputs'][cid] or sig['truth'] != config['truth'][cid] or sig['code'] != config['code'] or sig['numpy'] != config['numpy']:
        raise ValueError('Run signature mismatch')
    mapdir = paths.case_map(sig['settings']['resolution'],cid)
    if sha256(mapdir/'manifest.json') != sig['map'] or sig['map'] != config['maps'][cid]:
        raise ValueError('Map signature mismatch')
    c, fs = legacy_evaluate(folder)
    meta = write_run_metadata(folder,mapdir,cid,rid)
    if r.get('grid_id', meta['grid_id']) != meta['grid_id']:
        raise ValueError('Grid ID mismatch')
    c['grid_id'] = meta['grid_id']
    grid = GridSpec.load(folder/'grid.json')
    truth = sig['truth']
    found = np.array(grid.to_projected(float(truth['found_lon']),float(truth['found_lat'])))
    with np.load(folder/'probability_map.npz',allow_pickle=False) as z:
        offsets, ix, counts = z['frame_offsets'],z['cell_indices'],z['counts']
        for j,f in enumerate(fs):
            a,b = offsets[j:j+2]
            f.update(grid_id=meta['grid_id'], **additional_metrics(ix[a:b],counts[a:b],c['agents'],grid,found,c['found_in_grid']))
    dest=folder/'metrics'; dest.mkdir(exist_ok=True)
    write_csv(dest/'case_metrics.csv',[c]); write_csv(dest/'frame_metrics.csv',fs)
    atomic_json(dest/'evaluation.json',dict(case=c,frames=fs,manifest_sha256=sha256(folder/'manifest.json'),files={n:sha256(dest/n) for n in ('case_metrics.csv','frame_metrics.csv')}))
    return c,fs


def evaluate_run(paths, name, partial=False):
    from .status import discover
    out=paths.run(name); config=read(out/'config.json')
    if partial:
        results=[r for r in discover(paths,name) if r['status'] in ('built','reused')]
    else:
        summary=read(out/'summary.json'); results=summary['results']; ids=[r['case_id'] for r in results]
        if not summary['complete'] or not summary['successful'] or len(ids)!=len(set(ids)) or set(ids)!=set(config['case_ids']) or summary['settings']!=config['settings']:
            raise ValueError('Incomplete or inconsistent simulation summary')
    cases,frames=[],[]
    for r in results:
        if r['status']=='excluded': continue
        if r['status'] not in ('built','reused'): raise ValueError('Unexpected case status')
        c,fs=evaluate_case(paths,out,config,r)
        cases.append(c); frames.extend(fs)
        print(f"EVALUATED {r['case_id']}: {len(fs)} frames",flush=True)
    if not cases:
        raise ValueError('No runnable cases')
    ca,fa = aggregate(cases,False),aggregate(frames,True)
    dest=out/('partial-metrics' if partial else 'metrics'); dest.mkdir(exist_ok=True)
    for key,rows in [('case_metrics',cases),('frame_metrics',frames),('case_aggregate',ca),('frame_aggregate',fa)]:
        write_csv(dest/(key+'.csv'),rows)
    atomic_json(dest/'evaluation.json',dict(cases=cases,frames=frames,case_aggregate=ca,frame_aggregate=fa,excluded=[r for r in results if r['status']=='excluded'],selected_cases=len(config['case_ids']), evaluated_cases=len(cases), partial=partial, evaluated_ids=[c['case_id'] for c in cases],time_basis='fixed elapsed hours from IPP; observed elapsed time unverified',bin_policy='global projected bins; native cell centers assigned to bins; full nominal bin area including boundary portions',tie_policy='fractional positive-probability ties; zero cells not searched'))
    print(f'EVALUATION: {len(cases)} runs; {len(frames)} frames; 0 failed')
    return dest


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--name',required=True)
    p.add_argument('--partial',action='store_true'); a=p.parse_args(); evaluate_run(ExperimentPaths(a.root.resolve()),a.name,a.partial)

if __name__=='__main__': main()
