import { abmBehaviorLabels } from './abmBehavior.ts'
import { analysisBlockReason, type AnalysisStatus, type terrainAvailability } from './analysisStatus.ts'
import type { CaseInput } from './case.ts'
import type { AnalysisSettings, PreviewModel } from './DistancePanel.tsx'

export const analysisFormId = 'analysis-run-form'

/** ② 분석 › 조건에서 지금 실행할 수 있는지와 버튼 이름 */
export function analysisRunState({ input, hasPending, running, settings, liveAbm, status, terrain }: {
  input: CaseInput
  hasPending: boolean
  running: PreviewModel | null
  settings: AnalysisSettings
  liveAbm: boolean
  status: AnalysisStatus
  terrain: ReturnType<typeof terrainAvailability>
}) {
  const { model, abm } = settings
  const name = model === 'ring' ? 'Ring' : `ABM ${abmBehaviorLabels[abm.behavior]}`
  const blocked = analysisBlockReason(model, abm, status, terrain)
  const ready = Boolean(input.start && input.lastSeenUtc && !hasPending)
  const canRun = ready && !running && !blocked && (model !== 'abm' || liveAbm)
  return { ready, blocked, canRun, label: running ? `${name} 계산 중…` : `${name} 실행` }
}
