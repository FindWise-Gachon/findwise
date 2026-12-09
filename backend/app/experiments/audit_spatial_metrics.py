"""Audit spatial cohort and report explicit metric denominators without rerunning ABM."""
import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path
from statistics import mean, median, pstdev
from .paths import ROOT, ExperimentPaths, atomic_json, sha256


def indexed(rows):
    out = {}
    for r in rows:
        k = r['case_id']
        if k in out:
            raise ValueError(f'Duplicate case: {k}')
        out[k] = r
    return out


def csv_rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def audit_cohort(paths):
    inputs = indexed(csv_rows(paths.cohort/'cases_input.csv'))
    truth = indexed(csv_rows(paths.cohort/'cases_ground_truth.csv'))
    selected = indexed(csv_rows(paths.cohort/'cohorts/all-runnable.csv'))
    source = paths.terrain/'case-maps/eval-10m/map-summary-all.json'
    maps = indexed(json.loads(source.read_text(encoding='utf-8')))
    if not inputs.keys() == truth.keys() == maps.keys() == selected.keys():
        raise ValueError('Cohort ID mismatch')
    reasons = Counter()
    for cid, r in maps.items():
        if r['status'] not in ('built','reused') or not r['runnable'] or not r['ipp_accessible'] or r['ipp_xy'] is None:
            raise ValueError(f'Non-runnable case: {cid}')
        expected = set()
        if r['distance_m'] < 1000: expected.add('distance_under_1km')
        if r['found_xy'] is None: expected.add('found_outside')
        elif not r['found_accessible']: expected.add('found_inaccessible')
        if r['found_edge_cells'] is not None and r['found_edge_cells'] <= 100: expected.add('found_within_100_cells_of_edge')
        if expected != set(r['paper_exclusion_reasons']) or r['paper_compatible'] != (not expected):
            raise ValueError(f'Eligibility mismatch: {cid}: {expected}')
        reasons.update(expected)
    report = dict(selected=len(maps), found_in_grid=sum(r['found_xy'] is not None for r in maps.values()), found_accessible=sum(bool(r['found_accessible']) for r in maps.values()), paper_compatible=sum(r['paper_compatible'] for r in maps.values()), exclusion_reasons=dict(reasons), map_summary_sha256=sha256(source), scope='summary consistency only; not raster validation')
    return maps, report


def groups(rows):
    return {'all_runnable':rows, 'found_in_grid':[r for r in rows if r['found_in_grid']], 'found_accessible':[r for r in rows if r['found_accessible']], 'paper_compatible':[r for r in rows if r['paper_compatible']]}


def summarize(rows, metrics):
    output=[]
    for group, rs in groups(rows).items():
        for metric in metrics:
            vals=[]
            for r in rs:
                v=r.get(metric)
                if v is not None:
                    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v): raise ValueError(f'Invalid metric {metric}')
                    vals.append(v)
            output.append(dict(cohort=group, metric=metric, cases_total=len(rs), cases_valid=len(vals), cases_missing=len(rs)-len(vals), mean=mean(vals) if vals else None, median=median(vals) if vals else None, std=pstdev(vals) if vals else None))
    return output


def audit_evaluation(paths, name, partial, maps):
    out=paths.run(name); source=out/('partial-metrics' if partial else 'metrics')/'evaluation.json'
    e=json.loads(source.read_text(encoding='utf-8')); config=json.loads((out/'config.json').read_text(encoding='utf-8'))
    cases=indexed(e['cases']); frames=e['frames']; selected=config['case_ids']
    if len(selected)!=len(set(selected)) or not set(cases)<=set(selected)<=maps.keys() or e['selected_cases']!=len(selected) or e['evaluated_cases']!=len(cases) or e['partial']!=partial or set(e['evaluated_ids'])!=cases.keys(): raise ValueError('Evaluation selection mismatch')
    if config['settings']['resolution']!='eval-10m': raise ValueError('Audit requires eval-10m')
    by_hour={}
    for r in list(cases.values())+frames:
        m=maps[r['case_id']]
        for k,v in [('found_in_grid',m['found_xy'] is not None),('found_accessible',m['found_accessible']),('paper_compatible',m['paper_compatible'])]:
            if r[k]!=v: raise ValueError(f'Eligibility mismatch: {r["case_id"]} {k}')
    for f in frames:
        by_hour.setdefault(f['hour'],[]).append(f)
        for prefix in ('','bin_100m_','bin_250m_'):
            if not math.isclose(f[prefix+'mass'],1,abs_tol=1e-12): raise ValueError('Mass mismatch')
            keys=[k for k in f if k.startswith(prefix+'recall_at_')]
            if not keys: raise ValueError('Missing recall metrics')
            for k in keys:
                v=f[k]
                if not f['found_in_grid']:
                    if v is not None: raise ValueError('Outside recall must be null')
                elif v is None or not 0<=v<=1: raise ValueError('Invalid recall')
                # Separate operational metric: outside grid is a search miss.
                f['operational_'+k]=0.0 if not f['found_in_grid'] else v
    if set(by_hour)!=set(config['settings']['hours']): raise ValueError('Hour mismatch')
    def metrics(rs):
        return sorted(k for k in set().union(*(r.keys() for r in rs)) if k not in ('hour','seed','agents','found_in_grid','found_accessible','paper_compatible') and any(r.get(k) is None or isinstance(r.get(k),(int,float)) and not isinstance(r.get(k),bool) for r in rs))
    ca=summarize(list(cases.values()),metrics(list(cases.values())))
    fa=[]
    for h,rs in sorted(by_hour.items()):
        if indexed(rs).keys()!=cases.keys(): raise ValueError('Frame case mismatch')
        fa.extend(dict(hour=h,**r) for r in summarize(rs,metrics(rs)))
    report=dict(partial=partial,selected_cases=len(selected),evaluated_cases=len(cases),pending_or_unevaluated=sorted(set(selected)-cases.keys()),evaluation_sha256=sha256(source),case_aggregate=ca,frame_aggregate=fa,policy='Native and bin recall retain null outside grid; operational recall counts outside grid as zero. Required area is conditional on positive probability. Empty groups and all-null metrics are explicit.')
    dest=out/('partial-spatial-audit' if partial else 'spatial-audit')/'report.json'; atomic_json(dest,report)
    print(f'SPATIAL METRICS PASS | {len(cases)}/{len(selected)} cases | {len(frames)} frames | {dest}')


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--name'); p.add_argument('--partial',action='store_true'); a=p.parse_args()
    paths=ExperimentPaths(a.root.resolve()); maps,report=audit_cohort(paths)
    atomic_json(paths.cohort/'cohort_selection/spatial-metric-audit.json',report); print('COHORT PASS',json.dumps(report))
    if a.name: audit_evaluation(paths,a.name,a.partial,maps)

if __name__=='__main__': main()
