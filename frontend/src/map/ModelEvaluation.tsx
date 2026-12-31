import { useState } from 'react'
import { Segmented } from '../ui/Segmented'
import {
  abmRecall, evaluationAreas, evaluationHours, evaluationSource, evaluationVerdict, ringRecall, type EvaluationHour,
} from './evaluationSummary.ts'
import './ModelEvaluation.css'

const width = 320, height = 176
const plot = { left: 34, right: 10, top: 10, bottom: 26 }
const yMax = 70
const x = (index: number) => plot.left + index * (width - plot.left - plot.right) / (evaluationAreas.length - 1)
const y = (value: number) => plot.top + (1 - value / yMax) * (height - plot.top - plot.bottom)
const path = (values: number[]) => values.map((value, index) => `${index ? 'L' : 'M'}${x(index).toFixed(1)},${y(value).toFixed(1)}`).join('')
const areaLabel = (area: number) => `${area}km²`
const barAreas = ['1', '5', '25'] as const

/** 평가 결과로 "지금 시점이면 어느 모델을 먼저 볼지"를 보여 준다. 예측 화면과 분리된 비교 탭 전용. */
export function ModelEvaluation() {
  const [hour, setHour] = useState<EvaluationHour>(3)
  const [area, setArea] = useState<typeof barAreas[number]>('25')
  const abm = abmRecall[hour]
  const verdict = evaluationVerdict(hour)
  const areaIndex = evaluationAreas.indexOf(Number(area) as typeof evaluationAreas[number])
  const bars = [
    { name: `ABM ${hour}시간`, value: abm[areaIndex], tone: 'abm' },
    { name: 'Ring', value: ringRecall[areaIndex], tone: 'ring' },
  ]
  const best = Math.max(...bars.map(bar => bar.value))

  return <section className="model-evaluation" aria-labelledby="model-evaluation-title">
    <header>
      <h3 id="model-evaluation-title">어느 모델을 먼저 볼까</h3>
      <p>{evaluationSource.label} · {evaluationSource.note}</p>
    </header>

    <div className="model-evaluation__field">
      <span>실종 후 경과 시간</span>
      <Segmented label="실종 후 경과 시간" value={String(hour)} onChange={value => setHour(Number(value) as EvaluationHour)}
        options={evaluationHours.map(value => ({ value: String(value), label: `${value}시간` }))} className="model-evaluation__hours" />
    </div>

    <p className="model-evaluation__verdict" aria-live="polite">{verdict.text}</p>

    <figure className="model-evaluation__chart">
      <ul className="model-evaluation__legend" aria-hidden="true">
        <li><span className="model-evaluation__swatch model-evaluation__swatch--abm" />ABM {hour}시간</li>
        <li><span className="model-evaluation__swatch model-evaluation__swatch--ring" />Ring</li>
      </ul>
      <svg viewBox={`0 0 ${width} ${height}`} role="img"
        aria-label={`확률 높은 곳부터 수색한 면적별 발견 비율. ${evaluationAreas.map((value, index) =>
          `${areaLabel(value)}: ABM ${abm[index]}%, Ring ${ringRecall[index]}%`).join(', ')}`}>
        {[0, 20, 40, 60].map(value => <g key={value}>
          <line className="model-evaluation__grid" x1={plot.left} x2={width - plot.right} y1={y(value)} y2={y(value)} />
          <text className="model-evaluation__tick" x={plot.left - 6} y={y(value) + 4} textAnchor="end">{value}%</text>
        </g>)}
        {evaluationAreas.map((value, index) => <text key={value} className="model-evaluation__tick"
          x={x(index)} y={height - 8} textAnchor="middle">{value}</text>)}
        <path className="model-evaluation__line model-evaluation__line--ring" d={path(ringRecall)} />
        <path className="model-evaluation__line model-evaluation__line--abm" d={path(abm)} />
        {ringRecall.map((value, index) => <circle key={`r${index}`} className="model-evaluation__dot model-evaluation__dot--ring" cx={x(index)} cy={y(value)} r="3" />)}
        {abm.map((value, index) => <circle key={`a${index}`} className="model-evaluation__dot model-evaluation__dot--abm" cx={x(index)} cy={y(value)} r="3" />)}
      </svg>
      <figcaption>확률 높은 곳부터 수색한 면적(km²) · 세로: 118건 중 찾은 비율</figcaption>
    </figure>

    <div className="model-evaluation__bars">
      <div className="model-evaluation__bars-head">
        <h4>같은 면적을 찾으면</h4>
        <Segmented label="수색 면적" value={area} onChange={setArea}
          options={barAreas.map(value => ({ value, label: `${value}km²` }))} />
      </div>
      {bars.map(bar => <div key={bar.tone} className="model-evaluation__bar-row">
        <span className="model-evaluation__bar-name">{bar.name}</span>
        <span className="model-evaluation__bar-track">
          <span className={`model-evaluation__bar model-evaluation__bar--${bar.tone}`} style={{ width: `${Math.max(bar.value / yMax * 100, 4)}%` }} />
        </span>
        <span className="model-evaluation__bar-value">{Math.round(bar.value)}%{bar.value === best && bars[0].value !== bars[1].value ? ' · 우세' : ''}</span>
      </div>)}
      <p className="model-evaluation__help">{area}km²를 확률 높은 곳부터 찾았을 때 118건 중 찾은 비율</p>
    </div>
  </section>
}
