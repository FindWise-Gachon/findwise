"""Prepare the Seorak illustrative incident; never modify Yosemite artifacts."""
import argparse
import csv
import hashlib
import io
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CASE = 'SEORAK-2023-0526-01'
IPP = (128.48930, 38.14655)
FOUND = (128.48442136, 38.15359798)
TIME_FIELDS = ('DateTimeLa', 'DateTimeIn', 'DateTimeSu', 'DateTIme_1', 'TotalTimeM', 'TotalSearc')


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8')


def csv_bytes(fields, rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode('utf-8')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def feature(coords, role, properties):
    return {'type': 'FeatureCollection', 'features': [{'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': list(coords)}, 'properties': dict(case_id=CASE, coordinate_role=role, actual_gps=False, **properties)}]}


def prepare(root):
    raw = root / 'data/raw/seorak/incidents'
    out = root / 'data/evaluation/seorak/experiment-v1'
    start = '2023-05-26T19:44:00+09:00'
    end = '2023-05-27T18:00:00+09:00'
    elapsed = int((datetime.fromisoformat(end)-datetime.fromisoformat(start)).total_seconds())
    assert elapsed == 80160
    missing = json_bytes(feature(IPP, 'place_based_representative', dict(place='칠성봉', address='강원특별자치도 속초시 설악동 산 41', subject_category='Hiker', age=55, sex='Male', number_of_subjects=1, group_type='solo', reported_ipp_time=start, ipp_type='LKP', ipp_type_is_assumed=True)))
    located = json_bytes(feature(FOUND, 'terrain_based_assumed_evaluation_point', dict(reported_place='작은형제바위골', place_membership_verified=False, approximate_discovery_time=end, outcome='alive', reported_injury='leg fracture')))
    hashes = {'missing': digest(missing), 'located': digest(located)}
    source = '2023-05 incident press reports and project coordinate selection; not official SAR records'
    metadata = dict(source=source, license=None, downloaded_at=None, coordinate_system='EPSG:4326', layers={k: dict(sha256=v, record_count=1) for k,v in hashes.items()}, case_id=CASE, coordinate_provenance=dict(ipp='Place-based representative; official map marker coordinates not verified', found='D-01 terrain-based assumption; valley membership and actual GPS unverified', selected_before_simulation=True, projected_distance_m=891.29, preview_found_elevation_m=782.02, preview_found_slope_deg=29.57), time_provenance=dict(ipp=start, discovery_approximate=end, estimated_elapsed_seconds=elapsed, verified_elapsed_from_ipp_hours=None), references=['연합뉴스 2023-05-28 강태현', '뉴시스 2023-05-28 이순철', '노컷뉴스 2023-05-28 전영래', '강원일보 2023-05-31 김준겸', '국토정보플랫폼 칠성봉 검색 화면'], reference_note='Press references transcribed from handover; original URLs not independently verified here')
    inp = dict(case_id=CASE, incident_year=2023, ipp_lon=IPP[0], ipp_lat=IPP[1], ipp_type='LKP', ipp_classification=None, subject_category='Hiker', number_of_subjects=1)
    truth = dict(case_id=CASE, found_lon=FOUND[0], found_lat=FOUND[1], found_georef_unc_raw=None)
    cohort = dict(case_id=CASE, group_type='solo', number_of_subjects=1, group_dynamics='Solo Subject', paper_spatial_status='pending', split='not_assigned')
    times = dict(case_id=CASE, **{f'{side}_{field}': None for side in ('missing','located') for field in TIME_FIELDS}, verified_elapsed_hours=None)
    stats = {f'{side}_{field}': dict(present=0, negative=0, minimum=None, maximum=None, midnight_utc=0 if field.startswith('Date') else None) for side in ('missing','located') for field in TIME_FIELDS}
    summary = dict(cohort_version='seorak-experiment-v1', status='data_validated_spatial_pending', source=source, license=None, downloaded_at=None, sha256=hashes, candidate_cases=1, group_counts={'solo':1}, exclusions={}, legacy_exclusions={}, time_statistics=stats, verified_elapsed_cases=0, evaluation_time_policy='fixed_horizons_only_until_verified', paper_spatial_policy=dict(minimum_distance_m=1000,boundary_margin_cells=100,require_accessible_found_cell=True,require_inside_map=True), split_status='not_assigned')
    files = {raw/'missing.geojson':missing, raw/'located.geojson':located, raw/'metadata.json':json_bytes(metadata), out/'cohort_summary.json':json_bytes(summary)}
    for name,row in [('cases_input.csv',inp),('cases_ground_truth.csv',truth),('cohort.csv',cohort),('time_audit.csv',times)]:
        files[out/name] = csv_bytes(list(row), [row])
    files[out/'excluded_cases.csv'] = csv_bytes(['case_id','reason','missing_records','located_records'], [])
    # Check all conflicts before writing anything. Identical reruns are read-only.
    for path,data in files.items():
        if path.exists() and path.read_bytes()!=data:
            raise FileExistsError(f'Refusing to overwrite different content: {path}')
    for path,data in files.items():
        path.parent.mkdir(parents=True,exist_ok=True)
        if not path.exists():
            with path.open('xb') as f:
                f.write(data)
        if path.read_bytes()!=data:
            raise RuntimeError(f'File verification failed: {path}')
    for name in ('cases_input.csv','cases_ground_truth.csv','cohort.csv','time_audit.csv'):
        with (out/name).open(encoding='utf-8',newline='') as f:
            rows=list(csv.DictReader(f))
        if len(rows)!=1 or rows[0]['case_id']!=CASE:
            raise RuntimeError(f'Case ID verification failed: {name}')
    print('SEORAK INCIDENT PREPARATION PASS')
    print(f'Case ID: {CASE}\nCandidate cases: 1\nGroup: solo\nVerified elapsed cases: 0\nEstimated elapsed seconds: {elapsed}\nFiles verified: {len(files)}\nRaw: {raw}\nCohort: {out}')
    print('Spatial audit and actual Yosemite artifact comparison: PENDING')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    prepare(parser.parse_args().root.resolve())


if __name__=='__main__':
    main()
