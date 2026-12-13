import { useState } from 'react'
import { Clock, MapPin } from 'lucide-react'
import { Checkbox } from '../Checkbox'
import { Segmented } from '../Segmented'
import { Select } from '../Select'
import { Switch } from '../Switch'
import { TextField } from '../TextField'

const behaviors = [
  { value: 'RW', label: '무작위 보행 (RW)' }, { value: 'RT', label: '경로 따라가기 (RT)' }, { value: 'DT', label: '방향 유지 (DT)' },
  { value: 'SP', label: '제자리에 머무르기 (SP)' }, { value: 'VE', label: '높은 곳으로 이동 (VE)' }, { value: 'BT', label: '되돌아가기 (BT)' },
]
const trails = Array.from({ length: 14 }, (_, index) => ({ value: String(index), label: `등산로 ${index + 1}구간`, disabled: index === 3 }))
const reasons = ['다리 확인', '낙석', '침수', '현장 확인', '직접 입력'].map(name => ({ value: name, label: name }))
const baseMaps = [{ value: 'base', label: '기본' }, { value: 'satellite', label: '위성' }] as const
const reportKinds = [
  { value: 'searched', label: '수색 완료' }, { value: 'trace', label: '흔적 발견' },
  { value: 'blocked', label: '진입 불가' }, { value: 'hazard', label: '위험 요소' },
] as const

export function InputsPreview() {
  const [position, setPosition] = useState('37.6584, 126.9779')
  const [behavior, setBehavior] = useState('RT')
  const [trail, setTrail] = useState('0')
  const [reason, setReason] = useState('')
  const [contour, setContour] = useState(true)
  const [heatmap, setHeatmap] = useState(true)
  const [base, setBase] = useState<typeof baseMaps[number]['value']>('base')
  const [kind, setKind] = useState<typeof reportKinds[number]['value']>('searched')
  return <>
    <section className="preview-section">
      <h2>Text field</h2>
      <p>라벨 + 입력 + 도움말. 기본, 앞 아이콘, 오류, 비활성 순서입니다. Tab으로 초점 상태를 확인합니다.</p>
      <div className="preview-row preview-row--top">
        <TextField className="preview-cell" label="마지막 확인 위치" helper="지도를 누르거나 좌표를 입력하세요"
          value={position} onChange={event => setPosition(event.target.value)} />
        <TextField className="preview-cell" label="확인 시각" icon={Clock} placeholder="14:30" />
        <TextField className="preview-cell" label="마지막 확인 위치" icon={MapPin} error="분석 범위 밖입니다. 범위 안의 좌표를 입력하세요"
          defaultValue="38.2000, 127.5000" />
        <TextField className="preview-cell" label="마지막 확인 위치" helper="지도를 누르거나 좌표를 입력하세요"
          defaultValue="37.6584, 126.9779" disabled />
      </div>
    </section>

    <section className="preview-section">
      <h2>Select</h2>
      <p>직접 그린 목록입니다. 눌러서 펼치거나, Tab으로 초점을 옮긴 뒤 ↑↓·Enter·Esc·글자 입력으로 조작합니다. 기본, 라벨 있음, 긴 목록, 고른 값 없음, 비활성 순서입니다.</p>
      <div className="preview-row preview-row--top">
        <Select className="preview-cell" aria-label="이동 방식" options={behaviors} value={behavior} onChange={setBehavior} />
        <Select className="preview-cell" label="이동 방식" options={behaviors} value={behavior} onChange={setBehavior} />
        <Select className="preview-cell" label="지형 목록" options={trails} value={trail} onChange={setTrail} />
        <Select className="preview-cell" label="변경 이유" options={reasons} value={reason} onChange={setReason} placeholder="이유를 고르세요" />
        <Select className="preview-cell" label="이동 방식" options={behaviors} value="RW" onChange={() => undefined} disabled />
      </div>
    </section>

    <section className="preview-section">
      <h2>Checkbox</h2>
      <p>꺼짐, 켜짐, 일부 켜짐. 아랫줄은 비활성입니다.</p>
      <div className="preview-row">
        <Checkbox checked={!contour} onChange={() => setContour(!contour)}>등산로</Checkbox>
        <Checkbox checked={contour} onChange={() => setContour(!contour)}>등고선</Checkbox>
        <Checkbox mixed checked={false} onChange={() => undefined}>레이어 전체</Checkbox>
      </div>
      <div className="preview-row">
        <Checkbox disabled>등산로</Checkbox>
        <Checkbox defaultChecked disabled>등고선</Checkbox>
        <Checkbox mixed disabled>레이어 전체</Checkbox>
      </div>
    </section>

    <section className="preview-section">
      <h2>Switch</h2>
      <p>켜는 순간 바로 반영되는 설정 하나. 마지막은 비활성입니다.</p>
      <div className="preview-row">
        <Switch checked={!heatmap} onChange={() => setHeatmap(!heatmap)}>지도 마커 표시</Switch>
        <Switch checked={heatmap} onChange={() => setHeatmap(!heatmap)}>히트맵 표시</Switch>
        <Switch defaultChecked disabled>히트맵 표시</Switch>
      </div>
    </section>

    <section className="preview-section">
      <h2>Segmented control</h2>
      <p>2–4개 중 하나. 방향키로 옮길 수 있습니다. 마지막은 비활성입니다.</p>
      <div className="preview-row">
        <Segmented label="배경 지도" options={baseMaps} value={base} onChange={setBase} />
        <Segmented label="보고 유형" options={reportKinds} value={kind} onChange={setKind} />
        <Segmented label="배경 지도" options={baseMaps} value="base" onChange={() => undefined} disabled />
      </div>
    </section>
  </>
}
