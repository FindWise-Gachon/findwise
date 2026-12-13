import type { ReactNode } from 'react'
import { PanelLeftClose } from 'lucide-react'
import { IconButton } from '../ui/IconButton'
import './shell.css'

type PanelShellProps = {
  /** 예: 단계 2/4. 단계가 없는 메뉴는 비운다. */
  eyebrow?: string
  title: string
  /** 제목 아래 한 줄 요약 */
  summary?: string
  onCollapse: () => void
  /** 머리 아래 탭 줄 (Tabs) */
  tabs?: ReactNode
  /** 하단 고정 버튼 자리. 주 버튼은 하나만. */
  footer?: ReactNode
  /** 본문 영역에 붙일 클래스 (기존 패널 스타일을 유지할 때) */
  bodyClassName?: string
  children: ReactNode
}

/** 지도 위 왼쪽에 떠 있는 작업 패널 (Figma Panel shell 30:237). 본문만 스크롤된다. */
export function PanelShell({ eyebrow, title, summary, onCollapse, tabs, footer, bodyClassName, children }: PanelShellProps) {
  return <aside className="fw-panel" aria-label={title}>
    <header className="fw-panel__header">
      <div className="fw-panel__heading">
        {eyebrow && <p className="fw-panel__eyebrow">{eyebrow}</p>}
        <h2 className="fw-panel__title">{title}</h2>
        {summary && <p className="fw-panel__summary">{summary}</p>}
      </div>
      <IconButton icon={PanelLeftClose} label="패널 접기" size="sm" tooltipSide="bottom" onClick={onCollapse} />
    </header>
    {tabs && <div className="fw-panel__tabs">{tabs}</div>}
    <div className={['fw-panel__body', bodyClassName].filter(Boolean).join(' ')}>{children}</div>
    {footer && <footer className="fw-panel__footer">{footer}</footer>}
  </aside>
}
