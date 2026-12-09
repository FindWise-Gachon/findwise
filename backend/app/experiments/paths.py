"""Central paths; never migrate or delete existing research artifacts."""
from dataclasses import dataclass
from pathlib import Path
import re
import hashlib
import json
import os
import tempfile

ROOT = Path(__file__).resolve().parents[3]

def safe_name(value):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}', value) or value.upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}:
        raise ValueError(f'Invalid directory name: {value!r}')
    return value

def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, indent=2, allow_nan=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)

@dataclass(frozen=True)
class ExperimentPaths:
    root: Path = ROOT

    @property
    def raw(self): return self.root / 'data/raw/yosemite'
    @property
    def cohort(self): return self.root / 'data/evaluation/yosemite/experiment-v2'
    @property
    def terrain(self): return self.root / 'data/processed/yosemite/experiment-terrain'
    @property
    def output(self): return self.root / 'data/experiments/yosemite'

    def run(self, name): return self.output / safe_name(name)
    def case_map(self, resolution, case_id):
        from .config import RESOLUTIONS
        if resolution not in RESOLUTIONS: raise ValueError('Unknown resolution')
        return self.terrain / 'case-maps' / resolution / safe_name(case_id)

    def required_files(self):
        return ([self.raw/'incidents'/x for x in ('missing.geojson','located.geojson','metadata.json')]
                + [self.raw/'dem'/f'USGS_13_{x}.tif' for x in ('n38w120','n38w121','n39w120','n39w121')]
                + [self.terrain/x for x in ('features.geojson','terrain_plan.json')]
                + [self.cohort/x for x in ('cases_input.csv','cases_ground_truth.csv','cohort.csv','excluded_cases.csv','time_audit.csv','cohort_summary.json')])
