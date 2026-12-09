"""Run selected map, simulation, evaluation and research visualization stages."""
import argparse, hashlib, json, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path
from app.evaluation.run_experiment import ROOT, PRESETS, PMF, hours_for, _prepare_pmf, read_json, rows

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--preset',choices=PRESETS,default='smoke')
    p.add_argument('--resolution',choices=['eval-10m','paper-6.67m'])
    for k,t in [('agents',int),('hours',float),('interval',float),('seed',int),('workers',int),('pmf',Path)]: p.add_argument('--'+k,type=t)
    g=p.add_mutually_exclusive_group(required=True); g.add_argument('--all',action='store_true'); g.add_argument('--smoke',action='store_true'); g.add_argument('--case-id',action='append')
    p.add_argument('--skip-maps',action='store_true'); p.add_argument('--analysis-only',action='store_true'); p.add_argument('--no-figures',action='store_true')
    p.add_argument('--verbose',action='store_true'); p.add_argument('--show-osm',action='store_true'); p.add_argument('--snapshot-hours',type=float,nargs='+'); a=p.parse_args(); root=a.root.resolve(); res,n,h,dt=PRESETS[a.preset]; res=a.resolution or res
    settings=dict(resolution=res,agents=n if a.agents is None else a.agents,hours=hours_for(h if a.hours is None else a.hours,dt if a.interval is None else a.interval),seed=42 if a.seed is None else a.seed,pmf=dict(_prepare_pmf(read_json(a.pmf) if a.pmf else PMF)))
    base=root/'data/evaluation/yosemite/experiment-v2'; ids=sorted(r['case_id'] for r in rows(base/'cases_input.csv')) if a.all else ['YOSAR-2000-20000942','YOSAR-2000-20001009'] if a.smoke else list(dict.fromkeys(a.case_id))
    selection=['--all'] if a.all else ['--smoke'] if a.smoke else [v for i in ids for v in ('--case-id',i)]
    tag=hashlib.sha256(json.dumps([ids,settings],sort_keys=True).encode()).hexdigest()[:16]
    summary=base/'runs'/res/f'summary-{tag}.json'; out=base/'analysis'/'pipeline'/res/tag
    logdir=out/'logs'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    logdir.mkdir(parents=True,exist_ok=False)
    started=time.perf_counter(); stages=[]
    print(f'PIPELINE | {res} | {len(ids)} cases | {settings["agents"]} agents | seed {settings["seed"]}',flush=True)
    def run(module,args):
        t=time.perf_counter(); path=logdir/(module+'.log'); warnings=0
        cmd=[sys.executable,'-u','-m','app.evaluation.'+module,'--root',str(root),*args]
        print(f'STAGE: {module}',flush=True)
        with path.open('w',encoding='utf-8') as log:
            log.write(repr(cmd)+'\n'); log.flush()
            with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',env={**__import__('os').environ,'PYTHONIOENCODING':'utf-8'}) as proc:
                for line in proc.stdout:
                    log.write(line); log.flush()
                    warnings+=int('Warning:' in line)
                    if a.verbose or line.startswith(('MAP BUILD:', 'EXPERIMENT:', 'EVALUATION:', 'VISUALIZATION:', 'PROGRESS:')) or ('runnable=' in line) or line.startswith("{'case_id':"):
                        print(line.rstrip(),flush=True)
                rc=proc.wait()
        elapsed=time.perf_counter()-t
        stages.append(dict(stage=module,returncode=rc,seconds=elapsed,warning_lines=warnings,log=str(path)))
        (logdir/'stages.json').write_text(json.dumps(stages,indent=2),encoding='utf-8')
        print(f'  {"PASS" if rc==0 else "FAIL"} | {elapsed:.1f}s | warning lines: {warnings} | {path.name}',flush=True)
        if rc: raise RuntimeError(f'{module} failed; see {path}')
    if not a.analysis_only:
        if not a.skip_maps: run('build_experiment_maps',['--resolution',res,*selection])
        extra=[v for k in ('agents','hours','interval','seed','workers','pmf') if getattr(a,k) is not None for v in ('--'+k,str(getattr(a,k)))]
        run('run_experiment',['--preset',a.preset,'--resolution',res,*selection,*extra])
    report=read_json(summary)
    if [r['case_id'] for r in report]!=ids or any(r['status'] not in ('built','reused','excluded') for r in report): raise ValueError('Incomplete or failed run summary')
    run('evaluate_experiment',['--summary',str(summary),'--output',str(out)])
    if not a.no_figures: run('visualize_experiment',['--analysis',str(out),'--all',*(['--snapshot-hours',*map(str,a.snapshot_hours)] if a.snapshot_hours else []),*(['--show-osm'] if a.show_osm else [])])
    print(f'PIPELINE PASS: {out} | {time.perf_counter()-started:.1f}s',flush=True); print('LOGS:',logdir,flush=True)
if __name__=='__main__': main()
