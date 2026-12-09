"""Compare committed runs, excluding nondeterministic resource measurements."""
import argparse
import json
from pathlib import Path
import numpy as np
from .paths import ROOT, ExperimentPaths, atomic_json
from .status import discover, read


def require(ok, message):
    if not ok:
        raise ValueError(message)


def compare(paths, reference, candidates):
    base = paths.run(reference)
    refs = {r['case_id']: r for r in discover(paths, reference)}
    require(refs and all(r['status']=='reused' and r['evaluation']=='complete' for r in refs.values()), 'Reference incomplete or invalid')
    report=[]
    for name in candidates:
        other=paths.run(name)
        rows={r['case_id']:r for r in discover(paths,name)}
        require(set(rows)==set(refs), f'{name}: case set mismatch')
        for cid,r in refs.items():
            s=rows[cid]
            require(s['status']=='reused' and s['evaluation']=='complete', f'{name}/{cid}: incomplete or invalid')
            require(r['run_id']==s['run_id'], f'{name}/{cid}: run ID mismatch')
            a=base/'cases'/cid/r['run_id']; b=other/'cases'/cid/s['run_id']
            require(read(a/'manifest.json')['signature']==read(b/'manifest.json')['signature'], 'Signature mismatch')
            keys=[]
            for filename in ('probability_map.npz','nearest.npz'):
                with np.load(a/filename,allow_pickle=False) as x, np.load(b/filename,allow_pickle=False) as y:
                    require(set(x.files)==set(y.files), f'{name}/{cid}/{filename}: keys differ')
                    for k in sorted(x.files):
                        require(x[k].dtype==y[k].dtype and np.array_equal(x[k],y[k]), f'{name}/{cid}/{filename}/{k}: mismatch')
                        keys.append(filename+'/'+k)
            for filename in ('grid.json','timeline.json','integration.json','statistics.json'):
                x,y=read(a/filename),read(b/filename)
                if filename=='statistics.json':
                    for k in ('runtime_seconds','timing','resource_usage'):
                        x.pop(k,None); y.pop(k,None)
                require(x==y, f'{name}/{cid}/{filename}: mismatch')
            x,y=read(a/'metrics/evaluation.json'),read(b/'metrics/evaluation.json')
            for e in (x,y):
                e['case'].pop('runtime_seconds',None)
            require(x['case']==y['case'] and x['frames']==y['frames'], f'{name}/{cid}: metrics mismatch')
            report.append(dict(candidate=name,case_id=cid,run_id=r['run_id'],arrays=keys,status='PASS'))
            print(f'PASS | {name} | {cid} | {len(keys)} arrays',flush=True)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--reference',required=True)
    p.add_argument('--candidate',action='append',required=True)
    p.add_argument('--report',type=Path,required=True)
    a=p.parse_args()
    rows=compare(ExperimentPaths(a.root.resolve()),a.reference,a.candidate)
    atomic_json(a.report,dict(reference=a.reference,comparisons=rows))
    print(f'REPRODUCIBILITY PASS | {len(rows)} case comparisons')

if __name__=='__main__': main()
