"""Case-level execution using the existing validated ABM worker."""
import argparse
import csv
import json
import time
import traceback
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
from .config import ExperimentConfig, PRESETS, RESOLUTIONS
from .paths import ROOT, ExperimentPaths, atomic_json, safe_name, sha256
from .logging_utils import attempt_logger
from .grid_metadata import write_run_metadata

SMOKE_IDS=['YOSAR-2000-20000942','YOSAR-2000-20001009']

def select_cases(paths, all_cases=False, smoke=False, case_ids=None):
    def read(name):
        with (paths.cohort/name).open(encoding='utf-8-sig',newline='') as f:
            rows=list(csv.DictReader(f))
        result={r['case_id']:r for r in rows}
        if len(result)!=len(rows): raise ValueError('Duplicate case ID')
        return result
    inputs, truth=read('cases_input.csv'),read('cases_ground_truth.csv')
    if set(inputs)!=set(truth): raise ValueError('Cohort mismatch')
    ids=sorted(inputs) if all_cases else SMOKE_IDS.copy() if smoke else list(dict.fromkeys(case_ids or []))
    if not ids or any(i not in inputs for i in ids): raise ValueError('Empty or unknown case selection')
    for i in ids: safe_name(i)
    return ids,inputs,truth


def run_cases(paths, config, ids, inputs, truth, name, logger):
    from app.evaluation import run_experiment as legacy
    import numpy as np
    out=paths.run(name); out.mkdir(parents=True,exist_ok=True)
    settings=config.settings()
    worker_settings=dict(resolution=config.resolution,agents=config.agents,hours=settings['snapshot_hours'],seed=config.seed,pmf=settings['pmf'],collect_telemetry=True)
    app=Path(legacy.__file__).resolve().parents[1]
    code={str(f.relative_to(app)):sha256(f) for f in sorted((app/'abm_reproduction').rglob('*.py')) if not f.name.startswith('test_')}
    for f in ('run_experiment.py','build_experiment_maps.py'): code[f]=sha256(app/'evaluation'/f)
    contract={'settings':worker_settings,'case_ids':ids,'code':code,'numpy':np.__version__,
              'inputs':{i:inputs[i] for i in ids}, 'truth':{i:truth[i] for i in ids},
              'maps':{i:sha256(paths.case_map(config.resolution,i)/'manifest.json') for i in ids}}
    manifest=out/'config.json'
    if manifest.exists():
        if json.loads(manifest.read_text(encoding='utf-8'))!=contract: raise ValueError('Output configuration differs; choose a new --name')
    else: atomic_json(manifest,contract)
    tasks=[(paths.case_map(config.resolution,i),out/'cases',inputs[i],truth[i],worker_settings,code) for i in ids]
    results=[]; start=time.monotonic()
    logger.info("START | %s | %s | agents=%d | hours=%g | seed=%d | workers=%d | cases=%d",name,config.resolution,config.agents,config.hours,config.seed,config.workers,len(ids))
    def consume(r):
        if r['status'] in ('built','reused'):
            try:
                i=r['case_id']; run_id=r['run_id']
                metadata=write_run_metadata(out/'cases'/i/run_id, paths.case_map(config.resolution,i), i, run_id)
                r['grid_id']=metadata['grid_id']
            except Exception as exc:
                r={**r,'status':'failed','error':str(exc),'traceback':traceback.format_exc()}
        if r['status'] in ('built','reused'):
            try:
                from .evaluate import evaluate_case
                evaluate_case(paths,out,contract,r)
                r['evaluation']='complete'
            except Exception as exc:
                r['evaluation']='failed'; r['evaluation_error']=str(exc)
                logger.error('Evaluation failed for %s: %s',r['case_id'],traceback.format_exc())
        results.append(r); elapsed=time.monotonic()-start; done=len(results)
        eta=elapsed/done*(len(tasks)-done)
        logger.info('[%d/%d] %s | %s | elapsed %.1fs | ETA ~%.1fs',done,len(tasks),r['case_id'],r['status'],elapsed,eta)
        if r['status']=='failed': logger.error('%s\n%s',r.get('error'),r.get('traceback',''))
        atomic_json(out/'summary.json',{'settings':worker_settings,'results':sorted(results,key=lambda x:x['case_id']),'complete':done==len(tasks),'successful':done==len(tasks) and not any(x['status']=='failed' for x in results)})
        atomic_json(out/'cases'/'summary.json', sorted(results,key=lambda x:x['case_id']))
    if config.workers==1:
        for task in tasks: consume(legacy.worker(task))
    else:
        with ProcessPoolExecutor(max_workers=config.workers) as pool:
            futures={pool.submit(legacy.worker,t):t[2]['case_id'] for t in tasks}
            for f in as_completed(futures):
                try: r=f.result()
                except Exception as exc: r={'case_id':futures[f],'status':'failed','error':repr(exc),'traceback':traceback.format_exc()}
                consume(r)
    failed=sum(r['status']=='failed' for r in results)
    logger.info('SIMULATION: %d built, %d reused, %d excluded, %d failed',*(sum(r['status']==s for r in results) for s in ('built','reused','excluded','failed')))
    if failed: raise RuntimeError(f'{failed} cases failed')
    return results


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--preset',choices=PRESETS,default='smoke'); p.add_argument('--resolution',choices=RESOLUTIONS); p.add_argument('--name',required=True)
    for key,typ in [('agents',int),('hours',float),('interval',float),('seed',int),('workers',int)]: p.add_argument('--'+key,type=typ)
    g=p.add_mutually_exclusive_group(required=True); g.add_argument('--all',action='store_true'); g.add_argument('--smoke',action='store_true'); g.add_argument('--case-id',action='append')
    a=p.parse_args(); paths=ExperimentPaths(a.root.resolve()); config=ExperimentConfig.from_preset(a.preset,a.resolution,**{k:getattr(a,k) for k in ('agents','hours','interval','seed','workers') if getattr(a,k) is not None})
    ids,inputs,truth=select_cases(paths,a.all,a.smoke,a.case_id)
    with attempt_logger(paths.run(a.name)) as (logger,_): run_cases(paths,config,ids,inputs,truth,a.name,logger)

if __name__=='__main__': main()
