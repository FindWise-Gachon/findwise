import assert from 'node:assert/strict'
import test from 'node:test'
import { areaReports, readClueConnections, updateClueConnection } from '../src/map/evidenceRecords.ts'
import { candidateArea } from '../src/map/candidateArea.ts'
import { toLngLat, type GridSpec } from '../src/map/grid.ts'
import type { SearchRecord } from '../src/map/searchRecord.ts'

test('restores one connection per pair and edits it from either marker', () => {
  const link = { from: 'cctv', to: 'report', reason: '  같은 등산로  ', confirmed: false }
  const connections = readClueConnections([link, { ...link, from: 'report', to: 'cctv' },
    { ...link, to: 'cctv' }, { ...link, to: 'gps', reason: ' ' }])
  assert.deepEqual(connections, [{ ...link, reason: '같은 등산로' }])
  assert.deepEqual(updateClueConnection(connections, { from: 'report', to: 'cctv', reason: '시각 일치', confirmed: true }),
    [{ from: 'report', to: 'cctv', reason: '시각 일치', confirmed: true }])
})

test('labels applied reports even when outside the area and excludes unrelated reports', () => {
  const grid: GridSpec = { id: 'test', crs: 'EPSG:32611', projection: '+proj=utm +zone=11 +datum=WGS84 +units=m +no_defs',
    origin: [270000, 4180000], cellSizeM: 10, rows: 10, columns: 10 }
  const corner = { row: 1, column: 1, index: 11 }
  const area = candidateArea(1, corner, corner)
  const report = (id: string, point: [number, number]): SearchRecord => ({
    id, version: 1, caseKey: 'case', duplicateKey: id, rawText: id, searchedAtUtc: '2026-12-13T01:00:00.000Z',
    approvedAtUtc: '2026-12-13T01:05:00.000Z', reviewer: 'test', reason: 'test', kind: 'blocked',
    radius: 5, point: toLngLat(grid, point),
  })
  const overlapping = report('overlap', [270024, 4179985])
  const unrelated = report('unrelated', [270088, 4179910])
  const applied = report('applied', [270088, 4179910])
  assert.deepEqual(areaReports(grid, area, [overlapping, unrelated, applied], new Set([applied.id])),
    [{ report: overlapping, applied: false }, { report: applied, applied: true }])
})
