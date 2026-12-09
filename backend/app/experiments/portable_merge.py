"""Import independently built runs into a new local contract, preserving originals."""
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from .identity import map_identity, source_identity
from .paths import ExperimentPaths, atomic_json, safe_name, sha256
from .simulate import select_cases
from .status import REQUIRED, read
from .grid_metadata import describe_grid
from app.map_module.grid_spec import GridSpec


def run_id(signature):
    return hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()[:24]


def code_inventory(app):
    files = [p for p in (app/'abm_reproduction').rglob('*.py') if not p.name.startswith('test_')]
    result = {str(p.relative_to(app)): sha256(p) for p in sorted(files)}
    for name in ('run_experiment.py', 'build_experiment_maps.py'):
        result[name] = sha256(app/'evaluation'/name)
    return result


def normalized_code(app, recorded):
    # Legacy run signatures use bare names for the two evaluation modules.
    mapped = {}
    for key, value in recorded.items():
        name = key.replace('\\', '/')
        if name in ('run_experiment.py', 'build_experiment_maps.py'):
            name = 'evaluation/'+name
        if name in mapped:
            raise ValueError('Duplicate code path')
        mapped[name] = value
    return source_identity(app, mapped)


def portable_merge(paths, ids, sources, source_roots, name):
    import numpy as np
    if len(sources) != len(source_roots) or not sources:
        raise ValueError('One source root is required per source')
    dest = paths.run(name)
    if dest.exists():
        raise FileExistsError('Choose a new destination name')
    ids, inputs, truth = select_cases(paths, case_ids=ids)
    app = paths.root/'backend/app'
    local_code = code_inventory(app)
    local_normal = normalized_code(app, local_code)
    common = None
    selected = {}
    maps = {}
    for index, (source, root) in enumerate(zip(sources, source_roots), 1):
        source = Path(source).resolve()
        sp = ExperimentPaths(Path(root).resolve())
        cfg = read(source/'config.json')
        shared = dict(settings=cfg['settings'], code=local_code, numpy=cfg['numpy'])
        if cfg['numpy'] != np.__version__ or normalized_code(sp.root/'backend/app', cfg['code']) != local_normal:
            raise ValueError('Source code or NumPy mismatch')
        if common is not None and shared != common:
            raise ValueError('Source experiment conditions differ')
        common = shared
        if not set(cfg['case_ids']) <= set(ids):
            raise ValueError('Source outside target cohort')
        for cid in cfg['case_ids']:
            safe_name(cid)
            if cfg['inputs'][cid] != inputs[cid] or cfg['truth'][cid] != truth[cid]:
                raise ValueError('Input/truth mismatch: '+cid)
            sig = dict(settings=cfg['settings'], code=cfg['code'], numpy=cfg['numpy'], map=cfg['maps'][cid], input=inputs[cid], truth=truth[cid])
            rid = run_id(sig)
            folder = source/'cases'/cid/rid
            if not folder.exists():
                continue
            m = read(folder/'manifest.json')
            if m['signature'] != sig or set(m['files']) != set(REQUIRED):
                raise ValueError('Run signature or inventory mismatch: '+cid)
            for n,h in m['files'].items():
                if sha256(folder/n) != h:
                    raise ValueError('Run file mismatch: '+cid+'/'+n)
            sm = sp.case_map(cfg['settings']['resolution'], cid)
            lm = paths.case_map(cfg['settings']['resolution'], cid)
            if sha256(sm/'manifest.json') != sig['map']:
                raise ValueError('Source map signature mismatch: '+cid)
            a = map_identity(sm, sp.root/'backend/app')
            b = map_identity(lm, app)
            if a != b or sha256(folder/'grid.json') != sha256(lm/'grid.json'):
                raise ValueError('Map content mismatch: '+cid)
            if cid in selected:
                raise ValueError('Duplicate case in portable merge: '+cid)
            selected[cid] = (folder, rid, m, index, a['identity'])
    if not selected:
        raise ValueError('No completed source cases')
    for cid in ids:
        md = paths.case_map(common['settings']['resolution'], cid)
        map_identity(md, app)
        maps[cid] = sha256(md/'manifest.json')
    contract = dict(**common, case_ids=ids, inputs={i:inputs[i] for i in ids}, truth={i:truth[i] for i in ids}, maps=maps)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='.portable-merge-', dir=dest.parent))
    try:
        rows, provenance = [], []
        for cid,(folder,old_id,m,index,identity) in sorted(selected.items()):
            sig = dict(**common, map=maps[cid], input=inputs[cid], truth=truth[cid])
            rid = run_id(sig)
            target = tmp/'cases'/cid/rid
            target.mkdir(parents=True)
            for n,h in m['files'].items():
                shutil.copy2(folder/n,target/n)
                if sha256(target/n) != h:
                    raise ValueError('Copy integrity mismatch')
            timeline = read(target/'timeline.json')
            if timeline['case_id'] != cid or timeline['run_id'] != old_id:
                raise ValueError('Source timeline identity mismatch')
            timeline['run_id'] = rid
            atomic_json(target/'timeline.json', timeline)
            atomic_json(target/'manifest.json', dict(signature=sig, files={n:sha256(target/n) for n in REQUIRED}))
            if read(folder/'manifest.json') != m:
                raise ValueError('Source manifest changed during copy')
            provenance.append(dict(case_id=cid, source_index=index, source_run_id=old_id, local_run_id=rid, map_content_identity=identity, source_manifest_sha256=sha256(folder/'manifest.json'), source_manifest=m))
            rows.append(dict(case_id=cid, run_id=rid, status='reused', evaluation='pending', grid_id=describe_grid(GridSpec.load(target/'grid.json'), cid)['grid_id']))
        complete = len(rows)==len(ids)
        atomic_json(tmp/'config.json',contract)
        atomic_json(tmp/'summary.json',dict(settings=common['settings'],results=rows,complete=complete,successful=complete))
        atomic_json(tmp/'cases/summary.json',rows)
        atomic_json(tmp/'merge_report.json',dict(mode='portable-v1',selected=len(ids),merged=len(rows),missing=sorted(set(ids)-set(selected)),provenance=provenance))
        if dest.exists():
            raise FileExistsError(dest)
        tmp.rename(dest)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)
    print(f'PORTABLE MERGE PASS | {len(rows)}/{len(ids)}')
