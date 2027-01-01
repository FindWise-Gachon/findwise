import { useCallback, useEffect, useMemo, useReducer, useRef, useState, type CSSProperties } from 'react'
import type { Map as MapInstance, MapMouseEvent } from 'maplibre-gl'
import { Layers, History, Map as MapIcon, Satellite, ChevronDown, ChevronUp, Plus, Minus, LocateFixed, ArrowUpRight, Info, SlidersHorizontal, RotateCcw, Check, MapPin, Ruler, ClipboardCheck, Scan, Play, Pause, ChartArea, Route, Settings, Compass } from 'lucide-react'
import { exportTerrain } from './map/terrainDocument'
import { useTerrain } from './map/useTerrain'
import { analysisBlockReason, terrainAvailability } from './map/analysisStatus'
import { useAnalysisStatus } from './map/useAnalysisStatus'
import { AnalysisDataStatus } from './map/AnalysisDataStatus'
import { isClock } from './map/clockInput'
import { localDateTime, readCase, readSavedCases, readyCase, validLocation, type CaseInput } from './map/case'
import { TerrainPanel } from './map/TerrainPanel'
import { PointInfo } from './map/PointInfo'
import { DistancePanel, CoordinateEntry, type AbmOptions, type AnalysisSettings, type PreviewModel } from './map/DistancePanel'
import { distanceBands, distanceModelVersion, rankByDistance, type DistanceRun } from './map/distance'
import { MeasureLayer, MeasurePanel } from './map/MeasurePanel'
import { appendMeasurePoint, formatMeasure, measureMeters, type MapPoint, type Measurement } from './map/measure'
import { areaName, candidateArea, candidateExtent, candidateLimit, candidateMass, readCandidateAreas, type CandidateArea, type CandidateOrder } from './map/candidateArea'
import { AreaDetail, CandidateLayer, CandidatePanel, type CandidateSource } from './map/CandidatePanel'
import { AreaEvidence, ClueConnections, SituationBrief } from './map/SearchEvidence'
import { readClueConnections, sameConnection, updateClueConnection, type ClueConnection } from './map/evidenceRecords'
import { compareAbmRuns } from './map/compare'
import { ComparisonCaption, ComparisonControls } from './map/ComparisonControls'
import { MapView } from './map/MapView'
import { analysisGrid, defaults, readSettings, region } from './map/config'
import { regionCaseStorageKey, regions } from './map/regions'
import { boundary, gridManifest, gridMinZoom, projectedRectangle, projectedToCell, toLngLat, toProjected, type Cell } from './map/grid'
import { abmFrameMetrics, abmTimelineBounds, isAbmTimeline, demoTimeline, formatElapsed, frameAtOrAfter, readTimeline, type Timeline } from './map/timeline'
import { ProbabilityLegend } from './map/ProbabilityLegend'
import { inflateRingPayload, readRingResult, type RingResult } from './map/ring'
import { ReportArea, ReportPanel, reportFormId, type RadioDraft, type ReportView, type ReviewInput } from './map/ReportPanel'
import { changesProbability, missingFields, placedLocation, radioClient, radioEdits, readExtract, readRadioEvent, transcribeAudio, type RadioDecision, type RadioItem } from './map/radio'
import { radioGazetteer } from './map/radioGazetteer'
import { useRadioItems } from './map/useRadioItems'
import { reportEffects } from './map/reportEffect'
import { searchRecordAtPoint } from './map/reportMap'
import { latestSearchRecord, reportCells, reportDuplicateKey, searchCaseKey, searchRunKey, type NewSearchRecord, type SearchRecord, type SearchedRecord } from './map/searchRecord'
import { appendSearchRecord, useIncidentMarkers, useSearchRecords } from './map/searchRecordStorage'
import { IncidentMarkerLayer, IncidentPanel } from './map/IncidentPanel'
import type { GpsAdoption } from './map/gps'
import { unassignedMarkerKey, validMarkerPoint, type IncidentMarker, type MarkerDraft } from './map/incident'
import { mapStatusReducer } from './map/status'
import './App.css'
import { AppBar } from './shell/AppBar'
import { Rail } from './shell/Rail'
import { PanelShell } from './shell/PanelShell'
import { Tabs, TabPanel } from './ui/Tabs'
import { CaseInfo } from './map/CaseInfo'
import { AnalysisResult } from './map/AnalysisResult'
import { analysisFormId, analysisRunState } from './map/analysisRun'
import { Callout } from './ui/Callout'
import { Disclosure } from './ui/Disclosure'
import { ModeBanner } from './ui/ModeBanner'
import { RunList, runLimit, type AnalysisRun } from './map/RunList'
import { ModelEvaluation } from './map/ModelEvaluation'
import { Segmented } from './ui/Segmented'
import { Select } from './ui/Select'
import { IconButton } from './ui/IconButton'
import { Button } from './ui/Button'
import { Badge } from './ui/Badge'
import './shell/workspace.css'

const caseStorageKey = regionCaseStorageKey(region.id)
const pendingMarkerKey = region.id === 'yosemite-valley' ? unassignedMarkerKey : `${unassignedMarkerKey}:${region.id}`
/** 이벤트 처리기에서 쓰는 현재 시각 */
const nowIso = () => new Date().toISOString()
const nowMs = () => Date.now()
const emptyRadioDraft = (): RadioDraft => ({ type: '자동', text: '', reporter: '', radius: '', time: localDateTime(new Date().toISOString()).slice(0, 16), point: null })
// 웹(Vercel)에는 Ring 함수(api/ring.py)만 있다. ABM 실시간 실행은 로컬 개발 서버에서만 한다.
const liveAbm = import.meta.env.DEV && region.liveAbm
const modelEndpoint = (model: string) => `${import.meta.env.BASE_URL}api/${model}?region=${region.id}`
const gridDefinition = gridManifest(analysisGrid)
const [west, south, east, north] = gridDefinition.projected_extent
const formatKm = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 6 })
const areaSize = `${formatKm.format((east - west) / 1000)} × ${formatKm.format((north - south) / 1000)}km`
const cellSize = `${gridDefinition.cell_size_m}m`
const gridCenter = toLngLat(analysisGrid, [(west + east) / 2, (south + north) / 2])
const compareTerrainLayers = { trail: false, road: false, river: false, water: false, access: false }
const ignoreZoom = () => {}
const connectionLabels = {
  loading: '자료 연결 중',
  connected: '지도 연결됨',
  'data-error': '연결 확인 필요',
  'startup-error': '연결 확인 필요',
}
const panelTitles = { sources: '자료·설정', modules: '사건', results: '분석', measure: '거리 측정', candidate: '수색 구역', report: '현장 보고', history: '통행 수정 이력' } as const
/** 패널 머리의 작은 글자. 수색 흐름의 단계(사건·분석)는 단계 번호, 나머지는 레일 메뉴 이름. 다른 패널은 다시 만들 때 바꾼다. */
const panelEyebrows = { sources: '설정', modules: '단계 1/4', results: '단계 2/4', measure: '측정', candidate: '단계 3/4', report: '단계 4/4', history: '통행' } as const
const errorMessages = {
  'data-error': '일부 지도 자료를 불러오지 못했습니다. 연결을 확인하고 다시 시도해 주세요.',
  'startup-error': '지도를 시작하지 못했습니다. WebGL 지원과 브라우저 설정을 확인해 주세요.',
}

function downloadJson(name: string, value: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function readCaseStorage(): unknown {
  return JSON.parse(localStorage.getItem(caseStorageKey) ?? 'null')
}

function initialSavedCases(): CaseInput[] {
  try { return readSavedCases(readCaseStorage(), analysisGrid) }
  catch { return [] }
}

function caseLabel(input: CaseInput, index: number) {
  const time = input.lastSeenUtc && localDateTime(input.lastSeenUtc).slice(0, 16).replace('T', ' ')
  const location = input.start?.map(value => value.toFixed(4)).reverse().join(', ')
  return [`사건 ${index + 1}`, time, location].filter(Boolean).join(' · ')
}

function initialCase(): CaseInput {
  try {
    const input = readCase(readCaseStorage(), analysisGrid)
    const recordKey = input.recordKey || searchCaseKey(analysisGrid.id, input)
    return recordKey ? { ...input, recordKey } : input
  }
  catch { return { start: null, lastSeenUtc: '' } }
}

function loadAreas(key: string) {
  let raw: string | null = null
  try {
    raw = localStorage.getItem(key)
    const saved = JSON.parse(raw ?? 'null')
    const areas = readCandidateAreas(saved?.areas, analysisGrid)
    const sequence = Number.isSafeInteger(saved?.sequence) && saved.sequence >= 0 ? saved.sequence : 0
    return { key, raw, areas, sequence: Math.max(sequence, ...areas.map(area => area.id)), connections: readClueConnections(saved?.connections) }
  } catch {
    return { key, raw, areas: [], sequence: 0, connections: [] }
  }
}

type Panel = 'sources' | 'modules' | 'results' | 'measure' | 'candidate' | 'report' | 'history' | null
type MapInteraction = 'locate' | 'measure' | 'report-point' | 'marker-point' | 'candidate-area' | 'terrain-area' | null
function App() {
  const [settings, setSettings] = useState(readSettings)
  const terrain = useTerrain()
  const analysis = useAnalysisStatus()
  const terrainData = useMemo(() => terrainAvailability(terrain.document), [terrain.document])
  const refreshAnalysisData = () => {
    analysis.refresh()
    if (!terrain.document) terrain.retry()
  }
  const [caseInput, setCaseInput] = useState(initialCase)
  const [savedCases, setSavedCases] = useState(initialSavedCases)
  const [demoCase, setDemoCase] = useState(false)
  const [pendingLocation, setPendingLocation] = useState<[number, number] | null>(null)
  const [caseSaveError, setCaseSaveError] = useState('')
  const [resultCase, setResultCase] = useState('')
  const [distanceMessage, setDistanceMessage] = useState('')
  const [ring, setRing] = useState<RingResult | null>(null)
  const [modelSettings, setModelSettings] = useState<AnalysisSettings>({
    model: 'ring', hours: 1, abm: { applyAccess: true, allowUnknown: true, behavior: 'rw', slopeLimit: null },
  })
  const [previewRunning, setPreviewRunning] = useState<PreviewModel | null>(null)
  const [previewError, setPreviewError] = useState('')
  const previewRequest = useRef<AbortController | null>(null)
  const cancelPreview = useCallback(() => {
    previewRequest.current?.abort()
    previewRequest.current = null
    setPreviewRunning(null)
    setPreviewError('')
  }, [])
  const caseKey = JSON.stringify(caseInput)
  const reportCaseKey = searchCaseKey(analysisGrid.id, caseInput)
  const searchRecords = useSearchRecords(reportCaseKey, analysisGrid)
  const markerCaseKey = reportCaseKey || pendingMarkerKey
  const incident = useIncidentMarkers(markerCaseKey)
  const unassigned = useIncidentMarkers(reportCaseKey ? pendingMarkerKey : '')
  const [markerDraft, setMarkerDraft] = useState<(MarkerDraft & { caseKey: string }) | null>(null)
  const [selectedMarkerId, setSelectedMarkerId] = useState('')
  const [markersVisible, setMarkersVisible] = useState(true)
  const [markerPending, setMarkerPending] = useState(false)
  const [markerError, setMarkerError] = useState<{ caseKey: string; message: string } | null>(null)
  const markerRequest = useRef(false)
  const activeMarkerDraft = markerDraft?.caseKey === markerCaseKey ? markerDraft : null
  const selectedMarker = incident.markers.find(marker => marker.id === selectedMarkerId)
  const terrainLayers = useMemo(() => ({
    trail: settings.trail, road: settings.road, river: settings.river, water: settings.water, access: settings.access,
  }), [settings.trail, settings.road, settings.river, settings.water, settings.access])
  const updateCase = (next: CaseInput, requireSave = false, inDemo = demoCase) => {
    const recordKey = next.recordKey || (readyCase(next, analysisGrid) ? crypto.randomUUID() : undefined)
    if (recordKey) next = { ...next, recordKey }
    try {
      if (!inDemo) {
        const currentOnDisk = initialCase()
        const byKey = new Map<string, CaseInput>()
        for (const input of [...initialSavedCases(), currentOnDisk, caseInput, next]) {
          if (input.recordKey && !input.recordKey.startsWith('demo:')) byKey.set(input.recordKey, input)
        }
        const cases = [...byKey.values()]
        localStorage.setItem(caseStorageKey, JSON.stringify({ ...next, savedCases: cases }))
        setSavedCases(cases)
      }
      setCaseSaveError('')
    } catch {
      setCaseSaveError('마지막 확인 정보를 저장하지 못했습니다. 브라우저 저장소를 확인해 주세요.')
      if (requireSave) return false
    }
    cancelPreview()
    timelineLoad.current++
    setCaseInput(next)
    return true
  }
  const [pointOpen, setPointOpen] = useState(false)
  const [layersOpen, setLayersOpen] = useState(false)
  const [legendOpen, setLegendOpen] = useState(false)
  const [panel, setPanel] = useState<Panel>('modules')
  const [status, dispatchStatus] = useReducer(mapStatusReducer, 'loading')
  const [zoom, setZoom] = useState<number>(region.zoom)
  const [reload, setReload] = useState(0)
  const [distanceRun, setDistanceRun] = useState<DistanceRun | null>(null)
  const [timeline, setTimeline] = useState<Timeline | null>(null)
  const [baseline, setBaseline] = useState<Timeline | null>(null)
  const [compareOpen, setCompareOpen] = useState(false)
  const [compareIndex, setCompareIndex] = useState(0)
  const [baselineMap, setBaselineMap] = useState<MapInstance | null>(null)
  const [baselineStatus, dispatchBaselineStatus] = useReducer(mapStatusReducer, 'loading')
  const [timelineStep, setTimelineStep] = useState(0)
  const [playingTimeline, setPlayingTimeline] = useState(false)
  useEffect(() => {
    if (!playingTimeline || !timeline || !settings.heatmap || compareOpen) return
    const next = timelineStep + 1
    if (next >= timeline.frames.length) return
    const timer = window.setTimeout(() => {
      setTimelineStep(next)
      if (next === timeline.frames.length - 1) setPlayingTimeline(false)
    }, 1200)
    return () => window.clearTimeout(timer)
  }, [playingTimeline, timeline, timelineStep, settings.heatmap, compareOpen])
  const [timelineError, setTimelineError] = useState('')
  const [demoLoading, setDemoLoading] = useState(false)
  const [reportView, setReportView] = useState<ReportView>('entry')
  const [caseTab, setCaseTab] = useState<'info' | 'flow' | 'brief'>('info')
  const [analysisTab, setAnalysisTab] = useState<'setup' | 'result' | 'compare'>('setup')
  const [runs, setRuns] = useState<AnalysisRun[]>([])
  const [effectId, setEffectId] = useState('')
  const [radioDraft, setRadioDraft] = useState<RadioDraft>(() => emptyRadioDraft())
  const [radioItems, updateRadioItems] = useRadioItems(reportCaseKey)
  const [radioReviewer, setRadioReviewer] = useState('')
  const [radioPick, setRadioPick] = useState<string | null>(null)
  const [radioPicked, setRadioPicked] = useState<{ id: string; point: MapPoint } | null>(null)
  const [transcribing, setTranscribing] = useState(false)
  const [radioError, setRadioError] = useState('')
  const [lastAudio, setLastAudio] = useState<Blob | null>(null)
  const [reportRun, setReportRun] = useState<{ timeline: Timeline; key: string } | null>(null)
  const [selectedReportId, setSelectedReportId] = useState('')
  const [reportRecordsVisible, setReportRecordsVisible] = useState(true)
  useEffect(() => {
    if (!isAbmTimeline(timeline) || !timeline) return
    let active = true
    void searchRunKey(analysisGrid.id, timeline).then(key => {
      if (active) setReportRun({ timeline, key })
    }, () => {
      if (active) setReportRun({ timeline, key: '' })
    })
    return () => { active = false }
  }, [timeline])
  const [showAdjusted, setShowAdjusted] = useState(true)
  const [reportPending, setReportPending] = useState(false)
  const [reportMessage, setReportMessage] = useState('')
  const reportRequest = useRef(false)
  const timelineLoad = useRef(0)
  const [terrainOpen, setTerrainOpen] = useState(false)
  const [interaction, setInteraction] = useState<MapInteraction>(null)
  const areaStorageKey = `findwise.areas.v1:${caseInput.recordKey ?? pendingMarkerKey}`
  const [areaState, setAreaState] = useState(() => loadAreas(areaStorageKey))
  if (areaState.key !== areaStorageKey) setAreaState(loadAreas(areaStorageKey))
  const candidates = areaState.areas
  const [candidateError, setCandidateError] = useState('')
  const saveAreas = useCallback((areas: CandidateArea[], sequence: number, connections = areaState.connections) => {
    const raw = JSON.stringify({ areas, sequence, connections })
    try {
      if (localStorage.getItem(areaStorageKey) !== areaState.raw) {
        setAreaState(loadAreas(areaStorageKey))
        setCandidateError('다른 창에서 수색 구역이나 근거가 변경되었습니다. 새 내용을 확인한 뒤 다시 시도해 주세요.')
        return false
      }
      localStorage.setItem(areaStorageKey, raw)
    } catch {
      setCandidateError('수색 구역과 근거를 저장하지 못했습니다. 브라우저 저장소를 확인해 주세요.')
      return false
    }
    setCandidateError('')
    setAreaState({ key: areaStorageKey, raw, areas, sequence, connections })
    return true
  }, [areaStorageKey, areaState.raw, areaState.connections])
  const saveClueConnection = (connection: ClueConnection) => {
    if (!reportCaseKey || ![connection.from, connection.to].every(id => incident.markers.some(marker => marker.id === id))) return false
    const next = updateClueConnection(areaState.connections, connection)
    if (!next) {
      setCandidateError('이 사건의 단서 연결 한도에 도달했습니다. 기존 연결을 수정하거나 해제해 주세요.')
      return false
    }
    return saveAreas(candidates, areaState.sequence, next)
  }
  const removeClueConnection = (from: string, to: string) => {
    saveAreas(candidates, areaState.sequence, areaState.connections.filter(link => !sameConnection(link, from, to)))
  }
  const [selectedCandidateId, setSelectedCandidateId] = useState<number | null>(null)
  const [candidateOrder, setCandidateOrder] = useState<CandidateOrder>('mass')
  const [candidateMapView, setCandidateMapView] = useState(false)
  const selectedCandidate = candidates.find(area => area.id === selectedCandidateId) ?? candidates[0]
  const detailCandidate = candidates.find(area => area.id === selectedCandidateId)
  const [candidateCorner, setCandidateCorner] = useState<Cell | null>(null)
  const [candidateVisible, setCandidateVisible] = useState(true)
  const [candidateMessage, setCandidateMessage] = useState('')
  const startCandidate = () => {
    if (!reportCaseKey) {
      setCandidateError('사건에서 마지막 확인 위치와 시각을 먼저 정해 주세요.')
      return
    }
    if (candidates.length >= candidateLimit) return
    setCandidateError('')
    setCompareOpen(false); setPointOpen(false); setTerrainOpen(false); setLayersOpen(false); setPanel(null)
    setCandidateMapView(false); setCandidateCorner(null); setCandidateMessage(''); setCandidateVisible(true); setInteraction('candidate-area')
  }
  const cancelCandidate = () => {
    setInteraction(null); setCandidateCorner(null); setCandidateMessage(''); setPanel('candidate')
  }
  const chooseCandidateCorner = useCallback((point: MapPoint) => {
    const corner = projectedToCell(analysisGrid, ...toProjected(analysisGrid, point))
    if (!corner) {
      setCandidateMessage('분석 범위 안의 모서리를 선택해 주세요.')
      return
    }
    setCandidateMessage('')
    if (!candidateCorner) { setCandidateCorner(corner); return }
    if (candidates.length >= candidateLimit) return
    const area = candidateArea(areaState.sequence + 1, candidateCorner, corner)
    const saved = saveAreas([...candidates, area], area.id)
    if (saved) setSelectedCandidateId(area.id)
    setCandidateCorner(null); setInteraction(null); setPanel('candidate')
  }, [candidateCorner, candidates, areaState.sequence, saveAreas, setSelectedCandidateId, setInteraction, setPanel])
  const [measurements, setMeasurements] = useState<Measurement[]>([])
  const [selectedMeasure, setSelectedMeasure] = useState<number | null>(null)
  const [measureVisible, setMeasureVisible] = useState(true)
  const measureSequence = useRef(0)
  const measurement = measurements.find(item => item.id === selectedMeasure) ?? measurements.at(-1)
  const measureId = measurement?.id
  const measurePoints = measurement?.points ?? []
  const measureTotal = measureMeters(measurePoints)
  const hasMeasurements = measurements.some(item => item.points.length > 0)
  const hasVisibleMeasurements = measureVisible && measurements.some(item => item.visible && item.points.length > 0)
  const addMeasurePoint = useCallback((point: MapPoint) => {
    setMeasurements(previous => {
      const active = previous.find(item => item.id === selectedMeasure) ?? previous.at(-1)
      return previous.map(item => item === active ? { ...item, points: appendMeasurePoint(item.points, point) } : item)
    })
  }, [selectedMeasure, setMeasurements])
  const undoMeasure = () => setMeasurements(previous => previous.map(item => item.id === measureId
    ? { ...item, points: item.points.slice(0, -1) } : item))
  const startMeasure = (fresh: boolean) => {
    timelineLoad.current++
    setPointOpen(false); setTerrainOpen(false); setLayersOpen(false); setPanel(null)
    if (fresh || !measurement) {
      const id = ++measureSequence.current
      setMeasurements(previous => [...previous.filter(item => item.points.length), { id, points: [], visible: true }])
      setSelectedMeasure(id)
    } else {
      setMeasurements(previous => previous.map(item => item.id === measureId ? { ...item, visible: true } : item))
    }
    setMeasureVisible(true); setInteraction('measure')
  }
  const finishMeasure = () => { setInteraction(null); setPanel('measure') }
  const toggleMeasure = () => {
    setMeasureVisible(previous => !previous)
    if (interaction === 'measure') finishMeasure()
  }
  const setTerrainDrawing = useCallback((drawing: boolean) => {
    setInteraction(previous => drawing ? 'terrain-area' : previous === 'terrain-area' ? null : previous)
  }, [setInteraction])
  const closeTerrain = () => { setTerrainOpen(false); setTerrainDrawing(false) }
  const [mapInstance, setMapInstance] = useState<MapInstance | null>(null)
  const map = useRef<MapInstance | null>(null)
  const onReady = useCallback((value: MapInstance | null) => { map.current = value; setMapInstance(value) }, [])
  useEffect(() => { try { localStorage.setItem('findwise.map.v1', JSON.stringify(settings)) } catch { /* Browser storage is optional. */ } }, [settings])
  useEffect(() => { const close = (e: KeyboardEvent) => { if (e.key === 'Escape') { setPlayingTimeline(false); setCompareOpen(false); cancelPreview(); setPanel(null); setPointOpen(false); setTerrainOpen(false); setLayersOpen(false); setInteraction(null); setCandidateCorner(null); setPendingLocation(null); setDistanceMessage('') } }; window.addEventListener('keydown', close); return () => window.removeEventListener('keydown', close) }, [cancelPreview])
  const openPanel = (value: Panel) => {
    setCandidateMapView(false)
    setPlayingTimeline(false)
    setCompareOpen(false); setPointOpen(false); setInteraction(null); setTerrainOpen(false); setLayersOpen(false)
    setPanel(value)
  }
  const togglePanel = (value: Panel) => openPanel(panel === value ? null : value)
  const openAnalysis = (model?: PreviewModel) => {
    if (model) setModelSettings(previous => ({ ...previous, model }))
    setAnalysisTab('setup')
    openPanel('results')
  }
  const openTerrain = useCallback(() => {
    setPlayingTimeline(false)
    setCompareOpen(false)
    setPanel(null); setPointOpen(false); setInteraction(null); setPendingLocation(null); setLayersOpen(false); setTerrainOpen(true)
  }, [setPanel, setPointOpen, setInteraction])
  const inspectPoint = useCallback(() => {
    setPlayingTimeline(false)
    setInteraction(null); setPointOpen(true); setPanel(null); setTerrainOpen(false); setLayersOpen(false)
  }, [setInteraction, setPointOpen, setPanel])
  const pickLocation = () => {
    cancelPreview()
    setPointOpen(false); setTerrainOpen(false); setLayersOpen(false); setDistanceMessage('')
    setPendingLocation(null); setPanel(null); setInteraction('locate'); showArea()
  }
  const confirmLocation = () => {
    if (!pendingLocation) return
    updateCase({ ...caseInput, start: pendingLocation })
    setPendingLocation(null)
    setCaseTab('info')
    openPanel('modules')
  }
  const home = () => map.current?.flyTo({ center: region.center, zoom: region.zoom, bearing: 0, pitch: 0, essential: true })
  const showArea = () => {
    setSettings(s => ({ ...s, area: true }))
    const ring = boundary(analysisGrid).geometry.coordinates[0]
    map.current?.fitBounds([[Math.min(...ring.map(p => p[0])), Math.min(...ring.map(p => p[1]))], [Math.max(...ring.map(p => p[0])), Math.max(...ring.map(p => p[1]))]], { padding: 60, duration: 800 })
  }
  const focusCandidate = (area: CandidateArea) => {
    setSelectedCandidateId(area.id)
    setCandidateVisible(true)
    if (window.matchMedia('(max-width: 760px)').matches) {
      openPanel(null)
      setCandidateMapView(true)
    }
    const corners = projectedRectangle(analysisGrid, candidateExtent(analysisGrid, area)).geometry.coordinates[0]
    const bounds: [[number, number], [number, number]] = [
      [Math.min(...corners.map(point => point[0])), Math.min(...corners.map(point => point[1]))],
      [Math.max(...corners.map(point => point[0])), Math.max(...corners.map(point => point[1]))],
    ]
    map.current?.fitBounds(bounds, { padding: { top: 125, bottom: 135, left: 26, right: 26 }, maxZoom: 16.5, duration: 400 })
  }
  const inspectGrid = () => { setSettings(s => ({ ...s, area: true, grid: true })); map.current?.flyTo({ center: gridCenter, zoom: gridMinZoom + .8, bearing: 0, pitch: 0, essential: true }) }
  const exportGrid = () => downloadJson(`${analysisGrid.id}.json`, gridDefinition)
  const chooseLocation = useCallback((start: [number, number]) => {
    if (!validLocation(analysisGrid, start)) {
      setDistanceMessage('분석 범위 안에서 위치를 선택해 주세요.')
      return
    }
    cancelPreview()
    setPendingLocation(start); setInteraction(null); setTerrainOpen(false); setPointOpen(true); setPanel(null); setDistanceMessage('')
  }, [cancelPreview, setInteraction, setPointOpen, setPanel])
  const runDistance = () => {
    if (pendingLocation) {
      setDistanceMessage('새로 선택한 위치를 먼저 확정해 주세요.')
      setPointOpen(true); setPanel(null)
      return
    }
    if (!readyCase(caseInput, analysisGrid) || !caseInput.start) {
      setDistanceMessage('마지막 확인 위치와 시각을 먼저 정해 주세요.')
      return
    }
    cancelPreview()
    timelineLoad.current++
    setRing(null)
    setTimeline(null); setTimelineError('')
    setDistanceRun({ start: caseInput.start, lastSeenUtc: caseInput.lastSeenUtc, order: rankByDistance(analysisGrid, toProjected(analysisGrid, caseInput.start)) })
    setResultCase(caseKey)
    setSettings(previous => ({ ...previous, heatmap: true }))
    setPointOpen(false); setPanel(window.matchMedia('(max-width: 760px)').matches ? null : 'results'); setLayersOpen(false)
    setDistanceMessage('거리 기준 결과를 계산했습니다.')
  }
  const cancelPicking = () => {
    setInteraction(null)
    setDistanceMessage('')
    setCaseTab('info')
    setPanel('modules')
  }
  const clearDistance = () => {
    setDistanceRun(null)
    setDistanceMessage('')
  }
  const clearTimeline = () => {
    setPlayingTimeline(false)
    setCompareOpen(false)
    timelineLoad.current++
    setTimeline(null)
    setTimelineError('')
  }
  const focusAbm = (result: Timeline) => {
    map.current?.fitBounds(abmTimelineBounds(analysisGrid, result), {
      padding: { top: 115, bottom: 130, left: 24, right: 24 },
      maxZoom: 15.5, duration: 500,
    })
  }
  const removeLocation = () => {
    if (pendingLocation) {
      setPendingLocation(null)
    } else if (caseInput.start) {
      updateCase({ ...caseInput, start: null })
      clearTimeline()
      clearDistance()
      setRing(null)
      setBaseline(null)
      setTimelineStep(0)
      setResultCase('')
      setReportMessage('')
    }
    openPanel('modules')
  }
  const runPreview = async (model: PreviewModel, hours: 1 | 2, options: AbmOptions) => {
    if (previewRequest.current || pendingLocation || !caseInput.start || !readyCase(caseInput, analysisGrid)) return
    const blocked = analysisBlockReason(model, options, analysis.status, terrainData)
    if (blocked) { setPreviewError(blocked); return }
    let accessInput = null
    if (model === 'abm' && (options.applyAccess || options.behavior === 'rt')) {
      if (!terrain.document) {
        setPreviewError('지형 자료를 연결한 뒤 다시 실행해 주세요.')
        return
      }
      const { schema_version, revision, base_feature_count, features } = exportTerrain(terrain.document)
      accessInput = { schema_version, revision, base_feature_count, features }
    }
    const request = new AbortController()
    previewRequest.current = request
    timelineLoad.current++
    setPreviewRunning(model)
    setPreviewError('')
    try {
      const response = await fetch(modelEndpoint(model), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(model === 'ring' ? { grid: gridDefinition, point: toProjected(analysisGrid, caseInput.start) }
          : { lkp: caseInput.start, last_seen_utc: caseInput.lastSeenUtc, hours, terrain: accessInput,
            behavior: options.behavior, apply_access: options.applyAccess, allow_unknown: options.allowUnknown, slope_limit: options.slopeLimit }),
        signal: request.signal,
      })
      const payload = await response.json()
      if (!response.ok) throw new Error(typeof payload?.error === 'string' ? payload.error : '모델을 실행하지 못했습니다.')
      const nextRing = model === 'ring' ? readRingResult(await inflateRingPayload(payload), analysisGrid) : null
      const nextTimeline = model === 'abm' ? readTimeline(payload, analysisGrid) : null
      if (nextTimeline && !nextTimeline.abmPreview) throw new Error('ABM 결과 정보가 없습니다.')
      if (request.signal.aborted) return
      clearTimeline()
      clearDistance()
      setRing(nextRing)
      setTimeline(nextTimeline)
      setTimelineStep(nextTimeline ? nextTimeline.frames.length - 1 : 0)
      if (nextTimeline) focusAbm(nextTimeline)
      setResultCase(caseKey)
      setSettings(previous => ({ ...previous, heatmap: true }))
      setPointOpen(false)
      setPanel(previous => previous === 'modules' ? (window.matchMedia('(max-width: 760px)').matches ? null : 'results') : previous)
    } catch (error) {
      if (!request.signal.aborted) setPreviewError(error instanceof Error && !(error instanceof SyntaxError) && !(error instanceof TypeError)
        ? error.message : '모델에 연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요.')
    } finally {
      if (previewRequest.current === request) {
        previewRequest.current = null
        setPreviewRunning(null)
      }
    }
  }
  const resetCasePanels = () => {
    setReportMessage(''); setRadioError(''); setRadioDraft(emptyRadioDraft()); setLastAudio(null)
    setRadioPick(null); setRadioPicked(null); setSelectedReportId(''); setReportView('entry')
    setSelectedCandidateId(null); setCandidateCorner(null); setCandidateError('')
    setBaseline(null); setRuns([])
  }
  const caseSwitchBusy = reportPending || transcribing || markerPending || demoLoading
  const switchCase = (input: CaseInput, fromDemo = false) => {
    if (caseSwitchBusy || (!fromDemo && !updateCase(input, true))) return
    cancelPreview(); clearTimeline(); clearDistance(); setRing(null)
    resetCasePanels(); setDemoCase(false); setPendingLocation(null); setInteraction(null); setPointOpen(false)
    setCaseTab('info'); setPanel('modules')
    if (fromDemo) {
      setCaseInput(input)
      setSavedCases(initialSavedCases())
    }
    if (input.start) map.current?.easeTo({ center: input.start })
    else home()
  }
  const showTimeline = (next: Timeline, demo = demoCase) => {
    if (reportRequest.current || markerRequest.current) return
    setRing(null)
    clearTimeline()
    clearDistance()
    setInteraction(null)
    setTimelineStep(isAbmTimeline(next) ? next.frames.length - 1 : 0)
    const lastSeenUtc = new Date(next.lastSeenMs).toISOString()
    const sameCase = demo === demoCase && lastSeenUtc === caseInput.lastSeenUtc &&
      caseInput.start?.every((coordinate, index) => coordinate === next.start[index])
    const imported = { start: next.start, lastSeenUtc }
    const recordKey = searchCaseKey(analysisGrid.id, imported)
    const input = sameCase ? caseInput : { ...imported, recordKey: demo ? `demo:${recordKey}` : recordKey }
    if (!sameCase) resetCasePanels()
    setDemoCase(demo)
    updateCase(input, false, demo); setPendingLocation(null); setResultCase(JSON.stringify(input))
    setSettings(previous => ({ ...previous, heatmap: true }))
    setTimeline(next); setPanel(window.matchMedia('(max-width: 760px)').matches ? null : 'results'); setPointOpen(false)
    if (isAbmTimeline(next)) focusAbm(next)
  }
  const loadTimeline = async (file: File) => {
    cancelPreview()
    const request = ++timelineLoad.current
    try {
      if (file.size > 32 * 1024 * 1024) throw new Error('32MB 이하의 JSON을 선택해 주세요.')
      const next = readTimeline(JSON.parse(await file.text()), analysisGrid)
      if (request === timelineLoad.current) showTimeline(next)
    } catch (error) {
      if (request === timelineLoad.current) setTimelineError(
        error instanceof SyntaxError ? '올바른 JSON 파일을 선택해 주세요.' : (error as Error).message,
      )
    }
  }
  const loadModelDemo = async () => {
    if (!region.modelDemo || demoLoading) return
    cancelPreview()
    const request = ++timelineLoad.current
    setDemoLoading(true); setTimelineError('')
    try {
      const response = await fetch(`${import.meta.env.BASE_URL}models/${region.modelDemo.asset}`)
      if (!response.ok) throw new Error('ABM 데모를 불러오지 못했습니다. 다시 시도해 주세요.')
      const next = readTimeline(await response.json(), analysisGrid)
      if (request === timelineLoad.current) showTimeline(next, true)
    } catch (error) {
      if (request === timelineLoad.current) setTimelineError(error instanceof Error ? error.message : 'ABM 데모를 확인해 주세요.')
    } finally { setDemoLoading(false) }
  }
  const modelDemoAction = region.modelDemo && <>
    <Button size="sm" disabled={demoLoading || Boolean(previewRunning) || reportPending || transcribing || markerPending} onClick={() => { void loadModelDemo() }}>
      {demoLoading ? 'ABM 데모 불러오는 중…' : '20km ABM 데모 보기'}
    </Button>
    <p>예제 위치·시각으로 데모를 엽니다. 현재 사건은 이 브라우저에 보관됩니다.</p>
  </>
  const frame = timeline?.frames[timelineStep]
  const elapsed = frame ? formatElapsed(frame.elapsed_seconds) : ''
  const exportDistance = () => {
    if (!distanceRun) return
    downloadJson(`${analysisGrid.id}-distance.json`, {
      schema_version: 1,
      model_version: distanceModelVersion,
      grid: gridDefinition,
      start_lng_lat: distanceRun.start,
      last_seen_utc: distanceRun.lastSeenUtc,
      result: 'ascending projected distance to cell center',
      tie_break: 'row-major cell index',
    })
  }
  const candidateReturn = candidateMapView && candidateVisible && !panel && !interaction && !pointOpen && !terrainOpen
    ? selectedCandidate : undefined
  const hasResult = Boolean(distanceRun || ring || timeline)
  // 새 결과가 나오면 분석 패널은 결과 탭을 보여 준다.
  const latestResult = distanceRun ?? ring ?? timeline
  const [shownResult, setShownResult] = useState(latestResult)
  if (latestResult !== shownResult) {
    setShownResult(latestResult)
    if (latestResult) setAnalysisTab('result')
    const run = ring ?? (timeline && !timeline.synthetic ? timeline : null)
    if (run && run === latestResult) setRuns(previous => previous.some(item => item.result === run) ? previous
      : [{ id: (previous[0]?.id ?? 0) + 1, at: Date.now(), result: run }, ...previous].slice(0, runLimit))
  }
  const caseChanged = hasResult && resultCase !== caseKey
  const terrainChanged = Boolean(timeline && !timeline.synthetic && timeline.terrainRevision &&
    terrain.document && timeline.terrainRevision !== terrain.document.revision)
  const resultNotice = caseChanged ? '마지막 확인 정보가 변경됨 · 이전 입력의 결과입니다.' :
    terrainChanged ? '지형 자료가 변경됨 · 변경 전 자료로 계산된 결과입니다.' :
    timeline && !timeline.synthetic && timeline.terrainRevision && !terrain.document ? '계산에 사용한 지형 버전을 확인하려면 자료를 연결해 주세요.' :
    timeline && !timeline.synthetic && !isAbmTimeline(timeline) && !timeline.terrainRevision ? '이 결과에는 적용한 이동 조건 버전이 없습니다.' : ''
  const reportRunKey = reportRun?.timeline === timeline ? reportRun?.key ?? '' : ''
  /** 수색 완료·흔적 발견은 지금 보고 있는 ABM 시점의 셀 값에 반영한다. 반영할 수 없으면 그 이유 */
  const radioAbmNote = !isAbmTimeline(timeline) || !frame ? '분석에서 ABM 결과를 연 뒤 승인하면 지금 시점의 확률에 반영합니다.'
    : resultNotice ? '분석 결과가 오래됐습니다. 다시 계산한 뒤 승인해 주세요.'
    : !reportRunKey ? '분석 결과를 확인하는 중입니다.' : ''
  const reportsForStep = reportRunKey && frame ? searchRecords.records.filter((report): report is SearchedRecord =>
    report.kind === 'searched' && report.runKey === reportRunKey && report.stepSeconds === frame.elapsed_seconds) : []
  const activeReportRun = isAbmTimeline(timeline) && !resultNotice ? reportRunKey : ''
  const appliedEventIds = new Set(searchRecords.records.flatMap(record =>
    record.kind === 'searched' && record.runKey === activeReportRun && record.eventId ? [record.eventId] : []))
  const earlierReports = new Set(searchRecords.records.flatMap(record =>
    record.kind === 'searched' && record.runKey !== activeReportRun && (!record.eventId || !appliedEventIds.has(record.eventId))
      ? [record.eventId ?? record.id] : [])).size
  const selectedRecord = searchRecords.records.find(record => record.id === selectedReportId) ?? searchRecords.records[0]
  const displayTimeline = useMemo(() => {
    if (!timeline || !reportRunKey || !searchRecords.records.some(record => record.kind === 'searched' && record.runKey === reportRunKey)) return timeline
    const frames = timeline.frames.map(item => {
      const report = latestSearchRecord(searchRecords.records, reportRunKey, item.elapsed_seconds)
      return report ? { ...item, cells: report.cells } : item
    })
    const maxMass = frames.reduce((maximum, item) => item.cells.reduce((max, [, mass]) => Math.max(max, mass), maximum), timeline.maxMass)
    return { ...timeline, frames: showAdjusted ? frames : timeline.frames, maxMass }
  }, [timeline, reportRunKey, searchRecords.records, showAdjusted])
  const movement = useMemo(() => displayTimeline && isAbmTimeline(displayTimeline) ? abmFrameMetrics(analysisGrid, displayTimeline, timelineStep) : null,
    [displayTimeline, timelineStep])
  const stayingPut = timeline?.abmPreview?.behavior === 'sp'
  const cannotDepart = !stayingPut && timeline?.abmPreview?.canDepart === false
  const meanDistance = movement ? `${(stayingPut || cannotDepart ? 0 : Math.round(movement.meanDistanceM)).toLocaleString('ko-KR')}m` : ''
  const selectTimelineStep = (step: number) => {
    setPlayingTimeline(false)
    setTimelineStep(step)
  }
  const toggleTimelinePlayback = () => {
    if (!timeline) return
    if (playingTimeline) {
      setPlayingTimeline(false)
      return
    }
    if (timelineStep === timeline.frames.length - 1) setTimelineStep(0)
    setPlayingTimeline(true)
  }
  const replayTimeline = () => {
    openPanel(null)
    setSettings(previous => ({ ...previous, heatmap: true }))
    setTimelineStep(0)
    setPlayingTimeline(true)
  }
  const candidateStale = caseChanged || terrainChanged || Boolean(timeline?.terrainRevision && !terrain.document)
  const candidateEffects = useMemo(() => candidateStale || !frame || !reportRunKey ? [] :
    reportEffects(searchRecords.records, reportRunKey, frame.elapsed_seconds, frame.cells),
  [candidateStale, frame, reportRunKey, searchRecords.records])
  const openEffectRecord = (id: string) => {
    setSelectedReportId(id)
    setReportView('records')
    setReportMessage('')
    openPanel('report')
  }
  const candidateAdjusted = showAdjusted && reportsForStep.length > 0
  const candidateSource = useMemo<CandidateSource | null>(() => {
    if (candidateStale) return null
    if (ring) return {
      label: 'Ring · 분석 격자 안에서의 확률',
      atUtc: caseInput.lastSeenUtc,
      explanation: '구역에 포함된 셀의 확률을 합칩니다. 전체 모델에서 격자 밖의 확률은 제외된 값입니다.',
      probability: { kind: 'palette', indices: ring.indices, palette: ring.palette },
    }
    const current = displayTimeline?.frames[timelineStep]
    if (!isAbmTimeline(displayTimeline) || !displayTimeline || !current) return null
    return {
      label: `${displayTimeline.label} · ${elapsed} 후${candidateAdjusted ? ' · 최종 보고 반영' : ''}`,
      atUtc: new Date(displayTimeline.lastSeenMs + current.elapsed_seconds * 1000).toISOString(),
      explanation: candidateAdjusted ? '이 시점에 승인된 보고를 모두 반영한 결과입니다.' : '선택한 시점에 구역 안에 있는 경로의 비율을 표시합니다.',
      probability: { kind: 'sparse', cells: current.cells },
    }
  }, [candidateStale, ring, displayTimeline, timelineStep, elapsed, candidateAdjusted, caseInput.lastSeenUtc])
  const areaProbabilities = useMemo(() => Object.fromEntries(candidates.map(area =>
    [area.id, candidateSource ? candidateMass(analysisGrid, area, candidateSource.probability) : null])), [candidates, candidateSource])
  const chooseReportPoint = useCallback((point: MapPoint) => {
    if (!validLocation(analysisGrid, point)) {
      setReportMessage('분석 범위 안에서 위치를 찍어 주세요.')
      return
    }
    if (radioPick && radioPick !== 'draft') setRadioPicked({ id: radioPick, point })
    else setRadioDraft(previous => ({ ...previous, point }))
    setReportMessage('')
    setRadioPick(null)
    setInteraction(null)
    setPanel('report')
  }, [radioPick, setReportMessage, setRadioDraft, setInteraction, setPanel])
  const radioApi = useMemo(() => radioClient(`${import.meta.env.BASE_URL}api/radio?region=${region.id}`, gridDefinition), [])
  const startRadioPick = (target: string) => {
    setRadioPick(target)
    setReportMessage(''); setRadioError('')
    setPointOpen(false); setTerrainOpen(false); setLayersOpen(false)
    setInteraction('report-point')
  }
  const transcribe = async (audio: Blob) => {
    if (transcribing || demoLoading) return
    setLastAudio(audio)
    setTranscribing(true); setRadioError(''); setReportMessage('')
    try {
      const { text, warnings } = await transcribeAudio(`${import.meta.env.BASE_URL}api/transcribe`, audio)
      setRadioDraft(previous => ({ ...previous, text }))
      if (warnings.length) setReportMessage(warnings.join(' '))
    } catch (error) {
      setRadioError(error instanceof Error ? error.message : '녹음을 글자로 바꾸지 못했습니다.')
    } finally {
      setTranscribing(false)
    }
  }
  /** 보고 작성 → 서버가 무전을 해석(extract)해 승인 대기 보고를 만든다. 아직 지도·확률에는 반영하지 않는다 */
  const submitRadio = async () => {
    const text = radioDraft.text.trim()
    if (reportRequest.current || demoLoading || !reportCaseKey || !text) return
    const time = new Date(radioDraft.time)
    if (!isClock(radioDraft.time.slice(11, 16)) || !Number.isFinite(time.getTime())) { setRadioError('시각을 16:12처럼 입력해 주세요.'); return }
    if (time.getTime() > nowMs() + 60_000) { setRadioError('아직 오지 않은 시각입니다. 시각을 확인해 주세요.'); return }
    reportRequest.current = true
    setReportPending(true); setRadioError(''); setReportMessage('')
    try {
      const reportId = `r-${crypto.randomUUID().slice(0, 8)}`
      const received = { reporter: radioDraft.reporter.trim(), time: time.toISOString(), rawText: text, receivedAt: nowIso() }
      const payload = await radioApi({ action: 'extract', text, report_id: reportId, reporter: received.reporter, time: received.time,
        ...(caseInput.start ? { reference_point: toProjected(analysisGrid, caseInput.start) } : {}),
        ...(radioGazetteer(region.id) ? { gazetteer: radioGazetteer(region.id) } : {}) })
      let { items, warnings } = readExtract(payload, received)
      if (!items.length && radioDraft.type !== '자동') {
        const event = { event_id: `${reportId}-0`, type: radioDraft.type, location: {}, confidence: '보통' as const, note: '', status: '승인 대기' as const }
        items = [{ id: event.event_id, reportId, ...received, event, missing: missingFields(event) }]
      }
      if (!items.length) throw new Error(warnings[0] ?? '무전에서 보고를 찾지 못했습니다. 보고 유형을 골라 다시 올려 주세요.')
      const radius = Number(radioDraft.radius) || undefined
      const point = radioDraft.point
      if (point && validLocation(analysisGrid, point)) {
        warnings = warnings.filter(warning => !/지도에서 위치를 지정(?:해야 반영됩니다\)|해 주세요)$/.test(warning))
      }
      const added = items.map(item => {
        let event = item.event
        if (radioDraft.type !== '자동') event = { ...event, type: radioDraft.type }
        if (point) event = { ...event, location: placedLocation(analysisGrid, point, event.location) }
        if (radius) event = { ...event, location: { ...event.location, radius_m: radius } }
        // 사람이 위치를 정해 줬으면 서버가 "위치 불명"으로 둔 보고도 승인 대기로 되돌린다. 반영은 여전히 승인 뒤에만 한다.
        if (event.status === '기록만' && point && !missingFields(event).length) event = { ...event, status: '승인 대기' }
        return { ...item, event, missing: missingFields(event), ...(radioDraft.sourceMarkerId ? { sourceMarkerId: radioDraft.sourceMarkerId } : {}) }
      })
      updateRadioItems(previous => [...added, ...previous])
      setRadioDraft(emptyRadioDraft())
      setLastAudio(null)
      setReportView('records')
      setReportMessage(`보고 ${added.length}건을 승인 대기에 올렸습니다.${warnings.length ? ` ${warnings.join(' ')}` : ''}`)
    } catch (error) {
      setRadioError(error instanceof Error ? error.message : '무전 보고를 올리지 못했습니다.')
    } finally {
      reportRequest.current = false
      setReportPending(false)
    }
  }
  /** 승인 대기 보고 처리. 승인·수정 후 승인만 지도와 확률에 반영하고, 기록만은 서버를 거치지 않고 기록한다 */
  const reviewRadio = async (item: RadioItem, decision: RadioDecision, input: ReviewInput, reapproval = false) => {
    const reviewer = input.reviewer.trim()
    const reason = input.reason.trim()
    if (reportRequest.current || demoLoading || !reviewer || !reportCaseKey) return
    const at = nowIso()
    const time = decision === '수정' && input.time ? new Date(input.time) : new Date(item.time)
    if (!Number.isFinite(time.getTime()) || time.toISOString() > at) { setRadioError('보고 시각을 확인해 주세요.'); return }
    const done = (review: RadioItem['review'], event = item.event) => {
      const reviewed = { ...item, time: time.toISOString(), event, missing: [], review }
      updateRadioItems(previous => reapproval ? [reviewed, ...previous] : previous.map(entry => entry.id === item.id ? reviewed : entry))
      setRadioPicked(previous => previous?.id === item.id ? null : previous)
      setSelectedReportId(item.id)
    }
    if (decision === '기록만') {
      done({ decision, reviewer, reason, at, effect: '지도·확률에 반영하지 않음' }, { ...item.event, status: '기록만' })
      setRadioError(''); setReportMessage('기록만 남겼습니다. 지도와 확률은 그대로입니다.')
      return
    }
    const target = decision === '수정' && input.event ? input.event : item.event
    const edits = decision === '수정' ? radioEdits(item.event, target) : undefined
    const serverDecision = decision === '수정' && edits && !Object.keys(edits).length ? '승인' : decision
    if (serverDecision === '승인' && item.event.status !== '승인 대기') { setRadioError('위치나 유형을 고친 뒤 수정해서 승인해 주세요.'); return }
    const needsCells = decision !== '거절' && changesProbability(target.type)

    // 보고 발생 시각에 대응하는 프레임을 찾는다.
    // 현재 화면에서 선택한 frame은 반영 대상 결정에 사용하지 않는다.
    const targetFrame = needsCells && timeline
      ? frameAtOrAfter(timeline, time.toISOString())
      : null

    if (needsCells && radioAbmNote) {
      setRadioError(radioAbmNote)
      return
    }

    if (needsCells && !targetFrame) {
      setRadioError('보고 발생 시각이 ABM 분석 시간 범위 밖에 있어 확률에 자동 반영할 수 없습니다. 보고 시각을 확인하거나 분석을 다시 실행해 주세요.')
      return
    }

    // 같은 실행·같은 대상 프레임에 이미 반영된 보고만 이어서 적용한다.
    const targetReports = needsCells && targetFrame
      ? searchRecords.records.filter((report): report is SearchedRecord =>
          report.kind === 'searched' &&
          report.runKey === reportRunKey &&
          report.stepSeconds === targetFrame.frame.elapsed_seconds)
      : []

    const latest = needsCells && targetFrame
      ? latestSearchRecord(targetReports, reportRunKey, targetFrame.frame.elapsed_seconds)
      : undefined

    const cells = needsCells && targetFrame
      ? latest?.cells ?? targetFrame.frame.cells
      : null
    reportRequest.current = true
    setReportPending(true); setRadioError(''); setReportMessage('')
    try {
      const payload = await radioApi({ action: 'review', event: item.event, decision: serverDecision, reviewer, reason, at,
        ...(serverDecision === '수정' ? { edits } : {}),
        ...(cells ? { cells, applied_ids: targetReports.map(report => report.eventId ?? report.id) } : {}) })
      const event = readRadioEvent(payload.event)
      if (!event) throw new Error('보고 처리 결과를 확인해 주세요.')
      const applied = payload.applied === true
      let effect = decision === '거절' ? '반영하지 않음' : typeof payload.reason === 'string' && payload.reason && !applied ? payload.reason : '지도에 기록'
      let recordId: string | undefined
      const { x, y, lon, lat, radius_m: radius } = event.location
      const point: MapPoint | null = Number.isFinite(lon) && Number.isFinite(lat) ? [lon!, lat!]
        : Number.isFinite(x) && Number.isFinite(y) ? toLngLat(analysisGrid, [x!, y!]) : null
      if (decision !== '거절' && applied && point && validLocation(analysisGrid, point)) {
        recordId = crypto.randomUUID()
        const searchedAtUtc = time.toISOString()
        const eventId = event.event_id
        const base = { version: 1 as const, id: recordId, caseKey: reportCaseKey,
          duplicateKey: reportDuplicateKey(searchedAtUtc, item.rawText, eventId, reapproval ? reportRunKey : undefined),
          rawText: item.rawText, searchedAtUtc, approvedAtUtc: at, reviewer, reason: reason || decision, point,
          radius: radius ?? (event.type === '흔적 발견' ? 50 : 100), eventId, eventType: event.type,
          ...(item.sourceMarkerId ? { sourceMarkerId: item.sourceMarkerId } : {}) }
        let record: NewSearchRecord
              if (needsCells && cells && targetFrame) {
                const adjusted = reportCells(payload.cells, analysisGrid.rows * analysisGrid.columns)
              if (!adjusted || adjusted.length !== cells.length || adjusted.some((cell, index) => cell[0] !== cells[index][0])) {
                throw new Error('보고 반영 결과를 확인해 주세요.')
              }

              const changed = payload.changed === true
              const targetElapsed = formatElapsed(targetFrame.frame.elapsed_seconds)

              record = {
                ...base,
                kind: 'searched',
                runKey: reportRunKey,
                stepSeconds: targetFrame.frame.elapsed_seconds,
                changed,
                cells: adjusted
              }

              effect = changed
                ? areaChange(cells, adjusted) ?? `확인 후 ${targetElapsed} 확률에 반영`
                : `확률 변화 없음 (확인 후 ${targetElapsed})`
        } else {
          record = { ...base, kind: 'blocked' }
        }
        const saved = await appendSearchRecord(record, needsCells ? latest?.id : undefined, analysisGrid)
        searchRecords.acceptSaved(reportCaseKey, saved)
        setReportRecordsVisible(true)
        if (needsCells) setShowAdjusted(true)
      } else if (decision !== '거절' && !point) {
        effect = '기록 (위치 없음)'
      }
      done({ decision, reviewer, reason, at, effect, ...(recordId ? { recordId } : {}) }, event)
      setReportMessage(decision === '거절' ? '거절했습니다.' : `${event.status} · ${effect}`)
    } catch (error) {
      searchRecords.refresh()
      setRadioError(error instanceof Error ? error.message : '보고를 처리하지 못했습니다.')
    } finally {
      reportRequest.current = false
      setReportPending(false)
    }
  }
  /** 반영 전후로 확률이 가장 많이 바뀐 수색 구역 한 줄 (Figma: 동쪽 계곡 32.0% → 18.0%) */
  const areaChange = (before: SearchedRecord['cells'], after: SearchedRecord['cells']) => {
    let best: { name: string; from: number; to: number } | null = null
    for (const area of candidates) {
      const from = candidateMass(analysisGrid, area, { kind: 'sparse', cells: before })
      const to = candidateMass(analysisGrid, area, { kind: 'sparse', cells: after })
      if (Math.abs(to - from) > 1e-6 && (!best || Math.abs(to - from) > Math.abs(best.to - best.from))) best = { name: areaName(area), from, to }
    }
    return best ? `${best.name} ${(best.from * 100).toFixed(1)}% → ${(best.to * 100).toFixed(1)}%` : null
  }
  const focusReport = (record: SearchRecord) => {
    setSelectedReportId(record.id)
    setReportRecordsVisible(true)
    map.current?.easeTo({ center: record.point, zoom: Math.max(zoom, 15.5), duration: 350 })
  }
  const inspectSearchRecord = useCallback((event: MapMouseEvent) => {
    if (!reportRecordsVisible) return false
    const id = searchRecordAtPoint(event.target, event.point)
    if (!id) return false
    setSelectedReportId(id); setReportView('records'); setReportMessage(''); setPointOpen(false); setTerrainOpen(false); setPanel('report'); setLayersOpen(false)
    return true
  }, [reportRecordsVisible, setSelectedReportId, setReportView, setReportMessage, setPointOpen, setPanel])
  const selectIncidentMarker = useCallback((id: string) => {
    setMarkerDraft(null)
    setMarkerError(null)
    setSelectedMarkerId(id)
    setReportMessage('')
    setCaseTab('flow')
    setPlayingTimeline(false)
    setPointOpen(false)
    setTerrainOpen(false)
    setLayersOpen(false)
    setPanel('modules')
  }, [setReportMessage, setCaseTab, setPointOpen, setPanel])
  const focusIncidentPoint = (point: MapPoint) => {
    map.current?.easeTo({ center: point, zoom: Math.max(zoom, 15.5), duration: 350 })
  }
  const chooseMarkerPoint = useCallback((point: MapPoint) => {
    if (!validMarkerPoint(point)) {
      setMarkerError({ caseKey: markerCaseKey, message: '지도에서 유효한 위치를 선택해 주세요.' })
      return
    }
    setMarkerDraft({ caseKey: markerCaseKey, point })
    setMarkerError(null)
    setInteraction(null)
    setCaseTab('flow')
    setPanel('modules')
  }, [markerCaseKey, setInteraction, setCaseTab, setPanel])
  const startMarker = () => {
    if (!incident.ready || markerRequest.current) return
    openPanel(null)
    setMarkerError(null)
    setInteraction('marker-point')
  }
  const persistMarker = async (marker: IncidentMarker, action: 'add' | 'edit' | 'delete') => {
    if (!incident.ready || markerRequest.current) return
    markerRequest.current = true
    setMarkerPending(true)
    setMarkerError(null)
    try {
      await incident.save({ id: marker.id, marker: action === 'delete' ? undefined : marker, existing: action !== 'add' })
      setSelectedMarkerId(previous => action === 'delete' ? previous === marker.id ? '' : previous : marker.id)
      setMarkerDraft(previous => previous === activeMarkerDraft ? null : previous)
      if (action !== 'delete') setMarkersVisible(true)
    } catch (error) {
      setMarkerError({ caseKey: marker.caseKey, message: error instanceof Error ? error.message : '지도 마커를 저장하지 못했습니다.' })
    } finally {
      markerRequest.current = false
      setMarkerPending(false)
    }
  }
  const attachUnassignedMarkers = async () => {
    if (!reportCaseKey || !incident.ready || !unassigned.markers.length || markerRequest.current) return
    markerRequest.current = true
    setMarkerPending(true)
    setMarkerError(null)
    try {
      await incident.save({ attachUnassigned: pendingMarkerKey })
      unassigned.refresh()
      setMarkersVisible(true)
    } catch (error) {
      setMarkerError({ caseKey: markerCaseKey, message: error instanceof Error ? error.message : '임시 마커를 연결하지 못했습니다.' })
    } finally {
      markerRequest.current = false
      setMarkerPending(false)
    }
  }
  const adoptGps = (marker: IncidentMarker) => {
    const details = marker.gps
    const review = details?.review
    if (marker.kind !== 'gps' || !details || review?.status !== 'approved' || !validLocation(analysisGrid, marker.point)) return
    const previous = caseInput.start && caseInput.lastSeenUtc
      ? { point: caseInput.start, atUtc: new Date(caseInput.lastSeenUtc).toISOString() } : null
    const adoption: GpsAdoption = {
      markerId: marker.id, point: marker.point, atUtc: marker.atUtc, previous, adoptedAtUtc: new Date().toISOString(),
      source: details.source, accuracyM: details.accuracyM, review,
    }
    if (!updateCase({ ...caseInput, start: marker.point, lastSeenUtc: marker.atUtc, gpsAdoptions: [...(caseInput.gpsAdoptions ?? []), adoption] }, true)) {
      setMarkerError({ caseKey: markerCaseKey, message: 'GPS 채택을 저장하지 못했습니다. 브라우저 저장소를 확인해 주세요.' })
      return
    }
    setPendingLocation(null)
    setBaseline(null)
    openAnalysis('abm')
    map.current?.easeTo({ center: marker.point, zoom: 14, duration: 400 })
  }
  const startReportFromMarker = (marker: IncidentMarker) => {
    if (!reportCaseKey || !validLocation(analysisGrid, marker.point)) return
    setRadioDraft({ ...emptyRadioDraft(), type: '수색 완료', text: marker.note, time: localDateTime(marker.atUtc).slice(0, 16),
      point: marker.point, sourceMarkerId: marker.id })
    setReportMessage('')
    setReportView('entry')
  }
  const openIncidentReport = (record: SearchRecord) => {
    openEffectRecord(record.id)
    focusReport(record)
  }
  const comparisonCandidate = useMemo(() => {
    if (!baseline) return '현재 ABM 결과를 기준으로 저장해 주세요.'
    if (!timeline?.abmPreview || baseline === timeline) return '같은 확인 위치와 시각으로 ABM을 한 번 더 실행해 주세요.'
    return compareAbmRuns(baseline, timeline)
  }, [baseline, timeline])
  const comparison = compareOpen && typeof comparisonCandidate !== 'string' ? comparisonCandidate : null
  const compareStep = comparison ? Math.min(compareIndex, comparison.pairs.length - 1) : 0
  const pairedFrame = comparison?.pairs[compareStep]
  const compareSettings = useMemo(() => ({ ...settings, heatmap: true }), [settings])
  const compareWith = (previous: Timeline) => {
    if (!timeline) return
    const candidate = compareAbmRuns(previous, timeline)
    if (typeof candidate === 'string') return
    setBaseline(previous)
    const selected = candidate.pairs.findIndex(pair => pair.currentStep === timelineStep)
    setCompareIndex(Math.max(0, selected))
    dispatchBaselineStatus('retry')
    setInteraction(null); setPointOpen(false); setTerrainOpen(false); setLayersOpen(false); setPanel(null)
    setCompareOpen(true)
  }
  const closeComparison = () => {
    if (pairedFrame) setTimelineStep(pairedFrame.currentStep)
    setCompareOpen(false)
    setAnalysisTab('compare')
    setPanel('results')
  }
  useEffect(() => {
    if (!comparison || !baselineMap || !mapInstance) return
    let syncing = false
    const copy = (from: MapInstance, to: MapInstance) => {
      if (syncing) return
      syncing = true
      try {
        to.jumpTo({ center: from.getCenter(), zoom: from.getZoom(), bearing: from.getBearing(), pitch: from.getPitch() })
      } finally { syncing = false }
    }
    const fromBaseline = () => copy(baselineMap, mapInstance)
    const fromCurrent = () => copy(mapInstance, baselineMap)
    fromCurrent()
    baselineMap.on('move', fromBaseline)
    mapInstance.on('move', fromCurrent)
    return () => {
      baselineMap.off('move', fromBaseline)
      mapInstance.off('move', fromCurrent)
    }
  }, [baselineMap, mapInstance, comparison])
  const mapPoint = interaction === 'locate' ? chooseLocation :
    interaction === 'measure' ? addMeasurePoint :
    interaction === 'report-point' ? chooseReportPoint :
    interaction === 'marker-point' ? chooseMarkerPoint :
    interaction === 'candidate-area' ? chooseCandidateCorner : undefined
  const interval = zoom >= 14 ? 20 : zoom >= 12 ? 50 : 100
  const failed = status === 'data-error' || status === 'startup-error'
  const dotClass = failed ? 'warning-dot' : status === 'loading' ? 'loading-dot' : ''
  const lastSeen = caseInput.lastSeenUtc ? new Date(caseInput.lastSeenUtc) : null
  const caseHeadline = caseInput.start && lastSeen && !Number.isNaN(lastSeen.getTime())
    ? `${lastSeen.toLocaleString('ko-KR', { month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })} 마지막 확인${incident.markers.length ? `, 단서 ${incident.markers.length}건` : ''}`
    : '마지막 확인 위치와 시각을 입력하세요'
  const caseSummary = [
    caseInput.start && lastSeen && !Number.isNaN(lastSeen.getTime())
      ? `${lastSeen.toLocaleString('ko-KR', { month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })} 확인`
      : caseInput.start ? '확인 시각 미입력' : '확인 위치 미설정',
    `마커 ${incident.markers.length}`,
    `현장 보고 ${searchRecords.records.length}`,
  ].join(' · ')
  const analysisRun = analysisRunState({ input: caseInput, hasPending: Boolean(pendingLocation), running: previewRunning,
    settings: modelSettings, liveAbm, status: analysis.status, terrain: terrainData })
  // 오래된 결과를 지금 조건으로 다시 계산한다. 거리 순위는 바로, 모델은 조건 탭의 설정으로 실행한다.
  const rerunAnalysis = () => {
    if (distanceRun && !ring && !timeline) { runDistance(); return }
    if (analysisRun.canRun) void runPreview(modelSettings.model, modelSettings.hours, modelSettings.abm)
    else setAnalysisTab('setup')
  }
  const analysisHeadline = timeline ? `${timeline.synthetic ? '예제' : isAbmTimeline(timeline) ? 'ABM' : '시간별'} 결과, 확인 후 ${elapsed}${resultNotice ? ' · 다시 계산 필요' : ''}`
    : ring ? `Ring 결과${resultNotice ? ' · 다시 계산 필요' : ''}` : distanceRun ? '거리 순위 결과' : '모델을 골라 실행하세요'
  const radioWaiting = radioItems.filter(item => !item.review).length
  const radioApproved = radioItems.filter(item => item.review && (item.review.decision === '승인' || item.review.decision === '수정')).length
  const reportHeadline = radioWaiting ? `승인 대기 ${radioWaiting}건, 승인 ${radioApproved}건` : `승인 대기 0건, 처리 ${radioItems.length}건`
  const areaHeadline = candidates.length
    ? `${candidates.length}개 구역${candidateSource ? `, ${ring ? 'Ring' : `확인 후 ${elapsed}`} 기준` : ''}`
    : '지도에서 수색할 구역을 그리세요'
  const openClue = (marker: IncidentMarker) => {
    selectIncidentMarker(marker.id)
    setMarkersVisible(true)
    focusIncidentPoint(marker.point)
  }
  const openBrief = () => { setCaseTab('brief'); openPanel('modules') }
  const evidence = {
    grid: analysisGrid, markers: reportCaseKey ? incident.markers : [], connections: areaState.connections,
    reports: searchRecords.records, appliedIds: new Set(candidateSource && candidateAdjusted ? reportsForStep.map(report => report.id) : []),
    onClue: openClue, onReport: openIncidentReport,
  }
  const incidentFlow = <IncidentPanel input={caseInput} markers={incident.markers} reports={searchRecords.records} selected={selectedMarker}
          draft={activeMarkerDraft} ready={incident.ready} pending={markerPending} visible={markersVisible}
          hasCase={Boolean(reportCaseKey)} unassignedCount={unassigned.markers.length}
          reportPointAvailable={Boolean(selectedMarker && validLocation(analysisGrid, selectedMarker.point))}
          alreadyAdopted={Boolean(selectedMarker && caseInput.gpsAdoptions?.at(-1)?.markerId === selectedMarker.id &&
            caseInput.lastSeenUtc === selectedMarker.atUtc && caseInput.start?.every((value, i) => value === selectedMarker.point[i]))}
          onGpsReview={(marker, review) => {
            if (marker.gps?.source) void persistMarker({ ...marker, gps: { ...marker.gps, review } }, 'edit')
          }}
          onGpsAdopt={adoptGps}
          clueConnections={selectedMarker && reportCaseKey && <ClueConnections key={selectedMarker.id} marker={selectedMarker}
            markers={incident.markers} connections={areaState.connections} onClue={openClue}
            onSave={saveClueConnection} onRemove={removeClueConnection} />}
          error={incident.error || (markerError?.caseKey === markerCaseKey ? markerError.message : '') || candidateError}
          onAttach={() => { void attachUnassignedMarkers() }} onRetry={incident.refresh}
          onAdd={startMarker} onCancel={() => { setMarkerDraft(null); setMarkerError(null) }}
          onSave={fields => {
            if (!activeMarkerDraft) return
            const id = activeMarkerDraft.marker?.id ?? (crypto.randomUUID?.() ?? crypto.getRandomValues(new Uint32Array(4)).join('-'))
            void persistMarker({ ...fields, point: activeMarkerDraft.point, caseKey: markerCaseKey, id },
              activeMarkerDraft.marker ? 'edit' : 'add')
          }}
          onEdit={marker => { setMarkerError(null); setMarkerDraft({ caseKey: marker.caseKey, point: marker.point, marker }) }}
          onDelete={marker => { void persistMarker(marker, 'delete') }}
          onMarker={openClue}
          onMap={marker => { openPanel(null); setMarkersVisible(true); focusIncidentPoint(marker.point) }}
          onStart={point => {
            if (caseInput.start?.every((value, i) => value === point[i])) inspectPoint()
            else openPanel(null)
            focusIncidentPoint(point)
          }}
          onReport={openIncidentReport} onDraftReport={startReportFromMarker} onAnalysis={() => openAnalysis()}
          onVisibility={() => setMarkersVisible(previous => !previous)} />
  return <div className="workspace">
    <AppBar caseSummary={caseSummary} regionId={region.id} regions={Object.values(regions)} onHome={home} badge="개발 미리보기"
      connection={{ label: connectionLabels[status], tone: failed ? 'warning' : status === 'loading' ? 'loading' : 'success' }}
      onRegion={id => {
        const next = new URL(window.location.href)
        next.searchParams.set('region', id)
        window.location.assign(next.href)
      }} />
    <Rail groups={[[
      { key: 'case', label: '사건', icon: MapPin, active: panel === 'modules' || interaction === 'marker-point', onClick: () => togglePanel('modules') },
      { key: 'analysis', label: '분석', icon: ChartArea, active: panel === 'results', onClick: () => togglePanel('results') },
      { key: 'area', label: '수색 구역', icon: Scan, active: panel === 'candidate' || interaction === 'candidate-area', onClick: () => togglePanel('candidate') },
      { key: 'report', label: '현장 보고', icon: ClipboardCheck, active: panel === 'report' || interaction === 'report-point', onClick: () => togglePanel('report') },
    ], [
      { key: 'terrain', label: '통행', icon: Route, active: terrainOpen, onClick: () => terrainOpen ? closeTerrain() : openTerrain() },
      { key: 'measure', label: '측정', icon: Ruler, active: panel === 'measure' || interaction === 'measure', onClick: () => togglePanel('measure'), dot: hasVisibleMeasurements },
      { key: 'history', label: '통행 이력', icon: History, active: panel === 'history', onClick: () => togglePanel('history') },
    ]]} bottom={[
      { key: 'settings', label: '설정', icon: Settings, active: panel === 'sources', onClick: () => togglePanel('sources') },
    ]} />
    <main data-terrain-drawing={interaction === 'terrain-area' || undefined} className={`map-area ${comparison ? 'compare-active' : ''} ${settings.base === 'satellite' ? 'satellite-mode' : ''}`}>
      <div className="map-views">
        {comparison && baseline && pairedFrame && <div className="map-view-pane" key="baseline">
          <MapView settings={compareSettings} onReady={setBaselineMap} onStatus={dispatchBaselineStatus} onZoom={ignoreZoom}
            label="기준 A 지도" distanceRun={null} ring={null} timeline={baseline} timelineStep={pairedFrame.baselineStep}
            casePoint={baseline.start} pointPending={false} />
          <ComparisonCaption side="기준 A" timeline={baseline} failed={baselineStatus === 'data-error' || baselineStatus === 'startup-error'} />
        </div>}
        <div className="map-view-pane" key="current">
          <MapView key={reload} settings={comparison ? compareSettings : settings} onReady={onReady} onStatus={dispatchStatus} onZoom={setZoom}
            label={comparison ? '현재 B 지도' : undefined} distanceRun={distanceRun} ring={ring} timeline={comparison ? timeline : displayTimeline}
            timelineStep={pairedFrame?.currentStep ?? timelineStep}
            onMapPoint={mapPoint}
            casePoint={comparison && timeline ? timeline.start : pendingLocation ?? caseInput.start} pointPending={!comparison && Boolean(pendingLocation)}
            onPointInfo={comparison || interaction === 'terrain-area' ? undefined : inspectPoint} />
          {comparison && timeline && <ComparisonCaption side="현재 B" timeline={timeline} failed={failed} />}
        </div>
      </div>
      {comparison && timeline && <ComparisonControls comparison={comparison} step={compareStep} lastSeenMs={timeline.lastSeenMs}
        onStep={setCompareIndex} onClose={closeComparison} />}
      <div className="fw-map-corner">
        <div className="fw-map-base">
          <Segmented label="배경지도 선택" value={settings.base} onChange={base => setSettings(s => ({ ...s, base }))}
            options={[{ value: 'base', label: <><MapIcon size={16} strokeWidth={1.5} aria-hidden />기본</> }, { value: 'satellite', label: <><Satellite size={16} strokeWidth={1.5} aria-hidden />위성</> }]} />
        </div>
        <div className="fw-map-tools">
          <IconButton variant="map" icon={Plus} label="확대" tooltipSide="left" onClick={() => map.current?.zoomIn()} />
          <IconButton variant="map" icon={Minus} label="축소" tooltipSide="left" onClick={() => map.current?.zoomOut()} />
          <IconButton variant="map" icon={Compass} label="북쪽 정렬" tooltipSide="left" onClick={() => map.current?.resetNorth()} />
          <IconButton variant="map" icon={LocateFixed} label={`${region.shortName} 시작 위치로 돌아가기`} tooltipSide="left" onClick={home} />
          <span className="fw-map-tools__layers">
            <IconButton variant="map" icon={Layers} label={`지도 레이어 · ${['contours','hillshade','area','grid','trail','road','river','water','access','heatmap'].filter(key => settings[key as keyof typeof settings] === true).length + Number(hasVisibleMeasurements) + Number(candidateVisible && candidates.length > 0) + Number(reportRecordsVisible && searchRecords.records.length > 0)}개 켜짐`} tooltipSide="left"
              aria-expanded={layersOpen} aria-controls="layer-menu" className={layersOpen ? 'is-open' : undefined} onClick={() => setLayersOpen(!layersOpen)} />
            <span className="fw-map-tools__count" aria-hidden>{['contours','hillshade','area','grid','trail','road','river','water','access','heatmap'].filter(key => settings[key as keyof typeof settings] === true).length + Number(hasVisibleMeasurements) + Number(candidateVisible && candidates.length > 0) + Number(reportRecordsVisible && searchRecords.records.length > 0)}</span>
          </span>
          <IconButton variant="map" icon={RotateCcw} label="지도 표시 초기화" tooltipSide="left" onClick={() => { setSettings(defaults); home() }} />
        </div>
          <section id="layer-menu" className="layer-menu" aria-label="지도 레이어" hidden={!layersOpen} inert={!layersOpen}>
            <div className="section-label">지형 레이어</div>
            {([{ key: 'contours', label: '등고선', detail: `${interval}m 간격 · 확대 수준에 따라 변경` }, { key: 'hillshade', label: '음영기복', detail: '능선과 계곡의 입체적인 형태' }] as const).map(({ key, label, detail }) => <label className="layer-row" key={key}><input type="checkbox" checked={settings[key]} onChange={e => setSettings(s => ({ ...s, [key]: e.target.checked }))} /><span className="checkbox"><Check size={13} /></span><span><b>{label}</b><small>{detail}</small></span></label>)}
            <div className="opacity-control"><label htmlFor="opacity">등고선 선명도<span>{settings.opacity}%</span></label><input id="opacity" type="range" min="0" max="100" value={settings.opacity} disabled={!settings.contours} onChange={e => setSettings(s => ({ ...s, opacity: Number(e.target.value) }))} /></div>
            <div className="section-label separator">분석 기반</div>
            {([{ key: 'area', label: '분석 범위', detail: `${areaSize} · 개발용 영역` }, { key: 'grid', label: `${cellSize} 격자선`, detail: zoom < gridMinZoom ? `확대 수준 ${gridMinZoom} 이상에서 표시` : '화면에 보이는 구간만 표시' }] as const).map(({ key, label, detail }) => <label className="layer-row" key={key}><input type="checkbox" checked={settings[key]} onChange={e => setSettings(s => ({ ...s, [key]: e.target.checked }))} /><span className="checkbox"><Check size={13} /></span><span><b>{label}</b><small>{detail}</small></span></label>)}
            <button className="grid-action" onClick={inspectGrid}>격자 확인을 위해 확대 <ArrowUpRight size={13} /></button>
            <div className="section-label separator">지형 자료 <span className="terrain-load-state">{terrain.status === 'loading' ? '불러오는 중' : terrain.status === 'error' ? '연결 확인 필요' : '준비됨'}</span></div>
            {region.terrainImages && <label className="measure-picker">지역 지형 이미지
              <select value={settings.terrainImage} onChange={event => {
                const value = event.target.value
                if (value === 'none' || value === 'elevation' || value === 'slope') {
                  setSettings(previous => ({ ...previous, terrainImage: value }))
                }
              }}>
                <option value="none">숨김</option><option value="elevation">고도 · 표시용</option><option value="slope">경사 · 표시용</option>
              </select>
            </label>}
            {([{ key: 'trail', label: '등산로' }, { key: 'road', label: '도로' }, { key: 'river', label: '하천' }, { key: 'water', label: '호수·수역' }] as const).map(({ key, label }) => <label className="layer-row" key={key}>
              <input type="checkbox" checked={settings[key]} onChange={event => setSettings(previous => ({ ...previous, [key]: event.target.checked }))} />
              <span className="checkbox"><Check size={13} /></span><span><b>{label}</b></span>
            </label>)}
            {terrain.status === 'error' && <button className="secondary-action" onClick={terrain.retry}>지형 다시 불러오기</button>}
            {([{ key: 'access', label: '통행 상태 표시' }, { key: 'heatmap', label: '히트맵 표시' }] as const).map(({ key, label }) => <label className="layer-row" key={key}>
              <input type="checkbox" checked={settings[key]} onChange={event => {
                if (key === 'heatmap') setPlayingTimeline(false)
                setSettings(previous => ({ ...previous, [key]: event.target.checked }))
              }} />
              <span className="checkbox"><Check size={13} /></span><span><b>{label}</b></span>
            </label>)}
            {hasMeasurements && <label className="layer-row">
              <input type="checkbox" checked={measureVisible} onChange={toggleMeasure} />
              <span className="checkbox"><Check size={13} /></span><span><b>전체 측정선 표시</b></span>
            </label>}
            {candidates.length > 0 && <label className="layer-row">
              <input type="checkbox" checked={candidateVisible} onChange={event => setCandidateVisible(event.target.checked)} />
              <span className="checkbox"><Check size={13} /></span><span><b>수색 구역 표시</b></span>
            </label>}
            {searchRecords.records.length > 0 && <label className="layer-row">
              <input type="checkbox" checked={reportRecordsVisible} onChange={event => setReportRecordsVisible(event.target.checked)} />
              <span className="checkbox"><Check size={13} /></span><span><b>현장 보고 표시</b></span>
            </label>}
            <p className="layer-footnote">표시를 꺼도 분석에 적용한 이동 조건은 유지됩니다.</p>
          </section>
      </div>
      {interaction === 'locate' && <div className="fw-map-mode"><ModeBanner icon={MapPin} hint="Esc 취소" onCancel={cancelPicking}>
        {distanceMessage || '마지막 확인 위치를 누르세요'}</ModeBanner></div>}
      {interaction === 'measure' && <div className="distance-prompt measure-prompt" aria-label="지도 거리 측정">
        <span role="status">{measurePoints.length === 0 ? '첫 지점을 누르세요' : measurePoints.length === 1
          ? '다음 지점을 누르세요' : `${formatMeasure(measureTotal)} · 지점을 더 추가할 수 있어요`}</span>
        <div>
          <button onClick={undoMeasure} disabled={!measurePoints.length}>점 취소</button>
          <button onClick={finishMeasure}>{measurePoints.length >= 2 ? '완료' : '닫기'}</button>
        </div>
      </div>}
      {interaction === 'candidate-area' && <div className="fw-map-mode"><ModeBanner icon={Scan} hint="Esc 취소" onCancel={cancelCandidate}>
        {candidateMessage || (candidateCorner ? '반대쪽 모서리를 누르세요' : '구역의 첫 모서리를 누르세요')}</ModeBanner></div>}
      {interaction === 'marker-point' && <div className="fw-map-mode"><ModeBanner icon={MapPin} hint="Esc 취소"
        onCancel={() => { setCaseTab('flow'); openPanel('modules') }}>{markerError?.message || '단서를 남길 위치를 누르세요'}</ModeBanner></div>}
      {interaction === 'report-point' && <div className="fw-map-mode"><ModeBanner icon={ClipboardCheck} hint="Esc 취소"
        onCancel={() => { setInteraction(null); setPanel('report') }}>
        {reportMessage || (radioPick === 'draft' ? '무전 보고 위치를 누르세요' : '보고 위치를 정할 곳을 누르세요')}</ModeBanner></div>}
      {pointOpen && (pendingLocation || caseInput.start) && <PointInfo
        point={(pendingLocation ?? caseInput.start)!} pending={Boolean(pendingLocation)}
        lastSeenUtc={caseInput.lastSeenUtc} terrain={terrain.document}
        resultLabel={resultNotice ? '입력·설정 변경 · 결과 확인 필요' : timeline ? timeline.synthetic ? '합성 예제 표시 중' : isAbmTimeline(timeline) ? 'ABM 결과 표시 중' : '시간별 결과 표시 중' : ring ? 'Ring 모델 결과 표시 중' : distanceRun ? '거리 기준 결과 표시 중' : '분석 전'}
        onClose={() => setPointOpen(false)} onConfirm={confirmLocation} onRemove={removeLocation}
        onEdit={() => { setPointOpen(false); setCaseTab('info'); setPanel('modules') }} onPick={pickLocation} />}
      {panel === 'candidate' && !pointOpen && detailCandidate && <AreaDetail grid={analysisGrid} area={detailCandidate} source={candidateSource}
        effects={candidateEffects} effectId={effectId} onClose={() => setSelectedCandidateId(null)} onFocus={focusCandidate}
        onBrief={openBrief} evidence={<Disclosure key={detailCandidate.id} label="수색 판단 근거" defaultOpen>
          <AreaEvidence area={detailCandidate} evidence={evidence} source={candidateSource}
            onChange={clueIds => saveAreas(candidates.map(area => area.id === detailCandidate.id ? { ...area, clueIds } : area), areaState.sequence)} />
        </Disclosure>}
        onReport={openEffectRecord} onDelete={id => {
          if (saveAreas(candidates.filter(area => area.id !== id), areaState.sequence)) setSelectedCandidateId(null)
          setPanel('candidate')
        }} />}
      {candidateReturn ? <div className="fw-status-chip candidate-map-return"><ChartArea size={16} strokeWidth={1.5} aria-hidden />
        <span role="status">{areaName(candidateReturn)} · 지도에서 보는 중</span>
        <button onClick={() => openPanel('candidate')}>수색 구역으로 돌아가기</button>
        {resultNotice && <small>{resultNotice}</small>}
      </div> : hasResult && <div className={resultNotice || cannotDepart ? 'fw-status-chip needs-review' : 'fw-status-chip'} role="status">
        <ChartArea size={16} strokeWidth={1.5} aria-hidden />
        <span>{resultNotice || (cannotDepart ? '출발 불가 · 주변 통행 조건 확인' : timeline ? timeline.synthetic ? '합성 예제 · 화면 확인용' : isAbmTimeline(timeline) ? `${timeline.label} · 개발 시뮬레이션` : '시간별 위치 확률 결과' : ring ? 'Ring 모델 · 거리 기반 확률' : '거리 기준 결과 · 지형·시간 이동 미반영')}</span>
        {(resultNotice || cannotDepart) && <Badge tone="warning">{resultNotice ? '다시 계산 필요' : '확인 필요'}</Badge>}
        {resultNotice ? <button onClick={() => openAnalysis()}>분석 설정 확인</button> :
          !panel && !interaction && !pointOpen && !terrainOpen && !comparison && <button onClick={() => openPanel('results')}>결과 보기</button>}
      </div>}
      {failed && <div className="error-banner" role="alert"><Info size={17} /><span>{errorMessages[status]}</span><button onClick={() => { dispatchStatus('retry'); setZoom(region.zoom); setReload(n => n + 1) }}>다시 시도</button></div>}
      <section className="legend"><button className="legend-title" aria-expanded={legendOpen} aria-controls="legend-content" onClick={() => setLegendOpen(!legendOpen)}><SlidersHorizontal size={15} />지도 범례{legendOpen ? <ChevronDown size={14} /> : <ChevronUp size={14} />}</button><div id="legend-content" className="legend-content" hidden={!legendOpen} inert={!legendOpen}>{settings.contours && <span><i className="line-sample" />등고선 · {interval}m</span>}{settings.hillshade && <span><i className="shade-sample" />음영기복</span>}{settings.area && <span><i className="area-sample" />분석 범위 · {areaSize}</span>}{settings.grid && <span><i className="grid-sample" />{cellSize} 격자 {zoom < gridMinZoom ? '· 확대 시 표시' : ''}</span>}{distanceRun && settings.heatmap && <div className="distance-legend"><b>거리 기준 순위</b>{distanceBands.map(({ color, label }) => <span key={label}><i style={{ backgroundColor: `rgb(${color.slice(0, 3).join(' ')})` }} />{label}</span>)}</div>}{(ring || timeline) && settings.heatmap && <ProbabilityLegend model={ring && !timeline ? 'Ring' : timeline && isAbmTimeline(timeline) ? 'ABM' : '셀 확률'} />}{caseInput.start && <span><i className="last-seen-sample" />마지막 확인 위치</span>}{candidateVisible && candidates.length > 0 && <span><i className="candidate-sample" />후보 구역</span>}{reportRecordsVisible && searchRecords.records.length > 0 && <><span><i className="report-sample" />수색 완료 구역</span><span><i className="report-sample report-sample--blocked" />진입 불가 구역</span></>}{!settings.contours && !settings.hillshade && !settings.area && !settings.grid && !(hasResult && settings.heatmap) && !settings.trail && !settings.road && !settings.river && !settings.water && !settings.access && <span>배경지도만 표시 중</span>}{settings.trail && <span><i className="trail-sample" />등산로</span>}{settings.road && <span><i className="road-sample" />도로</span>}{settings.river && <span><i className="river-sample" />하천</span>}{settings.water && <span><i className="water-sample" />호수·수역</span>}{settings.access && <span>사선 · 통행 불가 / 점선 · 확인 필요</span>}<small>표시 레이어 · 통행 조건은 지형 편집에서 변경</small></div></section>
      {!comparison && timeline && frame && settings.heatmap && <section className="fw-time-slider" aria-label="시간별 모델 결과">
        <Button variant="primary" size="sm" icon={playingTimeline ? Pause : Play} aria-label={playingTimeline ? '일시정지' : '시간 변화 재생'}
          onClick={toggleTimelinePlayback}>{playingTimeline ? '정지' : '재생'}</Button>
        <div className="fw-time-slider__track">
          <input aria-label="계산된 시점" aria-valuetext={`${elapsed} 후`} type="range" min="0" max={timeline.frames.length - 1}
            value={timelineStep} onChange={event => selectTimelineStep(Number(event.target.value))}
            style={{ '--fw-slider-fill': `${timeline.frames.length > 1 ? timelineStep / (timeline.frames.length - 1) * 100 : 0}%` } as CSSProperties} />
          <small>{movement ? `평균 직선거리 ${meanDistance}${movement.unchanged ? ' · 이전 시점과 같은 분포' : ''}` : timeline.label}
            {showAdjusted && reportsForStep.length ? ' · 보고 반영' : ''}</small>
        </div>
        <p className="fw-time-slider__now"><strong>+{elapsed}</strong><time>{new Date(timeline.lastSeenMs + frame.elapsed_seconds * 1000).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })}</time></p>
      </section>}
      <div className="map-status"><span className={`status-dot ${dotClass}`} />{settings.base === 'base' ? '기본 지도' : '위성 영상'}<span>2D</span><span>ZOOM {zoom.toFixed(1)}</span></div>
    </main>
    <TerrainPanel map={mapInstance} open={terrainOpen} onOpen={openTerrain} onClose={closeTerrain} mapToolBusy={Boolean(comparison) || (interaction !== null && interaction !== 'terrain-area')}
      drawing={interaction === 'terrain-area'} onDrawingChange={setTerrainDrawing} onInspectOverlay={inspectSearchRecord} layers={comparison ? compareTerrainLayers : terrainLayers} terrain={terrain} />
    <MeasureLayer map={mapInstance} measurements={measurements} selectedId={measureId} visible={measureVisible} />
    {comparison && <MeasureLayer map={baselineMap} measurements={measurements} selectedId={measureId} visible={measureVisible} />}
    <CandidateLayer map={mapInstance} grid={analysisGrid} areas={candidates} probabilities={areaProbabilities} visible={candidateVisible} selectedId={detailCandidate?.id}
      corner={interaction === 'candidate-area' ? candidateCorner : null} />
    {comparison && <CandidateLayer map={baselineMap} grid={analysisGrid} areas={candidates} visible={candidateVisible} selectedId={detailCandidate?.id} corner={null} />}
    <IncidentMarkerLayer map={mapInstance} markers={incident.markers} selected={selectedMarker?.id}
      visible={markersVisible} interactive={!interaction && !comparison} onSelect={selectIncidentMarker} />
    <ReportArea map={mapInstance} point={panel === 'report' ? reportView === 'entry' ? radioDraft.point : radioPicked?.point ?? null : null}
      radius={Number(radioDraft.radius) || 100} records={searchRecords.records} selectedId={panel === 'report' ? selectedRecord?.id : undefined} visible={reportRecordsVisible} />
    {comparison && <ReportArea map={baselineMap} point={null} radius={100} records={searchRecords.records} visible={reportRecordsVisible} />}
    {panel && <PanelShell eyebrow={panelEyebrows[panel]} title={panelTitles[panel]} summary={panel === 'modules' ? caseHeadline : panel === 'candidate' ? areaHeadline : panel === 'report' ? reportHeadline : panel === 'results' ? analysisHeadline : undefined}
      onCollapse={() => setPanel(null)} bodyClassName="detail-panel-body"
      tabs={panel === 'modules' ? <Tabs id="case" label="사건 화면" value={caseTab} onChange={setCaseTab}
        tabs={[{ value: 'info', label: '확인 정보' }, { value: 'flow', label: '사건 흐름' }, { value: 'brief', label: '상황 브리핑' }]} />
        : panel === 'results' ? <Tabs id="analysis" label="분석 화면" value={analysisTab} onChange={setAnalysisTab}
          tabs={[{ value: 'setup', label: '조건' }, { value: 'result', label: '결과' }, { value: 'compare', label: '비교' }]} />
        : panel === 'report' ? <Tabs id="report" label="현장 보고 화면" value={reportView} onChange={view => { setReportView(view); setReportMessage('') }}
          tabs={[{ value: 'entry', label: '보고 작성' }, { value: 'records', label: radioWaiting ? `승인 기록 ${radioWaiting}` : '승인 기록' }]} /> : undefined}
      footer={panel === 'modules' && caseTab === 'info' ? <Button key="case-run" variant="primary" disabled={!readyCase(caseInput, analysisGrid) || Boolean(pendingLocation)}
        onClick={() => openAnalysis()}>분석으로</Button>
        : panel === 'results' && analysisTab === 'setup'
          ? <Button key="analysis-run" variant="primary" type="submit" form={analysisFormId} disabled={!analysisRun.canRun}>{analysisRun.label}</Button>
        : panel === 'results' && analysisTab === 'result' && hasResult
          ? resultNotice ? <Button key="analysis-rerun" variant="primary" disabled={Boolean(previewRunning) || (Boolean(ring || timeline?.abmPreview) && !analysisRun.canRun)} onClick={rerunAnalysis}>다시 계산</Button>
          : (ring || isAbmTimeline(timeline)) ? <Button key="analysis-area" variant="primary" onClick={startCandidate}>구역 그리기</Button> : undefined
        : panel === 'candidate' ? <Button key="area-report" variant="primary" onClick={() => { setReportView('entry'); openPanel('report') }}>보고 작성</Button>
        : panel === 'report' && reportView === 'entry'
          ? <Button key="report-submit" variant="primary" type="submit" form={reportFormId} disabled={reportPending || transcribing || !radioDraft.text.trim() || !reportCaseKey}>
            {reportPending ? '해석 중…' : '올리기'}</Button> : undefined}>
      {panel === 'modules' && caseTab === 'info' && <TabPanel tabsId="case" value="info">
        {demoCase ? <Callout title="ABM 데모">
          <Button size="sm" disabled={caseSwitchBusy} onClick={() => switchCase(initialCase(), true)}>작업 사건으로 돌아가기</Button>
        </Callout> : <div className="case-actions">
          {savedCases.some(input => input.recordKey !== caseInput.recordKey) && <Select label="저장된 사건"
            value={caseInput.recordKey ?? ''} disabled={caseSwitchBusy}
            options={savedCases.flatMap((input, index) => input.recordKey ? [{ value: input.recordKey, label: caseLabel(input, index) }] : [])}
            onChange={key => {
              const input = savedCases.find(entry => entry.recordKey === key)
              if (input && key !== caseInput.recordKey) switchCase(input)
            }} />}
          <Button size="sm" disabled={caseSwitchBusy || (!caseInput.start && !caseInput.lastSeenUtc)}
            onClick={() => switchCase({ start: null, lastSeenUtc: '', recordKey: crypto.randomUUID() })}>새 사건 시작</Button>
        </div>}
        <CaseInfo input={caseInput} pendingLocation={Boolean(pendingLocation)} markers={incident.markers} markersReady={incident.ready}
          message={distanceMessage} error={caseSaveError} onCoordinates={chooseLocation} onPick={pickLocation} onInfo={inspectPoint}
          onTime={lastSeenUtc => updateCase({ ...caseInput, lastSeenUtc })} onAddClue={startMarker}
          onClue={marker => { selectIncidentMarker(marker.id); setMarkersVisible(true); focusIncidentPoint(marker.point) }} />
      </TabPanel>}
      {panel === 'modules' && caseTab === 'flow' && <TabPanel tabsId="case" value="flow">{incidentFlow}</TabPanel>}
      {panel === 'modules' && caseTab === 'brief' && <TabPanel tabsId="case" value="brief">
        <SituationBrief input={caseInput} areas={candidates} probabilities={areaProbabilities} source={candidateSource}
          resultNotice={resultNotice} waiting={radioWaiting} evidence={evidence}
          onStart={() => { inspectPoint(); if (caseInput.start) focusIncidentPoint(caseInput.start) }}
          onArea={area => { openPanel('candidate'); setSelectedCandidateId(area.id); setCandidateVisible(true) }} />
      </TabPanel>}
      {panel === 'measure' && <MeasurePanel measurements={measurements} selected={measurement} onSelect={setSelectedMeasure}
        onStart={() => startMeasure(false)} onNew={() => startMeasure(true)} onUndo={undoMeasure}
        onToggle={() => setMeasurements(previous => previous.map(item => item.id === measureId ? { ...item, visible: !item.visible } : item))}
        onClear={() => setMeasurements(previous => previous.filter(item => item.id !== measureId))} />}
      {panel === 'candidate' && candidateError && <Callout tone="danger" title={candidateError} role="alert" />}
      {panel === 'candidate' && <CandidatePanel grid={analysisGrid} areas={candidates} source={candidateSource}
        selected={detailCandidate} order={candidateOrder} onOrder={setCandidateOrder} onFocus={focusCandidate}
        unavailable={candidateStale ? '현재 위치와 통행 조건으로 분석을 다시 실행해 주세요.' : 'Ring 또는 ABM을 실행하면 구역의 모델 확률이 표시됩니다.'}
        effects={candidateEffects} effectId={effectId} onEffect={setEffectId} onAnalysis={() => openAnalysis()}
        navigation={candidateSource && isAbmTimeline(timeline) && timeline ? { index: timelineStep, count: timeline.frames.length, onStep: selectTimelineStep } : undefined}
        visible={candidateVisible} onStart={startCandidate} onToggle={() => setCandidateVisible(previous => !previous)} />}
      {panel === 'report' && <TabPanel tabsId="report" value={reportView}><ReportPanel view={reportView} draft={radioDraft} items={radioItems}
        records={searchRecords.records} reviewer={radioReviewer} busy={reportPending || demoLoading} transcribing={transcribing} message={reportMessage}
        error={!reportCaseKey ? '마지막 확인 위치와 시각을 먼저 정해 주세요. 보고는 사건마다 저장합니다.' : radioError || searchRecords.error}
        abmNote={radioAbmNote} activeRunKey={activeReportRun} activeStep={frame?.elapsed_seconds} showAdjusted={showAdjusted}
        onReapprove={(item, input) => {
          if (radioAbmNote || !input.reason.trim() || appliedEventIds.has(item.event.event_id) || !changesProbability(item.event.type)) return
          void reviewRadio({ ...item, id: crypto.randomUUID(), event: { ...item.event, status: '승인 대기' } }, '승인', input, true)
        }} picked={radioPicked} selectedId={selectedReportId}
        onDraft={setRadioDraft} onSubmit={() => { void submitRadio() }} onPickDraft={() => startRadioPick('draft')}
        onAudio={audio => { void transcribe(audio) }} onRetranscribe={lastAudio ? () => { void transcribe(lastAudio) } : undefined}
        onReviewer={setRadioReviewer} onReview={(item, decision, input) => { void reviewRadio(item, decision, input) }}
        onPickItem={id => startRadioPick(id)} onSelect={setSelectedReportId} onFocus={focusReport} /></TabPanel>}
      {panel === 'results' && analysisTab !== 'compare' && previewError &&
        <Callout title="모델을 계산하지 못했습니다" tone="danger" role="alert">{previewError}</Callout>}
      {panel === 'results' && analysisTab === 'setup' && <TabPanel tabsId="analysis" value="setup">
        {timelineError && <Callout tone="danger" title="결과를 불러오지 못했습니다" role="alert" className="analysis-alert">{timelineError}</Callout>}
        <DistancePanel input={caseInput} hasPending={Boolean(pendingLocation)} onCase={() => { setCaseTab('info'); setPanel('modules') }}
          onRunModel={runPreview} modelSettings={modelSettings} onModelSettings={setModelSettings} liveAbm={liveAbm}
          analysisStatus={analysis.status} terrain={terrainData} onRefreshData={refreshAnalysisData} running={previewRunning}
          tools={<div className="analysis-setup__tools">
            {!region.liveAbm && <p>20 × 20km · 10m 격자. 새 범위의 DEM·통행 자료는 준비 중입니다. Ring 실행과 저장된 결과 보기를 지원합니다.</p>}
            {modelDemoAction}
            {/* 합성 예제는 모델 결과가 아니어서 배포 화면에서는 숨기고 개발 서버에서만 화면 확인용으로 쓴다. */}
            {import.meta.env.DEV && <>
              <Button size="sm" disabled={!readyCase(caseInput, analysisGrid)} onClick={() => {
                if (caseInput.start) showTimeline(demoTimeline(analysisGrid, caseInput.start, Date.parse(caseInput.lastSeenUtc)))
              }}>시간 변화 예제 보기</Button>
              <p>합성 자료로 화면 동작을 확인합니다(개발 서버 전용).</p>
            </>}
            <Button size="sm" onClick={runDistance} disabled={Boolean(pendingLocation) || Boolean(previewRunning) || !readyCase(caseInput, analysisGrid)}>거리 순위 보기</Button>
            <p>시작점에 가까운 셀부터 순위를 표시합니다. 지형·시간은 반영하지 않습니다.</p>
          </div>} />
      </TabPanel>}
      {panel === 'results' && analysisTab === 'result' && <TabPanel tabsId="analysis" value="result">
        {isAbmTimeline(timeline) && activeReportRun && earlierReports > 0 && <Callout role="status"
          title={`현재 시점 반영 ${showAdjusted ? reportsForStep.length : 0}건 · 현재 실행에 미반영된 승인 보고 ${earlierReports}건`}>
          이전 반영 내역은 현장 보고의 승인 기록에서 확인할 수 있습니다.
        </Callout>}
        <AnalysisResult hasResult={hasResult} timeline={timeline} ring={ring} distance={Boolean(distanceRun)} elapsed={elapsed}
          frameClock={frame && timeline ? new Date(timeline.lastSeenMs + frame.elapsed_seconds * 1000).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false }) : ''}
          meanDistance={movement ? meanDistance : ''} unchanged={Boolean(movement?.unchanged)} cannotDepart={cannotDepart}
          notice={resultNotice} areasHidden={candidateStale && Boolean(ring || timeline)}
          step={timelineStep} onStep={selectTimelineStep} onReplay={replayTimeline}
          onCase={() => { setCaseTab('info'); setPanel('modules') }} onConditions={() => setAnalysisTab('setup')} onPoint={inspectPoint}
          onClose={() => { cancelPreview(); clearDistance(); clearTimeline(); setRing(null) }} onRerunDistance={distanceRun ? runDistance : undefined}
          onReport={timeline?.abmPreview && import.meta.env.DEV ? () => { setReportView('entry'); openPanel('report') } : undefined} />
      </TabPanel>}
      {panel === 'results' && analysisTab === 'compare' && <TabPanel tabsId="analysis" value="compare">
        <ModelEvaluation />
        <RunList runs={runs} current={ring ?? timeline} onCompare={compareWith} />
      </TabPanel>}
      {panel === 'sources' && <section className="workspace-settings">
        <AnalysisDataStatus status={analysis.status} terrain={terrainData} onRefresh={refreshAnalysisData} />
        <div className="settings-section"><h3>좌표로 위치 지정</h3><CoordinateEntry point={caseInput.start} onSelect={chooseLocation} /></div>
        <div className="settings-section"><h3>모델 결과 가져오기</h3>
          {modelDemoAction}
          <label className="file-picker">결과 파일 선택<input aria-label="모델 결과 가져오기" type="file" accept=".json,application/json" onChange={event => {
            const file = event.currentTarget.files?.[0]; event.currentTarget.value = ''; if (file) void loadTimeline(file)
          }} /></label>
          {timelineError && <p role="alert">{timelineError}</p>}
          {distanceRun && <button className="secondary-action" onClick={exportDistance}>현재 실행 조건 저장</button>}
        </div>
        <details><summary>작업 지역·격자</summary><p>{region.name} · {areaSize}</p><p>{cellSize} 격자 · {gridDefinition.crs}</p>
          <button className="secondary-action" onClick={showArea}>분석 범위 보기</button><button className="secondary-action" onClick={exportGrid}>격자 정의 저장</button></details>
        <details><summary>자료 출처</summary>
          {[{ label: '기본 지도 · OpenStreetMap', href: 'https://www.openstreetmap.org/copyright' },
            { label: '위성 영상 · Esri', href: 'https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer' },
            { label: '고도 타일 · Mapzen / AWS', href: 'https://registry.opendata.aws/terrain-tiles/' }].map(source => <a className="source-card" key={source.label} href={source.href} target="_blank" rel="noreferrer">{source.label}</a>)}
        </details>
      </section>}
      {panel === 'history' && <>
        <p className="panel-intro">현재 적용 이력 · {terrain.document ? terrain.saveLabel : '자료 준비 중'}</p>
        {terrain.document?.changes.length ? <>
          <button className="secondary-action" onClick={() => openTerrain()}>지형 편집·되돌리기</button>
          <ol className="change-history">{terrain.document.changes.slice().reverse().map((change, index) => <li key={index}>
            <strong>{change.feature?.properties.name ?? '자료 기준 복원'}</strong>
            <span>{change.reason} · {new Date(change.at).toLocaleString('ko-KR')}</span>
          </li>)}</ol>
        </> : <p>아직 적용한 지형 변경이 없습니다.</p>}
      </>}
    </PanelShell>}
  </div>
}
export default App
