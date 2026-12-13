import { useState, type FormEvent } from 'react'
import { Clock, Crosshair, Info, MapPin, Plus } from 'lucide-react'
import { localDateTime, parseLastSeenTime, type CaseInput } from './case'
import { formatClockInput } from './clockInput'
import { markerLabels, orderedMarkers, type IncidentMarker } from './incident'
import { Button } from '../ui/Button'
import { Callout } from '../ui/Callout'
import { TextField } from '../ui/TextField'
import './CaseInfo.css'

const formatTime = new Intl.DateTimeFormat('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })

/** "37.6584, 126.9779" (위도, 경도) → [경도, 위도] */
function parseCoordinates(text: string): [number, number] | null {
  const parts = text.split(/[\s,]+/).filter(Boolean).map(Number)
  if (parts.length !== 2 || !parts.every(Number.isFinite)) return null
  const [lat, lng] = parts
  if (Math.abs(lat) > 90 || Math.abs(lng) > 180) return null
  return [lng, lat]
}

function LocationField({ point, pending, onCoordinates, onPick, onInfo }: {
  point: [number, number] | null
  pending: boolean
  onCoordinates: (point: [number, number]) => void
  onPick: () => void
  onInfo: () => void
}) {
  const shown = point ? `${point[1].toFixed(4)}, ${point[0].toFixed(4)}` : ''
  const [text, setText] = useState(shown)
  const [error, setError] = useState('')
  const [lastShown, setLastShown] = useState(shown)
  if (shown !== lastShown) { setLastShown(shown); setText(shown); setError('') }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (text.trim() === shown) return
    const next = parseCoordinates(text)
    if (next) { setError(''); onCoordinates(next) }
    else setError('위도, 경도 순서로 입력하세요. 예: 37.6584, 126.9779')
  }
  return <form className="case-info__group" onSubmit={submit}>
    <TextField label="마지막 확인 위치" icon={MapPin} inputMode="decimal" autoComplete="off" placeholder="위도, 경도"
      value={text} onChange={event => { setText(event.target.value); setError('') }}
      helper={pending ? '지도에서 고른 위치를 지점 정보에서 확정하세요' : '지도를 누르거나 좌표를 입력하세요'} error={error} />
    <div className="case-info__actions">
      <Button size="sm" variant="ghost" icon={Crosshair} onClick={onPick}>{point ? '지도에서 다시 고르기' : '지도에서 고르기'}</Button>
      {(point || pending) && <Button size="sm" variant="ghost" icon={Info} onClick={onInfo}>지점 정보</Button>}
      {text.trim() && text.trim() !== shown && <Button size="sm" type="submit">좌표 확인</Button>}
    </div>
  </form>
}

function TimeField({ utc, onConfirm }: { utc: string; onConfirm: (utc: string) => void }) {
  const [editing, setEditing] = useState(!utc)
  const local = localDateTime(utc)
  const [date, setDate] = useState(local.slice(0, 10))
  const [time, setTime] = useState(local.slice(11, 16))
  const [invalid, setInvalid] = useState(false)
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone
  function chooseDay(daysAgo: number) {
    const day = new Date()
    day.setDate(day.getDate() - daysAgo)
    setDate(localDateTime(day.toISOString()).slice(0, 10))
    setInvalid(false)
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = parseLastSeenTime(date, time)
    if (!value) { setInvalid(true); return }
    onConfirm(localDateTime(value).slice(0, 16) === local.slice(0, 16) ? utc : value)
    setEditing(false)
  }
  if (!editing) return <div className="case-info__group">
    <TextField label="확인 시각" icon={Clock} readOnly value={new Date(utc).toLocaleString('ko-KR', { year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })} />
    <div className="case-info__actions"><Button size="sm" variant="ghost" onClick={() => setEditing(true)}>시각 바꾸기</Button></div>
  </div>
  return <form className="case-info__group" onSubmit={submit}>
    <div className="case-info__time">
      <TextField label="확인 날짜" inputMode="numeric" autoComplete="off" placeholder="20261109" value={date}
        onChange={event => { setDate(event.target.value); setInvalid(false) }} />
      <TextField label="확인 시각" icon={Clock} inputMode="numeric" autoComplete="off" placeholder="14:30" maxLength={5} value={time}
        onChange={event => { setTime(formatClockInput(event.target.value, time)); setInvalid(false) }} />
    </div>
    <p className={invalid ? 'case-info__note case-info__note--error' : 'case-info__note'} role={invalid ? 'alert' : undefined}>
      {invalid ? '날짜와 시각을 확인해 주세요. 예: 2026-11-09, 14:30' : `24시간제 · 14:30 · ${zone}`}
    </p>
    <div className="case-info__actions">
      <Button size="sm" variant="ghost" onClick={() => chooseDay(0)}>오늘</Button>
      <Button size="sm" variant="ghost" onClick={() => chooseDay(1)}>어제</Button>
      <span className="case-info__spacer" />
      {utc && <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>취소</Button>}
      <Button size="sm" type="submit">시각 확정</Button>
    </div>
  </form>
}

/** ① 사건 › 확인 정보 (Figma 157:5837). 마지막 확인 위치·시각과 단서(사건 마커). 분석 단계로 넘어가는 버튼(분석으로)은 하단 고정. */
export function CaseInfo({ input, pendingLocation, markers, markersReady, message, error, onCoordinates, onPick, onInfo, onTime, onAddClue, onClue }: {
  input: CaseInput
  pendingLocation: boolean
  markers: readonly IncidentMarker[]
  markersReady: boolean
  /** 위치 고르기 안내·오류 */
  message: string
  error: string
  onCoordinates: (point: [number, number]) => void
  onPick: () => void
  onInfo: () => void
  onTime: (utc: string) => void
  onAddClue: () => void
  onClue: (marker: IncidentMarker) => void
}) {
  const clues = orderedMarkers(markers).reverse()
  return <div className="case-info">
    {error && <Callout tone="danger" title={error} role="alert" />}
    {message && <Callout tone="warning" title={message} role="status" />}
    <div className="case-info__section">
      <LocationField point={input.start} pending={pendingLocation} onCoordinates={onCoordinates} onPick={onPick} onInfo={onInfo} />
      <TimeField key={input.lastSeenUtc || 'empty'} utc={input.lastSeenUtc} onConfirm={utc => { if (utc !== input.lastSeenUtc) onTime(utc) }} />
    </div>
    <section className="case-info__clues" aria-labelledby="case-clues-title">
      <div className="case-info__list-header">
        <h3 id="case-clues-title">단서 <span>{clues.length}</span></h3>
        <Button size="sm" variant="ghost" icon={Plus} disabled={!markersReady} onClick={onAddClue}>단서 추가</Button>
      </div>
      {clues.length ? <ul className="case-info__list">
        {clues.map(marker => <li key={marker.id}>
          <button type="button" onClick={() => onClue(marker)}>
            <time dateTime={marker.atUtc}>{formatTime.format(new Date(marker.atUtc))}</time>
            <span><strong>{markerLabels[marker.kind]}</strong>{marker.note && <small>{marker.note}</small>}</span>
          </button>
        </li>)}
      </ul> : <p className="case-info__note">아직 단서가 없습니다. 제보나 발견물이 들어오면 지도에서 찍거나 여기서 추가하세요.</p>}
    </section>
  </div>
}
