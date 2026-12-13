import type { GridSpec } from './grid.ts'
import { isAbmTimeline, type Timeline } from './timeline.ts'
import { bandOf, bandThresholds, probabilityBands } from './probabilityBands.ts'

// These are display settings, not movement-model parameters or confidence bounds.
const smoothingM = 150
const rasterLimit = 768
const cutoff = Math.exp(-4.5)

export function timelineRasterSize(grid: GridSpec) {
  const factor = Math.max(1, grid.columns / rasterLimit, grid.rows / rasterLimit)
  return { columns: Math.ceil(grid.columns / factor), rows: Math.ceil(grid.rows / factor) }
}

function densityField(grid: GridSpec, timeline: Timeline, step: number) {
  const { columns, rows } = timelineRasterSize(grid)
  const field = new Float32Array(columns * rows)
  const cells = timeline.frames[step].cells
  const pixelWidthM = grid.columns * grid.cellSizeM / columns
  const pixelHeightM = grid.rows * grid.cellSizeM / rows
  // A single occupied cell (initial position or staying put) remains a compact mark.
  const baseSigma = cells.length === 1 ? Math.max(12, grid.cellSizeM / 2) : smoothingM
  const sigma = Math.max(baseSigma, pixelWidthM / 2, pixelHeightM / 2)
  const rx = 3 * sigma / pixelWidthM, ry = 3 * sigma / pixelHeightM
  for (const [index, mass] of cells) {
    const x = ((index % grid.columns) + .5) * columns / grid.columns - .5
    const y = (Math.floor(index / grid.columns) + .5) * rows / grid.rows - .5
    const firstColumn = Math.max(0, Math.ceil(x - rx)), lastColumn = Math.min(columns - 1, Math.floor(x + rx))
    const firstRow = Math.max(0, Math.ceil(y - ry)), lastRow = Math.min(rows - 1, Math.floor(y + ry))
    const weights = new Float64Array(lastColumn - firstColumn + 1)
    for (let c = firstColumn; c <= lastColumn; c++) {
      weights[c - firstColumn] = Math.exp(-.5 * ((c - x) * pixelWidthM / sigma) ** 2)
    }
    for (let r = firstRow; r <= lastRow; r++) {
      const wy = Math.exp(-.5 * ((r - y) * pixelHeightM / sigma) ** 2)
      for (let c = firstColumn; c <= lastColumn; c++) {
        const weight = (wy * weights[c - firstColumn] - cutoff) / (1 - cutoff)
        if (weight > 0) field[r * columns + c] += mass * weight
      }
    }
  }
  return field
}

export function paintTimelineFrame(grid: GridSpec, timeline: Timeline, step: number, pixels: Uint8ClampedArray) {
  pixels.fill(0)
  if (!isAbmTimeline(timeline)) {
    const cells = timeline.frames[step].cells
    const thresholds = bandThresholds(cells.map(([, mass]) => mass))
    if (!thresholds) return
    for (const [index, mass] of cells) {
      const band = bandOf(mass, thresholds)
      if (band >= 0) pixels.set(probabilityBands[band].color, index * 4)
    }
    return
  }
  // 주변을 부드럽게 합친 표시용 밀도에서 누적 영역을 나눈다. 구역·보고 계산은 원본 셀을 쓴다.
  const field = densityField(grid, timeline, step)
  const thresholds = bandThresholds(field)
  if (!thresholds) return
  for (let index = 0; index < field.length; index++) {
    const band = bandOf(field[index], thresholds)
    if (band >= 0) pixels.set(probabilityBands[band].color, index * 4)
  }
}
