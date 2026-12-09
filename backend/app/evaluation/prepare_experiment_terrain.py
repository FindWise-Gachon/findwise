"""Plan Yosemite experiment terrain; optionally download missing USGS tiles and extract shared OSM."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
from urllib.request import urlretrieve

import rasterio
from rasterio.warp import transform_bounds
from app.map_module.grid_generator import build_grid_from_ipp
from app.map_module.grid_spec import GridSpec
from app.map_module.osm_extract import extract_common_osm

CRS = 'EPSG:32611'
ROOT = Path(__file__).resolve().parents[3]


def tiles(bounds):
    w, s, e, n = bounds
    return {f'n{lat+1:02d}w{-lon:03d}' for lat in range(math.floor(s), math.ceil(n))
            for lon in range(math.floor(w), math.ceil(e))}


def tile_bounds(tile):
    n, w = int(tile[1:3]), -int(tile[4:])
    return w, n-1, w+1, n


def validate_tile(path, tile):
    with rasterio.open(path) as ds:
        if ds.count != 1 or ds.crs is None:
            raise ValueError(f'Invalid DEM: {path}')
        b = transform_bounds(ds.crs, 'EPSG:4326', *ds.bounds, densify_pts=41)
        w,s,e,n = tile_bounds(tile)
        if b[0] > w+1e-5 or b[1] > s+1e-5 or b[2] < e-1e-5 or b[3] < n-1e-5:
            raise ValueError(f'DEM does not cover nominal tile: {path}')
        ds.read(1, window=((0,1),(0,1)))


def plan(input_csv, buffer_m=1000):
    if not math.isfinite(buffer_m) or buffer_m < 100:
        raise ValueError('buffer must be finite and at least 100 m')
    records = []
    with input_csv.open(newline='', encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            g = build_grid_from_ipp(float(row['ipp_lon']), float(row['ipp_lat']), row['case_id'],
                                    target_crs=CRS, cell_size_m=10, rows=2000, columns=2000)
            w,s,e,n = g.extent
            b = transform_bounds(CRS, 'EPSG:4326', w-buffer_m,s-buffer_m,e+buffer_m,n+buffer_m,densify_pts=41)
            records.append({'case_id':row['case_id'],'extent_utm':list(g.extent),'buffered_bbox_wgs84':list(b),'dem_tiles':sorted(tiles(b))})
    if not records or len({r['case_id'] for r in records}) != len(records):
        raise ValueError('Empty or duplicate cohort')
    ext = [r['extent_utm'] for r in records]
    w,s,e,n = min(x[0] for x in ext),min(x[1] for x in ext),max(x[2] for x in ext),max(x[3] for x in ext)
    shared = GridSpec(grid_id='yosemite-experiment-shared',crs=CRS,origin_x=w,origin_y=n,cell_size_m=10,rows=math.ceil((n-s)/10),columns=math.ceil((e-w)/10))
    return records, shared


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--buffer-m',type=float,default=1000)
    p.add_argument('--download-dem',action='store_true')
    p.add_argument('--extract-osm',action='store_true')
    a=p.parse_args()
    root=a.root
    raw=root/'data/raw/yosemite'
    out=root/'data/processed/yosemite/experiment-terrain'
    out.mkdir(parents=True,exist_ok=True)
    records, shared=plan(root/'data/evaluation/yosemite/experiment-v2/cases_input.csv',a.buffer_m)
    required=sorted({t for r in records for t in r['dem_tiles']})
    dem=raw/'dem'; dem.mkdir(parents=True,exist_ok=True)
    status={}
    for t in required:
        path=dem/f'USGS_13_{t}.tif'
        if not path.exists() and a.download_dem:
            tmp=path.with_suffix('.part')
            try:
                urlretrieve(f'https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/current/{t}/{path.name}',tmp)
                validate_tile(tmp,t)
                os.replace(tmp,path)
            finally:
                tmp.unlink(missing_ok=True)
        if path.exists():
            validate_tile(path,t)
        status[t]='present' if path.exists() else 'missing'
    osm=raw/'osm/california-261203.osm.pbf'
    target=out/'features.geojson'
    manifest={'crs':CRS,'buffer_m':a.buffer_m,'cases':records,'dem_status':status,'shared_grid':shared.to_dict(),'osm_source':str(osm),'osm_source_exists':osm.is_file(),'osm_output_exists':target.is_file()}
    (out/'terrain_plan.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print('TERRAIN PLAN:',len(records),'cases')
    print('DEM:',status)
    print('Cases needing missing tiles:',sum(any(status[t]=='missing' for t in r['dem_tiles']) for r in records))
    print('OSM source exists:',osm.is_file())
    print('Output:',out)
    if a.extract_osm:
        extract_common_osm(shared,osm,target,buffer_m=a.buffer_m,source_version='california-261203')
        manifest['osm_output_exists']=True
        (out/'terrain_plan.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')


if __name__=='__main__':
    main()
