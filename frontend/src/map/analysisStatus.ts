import type { AbmBehavior } from './abmBehavior.ts'
import type { GridSpec } from './grid.ts'
import { exportTerrain, type TerrainDocument } from './terrainDocument.ts'

export type DemStatus =
  | { state: 'ready'; message: string; validCells: number; totalCells: number; sourceVersion: string }
  | { state: 'missing' | 'invalid'; message: string }
export type AnalysisStatus =
  | { state: 'loading' | 'error' | 'unavailable'; message: string }
  | { state: 'checked'; dem: DemStatus }

export function readAnalysisStatus(value: unknown, grid: GridSpec): AnalysisStatus {
  const data = value as { schema_version?: unknown; grid_id?: unknown; dem?: Record<string, unknown> } | null
  if (data?.schema_version !== 1 || data.grid_id !== grid.id || !data.dem ||
      typeof data.dem.message !== 'string' || !data.dem.message.trim()) throw new Error('분석 자료 상태를 확인하지 못했습니다.')
  const dem = data.dem
  const message = dem.message as string
  if (dem.state === 'missing' || dem.state === 'invalid') return { state: 'checked', dem: { state: dem.state, message } }
  if (dem.state !== 'ready' || !Number.isSafeInteger(dem.valid_cells) || !Number.isSafeInteger(dem.total_cells) ||
      (dem.valid_cells as number) < 1 || (dem.valid_cells as number) > (dem.total_cells as number) ||
      dem.total_cells !== grid.rows * grid.columns || typeof dem.source_version !== 'string' || !dem.source_version.trim()) {
    throw new Error('분석 자료의 격자와 유효 셀을 확인해 주세요.')
  }
  return { state: 'checked', dem: { state: 'ready', message, validCells: dem.valid_cells as number,
    totalCells: dem.total_cells as number, sourceVersion: dem.source_version } }
}

export function terrainAvailability(document: TerrainDocument | null) {
  if (!document) return { connected: false, hasLinear: false }
  // Match the features passed to build_access, including reviewed changes.
  return { connected: true, hasLinear: exportTerrain(document).features.some(feature =>
    ['trail', 'road', 'river', 'shoreline'].includes(feature.properties.kind)) }
}

export function analysisBlockReason(model: 'ring' | 'abm',
  options: { behavior: AbmBehavior; slopeLimit: 35 | 45 | null; applyAccess: boolean },
  status: AnalysisStatus, terrain: ReturnType<typeof terrainAvailability>): string {
  if (model === 'ring') return ''
  if (options.applyAccess && !terrain.connected) return '통행 자료가 연결되지 않았습니다. 자료를 연결하거나 통행 조건 적용을 해제해 주세요.'
  if (options.behavior === 'rt' && !terrain.hasLinear) return '경로 따라가기에 필요한 등산로·도로·하천 등의 자료가 없습니다.'
  if (options.behavior !== 've' && options.slopeLimit === null) return ''
  return status.state === 'checked' ? status.dem.state === 'ready' ? '' : status.dem.message : status.message
}
