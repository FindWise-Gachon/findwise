import test from 'node:test'
import assert from 'node:assert/strict'
import { paintTimelineFrame, timelineDensityMax, timelineRasterSize } from '../src/map/timelineOverlay.ts'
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
function paint(step: number, maximum?: number) {
  const pixels = new Uint8ClampedArray(grid.rows * grid.columns * 4)
  paintTimelineFrame(grid, timeline, step, maximum, pixels)
  return pixels
}

test('neighboring positions form a continuous fading region without redrawing point cores', () => {
  const pixels = paint(1)
  assert.ok(alpha(pixels, 100, 100) >= alpha(pixels, 100, 85))
  assert.ok(alpha(pixels, 100, 100) > alpha(pixels, 120, 100))
  assert.ok(alpha(pixels, 120, 100) > alpha(pixels, 140, 100))
  assert.equal(alpha(pixels, 199, 199), 0)
})

test('all times share one density scale and comparisons can explicitly share it', () => {
  const maximum = timelineDensityMax(grid, timeline)
  assert.ok(maximum > 0 && maximum < 1)
  assert.equal(timelineDensityMax(grid, timeline), maximum)
  const first = paint(1), later = paint(2)
  assert.ok(alpha(first, 100, 100) > alpha(later, 100, 100))
  assert.deepEqual(paint(1, maximum), first)
  assert.ok(alpha(paint(1, maximum * 2), 100, 100) < alpha(first, 100, 100))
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
  paintTimelineFrame(grid, timeline, 0, undefined, reused)
  assert.deepEqual(reused, initial)
})

test('a 20km display raster is bounded independently of analysis cell count', () => {
  const raster = timelineRasterSize({ ...grid, rows: 2000, columns: 2000 })
  assert.deepEqual(raster, { rows: 768, columns: 768 })
  assert.deepEqual(timelineRasterSize({ ...grid, rows: 3000, columns: 1500 }), { rows: 768, columns: 384 })
})
