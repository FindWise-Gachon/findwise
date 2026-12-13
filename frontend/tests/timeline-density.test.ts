import test from 'node:test'
import assert from 'node:assert/strict'
import { paintTimelineFrame, timelineRasterSize } from '../src/map/timelineOverlay.ts'
import { bandOf, bandThresholds } from '../src/map/probabilityBands.ts'
import { candidateMass } from '../src/map/candidateArea.ts'
import type { GridSpec } from '../src/map/grid.ts'
import type { Timeline } from '../src/map/timeline.ts'

const grid: GridSpec = { id: 'density', crs: 'EPSG:32611', projection: '+proj=utm +zone=11 +datum=WGS84 +units=m +no_defs',
  origin: [500000, 2000], rows: 200, columns: 200, cellSizeM: 10 }
const at = (row: number, column: number) => row * grid.columns + column
const timeline: Timeline = { label: 'ABM', start: [-117, 0], lastSeenMs: 0, synthetic: false,
  abmPreview: { seed: 1, samples: 500 }, maxMass: 1, frames: [
    { elapsed_seconds: 0, cells: [[at(100, 100), 1]] },
    { elapsed_seconds: 1800, cells: [[at(100, 85), .5], [at(100, 115), .5]] },
    { elapsed_seconds: 3600, cells: [[at(100, 85), .25], [at(100, 115), .25], [at(30, 85), .25], [at(30, 115), .25]] },
  ] }
const alpha = (pixels: Uint8ClampedArray, row: number, column: number) => pixels[at(row, column) * 4 + 3]
function paint(step: number) {
  const pixels = new Uint8ClampedArray(grid.rows * grid.columns * 4)
  paintTimelineFrame(grid, timeline, step, pixels)
  return pixels
}

test('neighboring positions form a continuous fading region without redrawing point cores', () => {
  const pixels = paint(1)
  assert.ok(alpha(pixels, 100, 100) >= alpha(pixels, 100, 85))
  assert.ok(alpha(pixels, 100, 100) > alpha(pixels, 120, 100))
  assert.ok(alpha(pixels, 120, 100) > alpha(pixels, 140, 100))
  assert.equal(alpha(pixels, 199, 199), 0)
})

test('each time is split into cumulative 25/50/75/95% areas so spread-out later times stay visible', () => {
  const first = paint(1), later = paint(2)
  // 시간이 지나 네 곳으로 퍼져도 각 무리의 중심은 첫 시점과 같은 단계로 진하게 보인다.
  assert.ok(alpha(later, 100, 85) > 0)
  assert.equal(alpha(later, 100, 85), alpha(later, 30, 115))
  assert.ok(alpha(later, 100, 85) >= alpha(first, 120, 85))
  const used = new Set<number>()
  for (let index = 3; index < later.length; index += 4) used.add(later[index])
  assert.ok(used.size >= 3)
})

test('band thresholds cover the requested share of probability', () => {
  const values = [.2, .05, .25, .25, .2, .03, .02]
  const thresholds = bandThresholds(values)
  // .25 두 칸은 합쳐서 50%라 상위 50%, 이어서 .2 두 칸까지 90%라 상위 95%, .05가 95%를 채운다.
  assert.deepEqual(values.map(value => bandOf(value, thresholds!)), [3, 3, 1, 1, 3, -1, -1])
  // 고르게 퍼진 영역은 전부 찾아야 95%이므로 상위 25%가 아니라 95% 단계다.
  assert.deepEqual(bandThresholds([.1], [10])!.map(Number.isFinite), [false, false, false, true])
  assert.equal(bandOf(.1, bandThresholds([.1], [10])!), 3)
  // Ring처럼 고리마다 25%씩이면 네 단계가 그대로 나온다.
  const ring = bandThresholds([.025, .0125, .005, .0025], [10, 20, 50, 100])!
  assert.deepEqual([.025, .0125, .005, .0025].map(value => bandOf(value, ring)), [0, 1, 2, 3])
  assert.equal(bandThresholds([0, 0]), null)
})

test('display interpolation changes neither source cells nor search-area probability', () => {
  const original = structuredClone(timeline)
  const area = { id: 1, firstRow: 90, lastRow: 110, firstColumn: 70, lastColumn: 130 }
  const before = candidateMass(grid, area, { kind: 'sparse', cells: timeline.frames[2].cells })
  paint(0); paint(1); paint(2)
  assert.deepEqual(timeline, original)
  assert.equal(candidateMass(grid, area, { kind: 'sparse', cells: timeline.frames[2].cells }), before)
  assert.equal(before, .5)
})

test('initial and stationary locations stay compact, and every draw clears the prior image', () => {
  const initial = paint(0)
  assert.ok(alpha(initial, 100, 100) > 0)
  assert.equal(alpha(initial, 110, 100), 0)
  const reused = paint(1)
  paintTimelineFrame(grid, timeline, 0, reused)
  assert.deepEqual(reused, initial)
})

test('a 20km display raster is bounded independently of analysis cell count', () => {
  const raster = timelineRasterSize({ ...grid, rows: 2000, columns: 2000 })
  assert.deepEqual(raster, { rows: 768, columns: 768 })
  assert.deepEqual(timelineRasterSize({ ...grid, rows: 3000, columns: 1500 }), { rows: 768, columns: 384 })
})
