import { useEffect, useMemo } from 'react'
import { Marker, type GeoJSONSource, type Map, type MapMouseEvent } from 'maplibre-gl'
import type { FeatureCollection, Point, Polygon } from 'geojson'
import { areaName, candidateArea, candidateExtent, candidateMass, candidateSize, orderCandidates, type AreaProbability, type CandidateArea, type CandidateOrder } from './candidateArea'
import type { ReportEffect } from './reportEffect'
import { cellCenter, projectedRectangle, projectedToCell, toLngLat, toProjected, type Cell, type GridSpec } from './grid'
import { Crosshair, Scan, Trash2, X } from 'lucide-react'
import { Button } from '../ui/Button'
import { Callout } from '../ui/Callout'
import { Checkbox } from '../ui/Checkbox'
import { Disclosure } from '../ui/Disclosure'
import { IconButton } from '../ui/IconButton'
import { Select } from '../ui/Select'
import './CandidatePanel.css'

const areaFormat = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 2 })
const probabilityFormat = new Intl.NumberFormat('ko-KR', { style: 'percent', minimumFractionDigits: 1, maximumFractionDigits: 1 })
const numberFormat = new Intl.NumberFormat('ko-KR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const formatSize = (size: number) => size < 1_000_000 ? `${areaFormat.format(size)} m²` : `${areaFormat.format(size / 1_000_000)} km²`
const formatMass = (mass: number) => mass > 0 && mass < 0.001 ? '<0.1%' : probabilityFormat.format(mass)
/** 보고 반영 전후 차이. 0이면 null */
function difference(before: number, after: number) {
  const points = (after - before) * 100
  if (Math.abs(points) < 1e-8) return null
  const amount = Math.abs(points) < .1 ? '0.1%p 미만' : `${numberFormat.format(Math.abs(points))}%p`
  return { up: points > 0, amount }
}
export const candidateLimit = 10

export type CandidateSource = { label: string; explanation: string; probability: AreaProbability }

type Row = { area: CandidateArea; id: number; size: number; mass: number | null; before: number | null; after: number | null }

function useRows(grid: GridSpec, areas: readonly CandidateArea[], source: CandidateSource | null, effect: ReportEffect | undefined) {
  return useMemo<Row[]>(() => areas.map(area => ({
    area,
    id: area.id,
    size: candidateSize(grid, area),
    mass: source ? candidateMass(grid, area, source.probability) : null,
    before: effect ? candidateMass(grid, area, { kind: 'sparse', cells: effect.before }) : null,
    after: effect ? candidateMass(grid, area, { kind: 'sparse', cells: effect.report.cells }) : null,
  })), [areas, grid, source, effect])
}

const pickEffect = (effects: readonly ReportEffect[], effectId: string) => effects.find(item => item.report.id === effectId) ?? effects.at(-1)

/** ③ 수색 구역 패널 본문 (Figma 157:7881) */
export function CandidatePanel({ grid, areas, source, unavailable, visible, selected, order, effects, effectId, navigation, onStart, onToggle, onFocus, onOrder, onEffect, onAnalysis }: {
  grid: GridSpec
  areas: readonly CandidateArea[]
  source: CandidateSource | null
  unavailable: string
  visible: boolean
  selected: CandidateArea | undefined
  order: CandidateOrder
  effects: readonly ReportEffect[]
  effectId: string
  navigation?: { index: number; count: number; onStep: (step: number) => void }
  onEffect: (id: string) => void
  onAnalysis: () => void
  onStart: () => void
  onToggle: () => void
  onFocus: (area: CandidateArea) => void
  onOrder: (order: CandidateOrder) => void
}) {
  const effect = pickEffect(effects, effectId)
  const rows = useRows(grid, areas, source, effect)
  const visibleOrder = !source && order === 'mass' ? 'created' : order
  const ordered = orderCandidates(rows, visibleOrder)
  const top = Math.max(0, ...rows.map(row => row.mass ?? 0))
  const moved = effect ? rows.reduce<Row | null>((best, row) => row.before === null || row.after === null ? best
    : !best || Math.abs(row.after - row.before) > Math.abs((best.after ?? 0) - (best.before ?? 0)) ? row : best, null) : null
  const movedChange = moved && moved.before !== null && moved.after !== null ? difference(moved.before, moved.after) : null
  return <div className="area-panel">
    {!source && <Callout title="구역 확률을 볼 수 없습니다">{unavailable}</Callout>}
    {!source && <Button size="sm" onClick={onAnalysis}>분석 조건 열기</Button>}
    {effect && <Callout tone="success" title="보고를 반영했습니다">
      {moved && movedChange && moved.before !== null && moved.after !== null
        ? `${areaName(moved)} ${formatMass(moved.before)}에서 ${formatMass(moved.after)}로 ${movedChange.up ? '올라갔습니다' : '내려갔습니다'}.`
        : `${effect.report.sequence}번째 보고 · ${effect.report.rawText.trim().slice(0, 48)}`}
    </Callout>}
    <section className="area-panel__group" aria-labelledby="area-list-title">
      <div className="area-panel__header">
        <h3 id="area-list-title">구역 <span>{areas.length}</span></h3>
        <Button variant="ghost" size="sm" icon={Scan} disabled={areas.length >= candidateLimit} onClick={onStart}>구역 그리기</Button>
      </div>
      {effects.length > 0 && <p className="area-panel__note">승인 보고 {effects.length}건 반영 중</p>}
      {effects.length > 1 && effect && <Select aria-label="비교할 승인 보고" value={effect.report.id} onChange={onEffect}
        options={effects.map(({ report }) => ({ value: report.id, label: `${report.sequence}번째 · ${report.rawText.trim().slice(0, 30)}` }))} />}
      {areas.length >= candidateLimit && <p className="area-panel__note">구역은 {candidateLimit}개까지 그릴 수 있습니다.</p>}
    </section>
    {ordered.length ? <ol className="area-panel__list" aria-label="수색 구역 목록">
      {ordered.map(({ area, id, mass, before, after }, index) => {
        const change = before !== null && after !== null ? difference(before, after) : null
        return <li key={id}>
          <button type="button" aria-pressed={selected?.id === id} onClick={() => onFocus(area)}>
            <span className="area-panel__rank">{index + 1}</span>
            <span className="area-panel__main">
              <span className="area-panel__name">{areaName(area)}</span>
              <span className="area-panel__bar" aria-hidden><span style={{ width: `${mass && top ? Math.max(2, mass / top * 100) : 0}%` }} /></span>
            </span>
            <span className="area-panel__value">
              <strong>{mass === null ? '—' : formatMass(mass)}</strong>
              {change && <small>{change.up ? '▲' : '▼'} {change.amount}</small>}
            </span>
          </button>
        </li>
      })}
    </ol> : <p className="area-panel__empty">아직 구역이 없습니다. 구역 그리기를 누르고 지도에서 두 모서리를 찍으세요.</p>}
    {source && areas.length > 0 && <p className="area-panel__note">
      확률은 실종자가 그 구역에 있을 가능성입니다. {source.label} 기준입니다.
      {effect ? ' 수색 완료 보고는 확인 강도에 따라 탐지 확률을 다르게 반영합니다.' : ''}
    </p>}
    {navigation && <div className="area-panel__actions">
      <Button variant="ghost" size="sm" disabled={navigation.index === 0} onClick={() => navigation.onStep(navigation.index - 1)}>이전 시점</Button>
      <Button variant="ghost" size="sm" disabled={navigation.index + 1 >= navigation.count} onClick={() => navigation.onStep(navigation.index + 1)}>다음 시점</Button>
    </div>}
    {areas.length > 0 && <div className="area-panel__options">
      <Select label="정렬" value={visibleOrder} onChange={onOrder} options={[
        { value: 'mass', label: '확률 높은 순', disabled: !source }, { value: 'size', label: '면적 작은 순' }, { value: 'created', label: '그린 순' }]} />
      <Checkbox checked={visible} onChange={onToggle}>지도에 구역 표시</Checkbox>
      <Disclosure label="확률 읽는 법">
        <p>구역 확률은 구역에 포함된 셀의 모델 확률을 합한 값입니다. 비슷한 면적끼리 비교하세요. 구역이 겹치면 같은 셀이 각 구역에 포함될 수 있습니다.</p>
        {effect && <p>보고 반영 전후는 같은 시점에서 선택한 보고 한 건의 영향을 보여 줍니다. 다른 구역의 확률이 줄면 이 구역의 비율이 올라갈 수 있습니다.</p>}
      </Disclosure>
    </div>}
  </div>
}

/** 지도 오른쪽에 뜨는 구역 상세 (Figma 157:8158 Detail pane) */
export function AreaDetail({ grid, area, source, effects, effectId, onClose, onFocus, onDelete, onReport }: {
  grid: GridSpec
  area: CandidateArea
  source: CandidateSource | null
  effects: readonly ReportEffect[]
  effectId: string
  onClose: () => void
  onFocus: (area: CandidateArea) => void
  onDelete: (id: number) => void
  onReport: (id: string) => void
}) {
  const effect = pickEffect(effects, effectId)
  const [row] = useRows(grid, [area], source, effect)
  const change = row.before !== null && row.after !== null ? difference(row.before, row.after) : null
  return <aside className="area-detail" aria-label={`${areaName(area)} 상세`}>
    <header className="area-detail__header">
      <div>
        <p className="area-detail__eyebrow">수색 구역 {area.id}</p>
        <h2>{areaName(area)}</h2>
        <p className="area-detail__summary">면적 {formatSize(row.size)}{effects.length ? `, 보고 ${effects.length}건 반영` : ''}</p>
      </div>
      <IconButton icon={X} label="상세 닫기" size="sm" onClick={onClose} />
    </header>
    <div className="area-detail__actions">
      <IconButton icon={Crosshair} label="지도에서 보기" size="sm" onClick={() => onFocus(area)} />
      <IconButton icon={Trash2} label={`${areaName(area)} 삭제`} size="sm" onClick={() => onDelete(area.id)} />
    </div>
    <div className="area-detail__body">
      <div className="area-detail__hero">
        <p>실종자가 이 구역에 있을 가능성</p>
        <strong>{row.mass === null ? '—' : formatMass(row.mass)}</strong>
        {row.before !== null && row.after !== null && change && <span>{formatMass(row.before)} → {formatMass(row.after)}</span>}
      </div>
      <dl className="area-detail__rows">
        <div><dt>기준</dt><dd>{source ? source.label : '분석 결과 없음'}</dd></div>
        {change && <div><dt>변화</dt><dd>{change.amount} {change.up ? '올라감' : '내려감'}</dd></div>}
        <div><dt>면적</dt><dd>{formatSize(row.size)}</dd></div>
      </dl>
      {effect && <section className="area-detail__report">
        <h3>반영된 보고</h3>
        <button type="button" onClick={() => onReport(effect.report.id)}>
          <strong>{effect.report.sequence}번째 승인 보고</strong>
          <small>{effect.report.rawText.trim().slice(0, 60)}{effect.report.rawText.trim().length > 60 ? '…' : ''} · 승인 {effect.report.reviewer}</small>
        </button>
      </section>}
      {source && <p className="area-detail__note">{source.explanation}</p>}
    </div>
  </aside>
}

const cssColor = (name: string, fallback: string) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback
const labelPercent = (mass: number) => mass > 0 && mass < 0.01 ? '<1%' : `${Math.round(mass * 100)}%`

/** 지도 위 수색 구역 (Figma 160:8699). 이름표는 왼쪽 위 모서리 위에 "구역 N 32%"로 붙는다. 그리는 중에는 점선 사각형을 미리 보여 준다. */
export function CandidateLayer({ map, grid, areas, visible, corner, selectedId, probabilities }: {
  map: Map | null
  grid: GridSpec
  areas: readonly CandidateArea[]
  visible: boolean
  corner: Cell | null
  selectedId: number | undefined
  /** 구역 id → 확률. 없으면 이름만 */
  probabilities?: Readonly<Record<number, number | null>>
}) {
  useEffect(() => {
    if (!map) return
    const id = 'search-candidates'
    const labels: Marker[] = []
    let cursor: Cell | null = null
    const clearLabels = () => { for (const label of labels.splice(0)) label.remove() }
    const update = () => {
      if (!map.getLayer('analysis-boundary')) return
      const data: FeatureCollection<Polygon | Point> = { type: 'FeatureCollection', features: [] }
      clearLabels()
      if (visible) {
        for (const area of areas) {
          const bounds = candidateExtent(grid, area)
          const selected = area.id === selectedId
          const feature = projectedRectangle(grid, bounds)
          data.features.push({ ...feature, properties: { ...feature.properties, kind: 'area', selected } })
          const [west, , , north] = bounds
          const element = document.createElement('span')
          element.className = selected ? 'candidate-map-label selected' : 'candidate-map-label'
          const mass = probabilities?.[area.id]
          element.textContent = mass === null || mass === undefined ? areaName(area) : `${areaName(area)} ${labelPercent(mass)}`
          labels.push(new Marker({ element, anchor: 'bottom-left', offset: [0, -4] })
            .setLngLat(toLngLat(grid, [west, north])).addTo(map))
        }
      }
      if (corner) {
        if (cursor) {
          const draft = projectedRectangle(grid, candidateExtent(grid, candidateArea(0, corner, cursor)))
          data.features.push({ ...draft, properties: { ...draft.properties, kind: 'draft' } })
        }
        data.features.push({
          type: 'Feature', properties: { kind: 'corner' }, geometry: { type: 'Point', coordinates: toLngLat(grid, cellCenter(grid, corner.row, corner.column)) },
        })
      }
      const area = cssColor('--fw-object-area', '#5187c8')
      const accent = cssColor('--fw-accent-solid', '#3b6fb0')
      const source = map.getSource<GeoJSONSource>(id)
      if (source) source.setData(data)
      else if (data.features.length) {
        map.addSource(id, { type: 'geojson', data })
        map.addLayer({ id, source: id, type: 'fill', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': area,
          'fill-opacity': ['case', ['==', ['get', 'kind'], 'draft'], .12, ['==', ['get', 'selected'], true], .20, .10] } })
        map.addLayer({ id: id + '-outline', source: id, type: 'line', filter: ['all', ['==', ['geometry-type'], 'Polygon'], ['==', ['get', 'kind'], 'area']],
          paint: { 'line-color': ['case', ['==', ['get', 'selected'], true], accent, area],
            'line-width': ['case', ['==', ['get', 'selected'], true], 3, 2] } })
        map.addLayer({ id: id + '-draft', source: id, type: 'line', filter: ['==', ['get', 'kind'], 'draft'],
          paint: { 'line-color': area, 'line-width': 1.5, 'line-dasharray': [4, 3] } })
        map.addLayer({ id: id + '-corner', source: id, type: 'circle', filter: ['==', ['geometry-type'], 'Point'],
          paint: { 'circle-radius': 5, 'circle-color': '#ffffff', 'circle-stroke-color': area, 'circle-stroke-width': 2 } })
      }
    }
    const move = (event: MapMouseEvent) => {
      const next = projectedToCell(grid, ...toProjected(grid, [event.lngLat.lng, event.lngLat.lat]))
      if (!next || (cursor && cursor.row === next.row && cursor.column === next.column)) return
      cursor = next
      update()
    }
    update()
    map.on('style.load', update)
    if (corner) map.on('mousemove', move)
    return () => { map.off('style.load', update); map.off('mousemove', move); clearLabels() }
  }, [map, grid, areas, visible, corner, selectedId, probabilities])
  return null
}
