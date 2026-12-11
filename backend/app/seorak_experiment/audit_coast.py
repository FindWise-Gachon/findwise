"""Read-only staging audit; low elevation is NOT a sea classification."""
import argparse
import json
from pathlib import Path
import numpy as np
from app.map_module.grid_spec import GridSpec
from app.map_module.osm_grid import load_common_osm_grid
from app.abm_reproduction.map_builder import build_inaccessible_mask
from app.seorak_experiment.prepare_terrain import ROOT, CASE, validate
from app.seorak_experiment.prepare_osm import digest


def summarize(e, valid, blocked, masks):
    zero = valid & (e == 0)
    low = valid & (e <= 0)
    water = masks['waterbody_mask']
    return {'zero': int(zero.sum()), 'nonpositive': int(low.sum()),
            'zero_water_overlap': int((zero & water).sum()),
            'zero_accessible': int((zero & ~blocked).sum()),
            'nonpositive_accessible': int((low & ~blocked).sum()),
            'blocked': int(blocked.sum()),
            'east_edge_zero': int(zero[:, -1].sum()),
            'east_edge_nonpositive': int(low[:, -1].sum())}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=ROOT)
    root = p.parse_args().root.resolve()
    stage = root/'data/processed/seorak/experiment-terrain/staging/eval-10m'/CASE
    names = ('grid.json','terrain.npz','dem-audit.json','features.geojson','osm-grid.npz')
    before = {n: digest(stage/n) for n in names}
    grid = GridSpec.load(stage/'grid.json')
    e, _, valid = validate(stage, grid)
    masks, _ = load_common_osm_grid(stage/'osm-grid.npz', expected_grid=grid)
    blocked = build_inaccessible_mask(grid, masks, valid)
    stats = summarize(e, valid, blocked, masks)
    features = json.loads((stage/'features.geojson').read_text(encoding='utf-8'))['features']
    print('========== COAST DIAGNOSTIC ==========')
    for k,v in stats.items(): print(f'{k}: {v:,}')
    print('Common features:', len(features))
    print('Common coastline tags:', sum(f.get('properties',{}).get('natural') == 'coastline' for f in features))
    print('NOTE: common extraction excludes natural=coastline; absence is not evidence of no coast.')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    west,south,east,north = grid.extent
    extent = (west,east,south,north)
    fig, axes = plt.subplots(2,2,figsize=(12,10), constrained_layout=True)
    im = axes[0,0].imshow(e,extent=extent,cmap='terrain',origin='upper',interpolation='nearest')
    fig.colorbar(im,ax=axes[0,0],label='m')
    axes[0,0].set_title('DEM elevation')
    for ax, arr, title in [(axes[0,1],valid & (e<=0),'Elevation <= 0 (NOT sea)'),(axes[1,0],masks['waterbody_mask'],'OSM waterbody'),(axes[1,1],blocked,'Existing policy: inaccessible')]:
        ax.imshow(arr,extent=extent,origin='upper',interpolation='nearest',cmap=ListedColormap(['white','#245b91']),vmin=0,vmax=1)
        ax.set_title(title)
    x,y = grid.to_projected(128.4893,38.14655)
    for ax in axes.flat:
        ax.plot(x,y,'r+',markersize=9); ax.set_aspect('equal'); ax.set_xlabel('Easting (m)'); ax.set_ylabel('Northing (m)')
    out = root/'data/processed/seorak/coordinate-preview/coast_diagnostic.png'
    out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('xb') as f: fig.savefig(f,format='png',dpi=160)
    plt.close(fig)
    if before != {n:digest(stage/n) for n in names}: raise RuntimeError('Staging inputs changed')
    print('Preview:',out)
    print('PASS: staging unchanged; sea classification and accessibility policy PENDING')

if __name__ == '__main__': main()
