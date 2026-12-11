"""설악산 ABM 산출물(zip 내용)을 data/demo/<지역>/<사건>/<버전>/ 데모 형식으로 변환. 입력 해시를 manifest로 먼저 검증."""
import argparse, hashlib, json, sys
from pathlib import Path
import numpy as np

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

ap = argparse.ArgumentParser()
ap.add_argument('--src', required=True, help='실행 폴더 (cases/<사건>/<run_id>: manifest.json, grid.json, probability_map.npz, timeline.json)')
ap.add_argument('--config', required=True, help='zip 최상위 config.json')
ap.add_argument('--out', required=True)
ap.add_argument('--last-seen-utc', required=True, help='예: 2023-05-26T05:00:00.000Z (화면 시각 기준)')
ap.add_argument('--model-version', default='abm-seorak-24h-15m-v1')
a = ap.parse_args()
src, out = Path(a.src), Path(a.out)

manifest = json.loads((src / 'manifest.json').read_text(encoding='utf-8'))
for name, want in manifest['files'].items():
    p = src / name
    if p.exists() and sha(p) != want: sys.exit(f'해시 불일치: {name}')
    if not p.exists() and name in ('probability_map.npz', 'grid.json'): sys.exit(f'파일 없음: {name}')
config = json.loads(Path(a.config).read_text(encoding='utf-8'))
sig = manifest['signature']
if config['settings'] != sig['settings'] or config['maps'][config['case_ids'][0]] != sig['map'] or config['inputs'][config['case_ids'][0]] != sig['input']:
    sys.exit('config.json이 manifest 서명과 다릅니다')
grid = json.loads((src / 'grid.json').read_text(encoding='utf-8'))
case_id = config['case_ids'][0]
inp = config['inputs'][case_id]
lkp = [float(inp['ipp_lon']), float(inp['ipp_lat'])]
settings = config['settings']

with np.load(src / 'probability_map.npz', allow_pickle=False) as d:
    n = int(d['num_agents']); off, ci, ct = d['frame_offsets'], d['cell_indices'], d['counts']
    secs = d['elapsed_seconds']
    assert tuple(int(v) for v in d['grid_shape']) == (grid['rows'], grid['columns'])
    frames = []
    for i in range(len(secs)):
        idx, cnt = ci[off[i]:off[i+1]], ct[off[i]:off[i+1]]
        assert int(cnt.sum()) == n and len(np.unique(idx)) == len(idx)
        frames.append({'elapsed_seconds': int(round(float(secs[i]))),
                       'cells': [[int(c), int(k) / n] for c, k in zip(idx, cnt)]})

ref = {'case_id': case_id, 'ipp_lonlat': lkp, 'ipp_type': inp['ipp_type'],
       'reference_kind': 'demo', 'reference_utc': a.last_seen_utc}
timeline = {'schema_version': 1, 'grid_id': grid['grid_id'], 'model_version': a.model_version,
            'lkp': lkp, 'last_seen_utc': a.last_seen_utc, 'reference_kind': 'demo',
            'ipp_type': inp['ipp_type'], 'result_kind': 'model', 'frames': frames}
metadata = {'case': ref, 'elapsed_seconds': [float(s) for s in secs],
            'probability_metadata': {'case_id': case_id, 'cell_index_order': 'row-major', 'grid': grid,
                'model_version': a.model_version, 'num_agents': n, 'master_seed': settings['seed'],
                'pmf': settings['pmf'], 'run_id': manifest.get('run_id') or json.loads((src/'timeline.json').read_text(encoding='utf-8'))['run_id'],
                'schema_version': 1, 'probability_kind': 'point_in_time_prior',
                'source_files': [{'path': k, 'sha256': v} for k, v in manifest['files'].items()],
                'source_manifest_sha256': sha(src / 'manifest.json')}}
out.mkdir(parents=True, exist_ok=True)
for name, obj in [('grid', grid), ('timeline', timeline), ('metadata', metadata), ('case', ref)]:
    (out / f'{name}.json').write_text(json.dumps(obj, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
for name in ('probability_map.npz',):
    (out / name).write_bytes((src / name).read_bytes())
print('입력 해시 확인 완료');print('frames', len(frames), 'cells max', max(len(f['cells']) for f in frames))
