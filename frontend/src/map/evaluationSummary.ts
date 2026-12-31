// Ring과 ABM 평가 요약(지석, ring-vs-abm 실험). 요세미티 실제 사건 중 발견점이 20km 격자 안인 118건의 평균.
// 지표: 250m 칸을 확률 높은 순서로 수색했을 때(확률 0인 칸은 마지막) 정해진 면적 안에서 찾은 사건 비율.
// 원본 CSV(comparison_aggregate.csv, metric bin_250m_recall_zl_at_*, cohort found_in_grid)는 평가 자료라 커밋하지 않는다.
// 사건별 값이나 발견점은 넣지 않는다. 예측·영역 선정에 쓰지 않는 평가 결과다.
//
// 출처(값을 다시 뽑을 때 먼저 해시를 확인한다)
//   ring-vs-abm.zip           SHA-256 bc1e2bb582160bdf0a69abac5a8e0ee30505123c6d3288991cac08a80eb6a280
//   comparison_aggregate.csv  SHA-256 e98e6eb465739bca7c21251fe23ee19cccf1d85f1bc2b15685c78c94713f327a
//   run.json: ring isrid-ring-v1 · hiker_temperate_mountain, ABM yosemite-final-24h_full.zip, 131건(이 중 격자 안 118건)
// 뽑는 방법: model이 ring(hour 빈칸)이거나 abm(hour 1.0·3.0·6.0·12.0·24.0), cohort가 found_in_grid,
//   metric이 bin_250m_recall_zl_at_{0.1,0.5,1,5,10,25}km2인 행의 mean × 100을 소수 첫째 자리로 반올림한다.
//   cases_valid가 118이어야 한다. summary.md의 표와 1·5·25km² 값이 같은지 대조한다.

export const evaluationSource = {
  label: '요세미티 실제 사건 118건 평가',
  note: '평가용 결과 · 예측과 지도 계산에는 사용하지 않음',
  ringModel: 'isrid-ring-v1',
  abmRun: 'yosemite-final-24h',
}

/** 확률 높은 곳부터 수색한 면적(km²) */
export const evaluationAreas = [0.1, 0.5, 1, 5, 10, 25] as const

export const evaluationHours = [1, 3, 6, 12, 24] as const
export type EvaluationHour = typeof evaluationHours[number]

/** 면적별 발견 비율(%), evaluationAreas와 같은 순서 */
export const ringRecall = [0.6, 4.7, 9.5, 35.7, 43.1, 65.2]

export const abmRecall: Record<EvaluationHour, number[]> = {
  1: [5.5, 19.1, 20.8, 33.8, 36.3, 38.7],
  3: [1.3, 5.1, 10.6, 35.1, 49.4, 52.6],
  6: [1.3, 7.3, 10.3, 26.8, 39.7, 52.0],
  12: [0.4, 3.4, 5.1, 18.3, 26.4, 42.1],
  24: [0.1, 0.9, 3.2, 15.9, 20.9, 32.9],
}

/** 좁은 수색(1km²)과 넓은 수색(25km²)에서 어느 모델이 더 많이 찾았는지 한 줄로 */
export function evaluationVerdict(hour: EvaluationHour) {
  const abm = abmRecall[hour]
  const narrow = evaluationAreas.indexOf(1), wide = evaluationAreas.indexOf(25)
  const abmNarrow = abm[narrow] > ringRecall[narrow], abmWide = abm[wide] > ringRecall[wide]
  if (abmNarrow && !abmWide) return { narrow: 'ABM', wide: 'Ring', text: '좁게 먼저 찾을 땐 ABM, 넓게 찾을 땐 Ring이 더 많이 찾았어요.' } as const
  if (abmNarrow && abmWide) return { narrow: 'ABM', wide: 'ABM', text: '이 시점에는 ABM이 좁은 수색과 넓은 수색 모두 더 많이 찾았어요.' } as const
  if (!abmNarrow && abmWide) return { narrow: 'Ring', wide: 'ABM', text: '좁게 찾을 땐 Ring, 넓게 찾을 땐 ABM이 더 많이 찾았어요.' } as const
  return { narrow: 'Ring', wide: 'Ring', text: '이 시점에는 Ring이 더 많이 찾았어요. ABM은 시간이 지날수록 약해져요.' } as const
}
