import { ChevronLeft, ChevronRight, Info, Play, X } from 'lucide-react'
import { Button } from '../ui/Button'
import { Callout } from '../ui/Callout'
import { Disclosure } from '../ui/Disclosure'
import { StaleBanner } from '../ui/StaleBanner'
import { abmBehaviorLabels } from './abmBehavior'
import type { RingResult } from './ring'
import { isAbmTimeline, type Timeline } from './timeline'
import './AnalysisResult.css'

function modelName(timeline: Timeline | null, ring: RingResult | null) {
  if (ring) return 'Ring, 거리 기반'
  if (!timeline) return '거리 순위'
  if (timeline.synthetic) return '동작 확인용 예제'
  if (timeline.abmPreview) return `ABM, ${timeline.abmPreview.behavior ? abmBehaviorLabels[timeline.abmPreview.behavior] : '단일 전략'}`
  if (timeline.simulation) return `ABM 행동 혼합 (${timeline.label})`
  return timeline.label
}

function access(timeline: Timeline) {
  const preview = timeline.abmPreview
  const revision = timeline.terrainRevision?.slice(0, 8)
  if (preview?.accessMode) {
    return `적용됨 · 미확인 셀 ${preview.accessMode === 'known-only' ? '제외' : '허용'}${revision ? ` · 지형판 ${revision}` : ''}`
  }
  if (preview?.behavior === 'rt') return '미적용 · 등산로·도로 자료는 사용'
  if (preview) return '미적용'
  return '불러온 결과 · 적용 여부 미확인'
}

/** ② 분석 › 결과 (Figma 157:6906, 157:7147, 157:7388). 아래 버튼(구역 그리기·다시 계산)은 PanelShell이 그린다. */
export function AnalysisResult({ hasResult, timeline, ring, distance, elapsed, frameClock, meanDistance, unchanged, cannotDepart, notice, areasHidden,
  step, onStep, onReplay, onCase, onConditions, onPoint, onClose, onRerunDistance, onReport }: {
  hasResult: boolean
  timeline: Timeline | null
  ring: RingResult | null
  distance: boolean
  elapsed: string
  frameClock: string
  meanDistance: string
  unchanged: boolean
  cannotDepart: boolean
  /** 입력·설정이 바뀌어 결과가 오래됐을 때의 설명 */
  notice: string
  areasHidden: boolean
  step: number
  onStep: (step: number) => void
  onReplay: () => void
  onCase: () => void
  onConditions: () => void
  onPoint: () => void
  onClose: () => void
  onRerunDistance?: () => void
  onReport?: () => void
}) {
  if (!hasResult) return <div className="analysis-result">
    <Callout title="아직 분석 결과가 없습니다">마지막 확인 위치와 시각을 정한 뒤 조건 탭에서 모델을 실행하세요.</Callout>
    <div className="analysis-result__actions">
      <Button size="sm" onClick={onCase}>확인 정보 입력</Button>
      <Button size="sm" variant="ghost" onClick={onConditions}>조건 보기</Button>
    </div>
  </div>
  const abm = isAbmTimeline(timeline)
  const frames = timeline?.frames.length ?? 0
  return <div className="analysis-result">
    {notice && <StaleBanner>{notice}</StaleBanner>}
    {cannotDepart && <Callout tone="warning" title="출발점에 머물렀습니다">현재 조건에서 마지막 확인 위치 주변에 이동할 수 있는 셀이 없습니다. 조건 탭에서 이동 조건을 확인하세요.</Callout>}
    <dl className="analysis-result__summary" aria-label="분석 결과 요약">
      <div><dt>모델</dt><dd>{modelName(timeline, ring)}</dd></div>
      {timeline && <div><dt>시점</dt><dd>확인 후 {elapsed}{frameClock ? ` (${frameClock})` : ''}</dd></div>}
      {meanDistance && <div><dt>평균 직선거리</dt><dd>{meanDistance}{unchanged ? ' · 이전 시점과 같음' : ''}</dd></div>}
      {timeline?.abmPreview && <div><dt>계산한 경로</dt><dd>{timeline.abmPreview.samples.toLocaleString('ko-KR')}개</dd></div>}
      {timeline?.simulation && <div><dt>계산한 경로</dt><dd>{timeline.simulation.samples.toLocaleString('ko-KR')}개 에이전트</dd></div>}
      {ring && <div><dt>등산객 유형</dt><dd>{ring.profileLabel}</dd></div>}
      {ring && <div><dt>분석 범위 안 확률</dt><dd>{(ring.inGridMass * 100).toFixed(1)}%</dd></div>}
      {(ring || distance) && <div><dt>통행 조건</dt><dd>미적용</dd></div>}
      {timeline && abm && <div><dt>통행 조건</dt><dd>{access(timeline)}</dd></div>}
    </dl>
    {areasHidden && <Callout title="수색 구역 확률을 숨겼습니다">조건이 바뀌어 이전 확률은 맞지 않습니다. 다시 계산하면 다시 보입니다.</Callout>}
    {timeline && frames > 1 && <div className="analysis-result__time">
      <Button size="sm" variant="ghost" icon={ChevronLeft} disabled={step === 0} onClick={() => onStep(step - 1)}>이전 시점</Button>
      <Button size="sm" variant="ghost" disabled={step === frames - 1} onClick={() => onStep(step + 1)}>다음 시점<ChevronRight size={16} strokeWidth={1.5} aria-hidden /></Button>
      <Button size="sm" icon={Play} onClick={onReplay}>시간 변화 재생</Button>
    </div>}
    {ring && <p className="analysis-result__note">Ring은 마지막 확인점 기준으로 확률 지도 한 장을 계산합니다. 시간에 따른 변화는 ABM에서 볼 수 있습니다.</p>}
    <Disclosure label="계산 방식">
      <div className="analysis-result__method">
        {timeline?.simulation && <>
          <p>ABM 행동 확률 혼합 · {timeline.simulation.samples}개 에이전트 · {frames}개 시점 · {timeline.simulation.ippType} 기준</p>
          <p>{timeline.simulation.referenceKind === 'demo' ? '예제 기준 시각이며 실제 사건 발생 시각이 아닙니다.' : '사건 기준 시각입니다.'} 현재 입력으로 다시 계산한 결과가 아니며, 수색 완료 보고의 확률 갱신·단일 전략 결과와의 비교는 지원하지 않습니다.</p>
          <p>색은 초기 위치를 뺀 시점들의 공통 상대 밀도입니다. 예측 정확도는 별도 평가가 필요합니다.</p>
        </>}
        {timeline?.abmPreview && <>
          <p>{timeline.abmPreview.samples}개 경로 · 30분 간격{timeline.abmPreview.behavior === 'bt' ? ' · 처음 30분 무작위 보행 후 같은 경로 되짚기' : ''}</p>
          {timeline.abmPreview.demVersion && <p>분석용 고도 자료 사용{timeline.abmPreview.slopeLimit ? ` · ${timeline.abmPreview.slopeLimit}° 초과 제외` : ''}</p>}
        </>}
        <p>{timeline ? abm ? '각 시점의 위치를 주변과 함께 부드러운 상대 밀도로 표시합니다. 원본 셀 확률과 수색 구역의 확률 합은 유지됩니다. 번진 색은 통행 가능 여부나 수색 범위의 확정이 아닙니다.'
          : '불러온 시점별 셀 값을 공통 색 척도로 표시합니다.'
          : ring ? `마지막 확인 위치로부터의 거리에 따라 확률을 배분합니다. 지형·통행 조건·경과 시간은 반영하지 않습니다. (${ring.modelVersion})`
          : '시작점에 가까운 셀부터 순위를 표시합니다. 지형·시간에 따른 이동은 반영하지 않습니다.'}</p>
      </div>
    </Disclosure>
    <div className="analysis-result__actions">
      <Button size="sm" variant="ghost" icon={Info} onClick={onPoint}>기준 지점 정보</Button>
      {onReport && <Button size="sm" variant="ghost" onClick={onReport}>현장 보고 작성</Button>}
      {onRerunDistance && !notice && <Button size="sm" variant="ghost" onClick={onRerunDistance}>거리 순위 다시 계산</Button>}
      <Button size="sm" variant="ghost" icon={X} onClick={onClose}>결과 닫기</Button>
    </div>
  </div>
}
