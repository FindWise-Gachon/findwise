import type { GridSpec } from './grid.ts'
import { isAbmTimeline, type Timeline } from './timeline.ts'

// These are display settings, not movement-model parameters or confidence bounds.
const smoothingM = 150
const rasterLimit = 768
const cutoff = Math.exp(-4.5)
const scaleCache = new WeakMap<Timeline, Map<string, number>>()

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

export function timelineDensityMax(grid: GridSpec, timeline: Timeline) {
  const key = `${grid.rows}:${grid.columns}:${grid.cellSizeM}`
  const cached = scaleCache.get(timeline)?.get(key)
  if (cached !== undefined) return cached
  // Keep one scale for the whole run. The initial point mass must not hide later movement.
  const steps = timeline.frames.flatMap((frame, step) => frame.elapsed_seconds > 0 ? [step] : [])
  if (!steps.length) steps.push(0)
  let maximum = 0
  for (const step of steps) {
    for (const value of densityField(grid, timeline, step)) maximum = Math.max(maximum, value)
  }
  const scale = maximum || 1
  const scales = scaleCache.get(timeline) ?? new Map<string, number>()
  scales.set(key, scale)
  scaleCache.set(timeline, scales)
  return scale
}

function probabilityColor(mass: number, maxMass: number, minAlpha: number) {
  const intensity = Math.sqrt(Math.min(1, mass / maxMass))
  return [138 + 117 * intensity, 84 + 137 * intensity, 208 - 61 * intensity, minAlpha + (210 - minAlpha) * intensity]
}

export function paintTimelineFrame(grid: GridSpec, timeline: Timeline, step: number, colorMax: number | undefined, pixels: Uint8ClampedArray) {
  pixels.fill(0)
  if (!isAbmTimeline(timeline)) {
    for (const [index, mass] of timeline.frames[step].cells) pixels.set(probabilityColor(mass, colorMax ?? timeline.maxMass, 80), index * 4)
    return
  }
  const field = densityField(grid, timeline, step)
  const maximum = colorMax ?? timelineDensityMax(grid, timeline)
  if (!Number.isFinite(maximum) || maximum <= 0) return
  // Sum neighboring kernels and fade to zero; never redraw bright point cores.
  // This raster is relative density only. Candidate/report calculations use the original cells.
  for (let index = 0; index < field.length; index++) {
    if (field[index] <= 0) continue
    const color = probabilityColor(field[index], maximum, 0)
    // Preserve a readable diffuse tail over terrain while still fading continuously to zero.
    const intensity = Math.sqrt(Math.min(1, field[index] / maximum))
    color[3] = 225 * (1 - Math.exp(-4 * intensity))
    pixels.set(color, index * 4)
  }
}
