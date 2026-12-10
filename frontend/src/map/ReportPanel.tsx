import { useEffect, useId, useMemo } from 'react'
import { Clock, Crosshair, MapPin } from 'lucide-react'
import { localDateTime } from './case'
import { clockPattern, formatClockInput } from './clockInput'
import { Button } from '../ui/Button'
import { Callout } from '../ui/Callout'
import { Checkbox } from '../ui/Checkbox'
import { Disclosure } from '../ui/Disclosure'
import { Segmented } from '../ui/Segmented'
import { Select } from '../ui/Select'
import { TextField } from '../ui/TextField'
import './ReportPanel.css'
import type { GeoJSONSource, Map } from 'maplibre-gl'
import type { FeatureCollection, Polygon } from 'geojson'
import { analysisGrid } from './config'
import { approvedFill, approvedLine, reportAreaSource, reportCircle } from './reportMap'
import type { MapPoint } from './measure'
import { findReportOverlaps, reviewWindowMinutes } from './reportOverlap'
import { reportLabels, reportRadii, type ReportKind, type ReportFields, type ReportRadius, type SearchRecord } from './searchRecord'
import { formatElapsed } from './timeline'

const formatDate = (utc: string) => new Date(utc).toLocaleString('ko-KR')
const formatClock = (utc: string) => new Date(utc).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })

export type ReportView = 'entry' | 'records'
export const reportFormId = 'field-report-form'

/** 여러 줄 입력. TextField와 같은 모양 */
function TextArea({ label, value, onChange, rows, maxLength, helper }: {
  label: string; value: string; onChange: (value: string) => void; rows: number; maxLength: number; helper?: string
}) {
  const id = useId()
  return <div className="fw-field report-panel__textarea">
    <label className="fw-field__label" htmlFor={id}>{label}</label>
    <div className="fw-field__control">
      <textarea id={id} className="fw-field__input" required rows={rows} maxLength={maxLength} value={value}
        aria-describedby={helper ? `${id}-note` : undefined} onChange={event => onChange(event.target.value)} />
    </div>
    {helper && <p id={`${id}-note`} className="fw-field__note">{helper}</p>}
  </div>
}

const dayFormat = new Intl.DateTimeFormat('ko-KR', { month: 'long', day: 'numeric', weekday: 'short' })
/** 로컬 날짜 YYYY-MM-DD (offset일 전) */
function localDay(offset = 0) {
  const day = new Date()
  day.setDate(day.getDate() - offset)
  return localDateTime(day.toISOString()).slice(0, 10)
}

/**
 * 현장 시각. Figma처럼 시각만 받고(16:12), 날짜는 오늘로 두되 어제로 바꿀 수 있다.
 * 값은 YYYY-MM-DDTHH:MM로 넘긴다. 시각이 덜 쓰였으면 그대로 넘겨 저장 단계에서 막힌다.
 */
function ReportClock({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  const date = value.slice(0, 10) || localDay()
  const clock = value.slice(11, 16)
  const set = (day: string, time: string) => onChange(`${day}T${time}`)
  const yesterday = date === localDay(1)
  return <div className="report-panel__clock">
    <TextField label={label} icon={Clock} required inputMode="numeric" autoComplete="off" placeholder="16:12" maxLength={5}
      pattern={clockPattern} title="24시간제로 입력하세요. 예: 16:12" value={clock}
      onChange={event => set(date, formatClockInput(event.target.value, clock))}
      helper={`${dayFormat.format(new Date(`${date}T00:00`))}${date === localDay() ? ' (오늘)' : yesterday ? ' (어제)' : ''} · 24시간제`} />
    <div className="report-panel__clock-actions">
      <Button size="xs" variant="ghost" onClick={() => {
        const now = localDateTime(new Date().toISOString())
        set(now.slice(0, 10), now.slice(11, 16))
      }}>지금</Button>
      <Button size="xs" variant="ghost" onClick={() => set(yesterday ? localDay() : localDay(1), clock)}>{yesterday ? '오늘로' : '어제로'}</Button>
    </div>
  </div>
}

/** ④ 현장 보고 패널 본문 (Figma 157:8535, 157:9176). 탭과 아래 버튼은 PanelShell이 그린다. */
export function ReportPanel({ view, kind, available, point, radius, elapsed, radii, adjusted, pending, message, fields, records,
  selected, visible, storageError, sourceNote, onSourceMarker, onPick, onRadius, onToggle, onApprove, onFields, onSelect, onFocus, onKind, onVisibility, onAnalysis, onShowEffect }: {
  view: ReportView
  kind: ReportKind
  available: boolean
  point: MapPoint | null
  radius: ReportRadius
  elapsed: string
  radii: readonly ReportRadius[]
  adjusted: boolean
  pending: boolean
  message: string
  fields: ReportFields
  records: readonly SearchRecord[]
  selected: SearchRecord | undefined
  visible: boolean
  storageError: string
  sourceNote?: string
  onSourceMarker?: () => void
  onPick: () => void
  onRadius: (radius: ReportRadius) => void
  onToggle: () => void
  onApprove: (approvedAtUtc: string) => void
  onFields: (fields: ReportFields) => void
  onSelect: (id: string) => void
  onFocus: (record: SearchRecord) => void
  onKind: (kind: ReportKind) => void
  onVisibility: () => void
  onAnalysis: (kind: ReportKind) => void
  onShowEffect?: () => void
}) {
  const overlaps = useMemo(() => findReportOverlaps(analysisGrid, records), [records])
  const ordered = useMemo(() => [...records].reverse(), [records])
  const searched = kind === 'searched'
  const requiresDev = searched && !import.meta.env.DEV
  return <div className="report-panel">
    {storageError && <Callout tone="danger" title="보고를 저장하거나 불러오지 못했습니다" role="alert">{storageError}</Callout>}
    {message && <Callout title={message} role="status" />}
    {view === 'records' ? <>
      <div className="report-panel__group">
        <Checkbox checked={visible} onChange={onVisibility}>지도에 현장 보고 표시</Checkbox>
        {radii.length > 0 && <Checkbox checked={adjusted} onChange={onToggle}>보고 반영 결과 표시 · 이 시점 {radii.length}건</Checkbox>}
      </div>
      <section className="report-panel__group" aria-labelledby="report-records-title">
        <div className="report-panel__list-header"><h3 id="report-records-title">기록 <span>{records.length}</span></h3></div>
        {ordered.length ? <ul className="report-panel__list">
          {ordered.map(record => {
            const open = selected?.id === record.id
            return <li key={record.id} className={open ? 'is-open' : undefined}>
              <button type="button" aria-expanded={open} onClick={() => onSelect(record.id)}>
                <span className="report-panel__item-main">
                  <strong>{reportLabels[record.kind]} · {record.rawText.trim().slice(0, 24)}{record.rawText.trim().length > 24 ? '…' : ''}</strong>
                  <small>{formatClock(record.searchedAtUtc)} · {record.reviewer}</small>
                </span>
                <span className="report-panel__status">승인</span>
              </button>
              {open && <article className="report-panel__card" aria-label="승인 보고 상세">
                <div className="report-panel__original"><span>원문</span><p>{record.rawText}</p></div>
                <dl>
                  <div><dt>유형</dt><dd>{reportLabels[record.kind]}</dd></div>
                  <div><dt>현장 시각</dt><dd>{formatDate(record.searchedAtUtc)}</dd></div>
                  <div><dt>{record.kind === 'searched' ? '수색 범위' : '구역 반경'}</dt><dd>{record.radius} m</dd></div>
                  <div><dt>검토</dt><dd>{record.reviewer}, {formatDate(record.approvedAtUtc)}</dd></div>
                  <div><dt>승인 근거</dt><dd>{record.reason}</dd></div>
                  {record.kind === 'searched'
                    ? <div><dt>반영 시점</dt><dd>{formatElapsed(record.stepSeconds)} 후 · {record.changed ? '확률 갱신' : '확률 변화 없음'}</dd></div>
                    : <div><dt>반영</dt><dd>지도 기록</dd></div>}
                </dl>
                <div className="report-panel__actions">
                  <Button size="sm" icon={Crosshair} onClick={() => onFocus(record)}>지도에서 보기</Button>
                  {onShowEffect && <Button size="sm" onClick={onShowEffect}>구역 변화 보기</Button>}
                  {onSourceMarker && <Button size="sm" variant="ghost" onClick={onSourceMarker}>원본 마커</Button>}
                </div>
              </article>}
            </li>
          })}
        </ul> : !storageError && <p className="report-panel__note">현재 확인 위치와 시각에 연결된 승인 기록이 없습니다.</p>}
      </section>
      {overlaps.length > 0 && <section className="report-panel__group" aria-labelledby="report-overlap-title">
        <div className="report-panel__list-header"><h3 id="report-overlap-title">함께 검토할 보고 <span>{overlaps.length}</span></h3></div>
        <p className="report-panel__note">같은 지역에서 {reviewWindowMinutes}분 이내에 두 유형의 범위가 겹친 기록입니다. 원문과 시각을 함께 확인하세요.</p>
        {overlaps.map(({ searched: search, blocked, gapMinutes }) => <Disclosure key={search.id + blocked.id}
          label={`수색 완료 / 진입 불가 · ${Math.round(gapMinutes)}분 차이`}>
          <div className="report-panel__pair">
            {[search, blocked].map(record => <article key={record.id} className="report-panel__card">
              <strong>{reportLabels[record.kind]}</strong>
              <small>{formatDate(record.searchedAtUtc)} · 반경 {record.radius} m</small>
              <p>{record.rawText}</p>
              <Button size="sm" onClick={() => onFocus(record)}>{reportLabels[record.kind]} 구역 보기</Button>
            </article>)}
          </div>
        </Disclosure>)}
      </section>}
    </> : <>
      {sourceNote && <Callout title="지도 마커에서 가져왔습니다">{sourceNote}</Callout>}
      <div className="report-panel__group">
        <p className="report-panel__label" id="report-kind-label">보고 유형</p>
        <Segmented label="보고 유형" value={kind} disabled={pending} onChange={onKind}
          options={[{ value: 'searched', label: reportLabels.searched }, { value: 'blocked', label: reportLabels.blocked }]} />
        <p className="report-panel__note">{searched ? '수색을 마친 범위를 승인하면 그 시점 확률에 반영합니다.' : '진입이 어려운 구역을 지도에 기록합니다. 모델의 이동 제한은 통행 설정에서 관리합니다.'}</p>
      </div>
      {!available ? <>
        <Callout title={requiresDev ? '로컬 개발 서버에서 사용할 수 있습니다' : searched ? 'ABM 결과가 필요합니다' : '확인 정보가 필요합니다'}>
          {requiresDev ? '수색 완료 보고의 확률 반영은 로컬 개발 서버에서 사용할 수 있습니다.' :
            searched ? '수색 완료 보고는 현재 ABM 결과의 시점에 반영합니다.' : '마지막 확인 위치와 시각을 먼저 설정해 주세요.'}
        </Callout>
        {!requiresDev && <Button size="sm" className="report-panel__start" onClick={() => onAnalysis(kind)}>{searched ? 'ABM 실행 조건 열기' : '확인 정보 열기'}</Button>}
      </> : <>
        <div className="report-panel__group">
          <p className="report-panel__label">위치</p>
          <div className="report-panel__location">
            <span>{point ? `${point[1].toFixed(4)}, ${point[0].toFixed(4)}` : '아직 정하지 않음'}</span>
            <Button size="sm" variant="ghost" icon={MapPin} disabled={pending} onClick={onPick}>{point ? '다시 고르기' : '지도에서 고르기'}</Button>
          </div>
          {searched && <p className="report-panel__note">기준 시점 · 확인 후 {elapsed}</p>}
        </div>
        {point && <form id={reportFormId} className="report-panel__form" onSubmit={event => { event.preventDefault(); onApprove(new Date().toISOString()) }}>
          <fieldset disabled={pending}>
            <TextArea label="무전 내용" rows={3} maxLength={4000} value={fields.rawText} onChange={rawText => onFields({ ...fields, rawText })}
              helper="받은 보고를 그대로 적어 주세요." />
            <div className="report-panel__fields">
              <ReportClock label={searched ? '수색 시각' : '확인 시각'} value={fields.searchedAt}
                onChange={searchedAt => onFields({ ...fields, searchedAt })} />
              <Select label={searched ? '수색 범위' : '구역 반경'} value={String(radius)} onChange={value => onRadius(Number(value) as ReportRadius)}
                options={reportRadii.map(value => ({ value: String(value), label: `${value} m` }))} />
            </div>
            <TextField label="검토자" required maxLength={80} value={fields.reviewer} onChange={event => onFields({ ...fields, reviewer: event.target.value })} />
            <TextArea label="승인 근거" rows={2} maxLength={1000} value={fields.reason} onChange={reason => onFields({ ...fields, reason })} />
            <p className="report-panel__note">{searched ? '지도에서 범위를 확인하세요. 이 개발 계산은 탐지 확률을 50%로 가정합니다.' : '지도에서 진입 불가 구역의 범위를 확인하세요.'}</p>
          </fieldset>
        </form>}
      </>}
    </>}
  </div>
}

const emptyRecords: SearchRecord[] = []

export function ReportArea({ map, point, radius, records = emptyRecords, selectedId, visible }: {
  map: Map | null
  point: MapPoint | null
  radius: ReportRadius
  records?: readonly SearchRecord[]
  selectedId?: string
  visible: boolean
}) {
  useEffect(() => {
    if (!map) return
    const update = () => {
      if (!map.getLayer('analysis-boundary')) return
      const features = visible ? records.map(record => reportCircle(analysisGrid, record.point, record.radius, record.id, record.id === selectedId, record.kind)) : []
      if (point) features.push(reportCircle(analysisGrid, point, radius, null, false))
      const data: FeatureCollection<Polygon> = { type: 'FeatureCollection', features }
      const source = map.getSource<GeoJSONSource>(reportAreaSource)
      if (source) source.setData(data)
      else if (features.length) {
        map.addSource(reportAreaSource, { type: 'geojson', data })
        map.addLayer({ id: approvedFill, source: reportAreaSource, type: 'fill', filter: ['==', ['get', 'approved'], true],
          paint: { 'fill-color': ['match', ['get', 'kind'], 'blocked', '#f4bd70', '#54d5c2'], 'fill-opacity': ['case', ['get', 'selected'], .25, .10] } })
        map.addLayer({ id: approvedLine, source: reportAreaSource, type: 'line', filter: ['==', ['get', 'approved'], true],
          paint: { 'line-color': ['match', ['get', 'kind'], 'blocked', '#ad6929', '#166a5e'], 'line-width': ['case', ['get', 'selected'], 4, 2] } })
        map.addLayer({ id: reportAreaSource + '-draft', source: reportAreaSource, type: 'line', filter: ['==', ['get', 'approved'], false],
          paint: { 'line-color': '#83e9dc', 'line-width': 3, 'line-dasharray': [2, 2] } })
      }
    }
    map.on('style.load', update)
    update()
    return () => { map.off('style.load', update) }
  }, [map, point, radius, records, selectedId, visible])
  return null
}
