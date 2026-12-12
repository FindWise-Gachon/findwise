import { candidateExtent, type CandidateArea } from './candidateArea.ts'
import { toProjected, type GridSpec } from './grid.ts'
import type { SearchRecord } from './searchRecord.ts'

export type ClueConnection = {
  from: string
  to: string
  reason: string
  confirmed: boolean
}

const connectionLimit = 120
export const clueReasonLimit = 300

export function sameConnection(connection: ClueConnection, from: string, to: string) {
  return (connection.from === from && connection.to === to) || (connection.from === to && connection.to === from)
}

export function readClueConnections(value: unknown): ClueConnection[] {
  if (!Array.isArray(value)) return []
  const connections: ClueConnection[] = []
  for (const item of value) {
    if (!item || typeof item !== 'object') continue
    const { from, to, reason, confirmed } = item as ClueConnection
    if (typeof from !== 'string' || !from || typeof to !== 'string' || !to || from === to ||
        typeof reason !== 'string' || !reason.trim() || reason.length > clueReasonLimit ||
        typeof confirmed !== 'boolean' || connections.some(link => sameConnection(link, from, to))) continue
    connections.push({ from, to, reason: reason.trim(), confirmed })
    if (connections.length >= connectionLimit) break
  }
  return connections
}

export function updateClueConnection(connections: readonly ClueConnection[], connection: ClueConnection) {
  const existing = connections.findIndex(link => sameConnection(link, connection.from, connection.to))
  if (existing < 0) return connections.length < connectionLimit ? [...connections, connection] : null
  return connections.map((link, index) => index === existing ? connection : link)
}

export function areaReports(grid: GridSpec, area: CandidateArea, reports: readonly SearchRecord[],
  appliedIds: ReadonlySet<string>) {
  const [west, south, east, north] = candidateExtent(grid, area)
  return reports.flatMap(report => {
    if (appliedIds.has(report.id)) return [{ report, applied: true }]
    const [x, y] = toProjected(grid, report.point)
    const dx = Math.max(west - x, 0, x - east)
    const dy = Math.max(south - y, 0, y - north)
    return dx * dx + dy * dy <= report.radius ** 2 ? [{ report, applied: false }] : []
  })
}
