import { Button } from '../ui/Button'
import { Disclosure } from '../ui/Disclosure'
import type { AnalysisStatus } from './analysisStatus'

export function AnalysisDataStatus({ status, terrain, onRefresh }: {
  status: AnalysisStatus
  terrain: { connected: boolean; hasLinear: boolean }
  onRefresh: () => void
}) {
  const dem = status.state === 'checked' ? status.dem : null
  const label = dem?.state === 'ready' ? '사용 가능' : dem?.state === 'missing' ? '자료 없음'
    : dem?.state === 'invalid' ? '자료 확인 필요' : status.state === 'loading' ? '확인 중' : '확인 못 함'
  const ready = dem?.state === 'ready' && terrain.connected
  return <section className="analysis-data" aria-label="분석 자료 준비 상태">
    <div className="analysis-data__row">
      <h3>분석 자료</h3>
      <span className={ready ? 'analysis-data__state is-ready' : 'analysis-data__state'}>{ready ? '준비됨' : `고도 ${label}${terrain.connected ? '' : ' · 통행 연결 안 됨'}`}</span>
    </div>
    <Disclosure label="자료 상태 자세히">
      <dl>
        <div><dt>통행 조건</dt><dd>{terrain.connected ? '연결됨' : '연결 안 됨'}</dd></div>
        <div><dt>경로 따라가기 자료</dt><dd>{terrain.hasLinear ? '자료 있음' : '자료 없음'}</dd></div>
        <div><dt>분석용 고도·경사</dt><dd>{label}</dd></div>
      </dl>
      {(dem || status.state !== 'checked') && <p role="status">{dem ? dem.message : status.state !== 'checked' ? status.message : ''}</p>}
      {dem?.state === 'ready' && <p>유효 셀 {(100 * dem.validCells / dem.totalCells).toFixed(1)}% · 위치에 따라 고도 자료가 없을 수 있습니다.</p>}
      {terrain.hasLinear && <p>경로 따라가기는 분석 범위 안의 선형 지형이 필요합니다.</p>}
      <p>지도에 보이는 등고선·음영은 표시용입니다. 이동 계산에는 별도 고도 자료를 사용합니다.</p>
      {status.state !== 'unavailable' && <Button size="sm" onClick={onRefresh} disabled={status.state === 'loading'}>자료 다시 확인</Button>}
    </Disclosure>
  </section>
}
