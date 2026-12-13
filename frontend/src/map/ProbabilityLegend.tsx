import { bandCss, probabilityBands } from './probabilityBands'

/** 히트맵 범례: 확률이 높은 곳부터 더해 누적 25/50/75/95%가 드는 영역 */
export function ProbabilityLegend({ model }: { model: string }) {
  return <div className="probability-legend">
    <b>{model} · 상위 확률 영역</b>
    <div className="probability-legend__bands">
      {probabilityBands.map(band => <span key={band.label}><i style={{ backgroundColor: bandCss(band.color) }} />{band.label}</span>)}
    </div>
    <small>진한 색부터 찾으면 확률의 25·50·75·95%를 덮습니다. 시점마다 다시 나눕니다.</small>
  </div>
}
