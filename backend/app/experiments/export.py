"""Read-only prior export and location queries; no radio update policy."""
import argparse
import math
import numpy as np
from pathlib import Path
from pyproj import Transformer
from app.map_module.grid_spec import GridSpec
from .paths import ROOT, ExperimentPaths, safe_name, sha256, atomic_json
from .evaluate import read
from .grid_metadata import describe_grid

class Prior:
    def __init__(self, paths, name, case_id):
        base=paths.run(name); cid=safe_name(case_id)
        summary=read(base/'summary.json'); config=read(base/'config.json')
        matches=[r for r in summary['results'] if r['case_id']==cid and r['status'] in ('built','reused')]
        if len(matches)!=1: raise ValueError('Expected one completed case')
        r=matches[0]; rid=safe_name(r['run_id']); self.folder=base/'cases'/cid/rid
        m=read(self.folder/'manifest.json'); sig=m['signature']; self.truth=sig['truth']
        if sig['settings']!=config['settings'] or sig['input']!=config['inputs'][cid] or sig['truth']!=config['truth'][cid] or sig['map']!=config['maps'][cid]: raise ValueError('Run signature mismatch')
        for f in ('grid.json','timeline.json','probability_map.npz'):
            if sha256(self.folder/f)!=m['files'][f]: raise ValueError('Run hash mismatch: '+f)
        self.grid=GridSpec.load(self.folder/'grid.json'); g=self.grid
        self.meta=read(self.folder/'integration.json'); expected=describe_grid(g,cid)
        expected.update(run_id=rid,grid_sha256=sha256(self.folder/'grid.json'),map_manifest_sha256=sig['map'],timeline_sha256=sha256(self.folder/'timeline.json'),probability_sha256=sha256(self.folder/'probability_map.npz'),time_reference='elapsed_from_ipp',simulation_start_at=None,probability_kind='point_in_time_prior',supported_ui_radius_m=[50,100,200,300])
        if self.meta!=expected or r['grid_id']!=expected['grid_id']: raise ValueError('Integration metadata mismatch')
        md=paths.case_map(sig['settings']['resolution'],cid); mm=read(md/'manifest.json')
        if sha256(md/'manifest.json')!=sig['map'] or GridSpec.load(md/'grid.json')!=g: raise ValueError('Map mismatch')
        for f in ('terrain.npz','model-map.npz'):
            if sha256(md/f)!=mm['files'][f]: raise ValueError('Map hash mismatch: '+f)
        with np.load(md/'terrain.npz',allow_pickle=False) as z: self.valid=z['valid']
        with np.load(md/'model-map.npz',allow_pickle=False) as z: self.blocked=z['inaccessible_mask']
        if self.valid.shape!=g.shape or self.blocked.shape!=g.shape: raise ValueError('Mask shape mismatch')
        with np.load(self.folder/'probability_map.npz',allow_pickle=False) as z:
            self.hours=z['requested_hours']; self.steps=z['target_steps']; self.seconds=z['elapsed_seconds']; self.offsets=z['frame_offsets']; self.ix=z['cell_indices']; self.counts=z['counts']; self.n=int(z['num_agents']); shape=tuple(z['grid_shape'])
        if shape!=g.shape or self.n!=sig['settings']['agents'] or self.n<=0 or list(self.hours)!=sig['settings']['hours'] or len(self.offsets)!=len(self.hours)+1 or self.offsets[0]!=0 or self.offsets[-1]!=len(self.ix) or len(self.ix)!=len(self.counts) or np.any(np.diff(self.offsets)<=0): raise ValueError('Invalid sparse structure')
        timeline=read(self.folder/'timeline.json')
        if timeline['case_id']!=cid or timeline['run_id']!=rid or timeline['hours']!=self.hours.tolist() or timeline['steps']!=self.steps.tolist() or timeline['elapsed_seconds']!=self.seconds.tolist(): raise ValueError('Timeline mismatch')
        for j in range(len(self.hours)):
            i,c=self.frame(j); y,x=np.divmod(i,g.columns)
            if np.any(i<0) or np.any(i>=g.cell_count) or np.any(np.diff(i)<=0) or np.any(c<=0) or c.sum()!=self.n or not self.valid[y,x].all() or self.blocked[y,x].any(): raise ValueError('Invalid sparse frame')
        self.transform=Transformer.from_crs(g.crs,'EPSG:4326',always_xy=True)
    def frame(self,j):
        a,b=self.offsets[j:j+2]; return self.ix[a:b],self.counts[a:b]
    def index(self,h):
        matches=np.flatnonzero(np.isclose(self.hours,h,rtol=0,atol=1e-8))
        if len(matches)!=1: raise ValueError('Requested hour not saved')
        return int(matches[0])
    def centers(self,i):
        g=self.grid; y,x=np.divmod(i,g.columns); return g.origin_x+(x+.5)*g.cell_size_m,g.origin_y-(y+.5)*g.cell_size_m
    def location(self,lon,lat):
        if not (math.isfinite(lon) and math.isfinite(lat) and -180<=lon<=180 and -90<=lat<=90): raise ValueError('Invalid lon/lat')
        g=self.grid; x,y=g.to_projected(lon,lat); cell=g.projected_to_cell(x,y)
        result=dict(lon=lon,lat=lat,x=x,y=y,inside_grid=cell is not None,row=None,col=None,cell_id=None,valid=None,accessible=None,warnings=[])
        if cell is None: result['warnings'].append(dict(code='OUTSIDE_GRID',message='Location outside grid')); return result
        row,col=cell; valid=bool(self.valid[row,col]); accessible=valid and not bool(self.blocked[row,col]); result.update(row=int(row),col=int(col),cell_id=int(row*g.columns+col),valid=valid,accessible=accessible)
        if not valid: result['warnings'].append(dict(code='INVALID_TERRAIN',message='Invalid terrain cell'))
        elif not accessible: result['warnings'].append(dict(code='INACCESSIBLE_CELL',message='Cell inaccessible to ABM agents'))
        return result
    def query(self,h,lon,lat,radii):
        j=self.index(h); loc=self.location(lon,lat); i,c=self.frame(j); x,y=self.centers(i); d=np.hypot(x-loc['x'],y-loc['y']); mass={}
        for radius in radii:
            if not math.isfinite(radius) or radius<=0: raise ValueError('Radius must be positive and finite')
            mass[str(radius)]=float(c[d<=radius].sum()/self.n)
        return dict(case_id=self.meta['case_id'],run_id=self.meta['run_id'],grid_id=self.meta['grid_id'],hour=float(self.hours[j]),elapsed_seconds=float(self.seconds[j]),location=loc,cell_probability=float(c[i==loc['cell_id']].sum()/self.n) if loc['inside_grid'] else None,radius_probability=mass,radius_policy='projected distance to cell centers; inclusive; grid mass only')
    def geojson(self,h):
        j=self.index(h); i,c=self.frame(j); x,y=self.centers(i); lon,lat=self.transform.transform(x,y,errcheck=True); features=[]
        for k,ct,a,b in zip(i,c,lon,lat):
            row,col=divmod(int(k),self.grid.columns); features.append(dict(type='Feature',geometry=dict(type='Point',coordinates=[float(a),float(b)]),properties=dict(cell_id=int(k),row=row,col=col,count=int(ct),probability=float(ct/self.n))))
        return dict(type='FeatureCollection',features=features,metadata=dict(case_id=self.meta['case_id'],run_id=self.meta['run_id'],grid_id=self.meta['grid_id'],hour=float(self.hours[j]),step=int(self.steps[j]),elapsed_seconds=float(self.seconds[j]),num_agents=self.n,probability_kind='point_in_time_prior',geometry_policy='positive probability cell centers; absent cells have zero mass'))

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--name',required=True); p.add_argument('--case-id',required=True); p.add_argument('--hours',type=float,nargs='+'); p.add_argument('--lon',type=float); p.add_argument('--lat',type=float); p.add_argument('--radius',type=float,nargs='+',default=[50,100,200,300]); p.add_argument('--ground-truth',action='store_true'); a=p.parse_args()
    if (a.lon is None)!=(a.lat is None): p.error('Provide both lon and lat')
    prior=Prior(ExperimentPaths(a.root.resolve()),a.name,a.case_id); hours=a.hours if a.hours is not None else prior.hours.tolist(); indices=[prior.index(h) for h in hours]; out=prior.folder/'exports'; atomic_json(out/'prior_metadata.json',prior.meta)
    for j in sorted(set(indices)):
        h=float(prior.hours[j]); atomic_json(out/'prior'/f'frame-{j:04d}.geojson',prior.geojson(h))
    if a.lon is not None: atomic_json(out/'location_query.json',[prior.query(float(prior.hours[j]),a.lon,a.lat,a.radius) for j in indices])
    if a.ground_truth:
        atomic_json(out/'evaluation_only'/'ground_truth.json',dict(case_id=a.case_id,grid_id=prior.meta['grid_id'],run_id=prior.meta['run_id'],found_lon=float(prior.truth['found_lon']),found_lat=float(prior.truth['found_lat']),verified_elapsed_from_ipp_hours=None,usage='evaluation only; not a prediction input'))
    print(f'EXPORT PASS | {a.case_id} | {len(set(indices))} frames | {out}')

if __name__=='__main__': main()
