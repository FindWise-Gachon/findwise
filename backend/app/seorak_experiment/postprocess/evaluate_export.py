"""Seorak postprocessing using the unchanged common evaluation/export API."""
import argparse
import math
from pathlib import Path
from app.experiments.evaluate import evaluate_run, read
from app.experiments.export import Prior
from app.experiments.paths import atomic_json, sha256
from app.seorak_experiment.experiment_paths import ROOT, CASE_ID, SeorakExperimentPaths


def run(paths, name):
    prior = Prior(paths, name, CASE_ID)
    folder = prior.folder
    manifest = read(folder / 'manifest.json')
    protected = {f: sha256(folder / f) for f in (*manifest['files'], 'manifest.json', 'integration.json')}
    if any(protected[f] != h for f, h in manifest['files'].items()):
        raise ValueError('Simulation artifact hash mismatch')
    print('Common Prior loader: PASS', flush=True)
    print('CRS:', prior.grid.crs, 'Frames:', len(prior.hours), 'Agents:', prior.n)
    metrics = evaluate_run(paths, name)
    evaluation = read(folder / 'metrics/evaluation.json')
    if len(evaluation['frames']) != len(prior.hours) or evaluation['case']['paper_compatible']:
        raise ValueError('Unexpected scenario evaluation status')
    out = folder / 'exports'
    atomic_json(out / 'prior_metadata.json', prior.meta)
    for j, h in enumerate(prior.hours):
        frame = prior.geojson(float(h))
        features = frame['features']
        if sum(f['properties']['count'] for f in features) != prior.n or not math.isclose(sum(f['properties']['probability'] for f in features), 1, abs_tol=1e-12):
            raise ValueError('Export mass mismatch')
        for f in features:
            lon, lat = f['geometry']['coordinates']
            loc = prior.location(lon, lat)
            if loc['cell_id'] != f['properties']['cell_id'] or not loc['accessible']:
                raise ValueError('Export coordinate round trip failed')
        atomic_json(out / 'prior' / f'frame-{j:04d}.geojson', frame)
    atomic_json(out / 'evaluation_only' / 'ground_truth.json', dict(case_id=CASE_ID, grid_id=prior.meta['grid_id'], run_id=prior.meta['run_id'], found_lon=float(prior.truth['found_lon']), found_lat=float(prior.truth['found_lat']), verified_elapsed_from_ipp_hours=None, usage='evaluation only; not a prediction input'))
    atomic_json(out / 'evaluation_only' / 'scenario_context.json', dict(case_id=CASE_ID, scenario_only=True, paper_compatible=False, coordinate_quality='representative IPP and discovery point; not verified GPS', verified_elapsed_from_ipp_hours=None, estimated_elapsed_seconds=80160, estimate_basis='news-based approximation; not verified', interpretation='Domestic terrain applicability and integration demonstration; not independent predictive validation'))
    if any(sha256(folder / f) != h for f, h in protected.items()):
        raise ValueError('Protected simulation artifact changed')
    print('Exported frames:', len(prior.hours))
    print('GeoJSON mass and coordinate round trips: PASS')
    print('Protected simulation files unchanged:', len(protected))
    print('Metrics:', metrics)
    print('Exports:', out)
    print('PASS: scenario evaluation and prior export; no simulation executed')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=ROOT)
    p.add_argument('--name', choices=('smoke-15m', 'radio-24h-15m'), required=True)
    a = p.parse_args()
    run(SeorakExperimentPaths(a.root.resolve()), a.name)


if __name__ == '__main__':
    main()
