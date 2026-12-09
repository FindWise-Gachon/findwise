"""Offline, non-destructive merge of committed runs into a new experiment."""
import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from .paths import ROOT, ExperimentPaths, safe_name, sha256, atomic_json
from .pipeline import cohort_ids
from .status import read, REQUIRED
from .simulate import select_cases


def merge(paths, ids, sources, name):
    dest=paths.run(name)
    if dest.exists(): raise FileExistsError('Choose a new destination name')
    ids,inputs,truth=select_cases(paths,case_ids=ids)
    common=None; selected={}; provenance=[]
    for source in sources:
        source=source.resolve(); cfg=read(source/'config.json')
        shared={k:cfg[k] for k in ('settings','code','numpy')}
        if common is not None and common!=shared: raise ValueError('Source experiment conditions differ')
        common=shared
        if not set(cfg['case_ids'])<=set(ids): raise ValueError('Source outside target cohort')
        for cid in cfg['case_ids']:
            safe_name(cid)
            if cfg['inputs'][cid]!=inputs[cid] or cfg['truth'][cid]!=truth[cid]: raise ValueError('Input/truth mismatch: '+cid)
            sig=dict(**common,map=cfg['maps'][cid],input=inputs[cid],truth=truth[cid])
            rid=hashlib.sha256(json.dumps(sig,sort_keys=True).encode()).hexdigest()[:24]
            folder=source/'cases'/cid/rid
            if not folder.exists(): continue
            m=read(folder/'manifest.json')
            if m['signature']!=sig: raise ValueError('Run signature mismatch: '+cid)
            if not set(REQUIRED)<=set(m['files']): raise ValueError('Missing required files')
            for n,h in m['files'].items():
                if Path(n).name!=n or sha256(folder/n)!=h: raise ValueError('File mismatch: '+cid+'/'+n)
            if cid in selected:
                if selected[cid][1]!=rid or selected[cid][2]!=m: raise ValueError('Conflicting duplicate: '+cid)
                continue
            selected[cid]=(folder,rid,m)
        provenance.append(str(source))
    if not selected: raise ValueError('No completed source cases')
    maps={}
    for cid in ids:
        md=paths.case_map(common['settings']['resolution'],cid); m=read(md/'manifest.json')
        for n,h in m['files'].items():
            if Path(n).name!=n or sha256(md/n)!=h: raise ValueError('Local map integrity mismatch: '+cid)
        maps[cid]=sha256(md/'manifest.json')
        if cid in selected and selected[cid][2]['signature']['map']!=maps[cid]: raise ValueError('Local map signature mismatch: '+cid)
    contract=dict(**common,case_ids=ids,inputs=inputs if set(inputs)==set(ids) else {i:inputs[i] for i in ids},truth={i:truth[i] for i in ids},maps=maps)
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix='.merge-',dir=dest.parent))
    try:
        rows=[]
        for cid,(folder,rid,m) in sorted(selected.items()):
            target=tmp/'cases'/cid/rid; target.mkdir(parents=True)
            for n,h in m['files'].items():
                shutil.copy2(folder/n,target/n)
                if sha256(target/n)!=h: raise ValueError('Copy integrity mismatch')
            shutil.copy2(folder/'manifest.json',target/'manifest.json')
            if read(target/'manifest.json')!=m: raise ValueError('Source changed during copy')
            rows.append(dict(case_id=cid,run_id=rid,status='reused',evaluation='pending'))
        atomic_json(tmp/'config.json',contract)
        complete=len(rows)==len(ids)
        atomic_json(tmp/'summary.json',dict(settings=common['settings'],results=rows,complete=complete,successful=complete))
        atomic_json(tmp/'cases/summary.json',rows)
        atomic_json(tmp/'merge_report.json',dict(sources=provenance,selected=len(ids),merged=len(rows),missing=sorted(set(ids)-set(selected))))
        if dest.exists(): raise FileExistsError(dest)
        tmp.rename(dest)
    finally:
        if tmp.exists(): shutil.rmtree(tmp)
    print(f'MERGE PASS | {len(rows)}/{len(ids)} | remaining={len(ids)-len(rows)}')


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--cohort',required=True); p.add_argument('--source',type=Path,action='append',required=True); p.add_argument('--name',required=True)
    p.add_argument('--source-root', type=Path, action='append', help='Portable mode: one project root per source, in matching order')
    a=p.parse_args(); paths=ExperimentPaths(a.root.resolve()); ids=cohort_ids(paths.cohort/'cohorts'/(safe_name(a.cohort)+'.csv'))
    if a.source_root:
        from .portable_merge import portable_merge
        portable_merge(paths,ids,a.source,a.source_root,a.name)
    else:
        merge(paths,ids,a.source,a.name)

if __name__=='__main__': main()
