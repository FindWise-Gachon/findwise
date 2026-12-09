"""Orchestrate validated experiment stages; resume by repeating the same command."""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from .config import ExperimentConfig, PRESETS, RESOLUTIONS
from .paths import ROOT, ExperimentPaths, atomic_json, safe_name, sha256
from .logging_utils import attempt_logger


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def cohort_ids(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        rows = csv.DictReader(stream)
        if not rows.fieldnames or 'case_id' not in rows.fieldnames:
            raise ValueError('Cohort CSV requires case_id column')
        ids = [safe_name(row['case_id']) for row in rows]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError('Empty or duplicate cohort IDs')
    return sorted(ids)


def execute(module, args, folder, logger):
    cmd = [sys.executable, '-u', '-m', 'app.experiments.' + module, *args]
    with (folder / (module + '.log')).open('w', encoding='utf-8') as log:
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding='utf-8', errors='replace',
                              env={**os.environ, 'PYTHONIOENCODING': 'utf-8'}) as proc:
            try:
                for line in proc.stdout:
                    log.write(line); log.flush(); logger.info('%s', line.rstrip().removeprefix('[INFO] '))
                return proc.wait()
            except BaseException:
                proc.terminate(); proc.wait(); raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=ROOT)
    p.add_argument('--preset', choices=PRESETS, default='smoke')
    p.add_argument('--resolution', choices=RESOLUTIONS)
    p.add_argument('--name')
    for key, typ in [('agents',int),('hours',float),('interval',float),('seed',int),('workers',int)]:
        p.add_argument('--'+key,type=typ)
    g=p.add_mutually_exclusive_group()
    g.add_argument('--all',action='store_true'); g.add_argument('--smoke',action='store_true'); g.add_argument('--case-id',action='append'); g.add_argument('--cohort')
    p.add_argument('--analysis-only',action='store_true'); p.add_argument('--skip-maps',action='store_true'); p.add_argument('--no-figures',action='store_true'); p.add_argument('--show-osm',action='store_true'); p.add_argument('--snapshot-hours',type=float,nargs='+')
    p.add_argument('--partial',action='store_true'); a=p.parse_args();
    if a.partial and not a.analysis_only: p.error('--partial requires --analysis-only')
    paths=ExperimentPaths(a.root.resolve()); name=safe_name(a.name or a.preset); out=paths.run(name)
    common=['--root',str(paths.root)]; named=common+['--name',name]
    stages=[]
    if a.analysis_only:
        if any([a.all,a.smoke,a.case_id,a.cohort,a.resolution,a.agents is not None,a.hours is not None,a.interval is not None,a.seed is not None,a.workers is not None]): p.error('Analysis-only uses existing configuration; specify --name only for selection')
        config=read(out/'config.json'); ids=config['case_ids']; hours=config['settings']['hours']
    else:
        from .simulate import select_cases
        if not any([a.all,a.smoke,a.case_id,a.cohort]): p.error('Select cases explicitly')
        source=None
        if a.cohort:
            source=paths.cohort/'cohorts'/(safe_name(a.cohort)+'.csv')
            a.case_id=cohort_ids(source)
        ids,_,_=select_cases(paths,a.all,a.smoke,a.case_id)
        cfg=ExperimentConfig.from_preset(a.preset,a.resolution,**{k:getattr(a,k) for k in ('agents','hours','interval','seed','workers') if getattr(a,k) is not None})
        hours=cfg.settings()['snapshot_hours']; selection=[v for i in ids for v in ('--case-id',i)]
        contract={'case_ids':ids,'settings':{k:v for k,v in cfg.settings().items() if k!='workers'},'cohort':a.cohort,'cohort_sha256':sha256(source) if source else None}
        target=out/'pipeline_selection.json'
        if target.exists() and read(target)!=contract: raise ValueError('Pipeline selection differs; choose a new --name')
        if (out/'config.json').exists():
            existing=read(out/'config.json'); expected=dict(resolution=cfg.resolution,agents=cfg.agents,hours=hours,seed=cfg.seed,pmf=cfg.settings()['pmf'],collect_telemetry=True)
            if existing['case_ids']!=ids or existing['settings']!=expected: raise ValueError('Existing simulation differs; choose a new --name')
        atomic_json(target,contract)
        stages.append(('prepare',common))
        if not a.skip_maps: stages.append(('build_maps',common+['--resolution',cfg.resolution]+selection))
        stages.append(('simulate',named+['--preset',cfg.preset,'--resolution',cfg.resolution]+[v for k in ('agents','hours','interval','seed','workers') for v in ('--'+k,str(getattr(cfg,k)))]+selection))
    stages.append(('evaluate',named+(['--partial'] if a.partial else [])))
    if not a.no_figures:
        snapshots=a.snapshot_hours if a.snapshot_hours is not None else ([h for h in (0,1,3,6,12,24) if h in hours] if hours[-1]==24 else [hours[0],hours[len(hours)//2],hours[-1]])
        if any(h not in hours for h in snapshots): p.error('Requested snapshot is not saved')
        stages.append(('visualize',named+['--all','--snapshot-hours',*map(str,snapshots)]+(['--show-osm'] if a.show_osm else [])+(['--partial'] if a.partial else [])))
    with attempt_logger(out) as (logger,folder):
        records=[]; start=time.monotonic()
        logger.info('PIPELINE | %s | %d selected cases',name,len(ids))
        for module,args in stages:
            record={'stage':module,'status':'running','returncode':None}; records.append(record); atomic_json(folder/'stages.json',records); t=time.monotonic()
            try:
                code=execute(module,args,folder,logger); record.update(returncode=code,status='passed' if code==0 else 'failed')
                if code: raise RuntimeError(f'{module} failed (exit {code})')
            except BaseException:
                record['status']='failed'; raise
            finally:
                record['seconds']=time.monotonic()-t; atomic_json(folder/'stages.json',records)
                if module=='simulate' and (out/'summary.json').exists():
                    results=read(out/'summary.json')['results']; atomic_json(folder/'case_status.json',results)
                    with (folder/'failed_excluded_cases.csv').open('w',encoding='utf-8',newline='') as f:
                        w=csv.DictWriter(f,fieldnames=['case_id','status','details']); w.writeheader(); w.writerows({'case_id':r['case_id'],'status':r['status'],'details':json.dumps(r,ensure_ascii=False)} for r in results if r['status'] in ('failed','excluded'))
            logger.info('STAGE PASS | %s | %.2fs',module,record['seconds'])
        logger.info('PIPELINE PASS | %d stages | %.2fs',len(records),time.monotonic()-start)

if __name__=='__main__': main()
