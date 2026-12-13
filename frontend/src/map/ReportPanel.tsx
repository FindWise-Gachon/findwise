import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { AlertTriangle, Check, Clock, Crosshair, MapPin, Mic, Paperclip, RotateCw } from 'lucide-react'
import { localDateTime } from './case'
import { clockPattern, formatClockInput } from './clockInput'
import { Button } from '../ui/Button'
import { Callout } from '../ui/Callout'
import { Segmented } from '../ui/Segmented'
import { Select } from '../ui/Select'
import { TextField } from '../ui/TextField'
import './ReportPanel.css'
import type { GeoJSONSource, Map } from 'maplibre-gl'
import type { FeatureCollection, Polygon } from 'geojson'
import { analysisGrid } from './config'
import { approvedFill, approvedLine, reportAreaSource, reportCircle } from './reportMap'
import type { MapPoint } from './measure'
import {
  changesProbability, isPending, locationResolved, missingFields, radioConfidences, radioDetection, radioRadii, radioStatus, radioTitle,
  placedLocation, radioTypes, radiusLabel, type RadioDecision, type RadioEvent, type RadioItem, type RadioStatus, type RadioType,
} from './radio'
import type { ReportRadius, SearchRecord } from './searchRecord'

export type ReportView = 'entry' | 'records'
export const reportFormId = 'field-report-form'

export type RadioDraft = {
  type: '자동' | RadioType
  text: string
  reporter: string
  /** '' = 정하지 않음 */
  radius: string
  /** 로컬 YYYY-MM-DDTHH:MM */
  time: string
  point: MapPoint | null
  sourceMarkerId?: string
}

export type ReviewInput = { reviewer: string; reason: string; event?: RadioEvent; time?: string }

const clockOf = (utc: string) => localDateTime(utc).slice(11, 16)
const statusTone: Record<RadioStatus, string> = { '승인 대기': 'pending', 승인: 'approved', '수정 후 승인': 'approved', 거절: 'muted', 기록만: 'muted' }
const radiusOptions = [{ value: '', label: '정하지 않음' }, ...radioRadii.map(value => ({ value: String(value), label: `${value} m` }))]

/** 여러 줄 입력. TextField와 같은 모양 */
function TextArea({ label, value, onChange, rows, maxLength, placeholder, action }: {
  label: string; value: string; onChange: (value: string) => void; rows: number; maxLength: number; placeholder?: string; action?: ReactNode
}) {
  const id = useId()
  return <div className="fw-field report-panel__textarea">
    <div className="report-panel__label-row"><label className="fw-field__label" htmlFor={id}>{label}</label>{action}</div>
    <div className="fw-field__control">
      <textarea id={id} className="fw-field__input" rows={rows} maxLength={maxLength} value={value} placeholder={placeholder}
        onChange={event => onChange(event.target.value)} />
    </div>
  </div>
}

/** 현장 시각. 시각만 받고(16:12) 날짜는 받은 날로 둔다. 값은 YYYY-MM-DDTHH:MM */
function ReportClock({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  const date = value.slice(0, 10)
  const clock = value.slice(11, 16)
  return <TextField label={label} icon={Clock} inputMode="numeric" autoComplete="off" placeholder="16:12" maxLength={5}
    pattern={clockPattern} title="24시간제로 입력하세요. 예: 16:12" value={clock}
    onChange={event => onChange(`${date}T${formatClockInput(event.target.value, clock)}`)} />
}

/** 누르고 말하기. 누르는 동안 녹음하고 떼면 변환을 맡긴다 */
function PushToTalk({ disabled, busy, onAudio }: { disabled: boolean; busy: boolean; onAudio: (audio: Blob) => void }) {
  const recorder = useRef<MediaRecorder | null>(null)
  const [recording, setRecording] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => () => recorder.current?.stream.getTracks().forEach(track => track.stop()), [])
  const start = async () => {
    if (disabled || recorder.current) return
    setError('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const chunks: Blob[] = []
      const next = new MediaRecorder(stream)
      next.ondataavailable = event => { if (event.data.size) chunks.push(event.data) }
      next.onstop = () => {
        stream.getTracks().forEach(track => track.stop())
        recorder.current = null
        const audio = new Blob(chunks, { type: next.mimeType || 'audio/webm' })
        if (audio.size) onAudio(audio)
      }
      recorder.current = next
      next.start()
      setRecording(true)
    } catch {
      setError('마이크를 쓸 수 없습니다. 브라우저의 마이크 권한을 확인하거나 파일을 첨부해 주세요.')
    }
  }
  const stop = () => {
    if (recorder.current?.state === 'recording') recorder.current.stop()
    setRecording(false)
  }
  return <>
    <button type="button" className={`report-panel__talk${recording ? ' is-recording' : ''}`} disabled={disabled}
      aria-pressed={recording} onPointerDown={() => { void start() }} onPointerUp={stop} onPointerLeave={() => { if (recording) stop() }}
      onKeyDown={event => { if ((event.key === ' ' || event.key === 'Enter') && !event.repeat) { event.preventDefault(); void start() } }}
      onKeyUp={event => { if (event.key === ' ' || event.key === 'Enter') stop() }}>
      <Mic size={20} strokeWidth={1.5} aria-hidden />
      <span>{busy ? '글자로 바꾸는 중…' : recording ? '듣는 중… 떼면 글자로 바꿉니다' : '누르고 말하기'}</span>
    </button>
    {error && <p className="report-panel__note report-panel__note--danger" role="alert">{error}</p>}
  </>
}

/** ④ 보고 작성 (Figma 157:8535). 아래 "올리기"는 PanelShell 바닥 버튼이 이 form을 제출한다 */
function ReportEntry({ draft, busy, transcribing, onDraft, onSubmit, onPick, onAudio, onRetranscribe }: {
  draft: RadioDraft
  busy: boolean
  transcribing: boolean
  onDraft: (draft: RadioDraft) => void
  onSubmit: () => void
  onPick: () => void
  onAudio: (audio: Blob) => void
  onRetranscribe?: () => void
}) {
  const file = useRef<HTMLInputElement>(null)
  const set = (change: Partial<RadioDraft>) => onDraft({ ...draft, ...change })
  return <form id={reportFormId} className="report-panel__form" onSubmit={event => { event.preventDefault(); onSubmit() }}>
    <fieldset disabled={busy}>
      <div className="report-panel__group">
        <p className="report-panel__label">보고 유형</p>
        <Segmented label="보고 유형" value={draft.type} onChange={type => set({ type })} className="report-panel__types"
          options={[{ value: '자동', label: '자동' }, ...radioTypes.map(type => ({ value: type, label: type }))]} />
      </div>
      <div className="report-panel__group">
        <div className="report-panel__label-row">
          <p className="report-panel__label">무전 내용</p>
          <Button size="xs" icon={Paperclip} disabled={transcribing} onClick={() => file.current?.click()}>파일 첨부</Button>
          <input ref={file} type="file" accept="audio/*" hidden onChange={event => {
            const audio = event.target.files?.[0]
            event.target.value = ''
            if (audio) onAudio(audio)
          }} />
        </div>
        <PushToTalk disabled={transcribing} busy={transcribing} onAudio={onAudio} />
      </div>
      <TextArea label="변환 결과" rows={3} maxLength={4000} value={draft.text} onChange={text => set({ text })}
        placeholder="녹음하거나 받은 무전을 그대로 적으세요. 틀린 글자는 바로 고칩니다."
        action={onRetranscribe && <Button size="xs" icon={RotateCw} disabled={transcribing} onClick={onRetranscribe}>다시 해석</Button>} />
      <div className="report-panel__fields">
        <TextField label="보고자" maxLength={80} placeholder="예: 3조" value={draft.reporter} onChange={event => set({ reporter: event.target.value })} />
        <Select label="반경" value={draft.radius} onChange={radius => set({ radius })} options={radiusOptions} />
      </div>
      <ReportClock label="시각" value={draft.time} onChange={time => set({ time })} />
      <div className="report-panel__group">
        <p className="report-panel__label">위치</p>
        <button type="button" className="report-panel__location" onClick={onPick}>
          <MapPin size={16} strokeWidth={1.5} aria-hidden />
          <span>{draft.point ? `${draft.point[1].toFixed(4)}, ${draft.point[0].toFixed(4)}` : '위치 불명'}</span>
          <small>{draft.point ? '다시 찍기' : '지도에서 찍기'}</small>
        </button>
        <p className="report-panel__note">지명이 들어 있으면 서버가 위치를 찾습니다. 모르면 비워 두고 승인할 때 정해도 됩니다.</p>
      </div>
    </fieldset>
  </form>
}

function Detail({ item, event, time }: { item: RadioItem; event: RadioEvent; time: string }) {
  const radius = event.location.radius_m
  const resolved = locationResolved(event.location)
  return <>
    <div className="report-panel__original"><span>원문</span><p>{item.rawText}</p></div>
    <dl className="report-panel__facts">
      <div><dt>유형</dt><dd>{event.type}</dd></div>
      <div><dt>위치</dt><dd>{resolved ? event.location.value || '지도에서 정함'
        : <span className="report-panel__missing"><AlertTriangle size={14} strokeWidth={1.5} aria-hidden />위치 불명</span>}</dd></div>
      <div><dt>{radiusLabel(event.type)}</dt><dd>{radius ? `${radius} m` : '정하지 않음'}</dd></div>
      <div><dt>시각</dt><dd>{clockOf(time)}</dd></div>
      <div><dt>확인 강도</dt><dd>{event.confidence}{event.type === '수색 완료' ? ` · 탐지 ${radioDetection[event.confidence]}%` : ''}</dd></div>
    </dl>
  </>
}

function CardHead({ item, status }: { item: RadioItem; status: RadioStatus }) {
  return <header className="report-panel__card-head">
    <div>
      <strong>{radioTitle(item)}</strong>
      <small>{item.reporter ? `${item.reporter} 무전` : '무전'} {clockOf(item.time)}</small>
    </div>
    <span className={`report-panel__badge is-${statusTone[status]}`}>{status}</span>
  </header>
}

/** 승인 대기 카드 (Figma 157:8816). 수정을 누르면 같은 카드에서 값을 고친다 */
function PendingCard({ item, reviewer, abmNote, busy, picked, onReviewer, onReview, onPick }: {
  item: RadioItem
  reviewer: string
  abmNote: string
  busy: boolean
  picked?: MapPoint
  onReviewer: (value: string) => void
  onReview: (decision: RadioDecision, input: ReviewInput) => void
  onPick: () => void
}) {
  const [reason, setReason] = useState('')
  const [editing, setEditing] = useState(false)
  const [edit, setEdit] = useState<RadioEvent>(item.event)
  const [time, setTime] = useState(localDateTime(item.time).slice(0, 16))
  const event = picked ? { ...edit, location: placedLocation(analysisGrid, picked, edit.location) } : edit
  const shown = editing ? event : item.event
  const missing = missingFields(shown)
  const needsAbm = changesProbability(shown.type) && Boolean(abmNote)
  const blocked = busy || !reviewer.trim()
  const send = (decision: RadioDecision) => onReview(decision, { reviewer, reason, ...(decision === '수정' ? { event, time } : {}) })
  return <article className="report-panel__card is-pending" aria-label={`${radioTitle(item)} 승인 대기`}>
    <CardHead item={item} status="승인 대기" />
    {editing ? <div className="report-panel__edit">
      <div className="report-panel__original"><span>원문</span><p>{item.rawText}</p></div>
      <Select label="유형" value={edit.type} onChange={type => setEdit({ ...edit, type })}
        options={radioTypes.map(type => ({ value: type, label: type }))} />
      <div className="report-panel__group">
        <p className="report-panel__label">위치</p>
        <button type="button" className="report-panel__location" onClick={onPick}>
          <MapPin size={16} strokeWidth={1.5} aria-hidden />
          <span>{locationResolved(event.location) ? event.location.value || '지도에서 정함' : '위치 불명'}</span>
          <small>지도에서 찍기</small>
        </button>
      </div>
      <div className="report-panel__fields">
        <Select label={radiusLabel(edit.type)} value={edit.location.radius_m ? String(edit.location.radius_m) : ''}
          options={edit.location.radius_m && !radioRadii.includes(edit.location.radius_m as typeof radioRadii[number])
            ? [...radiusOptions, { value: String(edit.location.radius_m), label: `${edit.location.radius_m} m` }] : radiusOptions}
          onChange={value => setEdit({ ...edit, location: { ...edit.location, radius_m: value ? Number(value) : undefined } })} />
        <ReportClock label="시각" value={time} onChange={setTime} />
      </div>
      <div className="report-panel__group">
        <p className="report-panel__label">확인 강도</p>
        <Segmented label="확인 강도" value={edit.confidence} onChange={confidence => setEdit({ ...edit, confidence })}
          options={radioConfidences.map(value => ({ value, label: edit.type === '수색 완료' ? `${value} ${radioDetection[value]}%` : value }))} />
      </div>
    </div> : <Detail item={item} event={item.event} time={item.time} />}
    {missing.includes('location') && <Callout tone="warning" title="위치를 정해야 지도에 반영됩니다">
      {editing ? '위치를 눌러 지도에 찍으세요.' : '수정에서 지도에 찍으세요.'}</Callout>}
    {missing.includes('radius_m') && <Callout tone="warning" title="수색 범위 반경을 정해야 반영됩니다">
      {editing ? '반경을 고르세요.' : '수정에서 반경을 고르세요.'}</Callout>}
    {needsAbm && !missing.length && <Callout title="ABM 결과의 시점에 반영합니다">{abmNote}</Callout>}
    <p className="report-panel__note">승인하면 지금 보고 있는 시점의 확률에만 반영합니다.</p>
    <div className="report-panel__review">
      <TextField label="검토자" maxLength={80} value={reviewer} onChange={event => onReviewer(event.target.value)} />
      <TextField label="승인 근거" maxLength={1000} value={reason} onChange={event => setReason(event.target.value)} />
    </div>
    {editing ? <div className="report-panel__decisions is-edit">
      <Button disabled={busy} onClick={() => { setEditing(false); setEdit(item.event) }}>취소</Button>
      <Button variant="primary" disabled={blocked || !reason.trim() || missing.length > 0 || needsAbm} onClick={() => send('수정')}>수정해서 승인</Button>
    </div> : <div className="report-panel__decisions">
      <Button disabled={blocked} onClick={() => send('거절')}>거절</Button>
      <Button disabled={blocked} onClick={() => send('기록만')}>기록만</Button>
      <Button disabled={blocked || !reason.trim() || missing.length > 0 || needsAbm || item.event.status === '기록만'} onClick={() => send('승인')}>승인</Button>
      <Button variant="primary" disabled={busy} onClick={() => setEditing(true)}>수정</Button>
    </div>}
  </article>
}

function DoneCard({ item, record, activeRunKey, activeStep, showAdjusted, reapplied, reviewer, busy, onReviewer, onReapprove, onFocus }: {
  item: RadioItem; record?: SearchRecord; activeRunKey: string; activeStep?: number; showAdjusted: boolean
  reapplied: boolean; reviewer: string; busy: boolean; onReviewer: (value: string) => void
  onReapprove: (item: RadioItem, input: ReviewInput) => void
  onFocus: (record: SearchRecord) => void
}) {
  const [rechecking, setRechecking] = useState(false)
  const [reason, setReason] = useState('')
  const canReapprove = record?.kind === 'searched' && record.runKey !== activeRunKey && Boolean(activeRunKey) && !reapplied
  const application = record?.kind === 'searched'
    ? !activeRunKey ? '현재 확인할 수 있는 ABM 결과 없음'
      : record.runKey !== activeRunKey ? (reapplied ? '현재 실행에서 다시 승인됨' : '이전 실행에 반영 · 현재 실행에 미반영')
      : record.stepSeconds !== activeStep ? '현재 실행의 다른 시점에 반영'
      : showAdjusted ? '현재 시점에 반영' : '현재 시점에 반영 · 지도에서 보정 표시 꺼짐'
    : ''
  const review = item.review!
  const status = radioStatus(item)
  return <article className="report-panel__card" aria-label={`${radioTitle(item)} ${status}`}>
    <CardHead item={item} status={status} />
    <Detail item={item} event={item.event} time={item.time} />
    <dl className="report-panel__facts is-review">
      <div><dt>검토</dt><dd>{review.reviewer}, {clockOf(review.at)} {review.decision === '수정' ? '수정 후 승인' : review.decision}</dd></div>
      {review.reason && <div><dt>승인 근거</dt><dd>{review.reason}</dd></div>}
      <div><dt>{application ? '승인 당시 반영' : '반영'}</dt><dd>{review.effect}</dd></div>
      {application && <div><dt>현재 지도</dt><dd>{application}</dd></div>}
    </dl>
    {canReapprove && (rechecking ? <>
      <div className="report-panel__review">
        <TextField label="검토자" maxLength={80} value={reviewer} onChange={event => onReviewer(event.target.value)} />
        <TextField label="재승인 근거" maxLength={1000} value={reason} onChange={event => setReason(event.target.value)} />
      </div>
      <div className="report-panel__decisions">
        <Button disabled={busy} onClick={() => setRechecking(false)}>취소</Button>
        <Button variant="primary" disabled={busy || !reviewer.trim() || !reason.trim()}
          onClick={() => onReapprove(item, { reviewer, reason })}>현재 시점에 승인</Button>
      </div>
    </> : <Button size="sm" disabled={busy} onClick={() => setRechecking(true)}>현재 실행에서 다시 검토</Button>)}
    {record ? <Button size="sm" variant="ghost" icon={Crosshair} onClick={() => onFocus(record)}>지도에서 보기</Button>
      : <p className="report-panel__checked"><Check size={14} strokeWidth={1.5} aria-hidden />기록 확인됨</p>}
  </article>
}

type Filter = 'all' | RadioStatus
const filters: { value: Filter; label: string }[] = [{ value: 'all', label: '전체 상태' }, { value: '승인', label: '승인' },
  { value: '수정 후 승인', label: '수정 후 승인' }, { value: '거절', label: '거절' }, { value: '기록만', label: '기록만' }]

/** ④ 현장 보고 패널 본문. 탭과 아래 버튼은 PanelShell이 그린다 */
export function ReportPanel({ view, draft, items, records, reviewer, busy, transcribing, message, error, abmNote, activeRunKey, activeStep, showAdjusted, picked, selectedId,
  onDraft, onSubmit, onPickDraft, onAudio, onRetranscribe, onReviewer, onReview, onReapprove, onPickItem, onSelect, onFocus }: {
  view: ReportView
  draft: RadioDraft
  items: readonly RadioItem[]
  records: readonly SearchRecord[]
  reviewer: string
  busy: boolean
  transcribing: boolean
  message: string
  error: string
  /** 수색 완료·흔적 발견을 지금 반영할 수 없는 이유. 빈 문자열이면 반영할 수 있다 */
  abmNote: string
  activeRunKey: string
  activeStep?: number
  showAdjusted: boolean
  picked: { id: string; point: MapPoint } | null
  selectedId: string
  onDraft: (draft: RadioDraft) => void
  onSubmit: () => void
  onPickDraft: () => void
  onAudio: (audio: Blob) => void
  onRetranscribe?: () => void
  onReviewer: (value: string) => void
  onReview: (item: RadioItem, decision: RadioDecision, input: ReviewInput) => void
  onReapprove: (item: RadioItem, input: ReviewInput) => void
  onPickItem: (id: string) => void
  onSelect: (id: string) => void
  onFocus: (record: SearchRecord) => void
}) {
  const [filter, setFilter] = useState<Filter>('all')
  const pending = items.filter(isPending)
  const done = items.filter(item => !isPending(item) && (filter === 'all' || radioStatus(item) === filter))
  const open = done.find(item => item.id === selectedId || item.review?.recordId === selectedId) ?? done[0]
  return <div className="report-panel">
    {error && <Callout tone="danger" title="보고를 처리하지 못했습니다" role="alert">{error}</Callout>}
    {message && <Callout title={message} role="status" />}
    {view === 'entry' ? <ReportEntry draft={draft} busy={busy} transcribing={transcribing} onDraft={onDraft} onSubmit={onSubmit}
      onPick={onPickDraft} onAudio={onAudio} onRetranscribe={onRetranscribe} /> : <>
      {pending.length > 0 && <section className="report-panel__group" aria-labelledby="report-pending-title">
        <h3 id="report-pending-title" className="report-panel__heading">승인 대기 <span>{pending.length}</span></h3>
        {pending.map(item => <PendingCard key={item.id} item={item}
          reviewer={reviewer} abmNote={abmNote} busy={busy} picked={picked?.id === item.id ? picked.point : undefined}
          onReviewer={onReviewer} onReview={(decision, input) => onReview(item, decision, input)} onPick={() => onPickItem(item.id)} />)}
      </section>}
      <section className="report-panel__group" aria-labelledby="report-records-title">
        <div className="report-panel__list-header">
          <h3 id="report-records-title" className="report-panel__heading">기록 <span>{items.length - pending.length}</span></h3>
          <Select aria-label="상태로 거르기" value={filter} onChange={setFilter} options={filters} className="report-panel__filter" />
        </div>
        {open && <DoneCard key={open.id} item={open} record={records.find(record => record.id === open.review?.recordId)}
          activeRunKey={activeRunKey} activeStep={activeStep} showAdjusted={showAdjusted}
          reapplied={records.some(record => record.kind === 'searched' && record.runKey === activeRunKey && record.eventId === open.event.event_id)}
          reviewer={reviewer} busy={busy} onReviewer={onReviewer} onReapprove={onReapprove} onFocus={onFocus} />}
        {done.length > 1 && <ul className="report-panel__list">
          {done.filter(item => item !== open).map(item => {
            const status = radioStatus(item)
            return <li key={item.id}><button type="button" onClick={() => onSelect(item.id)}>
              <span className={`report-panel__dot is-${statusTone[status]}`} aria-hidden />
              <span className="report-panel__item-main">
                <strong>{radioTitle(item)}</strong>
                <small>{item.reporter || '무전'} {clockOf(item.time)}, {item.review?.decision === '거절' || item.review?.decision === '기록만'
                  ? item.review.reason || item.review.reviewer : item.review?.reviewer}</small>
              </span>
              <span className="report-panel__status">{status}</span>
            </button></li>
          })}
        </ul>}
        {!done.length && <p className="report-panel__note">{items.length - pending.length ? '이 상태의 기록이 없습니다.'
          : '처리한 보고가 없습니다. 보고 작성에서 무전을 올리면 여기서 승인합니다.'}</p>}
      </section>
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
