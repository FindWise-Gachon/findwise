import { useState, type FormEvent } from 'react'
import { Button } from '../ui/Button'
import { Disclosure } from '../ui/Disclosure'
import { Callout } from '../ui/Callout'
import { areaClueLimit, areaName, candidateSize, formatMass, formatSize, type CandidateArea } from './candidateArea'
import type { CandidateSource } from './CandidatePanel'
import type { CaseInput } from './case'
import type { GridSpec } from './grid'
import { markerLabels, orderedMarkers, type IncidentMarker } from './incident'
import { reportLabels, type SearchRecord } from './searchRecord'
import { areaReports, clueReasonLimit, sameConnection, type ClueConnection } from './evidenceRecords'
import './SearchEvidence.css'

const stamp = new Intl.DateTimeFormat('ko-KR', { dateStyle: 'medium', timeStyle: 'short', hourCycle: 'h23' })
const markerTitle = (marker: IncidentMarker) => `${markerLabels[marker.kind]} · ${stamp.format(new Date(marker.atUtc))}`
const markerOption = (marker: IncidentMarker) => [markerTitle(marker), marker.note.slice(0, 45)].filter(Boolean).join(' · ')
const reportTitle = (report: SearchRecord) => report.eventType ?? reportLabels[report.kind]

type Evidence = {
  grid: GridSpec
  markers: readonly IncidentMarker[]
  connections: readonly ClueConnection[]
  reports: readonly SearchRecord[]
  appliedIds: ReadonlySet<string>
  onClue: (marker: IncidentMarker) => void
  onReport: (report: SearchRecord) => void
}

export function ClueConnections({ marker, markers, connections, onClue, onSave, onRemove }: {
  marker: IncidentMarker
  markers: readonly IncidentMarker[]
  connections: readonly ClueConnection[]
  onClue: Evidence['onClue']
  onSave: (connection: ClueConnection) => boolean
  onRemove: (from: string, to: string) => void
}) {
  const [target, setTarget] = useState('')
  const [reason, setReason] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const peers = orderedMarkers(markers.filter(other => other.id !== marker.id && other.caseKey === marker.caseKey))
  const related = peers.flatMap(peer => {
    const link = connections.find(entry => sameConnection(entry, marker.id, peer.id))
    return link ? [{ peer, link }] : []
  })
  const select = (id: string) => {
    const connection = related.find(item => item.peer.id === id)?.link
    setTarget(id)
    setReason(connection?.reason ?? '')
    setConfirmed(connection?.confirmed ?? false)
  }
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (reason.trim() && peers.some(peer => peer.id === target) &&
        onSave({ from: marker.id, to: target, reason: reason.trim(), confirmed })) select('')
  }
  return <Disclosure label={`관련 단서 연결 · ${related.length}건`} className="search-evidence">
    {related.length > 0 && <ul className="search-evidence__list">
      {related.map(({ peer, link }) => <li key={peer.id}>
        <button className="search-evidence__link" type="button" onClick={() => onClue(peer)}>{markerTitle(peer)}</button>
        <small>{link.confirmed ? '관련성 확인' : '관련성 미확인'} · {link.reason}</small>
        <div className="search-evidence__actions">
          <Button size="sm" variant="ghost" onClick={() => select(peer.id)}>연결 수정</Button>
          <Button size="sm" variant="ghost" onClick={() => { onRemove(marker.id, peer.id); if (target === peer.id) select('') }}>연결 해제</Button>
        </div>
      </li>)}
    </ul>}
    {peers.length ? <form className="search-evidence__form" onSubmit={submit}>
      <label>관련 단서
        <select value={target} onChange={event => select(event.target.value)}>
          <option value="">다른 단서 선택</option>
          {peers.map(peer => <option key={peer.id} value={peer.id}>{markerOption(peer)}</option>)}
        </select>
      </label>
      {target && <>
        <label>연결 이유<input value={reason} required maxLength={clueReasonLimit} onChange={event => setReason(event.target.value)} /></label>
        <label>확인 상태<select value={confirmed ? 'confirmed' : 'unconfirmed'}
          onChange={event => setConfirmed(event.target.value === 'confirmed')}>
          <option value="unconfirmed">관련성 미확인</option>
          <option value="confirmed">관련성 확인</option>
        </select></label>
        <Button type="submit" size="sm" disabled={!reason.trim()}>연결 저장</Button>
      </>}
    </form> : <p>다른 단서를 추가하면 여기에서 연결할 수 있습니다.</p>}
  </Disclosure>
}

function ReportLinks({ items, onReport }: {
  items: readonly { report: SearchRecord; label: string }[]
  onReport: Evidence['onReport']
}) {
  return <ul className="search-evidence__list">
    {items.map(({ report, label }) => <li key={report.id}>
      <button type="button" className="search-evidence__link" onClick={() => onReport(report)}>{reportTitle(report)} · {stamp.format(new Date(report.searchedAtUtc))}</button>
      <small>{label} · 승인 {report.reviewer}</small>
      <small>{report.rawText.slice(0, 100)}{report.rawText.length > 100 ? '…' : ''}</small>
    </li>)}
  </ul>
}

export function AreaEvidence({ area, evidence, source, onChange }: {
  area: CandidateArea
  evidence: Evidence
  source: CandidateSource | null
  onChange?: (ids: string[]) => boolean
}) {
  const [selected, setSelected] = useState('')
  const { grid, markers, connections, reports, appliedIds, onClue, onReport } = evidence
  const clues = orderedMarkers(markers.filter(marker => area.clueIds?.includes(marker.id)))
  const choices = onChange ? orderedMarkers(markers.filter(marker => !area.clueIds?.includes(marker.id))) : []
  const related = areaReports(grid, area, reports, appliedIds)
  return <div className="search-evidence">
    {source && <p>모델 기준 시각 <time dateTime={source.atUtc}>{stamp.format(new Date(source.atUtc))}</time></p>}
    <h4>연결된 단서</h4>
    {clues.length ? <ul className="search-evidence__list">
      {clues.map(marker => <li key={marker.id}>
        <button type="button" className="search-evidence__link" onClick={() => onClue(marker)}>{markerTitle(marker)}</button>
        {marker.note && <small>{marker.note}</small>}
        {connections.filter(link => link.from === marker.id || link.to === marker.id).map(link => {
          const peer = markers.find(other => other.id === (link.from === marker.id ? link.to : link.from))
          return peer && <div key={peer.id} className="search-evidence__related">
            <button type="button" className="search-evidence__link" onClick={() => onClue(peer)}>{markerLabels[peer.kind]} 관련 단서</button>
            <small>{link.confirmed ? '관련성 확인' : '관련성 미확인'} · {link.reason}</small>
          </div>
        })}
        {onChange && <Button size="sm" variant="ghost"
          aria-label={`${markerTitle(marker)} 구역 연결 해제`}
          onClick={() => onChange(clues.filter(clue => clue.id !== marker.id).map(clue => clue.id))}>구역 연결 해제</Button>}
      </li>)}
    </ul> : <p>이 구역에 연결된 단서가 없습니다.</p>}
    {onChange && choices.length > 0 && clues.length < areaClueLimit && <form className="search-evidence__form" onSubmit={event => {
      event.preventDefault()
      if (choices.some(marker => marker.id === selected) && onChange([...clues.map(clue => clue.id), selected])) setSelected('')
    }}>
      <label>연결할 단서<select value={selected} onChange={event => setSelected(event.target.value)}>
        <option value="">사건 단서 선택</option>
        {choices.map(marker => <option key={marker.id} value={marker.id}>{markerOption(marker)}</option>)}
      </select></label>
      <Button type="submit" size="sm" disabled={!selected}>구역에 단서 연결</Button>
    </form>}
    <h4>승인 보고</h4>
    {related.length ? <ReportLinks onReport={onReport} items={related.map(({ report, applied }) =>
      ({ report, label: applied ? '현재 모델 시점에 반영' : '구역과 겹침 · 현재 결과 미반영' }))} />
      : <p>이 구역과 겹치거나 현재 모델 시점에 반영된 승인 보고가 없습니다.</p>}
  </div>
}

export function SituationBrief({ input, areas, probabilities, source, resultNotice, waiting, evidence, onArea, onStart }: {
  input: CaseInput
  areas: readonly CandidateArea[]
  probabilities: Record<number, number | null>
  source: CandidateSource | null
  resultNotice: string
  waiting: number
  evidence: Evidence
  onArea: (area: CandidateArea) => void
  onStart: () => void
}) {
  const { grid, markers, reports, appliedIds, onClue, onReport } = evidence
  return <section className="search-evidence" aria-label="상황 브리핑">
    <h3>상황 브리핑</h3>
    {input.start && input.lastSeenUtc ? <div className="search-evidence__list">
      <button type="button" className="search-evidence__link" onClick={onStart}>마지막 확인 · {stamp.format(new Date(input.lastSeenUtc))}</button>
      <small>위도 {input.start[1].toFixed(5)} · 경도 {input.start[0].toFixed(5)}</small>
    </div> : <p>마지막 확인 위치와 시각을 먼저 입력하세요.</p>}
    {resultNotice && <Callout title="분석 결과를 다시 확인하세요" tone="warning">{resultNotice}</Callout>}
    <p>{source?.label ?? '표시할 구역 확률 결과 없음'}</p>
    <h4>수색 구역과 판단 근거</h4>
    {areas.length ? areas.map(area => {
      const mass = probabilities[area.id]
      const summary = [areaName(area), formatSize(candidateSize(grid, area)), mass == null ? '확률 없음' : formatMass(mass)]
      return <Disclosure key={area.id} label={summary.join(' · ')}>
        <Button size="sm" variant="ghost" onClick={() => onArea(area)}>수색 구역 상세 열기</Button>
        <AreaEvidence area={area} evidence={evidence} source={source} />
      </Disclosure>
    }) : <p>지정한 수색 구역이 없습니다.</p>}
    <h4>사건 단서</h4>
    {markers.length ? <ul className="search-evidence__list">{orderedMarkers(markers).map(marker => <li key={marker.id}>
      <button type="button" className="search-evidence__link" onClick={() => onClue(marker)}>{markerTitle(marker)}</button>
      {marker.note && <small>{marker.note}</small>}
    </li>)}</ul> : <p>등록된 단서가 없습니다.</p>}
    <h4>현장 보고</h4>
    <p>승인 {reports.length}건 · 검토 대기 {waiting}건</p>
    {reports.length > 0 && <ReportLinks onReport={onReport} items={reports.map(report =>
      ({ report, label: appliedIds.has(report.id) ? '현재 모델 시점에 반영' : '현재 결과 미반영' }))} />}
  </section>
}
