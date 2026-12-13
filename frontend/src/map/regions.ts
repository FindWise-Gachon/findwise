import { validateGrid } from './grid.ts'

export const defaultRegionId = 'yosemite-20km'

export type Region = {
  id: string; name: string; shortName: string; placeName: string; location: string; placeContext: string
  center: [number, number]; zoom: number; terrainAsset: string
  terrain: { type: 'prepared'; file: string } | { type: 'lines'; files: { path: string; kind: string; fallbackName: string }[] }
    | { type: 'unavailable'; message: string }
  terrainImages: { elevation: string; slope: string } | null
  demFile: string; demEnv: string; grid: import('./grid.ts').GridSpec
  liveAbm: boolean
  modelDemo?: { asset: string; directory: string }
}

const pendingTerrain = { type: 'unavailable' as const,
  message: '20km 범위의 분석용 지형 자료를 준비해야 합니다. 기존 범위의 자료를 확대해 사용하지 않습니다.' }

export const regions: Record<string, Region> = {
  [defaultRegionId]: {
    id: defaultRegionId, name: '요세미티 · 20km', shortName: '요세미티', placeName: 'Yosemite',
    location: '미국 · 캘리포니아', placeContext: 'California', center: [-119.59, 37.745], zoom: 11,
    terrainAsset: 'yosemite-20km.geojson', terrain: pendingTerrain, terrainImages: null,
    demFile: 'yosemite-20km-terrain.npz', demEnv: 'FINDWISE_YOSEMITE_20KM_DEM_NPZ', liveAbm: false,
    modelDemo: { asset: 'yosemite-abm-2022-v1.json', directory: 'yosemite/YOSAR-2000-20001416/abm-2022-v1' },
    grid: validateGrid({
      id: 'yosemite-eval-test', crs: 'EPSG:32611',
      projection: '+proj=utm +zone=11 +datum=WGS84 +units=m +no_defs +type=crs',
      origin: [261800.1259530966, 4190681.3991349335], cellSizeM: 10, rows: 2000, columns: 2000,
    }),
  },
  'yosemite-radio-20km': {
    id: 'yosemite-radio-20km', name: '요세미티 무전 사건 · 20km', shortName: '요세미티 무전 사건', placeName: 'Yosemite',
    location: '미국 · 캘리포니아', placeContext: 'California', center: [-119.8768, 37.9852], zoom: 12,
    terrainAsset: 'yosemite-radio-20km.geojson', terrain: pendingTerrain, terrainImages: null,
    demFile: 'yosemite-radio-20km-terrain.npz', demEnv: 'FINDWISE_YOSEMITE_RADIO_20KM_DEM_NPZ', liveAbm: false,
    modelDemo: { asset: 'yosemite-radio-abm-36h-30m-v1.json', directory: 'yosemite/YOSAR-2000-20003861/abm-radio-36h-30m-v1' },
    grid: validateGrid({
      id: 'YOSAR-2000-20003861', crs: 'EPSG:32611',
      projection: '+proj=utm +zone=11 +datum=WGS84 +units=m +no_defs +type=crs',
      origin: [237344.15131611878, 4218078.723423637], cellSizeM: 10, rows: 2000, columns: 2000,
    }),
  },
  'bukhansan-20km': {
    id: 'bukhansan-20km', name: '북한산 · 20km', shortName: '북한산', placeName: 'Bukhansan',
    location: '한국 · 서울·경기', placeContext: 'South Korea', center: [126.985, 37.658], zoom: 11,
    terrainAsset: 'bukhansan-20km.geojson', terrain: pendingTerrain, terrainImages: null,
    demFile: 'bukhansan-20km-terrain.npz', demEnv: 'FINDWISE_BUKHANSAN_20KM_DEM_NPZ', liveAbm: false,
    grid: validateGrid({
      id: 'bukhansan-20km-10m-v1', crs: 'EPSG:5179',
      projection: '+proj=tmerc +lat_0=38 +lon_0=127.5 +k=0.9996 +x_0=1000000 +y_0=2000000 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs',
      origin: [944870, 1973250], cellSizeM: 10, rows: 2000, columns: 2000,
    }),
  },
  'seorak-20km': {
    id: 'seorak-20km', name: '설악산 · 20km', shortName: '설악산', placeName: 'Seoraksan',
    location: '한국 · 강원', placeContext: 'South Korea', center: [128.4893, 38.14655], zoom: 12,
    terrainAsset: 'seorak-20km.geojson', terrain: pendingTerrain, terrainImages: null,
    demFile: 'seorak-20km-terrain.npz', demEnv: 'FINDWISE_SEORAK_20KM_DEM_NPZ', liveAbm: false,
    modelDemo: { asset: 'seorak-abm-24h-15m-v1.json', directory: 'seorak/SEORAK-2023-0526-01/abm-seorak-24h-15m-v1' },
    grid: validateGrid({
      id: 'SEORAK-2023-0526-01', crs: 'EPSG:5179',
      projection: '+proj=tmerc +lat_0=38 +lon_0=127.5 +k=0.9996 +x_0=1000000 +y_0=2000000 +ellps=GRS80 +units=m +no_defs +type=crs',
      origin: [1076685.7936216195, 2026722.5129916077], cellSizeM: 10, rows: 2000, columns: 2000,
    }),
  },
  'yosemite-valley': {
    id: 'yosemite-valley', name: '요세미티 · 기존 6km', shortName: '요세미티', placeName: 'Yosemite Valley',
    location: '미국 · 캘리포니아', placeContext: 'California', center: [-119.59, 37.745] as [number, number], zoom: 12,
    terrainAsset: 'yosemite.geojson', terrain: { type: 'prepared', file: 'yosemite-terrain-v2.geojson' },
    liveAbm: true, terrainImages: null, demFile: 'yosemite-terrain.npz', demEnv: 'FINDWISE_DEM_NPZ',
    grid: validateGrid({
      id: 'yosemite-valley-dev-6m-v1', crs: 'EPSG:32611',
      projection: '+proj=utm +zone=11 +datum=WGS84 +units=m +no_defs',
      origin: [268800, 4183680], cellSizeM: 6, rows: 1000, columns: 1000,
    }),
  },
  bukhansan: {
    id: 'bukhansan', name: '북한산 · 기존 범위', shortName: '북한산', placeName: 'Bukhansan',
    location: '한국 · 서울·경기', placeContext: 'South Korea', center: [126.985, 37.658] as [number, number], zoom: 12,
    terrainAsset: 'bukhansan.geojson', terrain: { type: 'lines', files: [
      { path: 'bukhansan-demo/trails.geojson', kind: 'trail', fallbackName: '이름 없는 등산로' },
      { path: 'bukhansan-demo/waterways.geojson', kind: 'river', fallbackName: '이름 없는 하천' },
    ] },
    liveAbm: true, terrainImages: { elevation: 'bukhansan-demo/elevation.png', slope: 'bukhansan-demo/slope.png' },
    demFile: 'bukhansan-terrain.npz', demEnv: 'FINDWISE_BUKHANSAN_DEM_NPZ',
    grid: validateGrid({
      id: 'bukhansan---test-grid', crs: 'EPSG:5179',
      projection: '+proj=tmerc +lat_0=38 +lon_0=127.5 +k=0.9996 +x_0=1000000 +y_0=2000000 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs',
      origin: [949970, 1971170], cellSizeM: 10, rows: 1584, columns: 980,
    }),
  },
}

export function findRegion(id: string): Region | undefined {
  return Object.hasOwn(regions, id) ? regions[id as keyof typeof regions] : undefined
}

// Preserve the original default region's storage keys after changing the default.
export function regionCaseStorageKey(id: string) {
  return id === 'yosemite-valley' ? 'findwise.case.v1' : `findwise.case.v1:${id}`
}
