import type { FormEvent, ReactNode } from 'react'
import { Button } from '../ui/Button'
import { Callout } from '../ui/Callout'
import { Checkbox } from '../ui/Checkbox'
import { Disclosure } from '../ui/Disclosure'
import { Segmented } from '../ui/Segmented'
import { Select } from '../ui/Select'
import { Switch } from '../ui/Switch'
import { analysisFormId, analysisRunState } from './analysisRun'
import './DistancePanel.css'
import { abmBehaviorLabels, isAbmBehavior, type AbmBehavior } from './abmBehavior'
import type { CaseInput } from './case'
import type { AnalysisStatus, terrainAvailability } from './analysisStatus'
import { AnalysisDataStatus } from './AnalysisDataStatus'

export function CoordinateEntry({ point, onSelect }: { point: [number, number] | null; onSelect: (point: [number, number]) => void }) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    onSelect([Number(data.get('longitude')), Number(data.get('latitude'))])
  }
  return <form key={point?.join(',')} className="distance-form" onSubmit={submit}>
    <label>위도<input name="latitude" type="number" step="any" min="-90" max="90" required defaultValue={point?.[1].toFixed(5)} /></label>
    <label>경도<input name="longitude" type="number" step="any" min="-180" max="180" required defaultValue={point?.[0].toFixed(5)} /></label>
    <button type="submit" className="secondary-action">지도에서 이 좌표 확인</button>
  </form>
}

export type PreviewModel = 'ring' | 'abm'
export type AbmOptions = { applyAccess: boolean; allowUnknown: boolean; behavior: AbmBehavior; slopeLimit: 35 | 45 | null }

export type AnalysisSettings = { model: PreviewModel; hours: 1 | 2; abm: AbmOptions }

/** ② 분석 › 조건 (Figma 157:6323, 157:6621). 실행 버튼은 PanelShell 아래 버튼이 analysisFormId 양식을 제출한다. */
export function DistancePanel({ input, hasPending, onCase, onRunModel, modelSettings, onModelSettings, liveAbm, analysisStatus, terrain, onRefreshData, running, tools }: {
  input: CaseInput
  hasPending: boolean
  /** 위치·시각이 없을 때 ① 사건으로 돌아가는 버튼 */
  onCase: () => void
  onRunModel?: (model: PreviewModel, hours: 1 | 2, options: AbmOptions) => void
  modelSettings: AnalysisSettings
  onModelSettings: (value: AnalysisSettings) => void
  liveAbm: boolean
  analysisStatus: AnalysisStatus
  terrain: ReturnType<typeof terrainAvailability>
  onRefreshData: () => void
  running: PreviewModel | null
  /** 결과 가져오기·다른 도구 묶음 안에 넣을 것 */
  tools: ReactNode
}) {
  const { model, hours, abm } = modelSettings
  const setAbm = (options: Partial<AbmOptions>) => onModelSettings({ ...modelSettings, abm: { ...abm, ...options } })
  const needsTerrain = abm.applyAccess || abm.behavior === 'rt'
  const { ready, blocked, canRun } = analysisRunState({ input, hasPending, running, settings: modelSettings, liveAbm, status: analysisStatus, terrain })
  const busy = Boolean(running)
  return <div className="analysis-setup">
    {!ready && <>
      <Callout title="마지막 확인 위치와 시각이 필요합니다">사건에서 위치와 시각을 정하면 여기서 모델을 골라 실행할 수 있습니다.</Callout>
      <Button size="sm" className="analysis-setup__start" onClick={onCase}>사건으로 가기</Button>
    </>}
    {onRunModel && <form id={analysisFormId} className="analysis-setup__form" onSubmit={event => { event.preventDefault(); if (canRun) onRunModel(model, hours, abm) }}>
      <fieldset disabled={busy || !ready}>
        <div className="analysis-setup__group">
          <div className="analysis-setup__field">
            <p className="analysis-setup__label">분석 모델</p>
            <Segmented label="분석 모델" value={model} onChange={value => onModelSettings({ ...modelSettings, model: value })}
              options={[{ value: 'ring', label: 'Ring' }, { value: 'abm', label: 'ABM', disabled: !liveAbm }]} />
            <p className="analysis-setup__note">{model === 'ring' ? 'Ring은 확인 위치에서의 거리로 확률 지도 한 장을 계산합니다.'
              : 'ABM은 시간에 따라 이동 경로를 계산합니다.'}{!liveAbm ? import.meta.env.DEV ? ' ABM은 기존 범위 지역에서 실행할 수 있습니다.' : ' 웹에서는 ABM을 실행하지 않고 저장된 결과(20km ABM 데모)를 불러옵니다.' : ''}</p>
          </div>
          {model === 'abm' && <>
            <div className="analysis-setup__field">
              <Select label="이동 방식" value={abm.behavior} onChange={behavior => { if (isAbmBehavior(behavior)) setAbm({ behavior }) }}
                options={Object.entries(abmBehaviorLabels).map(([code, label]) => ({ value: code, label: `${label} (${code.toUpperCase()})` }))} />
              {abm.behavior === 'rt' && <p className="analysis-setup__note">전방의 등산로·도로 등 선형 지형을 우선합니다. 전방에 경로가 없으면 무작위로 이동합니다.</p>}
              {abm.behavior === 'bt' && <p className="analysis-setup__note">처음 30분은 무작위로 이동해 경로를 만들고, 이후 그 경로를 되짚습니다.</p>}
            </div>
            <div className="analysis-setup__field">
              <p className="analysis-setup__label">계산 시간</p>
              <Segmented label="계산 시간" value={String(hours)} onChange={value => onModelSettings({ ...modelSettings, hours: value === '2' ? 2 : 1 })}
                options={[{ value: '1', label: '1시간' }, { value: '2', label: '2시간' }]} />
            </div>
          </>}
        </div>
        {model === 'abm' && <div className="analysis-setup__group analysis-setup__group--tight">
          <p className="analysis-setup__label">통행 조건</p>
          <Switch checked={abm.applyAccess} onChange={event => setAbm({ applyAccess: event.target.checked })}>지도 통행 조건 적용</Switch>
          {abm.applyAccess && <Checkbox checked={abm.allowUnknown} onChange={event => setAbm({ allowUnknown: event.target.checked })}>미확인 셀 이동 허용</Checkbox>}
          <Select label="경사 제한 (실험)" value={abm.slopeLimit === null ? 'none' : String(abm.slopeLimit)}
            onChange={value => setAbm({ slopeLimit: value === '35' ? 35 : value === '45' ? 45 : null })}
            options={[{ value: 'none', label: '제한 없음' }, { value: '35', label: '35° 넘으면 지나가지 않음' }, { value: '45', label: '45° 넘으면 지나가지 않음' }]} />
          {(abm.behavior === 've' || abm.slopeLimit !== null) && <p className="analysis-setup__note">현재 격자에 맞춘 분석용 고도 자료가 필요합니다.</p>}
          {needsTerrain && !terrain.connected && <Callout title={abm.behavior === 'rt' ? '선형 지형 자료가 필요합니다' : '통행 자료가 연결되지 않았습니다'}>
            {abm.behavior === 'rt' ? '지형 편집에서 등산로·도로 등 선형 지형 자료를 연결해 주세요.' : '지도 통행 자료를 연결하면 이 조건으로 계산할 수 있습니다.'}
          </Callout>}
          {needsTerrain && !terrain.connected && abm.behavior !== 'rt' &&
            <Button size="sm" className="analysis-setup__start" onClick={() => setAbm({ applyAccess: false })}>통행 조건 적용 해제</Button>}
        </div>}
      </fieldset>
      {blocked && <Callout tone="warning" title="이 조건으로는 실행할 수 없습니다" role="status">{blocked}</Callout>}
    </form>}
    {onRunModel && import.meta.env.DEV && <AnalysisDataStatus status={analysisStatus} terrain={terrain} onRefresh={onRefreshData} />}
    <Disclosure label="결과 가져오기·다른 도구">{tools}</Disclosure>
  </div>
}
