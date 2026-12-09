"""Offline YOSAR duration audit. Never treats last-seen duration as verified IPP time."""
import argparse
import csv
import json
import math
import statistics as st
from pathlib import Path
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parents[3] if len(Path(__file__).resolve().parents) > 3 else Path.cwd()
FIELDS = ('DateTimeLa','DateTimeIn','DateTimeSu','DateTIme_1','TotalTimeM','TotalSearc')
HOURS = (6,12,18,24,30,36,48,60,72,96,100)
SOURCE = 'https://services5.arcgis.com/ZY2TU3F6m1lSbSrn/ArcGIS/rest/services/YOSAR_MissingPersonData_v1/FeatureServer/layers'

def number(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)

def index(path):
    result = defaultdict(list)
    for f in json.loads(path.read_text(encoding='utf-8'))['features']:
        p = f['properties']
        if number(p.get('IncidYear')) and number(p.get('CaseNumber')):
            result[f"YOSAR-{int(p['IncidYear'])}-{int(p['CaseNumber'])}"].append(p)
    return result

def date_match(start,end,duration):
    if not all(map(number,(start,end,duration))):
        return None
    return abs((end-start)/86400000-duration/24)<1

def write(path, rows, fields):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)

def audit(raw, inputs, out):
    m,l=(index(raw/f'{s}.geojson') for s in ('missing','located'))
    with inputs.open(encoding='utf-8-sig',newline='') as f:
        cases=list(csv.DictReader(f))
    ids=[r['case_id'] for r in cases]
    if not ids or len(ids)!=len(set(ids)):
        raise ValueError('Empty or duplicate cohort IDs')
    rows=[]
    for c in cases:
        cid=c['case_id']
        if len(m[cid])!=1 or len(l[cid])!=1:
            raise ValueError(f'{cid}: expected one record per layer')
        p,q=m[cid][0],l[cid][0]
        a,b=p.get('TotalTimeM'),p.get('TotalSearc')
        equal=all(p.get(k)==q.get(k) for k in FIELDS)
        last=date_match(p.get('DateTimeLa'),p.get('DateTIme_1'),a)
        initiated=date_match(p.get('DateTimeIn'),p.get('DateTIme_1'),b)
        search=date_match(p.get('DateTimeSu'),p.get('DateTIme_1'),b)
        status=('layer_mismatch' if not equal else 'missing_or_non_numeric' if not all(map(number,(a,b))) else 'negative' if min(a,b)<0 else 'search_exceeds_missing' if b>a else 'consistent_candidate')
        ipp=p.get('IPPType')
        rows.append(dict(case_id=cid,ipp_type=ipp,group_type='solo' if p.get('NumberofSu')==1 else 'group',status=status,layer_match=equal,**{k:p.get(k) for k in FIELDS},**{f'located_{k}':q.get(k) for k in FIELDS},last_seen_date_match=last,initiated_date_match=initiated,search_date_match=search,zero_search=b==0,zero_missing=a==0,ipp_time_status='plausible_lkp_proxy' if status=='consistent_candidate' and last is True and a>0 and ipp=='LKP' else 'ambiguous_or_invalid',verified_ipp_hours=None))
    out.mkdir(parents=True,exist_ok=True)
    fields=list(rows[0]); write(out/'case_time_details.csv',rows,fields)
    write(out/'invalid_time_cases.csv',[r for r in rows if r['status']!='consistent_candidate' or r['last_seen_date_match'] is not True or r['initiated_date_match'] is not True or r['zero_search'] or r['zero_missing']],fields)
    valid=[r for r in rows if r['status']=='consistent_candidate']
    groups={'all_consistent':valid,'last_seen_date_consistent':[r for r in valid if r['last_seen_date_match'] is True and r['TotalTimeM']>0],'lkp_proxy':[r for r in valid if r['ipp_time_status']=='plausible_lkp_proxy'],'pls_consistent':[r for r in valid if r['ipp_type']=='PLS'],'solo':[r for r in valid if r['group_type']=='solo'],'group':[r for r in valid if r['group_type']=='group']}
    coverage=[]; percentiles=[]; stats=[]
    for name,group in groups.items():
        for field in ('TotalTimeM','TotalSearc'):
            vals=sorted(r[field] for r in group)
            if not vals: continue
            stats.append(dict(group=name,field=field,n=len(vals),minimum=min(vals),maximum=max(vals),mean=st.mean(vals),median=st.median(vals),std=st.pstdev(vals)))
            for pct in (25,50,70,75,80,85,90,95):
                percentiles.append(dict(group=name,field=field,percentile=pct,hours=vals[math.ceil(len(vals)*pct/100)-1]))
            prev=0
            for h in HOURS:
                selected=[r for r in group if r[field]<=h]; n=len(selected)
                coverage.append(dict(group=name,field=field,hours=h,count=n,denominator=len(group),percent=100*n/len(group),percent_all=100*n/len(rows),additional= n-prev)); prev=n
                if name in ('all_consistent','lkp_proxy'):
                    write(out/'cohorts'/f'{name}_{field}_within_{h}h.csv',selected,fields)
    for filename,data in [('duration_coverage.csv',coverage),('duration_percentiles.csv',percentiles),('subgroup_statistics.csv',stats)]:
        write(out/filename,data,list(data[0]))
    summary=dict(source=SOURCE,unit_status='hours_inferred_not_officially_confirmed',field_definitions={'TotalTimeM':'last seen to located','TotalSearc':'incident initiated to located'},date_mapping_status='DateTimeLa and DateTimeIn inferred from truncated names; DateTIme_1 treated as located candidate; DateTimeSu alternative checked',candidate_cases=len(rows),status_counts=dict(Counter(r['status'] for r in rows)),group_counts={k:len(v) for k,v in groups.items()},verified_ipp_cases=0,date_matches={k:dict(Counter(str(r[k]) for r in valid)) for k in ('last_seen_date_match','initiated_date_match','search_date_match')},zero_search=sum(r['zero_search'] for r in valid))
    (out/'time_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    (out/'time_field_audit.json').write_text(json.dumps({k:summary[k] for k in ('source','unit_status','field_definitions','date_mapping_status')},indent=2),encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots()
    for name in ('all_consistent','lkp_proxy','pls_consistent'):
        subset=[r for r in coverage if r['group']==name and r['field']=='TotalTimeM']
        if subset: ax.plot([r['hours'] for r in subset],[r['percent'] for r in subset],marker='o',label=name)
    ax.set(xlabel='Assumed hours since last seen',ylabel='Coverage within subgroup (%)',ylim=(0,105)); ax.legend(); fig.tight_layout(); fig.savefig(out/'cumulative_duration.png',dpi=150); plt.close(fig)
    fig,ax=plt.subplots(); ax.hist([r['TotalTimeM'] for r in valid],bins=[0,6,12,24,36,48,72,100,float(max(101,max(r['TotalTimeM'] for r in valid)+1))]); ax.set(xlabel='Assumed hours since last seen',ylabel='Cases'); fig.tight_layout(); fig.savefig(out/'duration_histogram.png',dpi=150); plt.close(fig)
    print(json.dumps(summary,indent=2))
    print('HOURS | ALL CONSISTENT | LKP PROXY | PLS CONSISTENT')
    for h in HOURS:
        print(h, '|', ' | '.join(f"{r['count']}/{r['denominator']} ({r['percent']:.1f}%)" for r in coverage if r['hours']==h and r['field']=='TotalTimeM' and r['group'] in ('all_consistent','lkp_proxy','pls_consistent')))
    print('TIME AUDIT PASS (not verified IPP time):',out)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--raw',type=Path,default=ROOT/'data/raw/yosemite/incidents')
    p.add_argument('--inputs',type=Path,default=ROOT/'data/evaluation/yosemite/experiment-v2/cases_input.csv')
    p.add_argument('--output',type=Path,default=ROOT/'data/evaluation/yosemite/experiment-v2/time_analysis')
    a=p.parse_args(); audit(a.raw,a.inputs,a.output)
