"""Publish evaluation cohorts from the completed all-case spatial audit; no simulation."""
import argparse
import csv
import hashlib
import json
from pathlib import Path


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    ids = [r['case_id'] for r in rows]
    if not ids or len(ids) != len(set(ids)) or not all(ids):
        raise ValueError(f'Invalid case IDs: {path}')
    return rows


def flag(row, key):
    value = row[key].lower()
    if value not in ('true', 'false'):
        raise ValueError(f'Invalid boolean {key}: {value}')
    return value == 'true'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def publish(base, audit_dir, dest):
    source = audit_dir / 'spatial_audit.csv'
    rows = sorted(read(source), key=lambda r: r['case_id'])
    summary = json.loads((audit_dir/'spatial_summary.json').read_text(encoding='utf-8'))
    if summary['max_hours'] is not None or summary['resolution'] != 'eval-10m':
        raise ValueError('Requires complete 10m spatial audit')
    ids = {r['case_id'] for r in rows}
    for name in ('cases_input.csv', 'cases_ground_truth.csv'):
        if ids != {r['case_id'] for r in read(base/name)}:
            raise ValueError(f'Case ID mismatch: {name}')
    for r in rows:
        if r['map_status'] not in ('built','reused') or (flag(r,'runnable') and not flag(r,'ipp_accessible')):
            raise ValueError(f'Invalid map status: {r}')
        if flag(r,'found_accessible') and not flag(r,'found_in_grid') or flag(r,'paper_compatible') and not all(flag(r,k) for k in ('runnable','found_accessible','found_in_grid')):
            raise ValueError(f'Inconsistent spatial flags: {r}')
        if r['time_group'] not in ('within_24h','over_24h','time_invalid'):
            raise ValueError('Unknown time group')
    run = [r for r in rows if flag(r,'runnable')]
    groups = {'all-runnable':run, 'found-in-grid':[r for r in run if flag(r,'found_in_grid')], 'found-accessible':[r for r in run if flag(r,'found_accessible')], 'paper-compatible':[r for r in run if flag(r,'paper_compatible')], 'outside-grid':[r for r in run if not flag(r,'found_in_grid')], 'inaccessible-found':[r for r in run if flag(r,'found_in_grid') and not flag(r,'found_accessible')], 'not-runnable':[r for r in rows if not flag(r,'runnable')]}
    for g in ('within_24h','over_24h','time_invalid'):
        groups[g.replace('_','-')] = [r for r in run if r['time_group']==g]
    for s in summary['groups']:
        sub = rows if s['group']=='all' else [r for r in rows if r['time_group']==s['group']]
        expected = dict(candidates=len(sub), **{k:sum(flag(r,k) for r in sub) for k in ('runnable','found_in_grid','found_accessible','paper_compatible')}, built=sum(r['map_status']=='built' for r in sub), reused=sum(r['map_status']=='reused' for r in sub))
        if any(s[k]!=v for k,v in expected.items()): raise ValueError('Summary mismatch: '+s['group'])
    dest.mkdir(parents=True, exist_ok=True)
    def write(name, data, fields):
        path=dest/name
        tmp=path.with_suffix('.tmp')
        with tmp.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(data)
        tmp.replace(path)
    for name, sub in groups.items():
        write(name+'.csv',sub,list(rows[0]))
    write('evaluation-membership.csv', [dict(r, recall_all_eligible=flag(r,'runnable'), recall_in_grid_eligible=flag(r,'runnable') and flag(r,'found_in_grid'), recall_accessible_eligible=flag(r,'runnable') and flag(r,'found_accessible')) for r in rows],list(rows[0])+['recall_all_eligible','recall_in_grid_eligible','recall_accessible_eligible'])
    result={'counts':{k:len(v) for k,v in groups.items()},'spatial_audit_sha256':digest(source),'spatial_summary_sha256':digest(audit_dir/'spatial_summary.json'),'input_sha256':digest(base/'cases_input.csv'),'truth_sha256':digest(base/'cases_ground_truth.csv'),'resolution':'eval-10m','hours':24,'agents':500,'seed':42,'interval':1,'unit_status':summary['unit_status'],'metric_policy':'Proposed: outside-grid misses in unconditional Recall; exclude from in-grid conditional Recall. Metric implementation verification pending.'}
    (dest/'final_cohort_summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2)); print('COHORT FINALIZATION PASS:',dest)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=Path.cwd()); a=p.parse_args()
    base=a.root/'data/evaluation/yosemite/experiment-v2'
    publish(base,base/'cohort_selection/spatial-all',base/'cohorts')

if __name__=='__main__': main()
