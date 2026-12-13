// 확률이 높은 곳부터 더해 누적 25/50/75/95%에 드는 영역을 단계로 칠한다.
// 확률값 자체로 구간을 나누면 시간이 지나 퍼질수록 모든 셀이 낮은 구간이 되어 구별되지 않는다.
// 표시용이다. 셀 확률과 수색 구역 확률 계산은 원본 셀을 그대로 쓴다.
export const probabilityBands = [
  { level: 0.25, label: '상위 25%', color: [189, 0, 38, 215] },
  { level: 0.5, label: '상위 50%', color: [240, 59, 32, 195] },
  { level: 0.75, label: '상위 75%', color: [253, 141, 60, 175] },
  { level: 0.95, label: '상위 95%', color: [254, 204, 92, 150] },
] as const

export const bandCss = (color: readonly number[]) => `rgb(${color[0]} ${color[1]} ${color[2]})`

/**
 * 각 단계에 들려면 넘어야 하는 최소값을 돌려준다(값이 없으면 null).
 * 같은 값의 셀은 한 묶음으로 본다. 묶음 전체를 더해도 누적이 그 단계 이하일 때만 그 단계에 넣고,
 * 어느 단계에도 못 들지만 95%를 채우는 데 필요하면 95% 단계로 칠한다.
 * 그래서 확률이 고르게 퍼진 영역은 "전부 찾아야 95%"로 보이고, 상위 25%로 잘못 보이지 않는다.
 */
export function bandThresholds(values: ArrayLike<number>, counts?: ArrayLike<number>) {
  const masses = new Map<number, number>()
  let total = 0
  for (let index = 0; index < values.length; index++) {
    const value = values[index], mass = value * (counts ? counts[index] : 1)
    if (value > 0 && mass > 0) { masses.set(value, (masses.get(value) ?? 0) + mass); total += mass }
  }
  if (!(total > 0)) return null
  const last = probabilityBands.length - 1
  const thresholds: number[] = probabilityBands.map(() => Infinity)
  let before = 0
  for (const value of [...masses.keys()].sort((a, b) => b - a)) {
    const through = before + masses.get(value)!
    let band = probabilityBands.findIndex(({ level }) => through <= level * total * (1 + 1e-9))
    if (band < 0) band = before < probabilityBands[last].level * total * (1 - 1e-9) ? last : -1
    if (band < 0) break
    for (let k = band; k <= last; k++) thresholds[k] = value
    before = through
  }
  return thresholds
}

/** 0부터 시작하는 단계 번호. 95% 밖이면 -1 */
export function bandOf(value: number, thresholds: readonly number[]) {
  if (!(value > 0)) return -1
  for (let band = 0; band < thresholds.length; band++) if (value >= thresholds[band]) return band
  return -1
}
