import { toProjected, type GridSpec } from './grid.ts'
/**
 * 무전 보고: 다연님 서버(api/radio, api/transcribe)와 주고받는 형식과 화면 쪽 처리.
 * 서버는 아무것도 저장하지 않으므로 받은 보고와 처리 기록은 화면(브라우저 저장소)이 갖고 있는다.
 * 사람이 승인한 보고(승인, 수정 후 승인)만 지도와 확률에 반영한다.
 */
export const radioTypes = ['수색 완료', '흔적 발견', '진입 불가', '위험 요소'] as const
export type RadioType = typeof radioTypes[number]
export const radioConfidences = ['꼼꼼히', '보통', '대충'] as const
export type RadioConfidence = typeof radioConfidences[number]
export type RadioStatus = '승인 대기' | '승인' | '수정 후 승인' | '거절' | '기록만'
/** 화면에서 고르는 처리. 서버는 승인·수정·거절만 받고 기록만은 화면이 기록한다 */
export type RadioDecision = '승인' | '수정' | '거절' | '기록만'

export type RadioLocation = {
  kind?: string
  value?: string
  lat?: number
  lon?: number
  /** 분석 격자 투영 좌표 (m) */
  x?: number
  y?: number
  radius_m?: number
}

export type RadioEvent = {
  event_id: string
  type: RadioType
  location: RadioLocation
  confidence: RadioConfidence
  note: string
  status: RadioStatus
}

export type RadioReview = {
  decision: RadioDecision
  reviewer: string
  reason: string
  at: string
  /** 반영 결과 한 줄 (예: 구역 1 32.0% → 18.0%) */
  effect: string
  /** 지도 기록(searchRecord) id. 지도에서 보기에 쓴다 */
  recordId?: string
}

export type RadioItem = {
  id: string
  reportId: string
  reporter: string
  /** 현장 시각 (UTC ISO) */
  time: string
  receivedAt: string
  rawText: string
  event: RadioEvent
  /** 승인하려면 채워야 하는 항목 (location, radius_m) */
  missing: string[]
  sourceMarkerId?: string
  review?: RadioReview
}

/** 지도에서 찍은 점 → 서버 위치 형식 (분석 격자 투영 좌표를 함께 넣는다) */
export function pointLocation(grid: GridSpec, point: [number, number]): RadioLocation {
  const [x, y] = toProjected(grid, point)
  return { kind: '좌표', value: `${point[1].toFixed(5)}, ${point[0].toFixed(5)}`, lon: point[0], lat: point[1], x, y }
}

/** 지도에서 위치를 정해도 무전에 나온 지명(예: 동쪽 계곡)은 표시용으로 남긴다 */
export function placedLocation(grid: GridSpec, point: [number, number], previous: RadioLocation): RadioLocation {
  const located = pointLocation(grid, point)
  const named = previous.value?.trim() && previous.kind !== '좌표'
  return { ...located, ...(named ? { kind: previous.kind, value: previous.value } : {}), ...(previous.radius_m ? { radius_m: previous.radius_m } : {}) }
}

export const radioDetection = { 꼼꼼히: 80, 보통: 50, 대충: 30 } as const satisfies Record<RadioConfidence, number>
export const radioRadii = [50, 100, 200, 300, 500, 1000] as const
export const maxRadioRadius = 3000

/** 유형마다 반경의 뜻이 다르다 (다연님 요청 4) */
export function radiusLabel(type: RadioType) {
  return type === '수색 완료' ? '수색 범위' : type === '흔적 발견' ? '표시 반경 (확률에는 영향 없음)' : '반경'
}

export function locationResolved(location: RadioLocation) {
  return Number.isFinite(location.x) && Number.isFinite(location.y)
}

/** 서버 missing_fields와 같은 규칙: 수색 완료는 위치·반경, 흔적 발견은 위치가 있어야 지도에 반영된다 */
export function missingFields(event: Pick<RadioEvent, 'type' | 'location'>) {
  if (event.type !== '수색 완료' && event.type !== '흔적 발견') return []
  if (!locationResolved(event.location)) return ['location']
  if (event.type === '수색 완료' && !event.location.radius_m) return ['radius_m']
  return []
}

/** 확률을 바꾸는 유형. 승인하려면 현재 ABM 시점의 셀 값이 필요하다 */
export function changesProbability(type: RadioType) {
  return type === '수색 완료' || type === '흔적 발견'
}

export function radioTitle(item: RadioItem) {
  const place = item.event.location.value?.trim()
  return place && item.event.location.kind !== '좌표' ? `${place} ${item.event.type}` : item.event.type
}

export function radioStatus(item: RadioItem): RadioStatus {
  if (!item.review) return '승인 대기'
  return item.review.decision === '기록만' ? '기록만' : item.event.status
}

/** 처리할 차례인 보고. 위치·유형을 몰라 서버가 기록만으로 둔 보고도 사람이 처리하기 전까지는 대기로 본다 */
export const isPending = (item: RadioItem) => !item.review

const isNumber = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value)
const text = (value: unknown, limit: number) => typeof value === 'string' && value.length <= limit ? value : null

function readLocation(value: unknown): RadioLocation | null {
  if (!value || typeof value !== 'object') return null
  const raw = value as Record<string, unknown>
  const location: RadioLocation = {}
  for (const key of ['kind', 'value'] as const) {
    if (raw[key] === undefined) continue
    const read = text(raw[key], 200)
    if (read === null) return null
    location[key] = read
  }
  for (const key of ['lat', 'lon', 'x', 'y', 'radius_m'] as const) {
    if (raw[key] === undefined || raw[key] === null) continue
    if (!isNumber(raw[key])) return null
    location[key] = raw[key]
  }
  return location
}

export function readRadioEvent(value: unknown): RadioEvent | null {
  if (!value || typeof value !== 'object') return null
  const raw = value as Record<string, unknown>
  const id = text(raw.event_id, 64)
  const location = readLocation(raw.location ?? {})
  const confidence = raw.confidence ?? '보통'
  const status = raw.status ?? '승인 대기'
  if (!id || !radioTypes.includes(raw.type as RadioType) || !location ||
      !radioConfidences.includes(confidence as RadioConfidence) ||
      !['승인 대기', '승인', '수정 후 승인', '거절', '기록만'].includes(status as string)) return null
  return { event_id: id, type: raw.type as RadioType, location, confidence: confidence as RadioConfidence,
    note: text(raw.note, 4000) ?? '', status: status as RadioStatus }
}

/** 수정 카드에서 바꾼 값만 서버 edits 형식으로 만든다 (서버는 바뀐 값이 없으면 거절한다) */
export function radioEdits(before: RadioEvent, after: RadioEvent) {
  const edits: Record<string, unknown> = {}
  if (before.type !== after.type) edits.type = after.type
  if (before.confidence !== after.confidence) edits.confidence = after.confidence
  if (before.note !== after.note) edits.note = after.note
  const location: Record<string, unknown> = {}
  for (const key of ['kind', 'value', 'lat', 'lon', 'x', 'y', 'radius_m'] as const) {
    if (before.location[key] !== after.location[key]) location[key] = after.location[key] ?? null
  }
  if (Object.keys(location).length) edits.location = location
  return edits
}

export class RadioError extends Error {}

async function readJson(response: Response, fallback: string) {
  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    throw new RadioError(response.status === 404 ? '무전 서버를 찾지 못했습니다. 개발 서버를 다시 시작해 주세요.' : fallback)
  }
  const error = (payload as { error?: unknown } | null)?.error
  if (!response.ok || typeof error === 'string') throw new RadioError(typeof error === 'string' ? error : fallback)
  return payload as Record<string, unknown>
}

export type RadioRequest = (body: Record<string, unknown>) => Promise<Record<string, unknown>>

/** api/radio 호출. 배포 함수는 grid를 본문으로 받고, 개발 서버는 지역 격자를 쓴다 */
export function radioClient(endpoint: string, grid: unknown): RadioRequest {
  return async body => {
    const response = await fetch(endpoint, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...body, grid }),
    })
    return readJson(response, '무전 보고를 처리하지 못했습니다.')
  }
}

export async function transcribeAudio(endpoint: string, audio: Blob) {
  const response = await fetch(endpoint, { method: 'POST', headers: { 'Content-Type': audio.type || 'audio/webm' }, body: audio })
  const payload = await readJson(response, '녹음을 글자로 바꾸지 못했습니다.')
  if (typeof payload.text !== 'string') throw new RadioError('변환 결과를 확인해 주세요.')
  return { text: payload.text, warnings: Array.isArray(payload.warnings) ? payload.warnings.filter((item): item is string => typeof item === 'string') : [] }
}

/** extract 응답 → 승인 대기 보고 목록 */
export function readExtract(payload: Record<string, unknown>, received: { reporter: string; time: string; rawText: string; receivedAt: string }) {
  const report = payload.report as Record<string, unknown> | undefined
  const events = Array.isArray(report?.events) ? report.events : null
  const reportId = text(report?.report_id, 64)
  if (!events || !reportId) throw new RadioError('무전 해석 결과를 확인해 주세요.')
  const items = events.map(raw => {
    const event = readRadioEvent(raw)
    if (!event) throw new RadioError('무전 해석 결과를 확인해 주세요.')
    return { id: event.event_id, reportId, ...received, event, missing: missingFields(event) } satisfies RadioItem
  })
  const warnings = Array.isArray(payload.warnings) ? payload.warnings.filter((item): item is string => typeof item === 'string') : []
  return { items, warnings }
}

export function readRadioItems(value: unknown): RadioItem[] {
  if (!Array.isArray(value)) return []
  return value.flatMap(raw => {
    if (!raw || typeof raw !== 'object') return []
    const item = raw as RadioItem
    const event = readRadioEvent(item.event)
    if (!event || typeof item.id !== 'string' || typeof item.rawText !== 'string' || typeof item.time !== 'string' ||
        typeof item.reporter !== 'string' || typeof item.reportId !== 'string') return []
    return [{ ...item, event, missing: missingFields(event) }]
  })
}
