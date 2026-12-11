"""Seorak adaptation of app.experiments.visualize; offline scenario figures."""
import argparse
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LightSource, LogNorm
from matplotlib.ticker import MaxNLocator, FuncFormatter
from app.evaluation.build_experiment_maps import digest
from app.evaluation.evaluate_experiment import ROOT, read_json, centers, evaluate
from app.map_module.grid_spec import GridSpec
from app.experiments.paths import sha256, atomic_json
from app.seorak_experiment.experiment_paths import SeorakExperimentPaths, CASE_ID
from app.experiments.evaluate import read

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--name',required=True); p.add_argument('--case-id',action='append'); p.add_argument('--all',action='store_true'); p.add_argument('--snapshot-hours',type=float,nargs='+'); p.add_argument('--show-osm',action='store_true'); p.add_argument('--partial',action='store_true'); a=p.parse_args()
    if not a.all and not a.case_id: p.error('Choose --case-id or --all')
    base=SeorakExperimentPaths(a.root.resolve()).run(a.name)
    source=base/('partial-metrics' if a.partial else 'metrics')/'evaluation.json'
    data=read(source); config=read(base/'config.json')
    ids=[c['case_id'] for c in data['cases']]
    if data['partial'] != a.partial or data['selected_cases'] != len(config['case_ids']) or len(ids)!=len(set(ids)) or set(ids)!=set(data['evaluated_ids']) or not set(ids)<=set(config['case_ids']):
        raise ValueError('Evaluation selection mismatch')
    from app.experiments.status import discover
    committed={(r['case_id'],r['run_id']) for r in discover(SeorakExperimentPaths(a.root.resolve()),a.name) if r['status']=='reused'}
    if not {(c['case_id'],c['run_id']) for c in data['cases']}<=committed:
        raise ValueError('Evaluation references invalid runs')
    if not a.partial and set(ids)!=set(config['case_ids'])- {r['case_id'] for r in data['excluded']}:
        raise ValueError('Incomplete final evaluation')
    out=base/('partial-figures' if a.partial else 'figures'); out.mkdir(parents=True,exist_ok=True)
    coverage=f"Scenario only | representative coordinates | evaluated {len(ids)}/{len(config['case_ids'])} cases"
    source_hash=sha256(source)
    protected = {source: source_hash, base/'config.json': sha256(base/'config.json')}
    count=0
    for c in data['cases']:
        if not a.all and c['case_id'] not in a.case_id: continue
        folder=base/'cases'/c['case_id']/c['run_id']; evaluate(folder)
        for filename in (*read(folder/'manifest.json')['files'], 'manifest.json', 'integration.json'):
            protected[folder/filename] = sha256(folder/filename)
        grid=GridSpec.load(folder/'grid.json'); m=read_json(folder/'manifest.json')['signature']; row=m['input']; truth=m['truth']; ipp=grid.to_projected(float(row['ipp_lon']),float(row['ipp_lat'])); found=grid.to_projected(float(truth['found_lon']),float(truth['found_lat']))
        dest=out/'cases'/c['case_id']/c['run_id'] if a.partial else folder/'figures'; dest.mkdir(parents=True,exist_ok=True)
        with np.load(folder/'probability_map.npz',allow_pickle=False) as z:
            hours=z['requested_hours']; offsets=z['frame_offsets']; ix=z['cell_indices']; counts=z['counts']; n=int(z['num_agents'])
            chosen=sorted(set([0,len(hours)//2,len(hours)-1])) if a.snapshot_hours is None else sorted({int(np.argmin(abs(hours-h))) for h in a.snapshot_hours});
            if a.snapshot_hours is not None and any(not np.any(np.isclose(hours,h,rtol=0,atol=1e-8)) for h in a.snapshot_hours): raise ValueError('Requested snapshot not saved');
            fig,axes=plt.subplots(1,len(chosen),figsize=(5*len(chosen),5),squeeze=False,layout='constrained')
            mapdir=SeorakExperimentPaths(a.root.resolve()).case_map(c['resolution'],c['case_id'])
            mm=read_json(mapdir/'manifest.json')
            if digest(mapdir/'manifest.json')!=m['map'] or digest(mapdir/'terrain.npz')!=mm['files']['terrain.npz']: raise ValueError('Terrain provenance mismatch')
            with np.load(mapdir/'terrain.npz',allow_pickle=False) as terrain:
                full_elev=terrain['elevation_m']; full_valid=terrain['valid']; stride=max(1,grid.rows//800); elev=full_elev[::stride,::stride]; valid=full_valid[::stride,::stride]
                shade=LightSource(azdeg=315,altdeg=45).hillshade(np.where(valid,elev,np.nan),dx=grid.cell_size_m*stride,dy=grid.cell_size_m*stride)
            w,s,e,north=grid.extent
            osm_points=[]
            if a.show_osm:
                if digest(mapdir/'osm-grid.npz')!=mm['files']['osm-grid.npz']: raise ValueError('OSM provenance mismatch')
                with np.load(mapdir/'osm-grid.npz',allow_pickle=False) as osm:
                    for key,color,label in [('road_mask','slategray','Road'),('trail_mask','saddlebrown','Trail')]:
                        yy,xx=np.nonzero(osm[key]); osm_points.append((w+(xx+.5)*grid.cell_size_m,north-(yy+.5)*grid.cell_size_m,color,label))
            for ax,j in zip(axes[0],chosen):
                w,s,e,north=grid.extent; ax.imshow(shade,extent=(w,e,s,north),cmap='gray',alpha=.45,origin='upper',vmin=0,vmax=1); l,r=offsets[j:j+2]; xy=centers(grid,ix[l:r]); sc=ax.scatter(xy[:,0],xy[:,1],c=counts[l:r]/n,cmap='plasma',norm=LogNorm(vmin=min(1/n,.5),vmax=1),s=26,edgecolors='white',linewidths=.35); ax.scatter(*ipp,marker='+',color='cyan',label='Representative IPP',s=65,linewidths=1.5,zorder=5); ax.scatter(*found,marker='x',c='green',label='Representative find (eval only)'); w,s,e,north=grid.extent; ax.set(xlim=(w,e),ylim=(s,north),aspect='equal',title=f'{hours[j]:g} h',xlabel='Easting (m)',ylabel='Northing (m)'); ax.legend(loc='upper right'); ax.xaxis.set_major_locator(MaxNLocator(4)); ax.yaxis.set_major_locator(MaxNLocator(5)); ax.xaxis.set_major_formatter(FuncFormatter(lambda x,pos:f'{x/1000:g}')); ax.yaxis.set_major_formatter(FuncFormatter(lambda x,pos:f'{x/1000:g}')); ax.set(xlabel='Easting (km)',ylabel='Northing (km)')
                if hours[j]==0:
                    ax.scatter(xy[:,0],xy[:,1],c=counts[l:r]/n,cmap='plasma',norm=sc.norm,s=120,edgecolors='black',linewidths=.7,zorder=4)
                for ox,oy,color,label in osm_points: ax.scatter(ox,oy,s=.4,color=color,alpha=.45,label=label,zorder=1.5)
                ax.legend(loc='upper right')
            fig.colorbar(sc,ax=list(axes[0]),label='Cell probability'); fig.suptitle(f"{c['case_id']} | {c['resolution']} | seed {c['seed']}\n{coverage}"); fig.savefig(dest/'probability_snapshots.png',dpi=160);
            points=np.vstack([centers(grid,ix[offsets[j]:offsets[j+1]]) for j in chosen]+[np.asarray([ipp,found])]); lo=points.min(axis=0); hi=points.max(axis=0); pad=max(250,float(max(hi-lo))*.12);
            cell=grid.cell_size_m
            xlo,xhi=max(w,lo[0]-pad),min(e,hi[0]+pad); ylo,yhi=max(s,lo[1]-pad),min(north,hi[1]+pad)
            c0=max(0,int(np.floor((xlo-w)/cell))); c1=min(grid.columns,int(np.ceil((xhi-w)/cell)))
            r0=max(0,int(np.floor((north-yhi)/cell))); r1=min(grid.rows,int(np.ceil((north-ylo)/cell)))
            if c1-c0>=2 and r1-r0>=2:
                crop=np.where(full_valid[r0:r1,c0:c1],full_elev[r0:r1,c0:c1],np.nan)
                zoomshade=LightSource(azdeg=315,altdeg=45).hillshade(crop,dx=cell,dy=cell)
                for ax in axes[0]:
                    ax.images[0].set_data(zoomshade); ax.images[0].set_extent((w+c0*cell,w+c1*cell,north-r1*cell,north-r0*cell))
                    ax.set(xlim=(xlo,xhi),ylim=(ylo,yhi))
            fig.savefig(dest/'probability_snapshots_zoom.png',dpi=160); plt.close(fig)
        fs=[f for f in data['frames'] if f['run_id']==c['run_id'] and f['case_id']==c['case_id']]; fs.sort(key=lambda f:f['hour']); fig,ax=plt.subplots(); ax.plot([f['hour'] for f in fs],[f['expected_distance_m'] for f in fs],marker='o'); ax.set(xlabel='Simulation hours',ylabel='Expected distance to representative find (m)',title=c['case_id']+' | scenario only'); fig.tight_layout(); fig.savefig(dest/'distance_over_time.png',dpi=160); plt.close(fig); count+=1
    selected=[c for c in data['cases'] if a.all or c['case_id'] in a.case_id]
    keys=sorted({c['condition_id'] for c in selected})
    common=set.intersection(*[{c['case_id'] for c in selected if c['condition_id']==k} for k in keys]) if keys else set()
    if not common: raise ValueError('No common cases for comparison')
    selected=[c for c in selected if c['case_id'] in common]
    labels=[next(f"{c['resolution']} / seed {c['seed']} / n={c['agents']}\n{k[:8]}" for c in selected if c['condition_id']==k) for k in keys]
    for metric in ('energy_m','nearest_mean_m','runtime_seconds'):
        fig,ax=plt.subplots(figsize=(max(7,len(keys)*2),5),layout='constrained'); ax.boxplot([[c[metric] for c in selected if c['condition_id']==k] for k in keys]); ax.set_xticks(range(1,len(keys)+1),labels,rotation=20); ax.set_ylabel(metric); fig.suptitle(coverage); fig.savefig(out/(metric+'_comparison.png'),dpi=160); plt.close(fig)
    for metric in ('recall_at_1km2','bin_100m_recall_at_1km2','bin_250m_recall_at_1km2','expected_distance_m','boundary_agents','mass_within_50m','mass_within_100m','mass_within_200m','mass_within_300m'):
        fig,ax=plt.subplots(layout='constrained')
        for k,label in zip(keys,labels):
            fs=[f for f in data['frames'] if f['condition_id']==k and any(c['run_id']==f['run_id'] and c['case_id']==f['case_id'] for c in selected)]; hs=sorted({f['hour'] for f in fs}); vals=[[(f[metric]/f['agents'] if metric=='boundary_agents' else f[metric]) for f in fs if f['hour']==h and f[metric] is not None] for h in hs]; ax.plot(hs,[np.mean(v) if v else np.nan for v in vals],label=label)
        ax.set(xlabel='Simulation hours',ylabel='Boundary agent fraction' if metric=='boundary_agents' else metric); ax.legend(fontsize=7); fig.suptitle(coverage); fig.savefig(out/(metric+'_comparison.png'),dpi=160); plt.close(fig)
    from app.evaluation.evaluate_experiment import AREAS
    fig,ax=plt.subplots(layout='constrained')
    for k,label in zip(keys,labels):
        fs=[f for f in data['frames'] if f['condition_id']==k and f['case_id'] in common]
        for h in sorted({f['hour'] for f in fs}):
            if h not in (min(f['hour'] for f in fs),max(f['hour'] for f in fs)): continue
            vals=[[f[f'recall_at_{b:g}km2'] for f in fs if f['hour']==h and f[f'recall_at_{b:g}km2'] is not None] for b in AREAS]
            ax.plot(AREAS,[np.mean(v) if v else np.nan for v in vals],marker='o',label=f'{label} / {h:g}h')
    ax.set(xlabel='Search area (km²)',ylabel='Recall (fractional ties)',xscale='log',ylim=(0,1.05)); ax.legend(fontsize=7); fig.suptitle(coverage); fig.savefig(out/'recall_by_area.png',dpi=160); plt.close(fig)
    if sha256(source)!=source_hash: raise ValueError('Evaluation changed during visualization; rerun')
    if any(sha256(path)!=h for path,h in protected.items()): raise ValueError('Protected input changed')
    print('Protected input files unchanged:', len(protected))
    atomic_json(out/'visualization.json',dict(partial=a.partial,selected_cases=len(config['case_ids']),evaluated_cases=len(ids),plotted_cases=count,plotted_ids=[c['case_id'] for c in data['cases'] if a.all or c['case_id'] in a.case_id],evaluation_sha256=source_hash))
    print(f'VISUALIZATION: {count} runs | {coverage}')
    if not count: raise SystemExit(1)

if __name__=='__main__': main()
