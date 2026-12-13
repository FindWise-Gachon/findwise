import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { loadModelDemo } from '../modelAssets.ts'
import { defaultRegionId, regions, regionCaseStorageKey } from '../src/map/regions.ts'
import { candidateMass } from '../src/map/candidateArea.ts'
import { gridExtent } from '../src/map/grid.ts'
import { isAbmTimeline, readTimeline } from '../src/map/timeline.ts'
import { paintTimelineFrame, timelineRasterSize } from '../src/map/timelineOverlay.ts'

const region = regions[defaultRegionId]

test('20km defaults retain independently selectable legacy grids and storage', () => {
  for (const id of [defaultRegionId, 'bukhansan-20km']) {
    const grid = regions[id].grid
    const [w, s, e, n] = gridExtent(grid)
    assert.deepEqual([e - w, n - s], [20000, 20000])
    assert.equal(grid.rows * grid.columns, 4000000)
    assert.equal(regions[id].terrain.type, 'unavailable')
    assert.equal(regions[id].terrainImages, null)
    assert.equal(regions[id].liveAbm, false)
  }
  assert.equal(regions['yosemite-valley'].grid.id, 'yosemite-valley-dev-6m-v1')
  assert.equal(regions.bukhansan.grid.id, 'bukhansan---test-grid')
  assert.equal(regionCaseStorageKey('yosemite-valley'), 'findwise.case.v1')
  assert.notEqual(regionCaseStorageKey(defaultRegionId), regionCaseStorageKey('yosemite-valley'))
})

test('registered demo loads unchanged cell masses and all 13 frames on its original grid', async () => {
  const value = await loadModelDemo(region)
  const source = JSON.parse(await readFile(new URL('../../data/demo/' + region.modelDemo!.directory + '/timeline.json', import.meta.url), 'utf8'))
  const timeline = readTimeline(value, region.grid)
  assert.deepEqual(timeline.frames, source.frames)
  assert.equal(timeline.frames.length, 13)
  assert.equal(timeline.simulation?.samples, 500)
  assert.equal(timeline.simulation?.referenceKind, 'demo')
  assert.equal(timeline.simulation?.ippType, 'PLS')
  assert.equal(timeline.abmPreview, undefined)
  assert.equal(readTimeline({ ...value, grid: { ...value.grid, proj4: value.grid.proj4.replace(' +type=crs', '') } }, region.grid).simulation?.samples, 500)
  assert.equal(isAbmTimeline(timeline), true)
  for (const frame of timeline.frames) assert.ok(Math.abs(frame.cells.reduce((sum, [, mass]) => sum + mass, 0) - 1) < 1e-8)
  const area = { id: 1, firstRow: 0, firstColumn: 0, lastRow: 1999, lastColumn: 1999 }
  for (const frame of timeline.frames) assert.ok(Math.abs(candidateMass(region.grid, area, { kind: 'sparse', cells: frame.cells }) - 1) < 1e-8)
  for (const id of ['yosemite-valley', 'bukhansan', 'bukhansan-20km']) assert.throws(() => readTimeline(value, regions[id].grid))
})

test('same ID never permits mismatched extent, resolution, metadata or incomplete probabilities', async () => {
  const value = await loadModelDemo(region)
  for (const grid of [{ ...value.grid, rows: 1000 }, { ...value.grid, cell_size_m: 6 },
    { ...value.grid, origin_north_west: [0, 0] }, { ...value.grid, proj4: '+proj=longlat' }]) assert.throws(() => readTimeline({ ...value, grid }, region.grid))
  for (const abm_simulation of [{ ...value.abm_simulation, num_agents: 0 },
    { ...value.abm_simulation, master_seed: -1 }, { ...value.abm_simulation, pmf: { RW: 1 } }]) {
    assert.throws(() => readTimeline({ ...value, abm_simulation }, region.grid))
  }
  assert.throws(() => readTimeline({ ...value, frames: [value.frames[0], { elapsed_seconds: 1800, cells: [[0, .5]] }] }, region.grid))
})

test('initial unit mass does not hide later frames, and display glow never changes source mass', async () => {
  const value = await loadModelDemo(region)
  const timeline = readTimeline(value, region.grid)
  const maxLater = Math.max(...timeline.frames.slice(1).flatMap(frame => frame.cells.map(([, mass]) => mass)))
  assert.equal(timeline.maxMass, maxLater)
  assert.ok(timeline.maxMass < 1)
  const before = JSON.stringify(timeline.frames)
  const raster = timelineRasterSize(region.grid)
  assert.ok(raster.rows <= 768 && raster.columns <= 768)
  const pixels = new Uint8ClampedArray(raster.rows * raster.columns * 4)
  paintTimelineFrame(region.grid, timeline, 0, pixels)
  assert.ok(pixels.some((value, index) => index % 4 === 3 && value > 0))
  assert.equal(JSON.stringify(timeline.frames), before)
})

test('radio case demo loads 73 half-hour frames on its own grid without find location', async () => {
  const radio = regions['yosemite-radio-20km']
  const value = await loadModelDemo(radio)
  const timeline = readTimeline(value, radio.grid)
  assert.equal(timeline.frames.length, 73)
  assert.equal(timeline.frames.at(-1)?.elapsed_seconds, 129600)
  assert.equal(timeline.simulation?.samples, 500)
  for (const frame of timeline.frames) assert.ok(Math.abs(frame.cells.reduce((sum, [, mass]) => sum + mass, 0) - 1) < 1e-8)
  assert.throws(() => readTimeline(value, region.grid))
  const root = new URL('../../data/demo/' + radio.modelDemo!.directory + '/', import.meta.url)
  for (const name of ['case.json', 'grid.json', 'metadata.json', 'timeline.json']) {
    const text = await readFile(new URL(name, root), 'utf8')
    assert.doesNotMatch(text, /found|truth|ground_truth/)
  }
})
