"""Audit YOSAR and create a versioned experiment cohort without changing v1 files."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

if __package__:
    from . import prepare_yosar as legacy
else:
    import prepare_yosar as legacy

ROOT = Path(__file__).resolve().parents[3]
TIME_FIELDS = ('DateTimeLa', 'DateTimeIn', 'DateTimeSu', 'DateTIme_1', 'TotalTimeM', 'TotalSearc')


def write_csv(path, rows, fields):
    legacy.save_csv(path, rows, fields)


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def canonical(rows):
    return [{k: '' if v is None else str(v) for k, v in r.items()} for r in rows]


def prepare(raw, previous_input, previous_truth, output):
    meta = json.loads((raw / 'metadata.json').read_text(encoding='utf-8'))
    layers = {}
    hashes = {}
    for name in ('missing', 'located'):
        path = raw / f'{name}.geojson'
        data = path.read_bytes()
        hashes[name] = hashlib.sha256(data).hexdigest()
        if hashes[name] != meta['layers'][name]['sha256']:
            raise ValueError(f'{name}: SHA-256 mismatch')
        layers[name] = json.loads(data)['features']
        if len(layers[name]) != meta['layers'][name]['record_count']:
            raise ValueError(f'{name}: record count mismatch')
    missing, located = layers['missing'], layers['located']
    inputs, truth, counts = legacy.prepare_cases(missing, located)
    if canonical(inputs) != read_csv(previous_input) or canonical(truth) != read_csv(previous_truth):
        raise ValueError('Existing v1 CSV differs from regenerated cohort; review before proceeding')
    mg, lg = legacy.group_by_case(missing), legacy.group_by_case(located)
    exclusions, cohort, times = [], [], []
    for key in sorted(set(mg) | set(lg)):
        case_id = legacy.make_case_id(key)
        m, l = mg.get(key, []), lg.get(key, [])
        if not m:
            reason = 'no_ipp_record'
        else:
            a, _, reasons = legacy.prepare_cases(m, l)
            reason = next((k for k, v in reasons.items() if v), '') if not a else ''
        if reason:
            exclusions.append(dict(case_id=case_id, reason=reason, missing_records=len(m), located_records=len(l)))
            continue
        p = m[0]['properties']
        n, group = p.get('NumberofSu'), p.get('GroupDynam')
        category = 'solo' if n == 1 and group == 'Solo Subject' else 'group' if isinstance(n, int) and n > 1 and group == 'Group Stayed Together' else 'unresolved'
        cohort.append(dict(case_id=case_id, group_type=category, number_of_subjects=n, group_dynamics=group, paper_spatial_status='pending', split='not_assigned'))
        times.append(dict(case_id=case_id, **{f'{side}_{field}': records[0]['properties'].get(field) for side, records in [('missing', m), ('located', l)] for field in TIME_FIELDS}, verified_elapsed_hours=None))
    for side, records in layers.items():
        for f in records:
            if legacy.get_case_key(f) is None:
                exclusions.append(dict(case_id='', reason=f'{side}_missing_case_key', missing_records=int(side=='missing'), located_records=int(side=='located')))
    ids = [r['case_id'] for r in inputs]
    if ids != [r['case_id'] for r in truth] or ids != [r['case_id'] for r in cohort] or len(ids) != len(set(ids)):
        raise ValueError('Cohort IDs inconsistent')
    stats = {}
    for side in ('missing', 'located'):
        for field in TIME_FIELDS:
            values = [r[f'{side}_{field}'] for r in times]
            numeric = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
            stats[f'{side}_{field}'] = dict(present=sum(not legacy.is_missing(v) for v in values), negative=sum(v < 0 for v in numeric), minimum=min(numeric, default=None), maximum=max(numeric, default=None), midnight_utc=sum(v % 86400000 == 0 for v in numeric) if field.startswith('Date') else None)
    summary = dict(cohort_version='hiker-experiment-v2', status='data_validated_spatial_pending', source=meta['source'], license=meta.get('license'), downloaded_at=meta.get('downloaded_at'), sha256=hashes, candidate_cases=len(ids), group_counts=dict(Counter(r['group_type'] for r in cohort)), exclusions=dict(Counter(r['reason'] for r in exclusions)), legacy_exclusions=dict(counts), time_statistics=stats, verified_elapsed_cases=0, evaluation_time_policy='fixed_horizons_only_until_verified', paper_spatial_policy={'minimum_distance_m':1000,'boundary_margin_cells':100,'require_accessible_found_cell':True,'require_inside_map':True}, split_status='not_assigned')
    output.mkdir(parents=True, exist_ok=True)
    for name, rows, fields in [('cases_input.csv', inputs, list(inputs[0])), ('cases_ground_truth.csv', truth, list(truth[0])), ('cohort.csv', cohort, list(cohort[0])), ('excluded_cases.csv', exclusions, ['case_id','reason','missing_records','located_records']), ('time_audit.csv', times, list(times[0]))]:
        write_csv(output / name, rows, fields)
    (output / 'cohort_summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw', type=Path, default=ROOT/'data/raw/yosemite/incidents')
    parser.add_argument('--previous-input', type=Path, default=ROOT/'data/processed/yosemite/incidents/cases_input.csv')
    parser.add_argument('--previous-truth', type=Path, default=ROOT/'data/evaluation/yosemite/cases_ground_truth.csv')
    parser.add_argument('--output', type=Path, default=ROOT/'data/evaluation/yosemite/experiment-v2')
    args = parser.parse_args()
    summary = prepare(args.raw, args.previous_input, args.previous_truth, args.output)
    print('YOSAR COHORT AUDIT PASS')
    for key in ('candidate_cases','group_counts','exclusions','verified_elapsed_cases'):
        print(f'{key}: {summary[key]}')
    print(f'Output: {args.output}')


if __name__ == '__main__':
    main()
