import { Button } from '../ui/Button'
import { compareAbmRuns } from './compare.ts'
import type { RingResult } from './ring.ts'
import type { Timeline } from './timeline.ts'
import './RunList.css'

/** 이번 접속에서 실행한 분석 결과. 새로고침하면 지워진다. */
export type AnalysisRun = { id: number; at: number; result: Timeline | RingResult }
export const runLimit = 8

const isRing = (result: Timeline | RingResult): result is RingResult => 'indices' in result

function describe(result: Timeline | RingResult) {
  if (isRing(result)) return { title: 'Ring', detail: `거리 기반 · ${result.profileLabel}` }
  const preview = result.abmPreview
  if (!preview) return { title: result.label, detail: result.simulation ? `${result.simulation.samples}개 에이전트` : '시간별 결과' }
  const access = preview.accessMode
    ? `통행 조건 적용${preview.accessMode === 'known-only' ? ' · 미확인 제외' : ''}` : '통행 조건 미적용'
  return { title: result.label, detail: [access, preview.slopeLimit ? `경사 ${preview.slopeLimit}° 초과 제외` : '', `${preview.samples}개 경로`].filter(Boolean).join(' · ') }
}

/** 비교할 수 없는 이유를 짧게 줄인다. */
function blocked(run: Timeline | RingResult, current: Timeline | RingResult | null): string | Timeline {
  if (isRing(run)) return 'Ring은 비교 안 됨'
  if (!current || isRing(current)) return '지금 결과가 ABM이 아님'
  const result = compareAbmRuns(run, current)
  if (typeof result !== 'string') return run
  if (result.includes('위치와 시각')) return '확인 위치·시각이 다름'
  if (result.includes('시드')) return '시드·경로 수가 다름'
  if (result.includes('공통')) return '공통 시점 없음'
  return 'ABM끼리만 비교'
}

const clock = (at: number) => new Date(at).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false })

export function RunList({ runs, current, onCompare }: {
  runs: AnalysisRun[]
  current: Timeline | RingResult | null
  onCompare: (previous: Timeline) => void
}) {
  return <section className="run-list" aria-labelledby="run-list-title">
    <h3 id="run-list-title">최근 실행</h3>
    {runs.length ? <ul>
      {runs.map(run => {
        const { title, detail } = describe(run.result)
        const state = run.result === current ? '지금 결과' : blocked(run.result, current)
        return <li key={run.id}>
          <div className="run-list__line">
            <span><time>{clock(run.at)}</time> {title}</span>
            {typeof state === 'string'
              ? <span className={run.result === current ? 'run-list__current' : 'run-list__note'}>{state}</span>
              : <Button size="xs" onClick={() => onCompare(state)}>비교</Button>}
          </div>
          <small>{detail}</small>
        </li>
      })}
    </ul> : <p className="run-list__empty">아직 실행한 분석이 없습니다. 조건 탭에서 분석을 실행하세요.</p>}
    {runs.length === 1 && <p className="run-list__help">조건을 바꿔 한 번 더 실행하면 여기서 고를 수 있습니다.</p>}
    <p className="run-list__help">같은 확인 위치·시각, 같은 시드·경로 수의 ABM 결과끼리 두 지도로 비교합니다. 새로고침하면 지워집니다.</p>
  </section>
}
