"""Read-only handoff preflight; raw OSM is not required for prepared terrain."""
import argparse
import csv
import json
import math
from pathlib import Path
from .paths import ROOT, ExperimentPaths, sha256, safe_name

def read_cases(path, lon, lat):
    result = set()
    with path.open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            case = safe_name(row['case_id'])
            if case in result: raise ValueError(f'Duplicate case: {case}')
            x,y = float(row[lon]),float(row[lat])
            if not (-180 <= x <= 180 and -90 <= y <= 90): raise ValueError(f'Invalid coordinates: {case}')
            result.add(case)
    if not result: raise ValueError(f'Empty cohort: {path}')
    return result

def inspect(paths, hashes=False):
    files = paths.required_files()
    missing = [str(p) for p in files if not p.is_file() or p.stat().st_size == 0]
    if missing: raise ValueError('Missing or empty inputs:\n'+'\n'.join(missing))
    ids = read_cases(paths.cohort/'cases_input.csv','ipp_lon','ipp_lat')
    truth = read_cases(paths.cohort/'cases_ground_truth.csv','found_lon','found_lat')
    plan = json.loads((paths.terrain/'terrain_plan.json').read_text(encoding='utf-8'))
    records = plan['cases']
    plan_ids = {r['case_id'] for r in records}
    if ids != truth or ids != plan_ids or len(records) != len(ids): raise ValueError('Input, truth and terrain plan case IDs differ')
    if plan['crs'] != 'EPSG:32611': raise ValueError('Unexpected terrain CRS')
    for record in records:
        if not record['dem_tiles']: raise ValueError('Empty DEM tile list')
        for tile in record['dem_tiles']:
            safe_name(tile)
            if not (paths.raw/'dem'/f'USGS_13_{tile}.tif').is_file(): raise ValueError(f'Missing planned DEM: {tile}')
    inventory = [{'path':p.relative_to(paths.root).as_posix(), 'bytes':p.stat().st_size, **({'sha256':sha256(p)} if hashes else {})} for p in files]
    return {'cases':len(ids), 'files':inventory, 'bytes':sum(r['bytes'] for r in inventory)}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--hashes', action='store_true', help='Read all input bytes; avoid during benchmarks')
    args = parser.parse_args()
    try:
        report = inspect(ExperimentPaths(args.root.resolve()), args.hashes)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f'PREFLIGHT FAILED: {exc}\n')
    print('========== FINDWISE INPUT PREFLIGHT ==========')
    for item in report['files']:
        print(f"OK {item['path']} ({item['bytes']/2**20:.2f} MiB)" + (f" SHA256={item['sha256']}" if args.hashes else ''))
    print(f"Candidates: {report['cases']} | Files: {len(report['files'])} | Size: {report['bytes']/2**30:.3f} GiB")
    print('PREFLIGHT PASS (presence and case IDs; terrain contents not fully validated)')

if __name__ == '__main__': main()
