"""Audit duration-based candidates; never publish a spatially unverified final cohort."""
import argparse
import csv
import hashlib
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

FIELDS = ('DateTimeLa','DateTimeIn','DateTimeSu','DateTIme_1','TotalTimeM','TotalSearc')

def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    result = {r['case_id']: r for r in rows}
    if not rows or len(result) != len(rows):
        raise ValueError(f'Empty or duplicate IDs: {path}')
    return result

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def number(v):
    return type(v) in (int,float) and math.isfinite(v)

def date_match(start,end,duration):
    return all(map(number,(start,end,duration))) and abs((end-start)/86400000-duration/24)<1

def write_csv(path, rows, fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)

def main(root):
    raw=root/'data/raw/yosemite/incidents'; base=root/'data/evaluation/yosemite/experiment-v2'
    meta=json.loads((raw/'metadata.json').read_text(encoding='utf-8'))
    inputs=read_csv(base/'cases_input.csv'); truth=read_csv(base/'cases_ground_truth.csv')
    if inputs.keys()!=truth.keys(): raise ValueError('Input/truth IDs differ')
    layers={}; hashes={}
    for name in ('missing','located'):
        path=raw/f'{name}.geojson'; hashes[name]=digest(path)
        if hashes[name]!=meta['layers'][name]['sha256']: raise ValueError(f'{name} hash mismatch')
        features=json.loads(path.read_text(encoding='utf-8'))['features']
        if len(features)!=meta['layers'][name]['record_count']: raise ValueError('Record count mismatch')
        idx=defaultdict(list)
        for f in features:
            p=f['properties']; idx[f"YOSAR-{int(p['IncidYear'])}-{int(p['CaseNumber'])}"].append(p)
        layers[name]=idx
    from pyproj import Geod
    geod=Geod(ellps='WGS84'); rows=[]
    for cid,c in sorted(inputs.items()):
        m,l=layers['missing'][cid],layers['located'][cid]
        if len(m)!=1 or len(l)!=1: raise ValueError(f'Nonunique match: {cid}')
        p,q=m[0],l[0]; a,b=p.get('TotalTimeM'),p.get('TotalSearc')
        status=('layer_mismatch' if any(p.get(k)!=q.get(k) for k in FIELDS) else 'missing_or_non_numeric' if not all(map(number,(a,b))) else 'negative' if min(a,b)<0 else 'search_exceeds_missing' if b>a else 'consistent_candidate')
        group='time_invalid' if status!='consistent_candidate' else 'within_24h' if a<=24 else 'over_24h'
        t=truth[cid]; _,_,distance=geod.inv(float(c['ipp_lon']),float(c['ipp_lat']),float(t['found_lon']),float(t['found_lat']))
        if not math.isfinite(distance): raise ValueError(f'Invalid coordinates: {cid}')
        rows.append(dict(case_id=cid,group=group,status=status,TotalTimeM=a,TotalSearc=b,last_seen_date_match=date_match(p.get('DateTimeLa'),p.get('DateTIme_1'),a),initiated_date_match=date_match(p.get('DateTimeIn'),p.get('DateTIme_1'),b),zero_search=b==0,zero_missing=a==0,ipp_type=c['ipp_type'],party='solo' if int(c['number_of_subjects'])==1 else 'group',behavior=p.get('LostPerson'),ipp_classification=c['ipp_classification'],incident_year=c['incident_year'],distance_m=distance,verified_ipp_hours=None))
    out=base/'cohort_selection'; out.mkdir(parents=True,exist_ok=True)
    selected=[r for r in rows if r['group']=='within_24h']; excluded=[r for r in rows if r['group']!='within_24h']
    for name,data in [('all_cases',rows),('within-24h-candidates',selected),('excluded_time',excluded)]: write_csv(out/f'{name}.csv',data,list(rows[0]))
    stats={}; distributions=[]
    for group in ('within_24h','over_24h','time_invalid'):
        subset=[r for r in rows if r['group']==group]; d=[r['distance_m'] for r in subset]
        stats[group]=dict(n=len(subset),distance_mean_m=statistics.mean(d) if d else None,distance_median_m=statistics.median(d) if d else None,distance_min_m=min(d) if d else None,distance_max_m=max(d) if d else None,last_seen_date_matches=sum(r['last_seen_date_match'] for r in subset),zero_search=sum(r['zero_search'] for r in subset),zero_missing=sum(r['zero_missing'] for r in subset),distance_under_1km=sum(v<1000 for v in d))
        for field in ('party','ipp_type','behavior','ipp_classification','incident_year','status'):
            for value,n in sorted(Counter(str(r[field]) for r in subset).items()): distributions.append(dict(group=group,field=field,value=value,count=n,denominator=len(subset),percent=100*n/len(subset)))
    write_csv(out/'group_distributions.csv',distributions,['group','field','value','count','denominator','percent'])
    summary=dict(unit_status='hours_inferred_not_officially_confirmed',selection='0 <= TotalSearc <= TotalTimeM <= 24; identical time fields across layers',verified_ipp_cases=0,spatial_validation='pending',raw_sha256=hashes,input_sha256=digest(base/'cases_input.csv'),truth_sha256=digest(base/'cases_ground_truth.csv'),groups=stats)
    (out/'selection_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2)); print('CANDIDATE AUDIT PASS (not final cohort):',out)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--root',type=Path,default=Path.cwd()); main(parser.parse_args().root.resolve())
