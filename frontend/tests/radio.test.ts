import test from 'node:test'
import assert from 'node:assert/strict'
import { missingFields, radioEdits, radioStatus, readExtract, readRadioItems, type RadioEvent, type RadioItem } from '../src/map/radio.ts'
import { reportDuplicateKey } from '../src/map/searchRecord.ts'

const event: RadioEvent = { event_id: 'r1-0', type: '수색 완료', location: { kind: '지명', value: '동쪽 계곡' }, confidence: '보통', note: '', status: '승인 대기' }
const received = { reporter: '2조', time: '2026-12-11T06:40:00.000Z', rawText: '동쪽 계곡 수색 마쳤습니다.', receivedAt: '2026-12-11T06:41:00.000Z' }

test('requires location and radius the same way the radio server does', () => {
  assert.deepEqual(missingFields(event), ['location'])
  assert.deepEqual(missingFields({ ...event, location: { x: 1, y: 2 } }), ['radius_m'])
  assert.deepEqual(missingFields({ ...event, location: { x: 1, y: 2, radius_m: 300 } }), [])
  assert.deepEqual(missingFields({ ...event, type: '흔적 발견', location: { x: 1, y: 2 } }), [])
  assert.deepEqual(missingFields({ ...event, type: '진입 불가' }), [])
})

test('sends only changed fields as review edits', () => {
  assert.deepEqual(radioEdits(event, event), {})
  const edited = radioEdits(event, { ...event, confidence: '꼼꼼히', location: { ...event.location, x: 10, y: 20, radius_m: 300 } })
  assert.deepEqual(edited, { confidence: '꼼꼼히', location: { x: 10, y: 20, radius_m: 300 } })
})

test('turns an extract response into pending reports and rejects malformed events', () => {
  const { items, warnings } = readExtract({ report: { report_id: 'r1', events: [event] }, warnings: ['지명 사전 없음'] }, received)
  assert.equal(items.length, 1)
  assert.equal(items[0].id, 'r1-0')
  assert.deepEqual(items[0].missing, ['location'])
  assert.equal(radioStatus(items[0]), '승인 대기')
  assert.deepEqual(warnings, ['지명 사전 없음'])
  assert.throws(() => readExtract({ report: { report_id: 'r1', events: [{ ...event, type: '모름' }] } }, received))
})

test('reads stored reports and shows the human decision as the status', () => {
  const item: RadioItem = { id: 'r1-0', reportId: 'r1', ...received, event: { ...event, status: '기록만' }, missing: [],
    review: { decision: '기록만', reviewer: '김 소방장', reason: '중복 보고', at: '2026-12-11T06:50:00.000Z', effect: '' } }
  const [read] = readRadioItems([item, { id: 3 }])
  assert.equal(radioStatus(read), '기록만')
  assert.equal(readRadioItems('nope').length, 0)
})

test('keeps one saved record per radio event even when events share the same message', () => {
  const at = '2026-12-11T06:40:00.000Z'
  assert.notEqual(reportDuplicateKey(at, '같은 무전', 'r1-0'), reportDuplicateKey(at, '같은 무전', 'r1-1'))
  assert.equal(reportDuplicateKey(at, '같은 무전'), JSON.stringify([at, '같은 무전']))
})
