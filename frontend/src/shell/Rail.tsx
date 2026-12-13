import type { LucideIcon } from 'lucide-react'
import './shell.css'

export type RailItem = {
  key: string
  label: string
  icon: LucideIcon
  active: boolean
  onClick: () => void
  /** 지도에 이 메뉴의 표시가 켜져 있다는 작은 점 */
  dot?: boolean
}

type RailProps = {
  /** 묶음 사이에는 구분선이 들어간다. */
  groups: readonly (readonly RailItem[])[]
  /** 아래쪽에 붙는 묶음 (설정 등) */
  bottom?: readonly RailItem[]
}

function RailButton({ item }: { item: RailItem }) {
  const Icon = item.icon
  return <button type="button" className="fw-rail__item" aria-pressed={item.active} onClick={item.onClick}>
    <Icon size={20} strokeWidth={1.5} aria-hidden />
    <span className="fw-rail__label">{item.label}</span>
    {item.dot && <span className="fw-rail__dot" aria-hidden />}
  </button>
}

/** 왼쪽 레일 (Figma Rail 30:133). 아이콘 위, 이름 아래. 고른 메뉴는 연파랑 면. */
export function Rail({ groups, bottom }: RailProps) {
  return <nav className="fw-rail" aria-label="작업 메뉴">
    {groups.map((group, index) => <div key={index} className="fw-rail__group">
      {index > 0 && <span className="fw-rail__divider" aria-hidden />}
      {group.map(item => <RailButton key={item.key} item={item} />)}
    </div>)}
    {bottom && <div className="fw-rail__group fw-rail__group--bottom">
      {bottom.map(item => <RailButton key={item.key} item={item} />)}
    </div>}
  </nav>
}
