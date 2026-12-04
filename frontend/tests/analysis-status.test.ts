import test from 'node:test'
import assert from 'node:assert/strict'
import { analysisBlockReason, readAnalysisStatus, terrainAvailability, type AnalysisStatus } from '../src/map/analysisStatus.ts'
import { gridManifest, validateGrid } from '../src/map/grid.ts'

const grid = validateGrid({ id: 'test', crs: 'EPSG:32611', projection: '+proj=utm +zone=11 +datum=WGS84 +units=m +no_defs',
  origin: [500000, 300], cellSizeM: 10, rows: 30, columns: 30 })
const payload = { schema_version: 1, grid_id: grid.id, dem: {
  state: 'ready', message: 'ready', valid_cells: 800, total_cells: 900, source_version: 'test-v1',
} }
const options = { behavior: 'rw' as const, slopeLimit: null, applyAccess: false }
const noTerrain = { connected: false, hasLinear: false }
const missing: AnalysisStatus = { state: 'checked', dem: { state: 'missing', message: '고도 자료 없음' } }

test('server status is accepted only for the selected grid with valid coverage', () => {
  const status = readAnalysisStatus(payload, grid)
  assert.deepEqual(status, { state: 'checked', dem: { state: 'ready', message: 'ready',
    validCells: 800, totalCells: 900, sourceVersion: 'test-v1' } })
  for (const invalid of [
    { ...payload, grid_id: 'another-region' }, { ...payload, schema_version: 2 }, null,
    ...[0, 901, NaN, 1.5].map(valid_cells => ({ ...payload, dem: { ...payload.dem, valid_cells } })),
    { ...payload, dem: { ...payload.dem, total_cells: 1000 } },
    { ...payload, dem: { ...payload.dem, source_version: '' } },
    { ...payload, dem: { ...payload.dem, state: 'connected' } },
  ]) assert.throws(() => readAnalysisStatus(invalid, grid))
})

test('missing and invalid DEM blocks only options that actually need elevation', () => {
  for (const status of [missing, { state: 'checked', dem: { state: 'invalid', message: '잘못된 자료' } } as AnalysisStatus,
    { state: 'loading', message: '확인 중' } as AnalysisStatus, { state: 'error', message: '연결 실패' } as AnalysisStatus]) {
    assert.equal(analysisBlockReason('ring', { ...options, behavior: 've', slopeLimit: 35, applyAccess: true }, status, noTerrain), '')
    assert.equal(analysisBlockReason('abm', options, status, noTerrain), '')
    assert.notEqual(analysisBlockReason('abm', { ...options, behavior: 've' }, status, noTerrain), '')
    assert.notEqual(analysisBlockReason('abm', { ...options, slopeLimit: 35 }, status, noTerrain), '')
  }
  assert.equal(analysisBlockReason('abm', { ...options, behavior: 've' }, readAnalysisStatus(payload, grid), noTerrain), '')
})

test('a loaded empty terrain document is not treated as route data', () => {
  assert.deepEqual(terrainAvailability(null), noTerrain)
  const document = { version: 1 as const, grid: gridManifest(grid), revision: 'test', base: [], changes: [] }
  const terrain = terrainAvailability(document)
  assert.equal(terrain.connected, true)
  assert.equal(terrain.hasLinear, false)
  assert.match(analysisBlockReason('abm', { ...options, behavior: 'rt' }, missing, terrain), /경로/)
  assert.match(analysisBlockReason('abm', { ...options, applyAccess: true }, missing, noTerrain), /통행/)
  // Missing DEM never blocks route following with connected route features.
  assert.equal(analysisBlockReason('abm', { ...options, behavior: 'rt', applyAccess: true },
    missing, { connected: true, hasLinear: true }), '')
})

test('reviewed features participate in readiness regardless of display toggles', () => {
  const feature = { type: 'Feature' as const, geometry: { type: 'LineString' as const,
    coordinates: [[-117, 0], [-117, 0.001]] }, properties: {
    id: 'trail', kind: 'trail', status: 'allowed' as const, name: 'trail', source: 'synthetic', reason: 'test',
  } }
  const document = { version: 1 as const, grid: gridManifest(grid), revision: 'test', base: [],
    changes: [{ id: 'trail', feature, reason: 'test', at: '2026-12-04T00:00:00Z' }] }
  assert.equal(terrainAvailability(document).hasLinear, true)
})
