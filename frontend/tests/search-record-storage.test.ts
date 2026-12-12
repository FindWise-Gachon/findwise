import 'fake-indexeddb/auto'
import { IDBIndex, IDBObjectStore } from 'fake-indexeddb'
import test from 'node:test'
import assert from 'node:assert/strict'
import { appendSearchRecord, loadSearchRecords } from '../src/map/searchRecordStorage.ts'
import { latestSearchRecord, readSearchRecords, reportDuplicateKey, type NewSearchRecord } from '../src/map/searchRecord.ts'
import { cellCenter, toLngLat, type GridSpec } from '../src/map/grid.ts'

const grid: GridSpec = { id: 'test', crs: 'EPSG:32611', projection: '+proj=utm +zone=11 +datum=WGS84 +units=m +no_defs',
  origin: [500000, 300], cellSizeM: 10, rows: 30, columns: 30 }
const runKey = 'a'.repeat(64)
function report(caseKey: string, id = 'first'): NewSearchRecord {
  const searchedAtUtc = '2026-12-01T00:00:00.000Z'
  return { version: 1, kind: 'searched', id: `${caseKey}:${id}`, caseKey, runKey, stepSeconds: 1800,
    searchedAtUtc, approvedAtUtc: '2026-12-01T01:00:00.000Z', rawText: id, reviewer: '검토자', reason: '현장 확인',
    duplicateKey: reportDuplicateKey(searchedAtUtc, id), point: toLngLat(grid, cellCenter(grid, 15, 15)),
    radius: 100, changed: true, cells: [[0, 0.4], [1, 0.6]] }
}

test('an aborted IndexedDB write saves neither approval nor map snapshot and can be retried', async () => {
  const record = report('abort')
  const add = IDBObjectStore.prototype.add
  try {
    IDBObjectStore.prototype.add = function (...args: Parameters<typeof add>) {
      const request = add.apply(this, args)
      this.transaction.abort()
      return request
    }
    await assert.rejects(appendSearchRecord(record, undefined, grid), /저장/)
  } finally {
    IDBObjectStore.prototype.add = add
  }
  assert.deepEqual(await loadSearchRecords('abort', grid), [])
  const saved = await appendSearchRecord(record, undefined, grid)
  assert.equal(latestSearchRecord(saved, runKey, 1800)?.sequence, 1)
})

test('concurrent duplicate approvals commit exactly once', async () => {
  const first = report('duplicate')
  const results = await Promise.allSettled([
    appendSearchRecord(first, undefined, grid),
    appendSearchRecord({ ...first, id: 'duplicate:retry' }, undefined, grid),
  ])
  assert.equal(results.filter(result => result.status === 'fulfilled').length, 1)
  const rejected = results.find(result => result.status === 'rejected')
  assert.ok(rejected?.status === 'rejected' && /이미 승인/.test(rejected.reason.message))
  const loaded = await loadSearchRecords('duplicate', grid)
  assert.equal(loaded.length, 1)
  assert.equal(latestSearchRecord(loaded, runKey, 1800)?.sequence, 1)
})

test('a stale approval cannot overwrite a newer map; reloading allows a safe retry', async () => {
  const first = report('stale')
  const second = { ...report('stale', 'second'), cells: [[0, 0.3], [1, 0.7]] as [number, number][] }
  await appendSearchRecord(first, undefined, grid)
  await assert.rejects(appendSearchRecord(second, undefined, grid), /다른 창/)
  assert.equal((await loadSearchRecords('stale', grid)).length, 1)
  await appendSearchRecord(second, first.id, grid)
  const restored = await loadSearchRecords('stale', grid)
  assert.deepEqual(latestSearchRecord(restored, runKey, 1800)?.cells, second.cells)
  assert.equal(latestSearchRecord(restored, runKey, 1800)?.sequence, 2)
  assert.deepEqual(await loadSearchRecords('unrelated-case', grid), [])
})

test('recovery refuses duplicate or incomplete approval chains, including legacy records', () => {
  const first = { ...report('chain'), sequence: 1 }
  const second = { ...report('chain', 'second'), sequence: 2 }
  const decode = (records: unknown[]) => readSearchRecords(records, grid, 'chain')
  assert.equal(decode([first, second]).length, 2)
  assert.equal(decode([{ ...first, kind: undefined }]).length, 1)
  for (const records of [
    [second],
    [first, { ...second, sequence: 1 }],
    [first, { ...second, sequence: 3 }],
    [first, { ...second, id: first.id }],
    [first, { ...first, id: 'duplicate' }],
    [first, { ...second, cells: [[2, 0.4], [3, 0.6]] }],
  ]) assert.throws(() => decode(records))
})

test('a read transaction must complete before restored records become available', async () => {
  await appendSearchRecord(report('read-abort'), undefined, grid)
  const getAll = IDBIndex.prototype.getAll
  try {
    IDBIndex.prototype.getAll = function (...args: Parameters<typeof getAll>) {
      const request = getAll.apply(this, args)
      request.addEventListener('success', () => this.objectStore.transaction.abort())
      return request
    }
    await assert.rejects(loadSearchRecords('read-abort', grid))
  } finally {
    IDBIndex.prototype.getAll = getAll
  }
  assert.equal((await loadSearchRecords('read-abort', grid)).length, 1)
})

test('an approved radio event can be reviewed for a new run only once', async () => {
  const first = { ...report('reapproval'), eventId: 'r-123' }
  first.duplicateKey = reportDuplicateKey(first.searchedAtUtc, first.rawText, first.eventId)
  await appendSearchRecord(first, undefined, grid)
  const nextRun = 'b'.repeat(64)
  const later = { ...first, id: 'reapproval:later', runKey: nextRun,
    duplicateKey: reportDuplicateKey(first.searchedAtUtc, first.rawText, first.eventId, nextRun) }
  await appendSearchRecord(later, undefined, grid)
  await assert.rejects(appendSearchRecord({ ...later, id: 'reapproval:retry', stepSeconds: 3600 }, undefined, grid), /이미 승인/)
  await assert.rejects(appendSearchRecord({ ...first, id: 'reapproval:legacy-retry',
    duplicateKey: reportDuplicateKey(first.searchedAtUtc, first.rawText, first.eventId, runKey) }, undefined, grid), /이미 승인/)
  assert.equal((await loadSearchRecords('reapproval', grid)).length, 2)
})
