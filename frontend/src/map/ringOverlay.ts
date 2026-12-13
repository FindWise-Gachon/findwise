import type { GridSpec } from './grid.ts'
import type { RingResult } from './ring.ts'
import { bandOf, bandThresholds, probabilityBands } from './probabilityBands.ts'

/** Ring 셀 확률을 누적 25/50/75/95% 영역으로 칠한다. 같은 거리의 셀은 같은 값이라 경계가 고리 모양이 된다. */
export function paintRingOverlay(ring: RingResult, grid: GridSpec, pixels: Uint8ClampedArray) {
  const counts = new Float64Array(ring.palette.length)
  for (const index of ring.indices) counts[index]++
  const thresholds = bandThresholds(ring.palette, counts)
  pixels.fill(0)
  if (!thresholds) return
  const colors = ring.palette.map(value => {
    const band = bandOf(value, thresholds)
    return band >= 0 ? probabilityBands[band].color : null
  })
  for (let index = 0; index < grid.columns * grid.rows; index++) {
    const color = colors[ring.indices[index]]
    if (color) pixels.set(color, index * 4)
  }
}
