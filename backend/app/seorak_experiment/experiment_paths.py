"""Seorak experiment paths; preserve the existing Yosemite path contract."""
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from app.experiments.paths import ExperimentPaths, ROOT


@dataclass(frozen=True)
class SeorakExperimentPaths(ExperimentPaths):
    @property
    def raw(self):
        return self.root / 'data/raw/seorak'

    @property
    def cohort(self):
        return self.root / 'data/evaluation/seorak/experiment-v1'

    @property
    def terrain(self):
        return self.root / 'data/processed/seorak/experiment-terrain'

    @property
    def output(self):
        return self.root / 'data/experiments/seorak'

    def case_map(self, resolution, case_id):
        if resolution != 'eval-10m':
            raise ValueError('Seorak currently supports eval-10m only')
        return super().case_map(resolution, case_id)

    def required_files(self):
        return ([self.raw / 'incidents' / n for n in
                 ('missing.geojson', 'located.geojson', 'metadata.json')]
                + [self.root / 'data/raw' / n for n in
                   ('seoraksan_srtm.tif', 'south-korea-261107.osm.pbf')]
                + [self.terrain / n for n in ('features.geojson', 'terrain_plan.json')]
                + [self.cohort / n for n in
                   ('cases_input.csv', 'cases_ground_truth.csv', 'cohort.csv',
                    'excluded_cases.csv', 'time_audit.csv', 'cohort_summary.json')])


CASE_ID = 'SEORAK-2023-0526-01'
MAP_FILES = ('grid.json', 'terrain.npz', 'osm-grid.npz', 'elevation-features.npz',
             'model-map.npz', 'features.geojson', 'dem-audit.json', 'manifest.json')


def self_test():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        s, y = SeorakExperimentPaths(root), ExperimentPaths(root)
        assert s.raw == root / 'data/raw/seorak'
        assert s.cohort == root / 'data/evaluation/seorak/experiment-v1'
        assert s.terrain == root / 'data/processed/seorak/experiment-terrain'
        assert s.output == root / 'data/experiments/seorak'
        assert s.run('smoke-15m') != s.run('radio-24h-15m')
        assert s.case_map('eval-10m', CASE_ID) == s.terrain / 'case-maps/eval-10m' / CASE_ID
        assert len(s.required_files()) == len(set(s.required_files())) == 13
        assert set(s.required_files()).isdisjoint(y.required_files())
        assert all(a != b for a, b in zip((s.raw,s.cohort,s.terrain,s.output),(y.raw,y.cohort,y.terrain,y.output)))
        for fn in (lambda: s.run('../escape'), lambda: s.run('CON'),
                   lambda: s.case_map('paper-6.67m', CASE_ID),
                   lambda: s.case_map('eval-10m', '../escape')):
            try:
                fn()
            except ValueError:
                pass
            else:
                raise AssertionError('Invalid path accepted')
        assert not list(root.iterdir()), 'Path tests must not write files'
    print('Path isolation, resolution and name safety: PASS')


def main():
    import argparse
    from app.experiments.simulate import select_cases
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    self_test()
    if args.self_test:
        return
    paths = SeorakExperimentPaths(args.root.resolve())
    folder = paths.case_map('eval-10m', CASE_ID)
    required = paths.required_files() + [folder / n for n in MAP_FILES]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        raise FileNotFoundError('\n'.join(missing))
    ids, inputs, truth = select_cases(paths, case_ids=[CASE_ID])
    if ids != [CASE_ID] or set(inputs) != {CASE_ID} or set(truth) != {CASE_ID}:
        raise ValueError('Unexpected Seorak cohort')
    print('Required files:', len(required))
    print('Selected cases:', ids)
    print('Map:', folder)
    print('Smoke output:', paths.run('smoke-15m'))
    print('Full output:', paths.run('radio-24h-15m'))
    print('PASS: Seorak paths and case selection; no simulation executed')


if __name__ == '__main__':
    main()
