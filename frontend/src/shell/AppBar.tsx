import { ChevronDown, MapPin } from 'lucide-react'
import './shell.css'

type AppBarProps = {
  /** 사건 한 줄 요약. 예: "11월 9일 14:30 확인 · 단서 3 · 승인 보고 2" */
  caseSummary: string
  regionId: string
  regions: readonly { id: string; name: string }[]
  onRegion: (id: string) => void
  connection: { label: string; tone: 'success' | 'warning' | 'loading' }
  onHome: () => void
  /** 개발 미리보기처럼 화면 전체에 붙는 짧은 표시 */
  badge?: string
}

/** 상단 바 (Figma App bar 30:273). 네이비 면, 56px. */
export function AppBar({ caseSummary, regionId, regions, onRegion, connection, onHome, badge }: AppBarProps) {
  return <header className="fw-appbar">
    <a className="fw-appbar__brand" href="#" onClick={event => { event.preventDefault(); onHome() }} aria-label="FindWise 시작 위치">FindWise</a>
    {badge && <span className="fw-appbar__badge">{badge}</span>}
    <span className="fw-appbar__divider" aria-hidden />
    <p className="fw-appbar__case"><MapPin size={16} strokeWidth={1.5} aria-hidden /><span>{caseSummary}</span></p>
    <span className="fw-appbar__spacer" />
    <label className="fw-appbar__region">
      <span className="fw-visually-hidden">작업 지역</span>
      <select value={regionId} onChange={event => onRegion(event.target.value)}>
        {regions.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
      <ChevronDown size={16} strokeWidth={1.5} aria-hidden />
    </label>
    <span className="fw-appbar__connection" role="status">
      <span className={`fw-appbar__dot fw-appbar__dot--${connection.tone}`} aria-hidden />{connection.label}
    </span>
  </header>
}
