"""read-only Seorak preflight and common simulator adapter."""
import argparse
import math
import numpy as np
from app.experiments.config import ExperimentConfig, PMF
from app.experiments.simulate import select_cases
from app.evaluation import run_experiment as legacy
from app.evaluation.build_experiment_maps import FILES, digest, read_json, load_case, assess
from app.map_module.grid_spec import GridSpec
from app.abm_reproduction.time_policy import TimePolicy
from app.seorak_experiment.experiment_paths import SeorakExperimentPaths, ROOT, CASE_ID
from app.seorak_experiment.prepare_terrain import validate


def require(ok, message):
    if not ok:
        raise ValueError(message)


def config_for(name):
    presets = {'smoke-15m': 'smoke', 'radio-24h-15m': 'radio'}
    return ExperimentConfig.from_preset(presets[name], 'eval-10m', interval=.25, seed=42, workers=1)


def worker_settings(config):
    s = config.settings()
    return dict(resolution=config.resolution, agents=config.agents, hours=s['snapshot_hours'], seed=config.seed, pmf=s['pmf'], collect_telemetry=True)


def prepare_case(paths):
    ids, inputs, truths = select_cases(paths, case_ids=[CASE_ID])
    require(ids == [CASE_ID], 'Case selection mismatch')
    row, truth = inputs[CASE_ID], truths[CASE_ID]
    folder = paths.case_map('eval-10m', CASE_ID)
    manifest = read_json(folder/'manifest.json')
    sig = manifest['signature']
    require(sig['terrain_revision'] == 'seorak-srtm-ocean-v1', 'Terrain revision mismatch')
    require(set(manifest['files']) == set(FILES), 'Manifest file inventory mismatch')
    require(all(digest(folder/f) == manifest['files'][f] for f in FILES), 'Map hash mismatch')
    grid = GridSpec.load(folder/'grid.json')
    require(grid.crs == 'EPSG:5179' and grid.shape == (2000,2000) and grid.cell_size_m == 10, 'Grid mismatch')
    require(sig['grid'] == grid.to_dict(), 'Manifest grid mismatch')
    validate(folder, grid)
    terrain = load_case(folder)
    coast = paths.terrain/'staging/eval-10m'/CASE_ID/'ocean-diagnostic'
    ext = sig['regional_extension']
    require(ext['name'] == 'seorak_osm_ocean_v1', 'Regional policy mismatch')
    require(digest(coast/'ocean-mask.npz') == ext['ocean_sha256'] and digest(coast/'ocean-audit.json') == ext['ocean_audit_sha256'], 'Ocean provenance mismatch')
    with np.load(coast/'ocean-mask.npz', allow_pickle=False) as z:
        ocean = z['ocean_mask']
    blocked = terrain.terrain_grid.inaccessible_mask
    require(ocean.dtype == np.bool_ and ocean.shape == grid.shape and int(ocean.sum()) == 45028, 'Ocean mask mismatch')
    require(int(blocked.sum()) == 49138 and np.all(blocked[ocean]), 'Ocean blocking mismatch')
    assessment = assess(terrain, row, truth)
    require(assessment['runnable'] and assessment['found_accessible'] and not assessment['paper_compatible'], 'Spatial status mismatch')
    require(assessment['paper_exclusion_reasons'] == ['distance_under_1km'], 'Spatial reason mismatch')
    require(tuple(assessment['ipp_xy']) == (1000,1000) and tuple(assessment['found_xy']) == (956,922), 'Case coordinates changed')
    found = grid.to_projected(float(truth['found_lon']), float(truth['found_lat']))
    return terrain, assessment, found


def simulate_case(prepared, settings):
    terrain, assessment, found = prepared
    return legacy.simulate(terrain, tuple(assessment['ipp_xy']), found, settings)


def self_test():
    for name, agents, frames in [('smoke-15m',10,5), ('radio-24h-15m',500,97)]:
        c = config_for(name); s = worker_settings(c)
        require(c.pmf == PMF and c.agents == agents and len(s['hours']) == frames, 'Config mismatch')
        require(s['hours'] == legacy.hours_for(c.hours,.25), 'Timeline mismatch')
        require(c.seed == 42 and c.workers == 1, 'Seed/workers mismatch')
    print('Config and legacy timeline: PASS')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=__import__('pathlib').Path, default=ROOT)
    p.add_argument('--self-test', action='store_true')
    a = p.parse_args(); self_test()
    if a.self_test: return
    paths = SeorakExperimentPaths(a.root.resolve())
    prepared = prepare_case(paths)
    terrain, assessment, _ = prepared
    policy = TimePolicy.from_config(terrain.config)
    require(math.isclose(policy.steps_per_hour, 1700/3), 'Speed mismatch')
    for name in ('smoke-15m','radio-24h-15m'):
        s = worker_settings(config_for(name)); targets = [policy.steps_for_hours(h) for h in s['hours']]
        require(targets[-1] == (566 if name == 'smoke-15m' else 13600), 'Final step mismatch')
        print(f'{name}: agents={s["agents"]}, frames={len(targets)}, final_steps={targets[-1]}')
    # Two agents, four complete steps, no disk output. Not the K-6 smoke run.
    s = worker_settings(config_for('smoke-15m'))
    s.update(agents=2, hours=[0., 4*policy.seconds_per_step/3600])
    sparse, nearest, boundary = simulate_case(prepared,s)
    require(sparse['target_steps'].tolist() == [0,4], 'Probe steps mismatch')
    require(sparse['cell_indices'][0] == 2001000 and sparse['counts'][0] == 2, 'Zero frame mismatch')
    for lo, hi in zip(sparse['frame_offsets'][:-1], sparse['frame_offsets'][1:]):
        ix = sparse['cell_indices'][lo:hi]; ct = sparse['counts'][lo:hi]
        require(int(ct.sum()) == 2 and np.all(ct>0), 'Probability mass mismatch')
        require(not np.any(terrain.terrain_grid.inaccessible_mask[ix//2000,ix%2000]), 'Blocked snapshot')
    require(nearest['cumulative_behavior_counts'].sum(axis=1).tolist() == [0,8], 'Behavior telemetry mismatch')
    require(nearest['cumulative_outcome_counts'].sum(axis=1).tolist() == [0,8], 'Outcome telemetry mismatch')
    print('Steps/hour:', policy.steps_per_hour)
    print('Probe: 2 agents, 2 frames, 8 total steps; probability mass and telemetry PASS')
    print('PASS: Seorak preflight and common simulator; no run artifacts written')

if __name__ == '__main__': main()
