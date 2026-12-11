"""Sequential Seorak experiment runner; does not change simulation signatures."""
import argparse
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

STAGES = (
    ('simulate', 'app.seorak_experiment.save_experiment'),
    ('evaluate_export', 'app.seorak_experiment.postprocess.evaluate_export'),
    ('visualize', 'app.seorak_experiment.postprocess.visualize_seorak'),
)
HOURS = {'smoke-15m': [0, .25, .5, .75, 1],
         'radio-24h-15m': [0, 1, 3, 6, 12, 22.25, 24]}


def commands(root, name):
    for stage, module in STAGES:
        cmd = [sys.executable, '-u', '-m', module, '--root', str(root), '--name', name]
        if stage == 'visualize':
            cmd += ['--all', '--snapshot-hours', *map(str, HOURS[name])]
        yield stage, cmd


def run(root, name):
    from app.seorak_experiment.experiment_paths import SeorakExperimentPaths
    from app.experiments.paths import atomic_json
    out = SeorakExperimentPaths(root).run(name)
    logdir = out / 'logs' / 'seorak-pipeline' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    logdir.mkdir(parents=True, exist_ok=False)
    report = {'name': name, 'complete': False, 'successful': False,
              'stages': {stage: {'status': 'pending'} for stage, _ in STAGES}}
    def save():
        atomic_json(logdir / 'stages.json', report)
    save()
    for stage, cmd in commands(root, name):
        print(f'========== {stage.upper()} ==========', flush=True)
        record = report['stages'][stage]
        record.update(status='running', command=cmd)
        save()
        start = time.perf_counter()
        try:
            with (logdir / (stage + '.log')).open('w', encoding='utf-8') as log:
                with subprocess.Popen(cmd, cwd=root, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, text=True,
                                      encoding='utf-8', errors='replace',
                                      env={**os.environ, 'PYTHONIOENCODING': 'utf-8'}) as proc:
                    try:
                        for line in proc.stdout:
                            log.write(line); log.flush()
                            print(line, end='', flush=True)
                        rc = proc.wait()
                    except BaseException:
                        proc.kill(); proc.wait(); raise
            record.update(status='passed' if rc == 0 else 'failed', returncode=rc)
        except BaseException as exc:
            record.update(status='failed', error=repr(exc))
            raise
        finally:
            record['seconds'] = time.perf_counter() - start
            save()
        if rc != 0:
            print('Pipeline stopped. Logs:', logdir, flush=True)
            return 1
    report.update(complete=True, successful=True)
    save()
    print('Stages: 3/3 PASS')
    print('Logs:', logdir)
    print('PASS: Seorak pipeline complete')
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=Path.cwd())
    p.add_argument('--name', choices=tuple(HOURS), required=True)
    p.add_argument('--dry-run', action='store_true')
    a = p.parse_args()
    root = a.root.resolve()
    if a.dry_run:
        for stage, cmd in commands(root, a.name):
            print(stage, subprocess.list2cmdline(cmd))
        return 0
    return run(root, a.name)


if __name__ == '__main__':
    sys.exit(main())
