"""Build and audit candidate maps without running ABM or publishing a final cohort."""
import argparse
import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from .select_within_24h import read_csv, digest, write_csv


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=Path.cwd())
    selection = p.add_mutually_exclusive_group()
    selection.add_argument('--max-hours', type=int, choices=(24,36,48), default=24)
    selection.add_argument('--all', action='store_true', help='Audit every input case regardless of time quality')
    a = p.parse_args(); root = a.root.resolve()
    base = root/'data/evaluation/yosemite/experiment-v2'
    out = base/'cohort_selection'
    source = out/'all_cases.csv'
    summary = json.loads((out/'selection_summary.json').read_text(encoding='utf-8'))
    for name,key in [('cases_input.csv','input_sha256'),('cases_ground_truth.csv','truth_sha256')]:
        if digest(base/name)!=summary[key]: raise ValueError('Source changed: '+name)
    for name,h in summary['raw_sha256'].items():
        if digest(root/'data/raw/yosemite/incidents'/f'{name}.geojson')!=h: raise ValueError('Raw source changed: '+name)
    rows = read_csv(source)
    if rows.keys()!=read_csv(base/'cases_input.csv').keys(): raise ValueError('Candidate IDs mismatch')
    eligible = {i:r for i,r in rows.items() if r['status']=='consistent_candidate'}
    ids = sorted(rows) if a.all else sorted(i for i,r in eligible.items() if float(r['TotalTimeM'])<=a.max_hours)
    if not ids: raise ValueError('No candidates')
    tag = hashlib.sha256(','.join(ids).encode()).hexdigest()[:12]
    cmd = [sys.executable,'-u','-m','app.evaluation.build_experiment_maps','--root',str(root),'--resolution','eval-10m']
    if a.all:
        cmd += ['--all']; tag = 'all'
    else:
        for i in ids: cmd += ['--case-id',i]
    subprocess.run(cmd,check=True)
    report = root/'data/processed/yosemite/experiment-terrain/case-maps/eval-10m'/f'map-summary-{tag}.json'
    results = json.loads(report.read_text(encoding='utf-8'))
    if len(results)!=len(ids) or {r['case_id'] for r in results}!=set(ids): raise ValueError('Map summary IDs mismatch')
    audit=[]
    for r in results:
        if r['status'] not in ('built','reused'): raise ValueError('Map failure: '+r['case_id'])
        audit.append(dict(case_id=r['case_id'],duration_proxy=rows[r['case_id']]['TotalTimeM'],time_group=rows[r['case_id']]['group'],time_status=rows[r['case_id']]['status'],map_status=r['status'],runnable=r['runnable'],ipp_accessible=r['ipp_accessible'],found_in_grid=r['found_xy'] is not None,found_accessible=r['found_accessible'],distance_m=r['distance_m'],found_edge_cells=r['found_edge_cells'],paper_compatible=r['paper_compatible'],paper_exclusion_reasons=';'.join(r['paper_exclusion_reasons'])))
    dest=out/('spatial-all' if a.all else f'spatial-through-{a.max_hours}h'); dest.mkdir(exist_ok=True)
    write_csv(dest/'spatial_audit.csv',audit,list(audit[0]))
    write_csv(dest/'excluded_spatial.csv',[r for r in audit if not r['runnable'] or not r['paper_compatible']],list(audit[0]))
    comparison=[]
    for h in (12,24,36,48):
        n=sum(float(r['TotalTimeM'])<=h for r in eligible.values())
        sub=[r for r in audit if r['time_status']=='consistent_candidate' and float(r['duration_proxy'])<=h]
        complete=a.all or h<=a.max_hours
        comparison.append(dict(hours=h,time_candidates=n,spatial_checked=len(sub),runnable=sum(r['runnable'] for r in sub) if complete else None,found_in_grid=sum(r['runnable'] and r['found_in_grid'] for r in sub) if complete else None,paper_compatible=sum(r['paper_compatible'] for r in sub) if complete else None,estimated_wall_h_low=n*h*31.1/(131*24),estimated_wall_h_high=n*h*46.2/(131*24)))
    write_csv(dest/'horizon_comparison.csv',comparison,list(comparison[0]))
    groups=[]
    for group in ('all','within_24h','over_24h','time_invalid'):
        sub=[r for r in audit if group=='all' or r['time_group']==group]
        groups.append(dict(group=group,candidates=len(sub),runnable=sum(r['runnable'] for r in sub),found_in_grid=sum(r['found_in_grid'] for r in sub),found_accessible=sum(bool(r['found_accessible']) for r in sub),paper_compatible=sum(r['paper_compatible'] for r in sub),built=sum(r['map_status']=='built' for r in sub),reused=sum(r['map_status']=='reused' for r in sub)))
    write_csv(dest/'group_comparison.csv',groups,list(groups[0]))
    result=dict(groups=groups,status='provisional_not_final',unit_status=summary['unit_status'],resolution='eval-10m',candidate_sha256=digest(source),map_summary_sha256=digest(report),max_hours=None if a.all else a.max_hours,comparison=comparison)
    (dest/'spatial_summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2)); print('SPATIAL AUDIT PASS (not final cohort):',dest)

if __name__=='__main__': main()
