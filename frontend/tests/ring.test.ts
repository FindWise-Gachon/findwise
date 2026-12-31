import assert from 'node:assert/strict'
import test from 'node:test'
import { inflateRingPayload, readRingResult } from '../src/map/ring.ts'
import { paintRingOverlay } from '../src/map/ringOverlay.ts'
import { probabilityBands } from '../src/map/probabilityBands.ts'
import type { GridSpec } from '../src/map/grid.ts'

const grid: GridSpec = { id: 'sample', crs: 'EPSG:32611', projection: 'test', origin: [0, 0], cellSizeM: 6, rows: 2, columns: 2 }
const payload = {
  grid_id: grid.id, model_version: 'isrid-ring-v1', profile_label: '등산객 (온대, 산악)',
  in_grid_mass: 0.4, palette: [0, 0.25, 0.5], cell_indices: btoa(String.fromCharCode(2, 1, 0, 1)),
}

test('keeps Ring cells in row-major order and separates grid coverage from normalized mass', () => {
  const result = readRingResult(payload, grid)
  assert.deepEqual(Array.from(result.indices, index => result.palette[index]), [0.5, 0.25, 0, 0.25])
  assert.equal(result.inGridMass, 0.4)
  assert.equal(result.maxMass, 0.5)
})

test('rejects the wrong grid, truncated cells and invalid palette indices', () => {
  assert.throws(() => readRingResult({ ...payload, grid_id: 'other' }, grid))
  assert.throws(() => readRingResult({ ...payload, cell_indices: 'AA==' }, grid))
  assert.throws(() => readRingResult({ ...payload, palette: [0, 0.25] }, grid))
  assert.throws(() => readRingResult({ ...payload, palette: [0, 0.1, 0.5] }, grid))
})

test('paints Ring cells by cumulative probability area without painting zero-mass cells', () => {
  const row = { ...grid, rows: 1, columns: 9, cellSizeM: 85 }
  const result = readRingResult({
    ...payload, palette: [0, 0.01, 0.24],
    cell_indices: btoa(String.fromCharCode(2, 2, 2, 2, 1, 1, 1, 1, 0)),
  }, row)
  const pixels = new Uint8ClampedArray(4 * row.columns)
  paintRingOverlay(result, row, pixels)
  const alpha = (index: number) => pixels[index * 4 + 3]
  // 0.24 셀 4개는 합쳐서 96%라 전부 찾아야 95%를 채우므로 95% 단계, 0.01 셀은 95% 밖이다.
  assert.equal(alpha(0), probabilityBands[3].color[3])
  assert.equal(alpha(3), alpha(0))
  assert.equal(alpha(4), 0)
  assert.equal(alpha(8), 0)
  assert.deepEqual(result.palette, [0, 0.01, 0.24])
})

test('compressed web response reads the same as the dev server response', async () => {
  const raw = new Uint8Array([2, 1, 0, 1])
  const packed = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream('deflate'))).arrayBuffer())
  const { cell_indices: _, ...rest } = payload
  const web = { ...rest, cell_indices_zlib: btoa(String.fromCharCode(...packed)) }
  assert.deepEqual(readRingResult(await inflateRingPayload(web), grid), readRingResult(payload, grid))
  assert.equal(await inflateRingPayload(payload), payload)
  await assert.rejects(inflateRingPayload({ ...rest, cell_indices_zlib: btoa('not zlib') }))
})
