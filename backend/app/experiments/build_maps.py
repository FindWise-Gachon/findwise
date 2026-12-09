"""Run the validated research map builder without changing its cache format."""
import argparse
import subprocess
import sys
from pathlib import Path
from .paths import ROOT, ExperimentPaths
from .config import RESOLUTIONS


def build_maps(paths, resolution, ids, logger=None):
    if not ids:
        raise ValueError('No cases selected')
    cmd = [sys.executable, '-u', '-m', 'app.evaluation.build_experiment_maps',
           '--root', str(paths.root), '--resolution', resolution]
    for case in ids:
        cmd += ['--case-id', case]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding='utf-8', errors='replace',
                          env={**__import__('os').environ, 'PYTHONIOENCODING':'utf-8'}) as proc:
        for line in proc.stdout:
            if logger: logger.info('%s', line.rstrip())
            else: print(line.rstrip(), flush=True)
        if proc.wait():
            raise RuntimeError('Map builder failed; see preceding output')


def main():
    from .simulate import select_cases
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=ROOT)
    p.add_argument('--resolution', choices=RESOLUTIONS, default="eval-10m")
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--all', action='store_true'); g.add_argument('--smoke', action='store_true'); g.add_argument('--case-id', action='append')
    a=p.parse_args(); paths=ExperimentPaths(a.root.resolve())
    ids, _, _ = select_cases(paths,a.all,a.smoke,a.case_id)
    build_maps(paths,a.resolution,ids)

if __name__ == '__main__': main()
