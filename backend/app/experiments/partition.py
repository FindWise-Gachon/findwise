"""Deterministic, stratified allocation of outstanding cases to separate runs."""
import argparse
import csv
import random
from collections import defaultdict
from pathlib import Path
from .paths import ROOT, ExperimentPaths, safe_name, atomic_json
from .pipeline import cohort_ids
from .status import discover


def allocate(ids, groups, parts, seed=42):
    if parts < 1 or parts > len(ids) or len(set(ids)) != len(ids):
        raise ValueError('Invalid partition size or duplicate IDs')
    strata=defaultdict(list)
    for cid in sorted(ids): strata[groups.get(cid, ('unknown',))].append(cid)
    rng=random.Random(seed)
    for members in strata.values(): rng.shuffle(members)
    order=[]
    while any(strata.values()):
        for key in sorted(strata):
            if strata[key]: order.append(strata[key].pop())
    return [order[i::parts] for i in range(parts)]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--cohort',required=True)
    p.add_argument('--completed-run',action='append',default=[]); p.add_argument('--parts',type=int,required=True); p.add_argument('--prefix',required=True); p.add_argument('--seed',type=int,default=42)
    a=p.parse_args(); paths=ExperimentPaths(a.root.resolve()); base=paths.cohort/'cohorts'
    ids=cohort_ids(base/(safe_name(a.cohort)+'.csv')); done=set(); settings=None
    from .status import read
    for name in a.completed_run:
        cfg=read(paths.run(name)/'config.json'); common={k:cfg[k] for k in ('settings','code','numpy')}
        if settings is not None and settings!=common: raise ValueError('Completed run conditions differ')
        settings=common
        if not set(cfg['case_ids'])<=set(ids): raise ValueError('Completed run outside cohort')
        done.update(r['case_id'] for r in discover(paths,name) if r['status']=='reused')
    remaining=[i for i in ids if i not in done]; groups={}
    audit=paths.cohort/'cohort_selection/spatial-all/spatial_audit.csv'
    if audit.exists():
        with audit.open(encoding='utf-8-sig',newline='') as f:
            groups={r['case_id']:(r['paper_compatible'],r['time_group']) for r in csv.DictReader(f)}
    chunks=allocate(remaining,groups,a.parts,a.seed)
    names=[safe_name(f'{a.prefix}-{i+1:02d}') for i in range(a.parts)]
    targets=[base/(n+'.csv') for n in names]; report=base/(safe_name(a.prefix)+'-allocation.json')
    if any(x.exists() for x in [*targets,report]): raise FileExistsError('Allocation already exists; choose another prefix')
    for target,chunk in zip(targets,chunks):
        with target.open('x',encoding='utf-8',newline='') as f:
            w=csv.writer(f); w.writerow(['case_id']); w.writerows([i] for i in chunk)
    atomic_json(report,dict(cohort=a.cohort,selected=len(ids),completed=sorted(done),remaining=len(remaining),conditions=settings,seed=a.seed,parts=dict(zip(names,chunks))))
    print(f'PARTITION PASS | selected={len(ids)} completed={len(done)} remaining={len(remaining)} | sizes={[len(c) for c in chunks]}')

if __name__=='__main__': main()
