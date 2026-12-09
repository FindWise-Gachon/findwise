"""Discover committed runs independently of transient execution summaries."""
import argparse
import hashlib
import json
from pathlib import Path
from collections import Counter
from .paths import ROOT, ExperimentPaths, safe_name, sha256

REQUIRED=('grid.json','timeline.json','probability_map.npz','nearest.npz','statistics.json')
def read(p): return json.loads(p.read_text(encoding='utf-8'))

def discover(paths,name):
    out=paths.run(name); config=read(out/'config.json')
    summary=read(out/'summary.json') if (out/'summary.json').exists() else {'results':[]}
    previous={r['case_id']:r for r in summary['results']}
    rows=[]
    for cid in config['case_ids']:
        safe_name(cid)
        sig=dict(settings=config['settings'],map=config['maps'][cid],input=config['inputs'][cid],truth=config['truth'][cid],code=config['code'],numpy=config['numpy'])
        rid=hashlib.sha256(json.dumps(sig,sort_keys=True).encode()).hexdigest()[:24]
        folder=out/'cases'/cid/rid
        r=dict(case_id=cid,run_id=rid,status='pending',evaluation='pending')
        try:
            if folder.exists():
                m=read(folder/'manifest.json')
                if m['signature']!=sig or any(sha256(folder/n)!=m['files'][n] for n in REQUIRED): raise ValueError('Run integrity mismatch')
                if sha256(paths.case_map(sig['settings']['resolution'],cid)/'manifest.json')!=sig['map']: raise ValueError('Map signature mismatch')
                r['status']='reused'
                try:
                    d=folder/'metrics'; e=read(d/'evaluation.json')
                    if e['manifest_sha256']==sha256(folder/'manifest.json') and all(sha256(d/n)==e['files'][n] for n in ('case_metrics.csv','frame_metrics.csv')): r['evaluation']='complete'
                except (OSError,ValueError,KeyError): pass
            elif previous.get(cid,{}).get('status') in ('failed','excluded'):
                r['status']=previous[cid]['status']
        except (OSError,ValueError,KeyError) as exc:
            r.update(status='invalid',error=str(exc))
        rows.append(r)
    return rows

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--name',required=True); a=p.parse_args()
    rows=discover(ExperimentPaths(a.root.resolve()),a.name)
    print(json.dumps(dict(selected=len(rows),simulation=dict(Counter(r['status'] for r in rows)),evaluation=dict(Counter(r['evaluation'] for r in rows)),cases=rows),indent=2))

if __name__=='__main__': main()
