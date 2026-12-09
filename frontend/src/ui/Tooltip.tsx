import type { ReactNode } from 'react'
import './ui.css'

export type TooltipSide = 'top' | 'bottom' | 'left' | 'right'

type TooltipProps = {
  label: ReactNode
  /** 단축키 (예: L) */
  shortcut?: string
  side?: TooltipSide
  className?: string
  /** 설명할 컨트롤 하나. 이름(aria-label 등)은 컨트롤이 직접 가진다. */
  children: ReactNode
}

/** 마우스를 올리거나 키보드 초점이 가면 뜨는 짧은 설명. 보이는 용도라 화면 낭독기에는 숨긴다. */
export function Tooltip({ label, shortcut, side = 'bottom', className, children }: TooltipProps) {
  return <span className={['fw-tooltip', `fw-tooltip--${side}`, className].filter(Boolean).join(' ')}>
    {children}
    <span className="fw-tooltip__bubble" aria-hidden>
      {label}
      {shortcut && <span className="fw-tooltip__shortcut">{shortcut}</span>}
    </span>
  </span>
}
