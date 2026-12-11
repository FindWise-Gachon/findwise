"""Seorak-only coastline mask. Never changes existing terrain or OSM files."""
import argparse
import json
import tempfile
from pathlib import Path
import numpy as np
from shapely.geometry import LineString, Point, box, mapping
from shapely.ops import unary_union, polygonize_full
from rasterio.features import rasterize


def lines_of(g):
    if g.geom_type == 'LineString':
        if g.length: yield g
    elif hasattr(g, 'geoms'):
        for part in g.geoms: yield from lines_of(part)


def ocean_faces(lines, extent):
    frame = box(*extent)
    clipped = [p for line in lines for p in lines_of(line.intersection(frame))]
    if not clipped: raise ValueError('No coastline intersects grid')
    # Node the boundary and coast together. Reject incomplete topology.
    faces, cuts, dangles, invalid = polygonize_full(unary_union([frame.boundary, *clipped]))
    if any(not g.is_empty for g in (cuts, dangles, invalid)):
        raise ValueError('Incomplete coastline topology (cuts/dangles/invalid rings)')
    polygons = list(faces.geoms)
    if abs(sum(p.area for p in polygons)-frame.area) > 0.01:
        raise ValueError('Polygon coverage mismatch')
    labels = [set() for _ in polygons]
    # Use original directed segments, not direction of polygonized rings.
    for line in lines:
        coords = list(line.coords)
        for a,b in zip(coords,coords[1:]):
            for seg in lines_of(LineString([a,b]).intersection(frame)):
                if seg.length < 1e-7: continue
                mid = seg.interpolate(.5, normalized=True)
                dx,dy = b[0]-a[0],b[1]-a[1]
                norm = (dx*dx+dy*dy)**.5
                if not norm: continue
                # Find both adjacent faces with small perpendicular probes.
                for eps in (0.1,0.01,0.001,0.0001):
                    left = Point(mid.x-dy/norm*eps,mid.y+dx/norm*eps)
                    right = Point(mid.x+dy/norm*eps,mid.y-dx/norm*eps)
                    li = [i for i,p in enumerate(polygons) if p.contains(left)]
                    ri = [i for i,p in enumerate(polygons) if p.contains(right)]
                    if len(li)==len(ri)==1 and li!=ri:
                        labels[li[0]].add('land'); labels[ri[0]].add('sea'); break
                else:
                    raise ValueError('Ambiguous directed coastline segment')
    if any(len(s)!=1 for s in labels): raise ValueError('Unclassified or conflicting coastline faces')
    return [p for p,s in zip(polygons,labels) if s=={'sea'}]


def read_opl(path, project):
    nodes, ways = {}, []
    with path.open(encoding='utf-8') as f:
        for line in f:
            fields=line.split(); kind=fields[0][0]
            if kind=='n':
                x=next((s[1:] for s in fields[1:] if s.startswith('x')), '')
                y=next((s[1:] for s in fields[1:] if s.startswith('y')), '')
                if x and y: nodes[fields[0]]= (float(x),float(y))
            elif kind=='w':
                tags=next((s[1:] for s in fields[1:] if s.startswith('T')), '')
                if 'natural=coastline' not in tags.split(','): continue
                refs=next(s[1:] for s in fields[1:] if s.startswith('N')).split(',')
                ways.append(refs)
    return [LineString([project(*nodes[n]) for n in refs]) for refs in ways]


def main():
    from app.map_module.grid_spec import GridSpec
    from app.map_module.osm_extract import get_grid_bbox, run_osmium
    from app.map_module.osm_grid import load_common_osm_grid
    from app.abm_reproduction.map_builder import build_inaccessible_mask
    from app.seorak_experiment.prepare_terrain import ROOT, CASE, validate
    from app.seorak_experiment.prepare_osm import digest, EXPECTED_HASH
    from pyproj import Transformer
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=ROOT)
    root=p.parse_args().root.resolve()
    stage=root/'data/processed/seorak/experiment-terrain/staging/eval-10m'/CASE
    source=root/'data/raw/south-korea-261107.osm.pbf'
    names=('grid.json','terrain.npz','dem-audit.json','features.geojson','osm-grid.npz')
    before={n:digest(stage/n) for n in names}
    if digest(source)!=EXPECTED_HASH: raise ValueError('PBF hash mismatch')
    out=stage/'ocean-diagnostic'
    if out.exists(): raise FileExistsError(out)
    grid=GridSpec.load(stage/'grid.json'); e,_,valid=validate(stage,grid)
    masks,_=load_common_osm_grid(stage/'osm-grid.npz',expected_grid=grid)
    blocked=build_inaccessible_mask(grid,masks,valid)
    project=Transformer.from_crs('EPSG:4326',grid.crs,always_xy=True).transform
    with tempfile.TemporaryDirectory(dir=stage.parent) as tmp:
        work=Path(tmp); regional=work/'region.osm.pbf'; coast=work/'coast.osm.pbf'; opl=work/'coast.opl'
        bbox=','.join(f'{x:.8f}' for x in get_grid_bbox(grid,buffer_m=1000))
        run_osmium('extract','--bbox',bbox,'--strategy','smart',source,'-o',regional)
        run_osmium('tags-filter',regional,'w/natural=coastline','-o',coast)
        run_osmium('check-refs',coast)
        run_osmium('cat',coast,'-o',opl)
        lines=read_opl(opl,project)
        sea=ocean_faces(lines,grid.extent)
        ocean=rasterize([(mapping(g),1) for g in sea],out_shape=grid.shape,transform=grid.transform,all_touched=False,dtype='uint8').astype(bool)
        if not ocean.any() or ocean.all(): raise ValueError('Unexpected ocean coverage')
        for lon,lat in [(128.4893,38.14655),(128.48442136,38.15359798)]:
            if ocean[grid.lonlat_to_cell(lon,lat)]: raise ValueError('Representative point classified as ocean')
        stats={'coastline_ways':len(lines),'sea_polygons':len(sea),'ocean_cells':int(ocean.sum()),'ocean_nonpositive':int((ocean & (e<=0)).sum()),'nonpositive_outside_ocean':int((~ocean & (e<=0)).sum()),'newly_blocked':int((ocean & ~blocked).sum()),'proposed_blocked':int((ocean | blocked).sum())}
        print('========== OCEAN AUDIT ==========')
        for k,v in stats.items(): print(f'{k}: {v:,}')
        publish=work/'publish'; publish.mkdir()
        meta={'grid':grid.to_dict(),'source_sha256':EXPECTED_HASH,'policy':'OSM directed coastline; cell center; diagnostic only','stats':stats,'input_sha256':before}
        np.savez_compressed(publish/'ocean-mask.npz',ocean_mask=ocean,metadata=json.dumps(meta))
        with np.load(publish/'ocean-mask.npz',allow_pickle=False) as z:
            if not np.array_equal(z['ocean_mask'],ocean): raise ValueError('Roundtrip mismatch')
        (publish/'ocean-audit.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        w,s,east,n=grid.extent
        fig,axes=plt.subplots(1,3,figsize=(15,5),constrained_layout=True)
        for ax,arr,title in zip(axes,[e,ocean,ocean|blocked],['DEM and coastline','OSM ocean mask','Proposed inaccessible']):
            ax.imshow(arr,extent=(w,east,s,n),origin='upper',cmap='terrain' if title.startswith('DEM') else 'Blues',interpolation='nearest')
            for line in lines:
                for part in lines_of(line.intersection(box(*grid.extent))): ax.plot(*part.xy,color='red',linewidth=.6)
            ax.set_title(title); ax.set_aspect('equal')
        fig.savefig(publish/'ocean-preview.png',dpi=150); plt.close(fig)
        if before!={n:digest(stage/n) for n in names}: raise ValueError('Staging changed')
        if out.exists(): raise FileExistsError(out)
        publish.rename(out)
    print('Output:',out)
    print('PASS: ocean mask generated; visual review and model integration PENDING')

if __name__=='__main__': main()
