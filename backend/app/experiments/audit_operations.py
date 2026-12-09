"""Isolated process-kill, recovery and corruption audit (serial worker only)."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import uuid4
from .paths import ROOT, ExperimentPaths, atomic_json, sha256
from .status import discover
from .audit_reproducibility import compare

# Child deliberately pauses before starting its second worker, after the first
# worker's result and evaluation have been committed by run_cases.consume.
CHILD = '''
import sys, time
from app.evaluation import run_experiment as legacy
from app.experiments import simulate
original = legacy.worker
calls = 0
def paused(task):
    global calls
    calls += 1
    if calls == 2:
        print("AUDIT_PAUSE", flush=True)
        time.sleep(600)
    return original(task)
legacy.worker = paused
simulate.main()
'''

def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=ROOT)
    p.add_argument('--reference', default='smoke-incremental')
    a = p.parse_args()
    paths = ExperimentPaths(a.root.resolve())
    ref = discover(paths, a.reference)
    require(len(ref)==2 and all(r['status']=='reused' and r['evaluation']=='complete' for r in ref), 'Need complete two-case smoke reference')
    name = 'ops-audit-' + uuid4().hex[:12]
    out = paths.run(name)
    out.mkdir(parents=True, exist_ok=False)
    args = ['--root', str(paths.root), '--preset','smoke','--smoke','--name',name,'--workers','1']
    env = {**os.environ, 'PYTHONUNBUFFERED':'1'}
    report = []
    def passed(label):
        report.append(label)
        atomic_json(out/'operations-audit.json', {'name':name,'passed':report})
        print('PASS | '+label, flush=True)
    def run(extra=(), expected=0):
        result = subprocess.run([sys.executable,'-m','app.experiments.simulate',*args,*extra],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',timeout=180)
        print(result.stdout)
        require((result.returncode==0)==(expected==0), 'Unexpected subprocess exit')
        return result.stdout
    # Use a file instead of a pipe so a timeout can be enforced on Windows.
    import time
    log = out/'interrupted.log'
    with log.open('w',encoding='utf-8') as f:
        proc = subprocess.Popen([sys.executable,'-u','-c',CHILD,*args],stdout=f,stderr=subprocess.STDOUT,env=env)
        try:
            deadline=time.monotonic()+180
            while time.monotonic()<deadline:
                if 'AUDIT_PAUSE' in log.read_text(encoding='utf-8',errors='replace'): break
                require(proc.poll() is None,'Child exited before pause; inspect interrupted.log')
                time.sleep(.1)
            else: raise TimeoutError('Pause not reached')
        finally:
            if proc.poll() is None: proc.kill()
            proc.wait(timeout=30)
    rows=discover(paths,name)
    require([r['status'] for r in rows]==['reused','pending'] and rows[0]['evaluation']=='complete','Interrupted state mismatch')
    passed('process killed between cases; first case and evaluation preserved')
    first=out/'cases'/rows[0]['case_id']/rows[0]['run_id']
    before={n:sha256(first/n) for n in ('manifest.json','probability_map.npz','nearest.npz')}
    # An uncommitted temporary directory must not count as a completed case.
    orphan=out/'cases'/rows[1]['case_id']/'audit-orphan-temp'
    orphan.mkdir(parents=True)
    (orphan/'partial.bin').write_bytes(b'incomplete')
    require(discover(paths,name)[1]['status']=='pending','Orphan accepted')
    passed('uncommitted directory ignored')
    stdout=run()
    require('1 built, 1 reused' in stdout,'Expected one build and one reuse')
    require(before=={n:sha256(first/n) for n in before},'Committed raw files changed')
    passed('resume reuses first case and builds second')
    require(len(compare(paths,a.reference,[name]))==2,'Comparison count mismatch')
    passed('recovered arrays and metrics equal reference')
    contract_hash=sha256(out/'config.json')
    stdout=run(('--seed','43'),expected=1)
    require('Output configuration differs' in stdout and sha256(out/'config.json')==contract_hash,'Configuration rejection not verified')
    passed('changed seed rejected')
    # Only mutate the newly created audit output, restoring it even on failure.
    target=first/'probability_map.npz'
    original=target.read_bytes()
    try:
        target.write_bytes(original+b'AUDIT_CORRUPTION')
        require(discover(paths,name)[0]['status']=='invalid','Corrupt file accepted by status')
        stdout=run(expected=1)
        require('Existing run mismatch' in stdout,'Cache rejection not verified')
        require(target.read_bytes()==original+b'AUDIT_CORRUPTION','Corrupt file silently overwritten')
        passed('corrupt cache detected and rejected without overwrite')
    finally:
        target.write_bytes(original)
    require(all(r['status']=='reused' and r['evaluation']=='complete' for r in discover(paths,name)),'Restored outputs invalid')
    # Rebuild transient summary after intentional failed attempt.
    run()
    passed('restored audit run valid')
    print(f'OPERATIONS PASS | {len(report)} checks | {name}')

if __name__=='__main__': main()
