import type { HTMLAttributes, KeyboardEvent, ReactNode } from 'react'
import './ui.css'

type TabsProps<T extends string> = {
  /** 탭과 TabPanel을 잇는 이름. 같은 값을 TabPanel의 tabsId에 넘긴다. */
  id: string
  /** 탭 묶음의 이름 (화면 낭독기용) */
  label: string
  /** 이름은 명사로. 대기 개수는 이름 뒤에 숫자만 붙인다 (예: 승인 기록 2). */
  tabs: readonly { value: T; label: ReactNode }[]
  value: T
  onChange: (value: T) => void
  className?: string
}

/** 패널 안 하위 화면 전환. ←→ Home End로 옮기면 바로 그 탭이 열린다. */
export function Tabs<T extends string>({ id, label, tabs, value, onChange, className }: TabsProps<T>) {
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const index = tabs.findIndex(tab => tab.value === value)
    const next = event.key === 'ArrowRight' ? (index + 1) % tabs.length
      : event.key === 'ArrowLeft' ? (index - 1 + tabs.length) % tabs.length
      : event.key === 'Home' ? 0
      : event.key === 'End' ? tabs.length - 1
      : -1
    if (next < 0) return
    event.preventDefault()
    onChange(tabs[next].value)
    event.currentTarget.querySelectorAll<HTMLElement>('[role="tab"]')[next]?.focus()
  }
  return <div role="tablist" aria-label={label} className={['fw-tabs', className].filter(Boolean).join(' ')} onKeyDown={onKeyDown}>
    {tabs.map(tab => <button key={tab.value} type="button" role="tab" className="fw-tab" id={`${id}-tab-${tab.value}`}
      aria-selected={tab.value === value} aria-controls={`${id}-panel-${tab.value}`} tabIndex={tab.value === value ? 0 : -1}
      onClick={() => onChange(tab.value)}>{tab.label}</button>)}
  </div>
}

type TabPanelProps = HTMLAttributes<HTMLDivElement> & {
  tabsId: string
  /** 이 내용이 속한 탭의 value. 지금 고른 탭의 내용만 그린다. */
  value: string
}

export function TabPanel({ tabsId, value, className, children, ...rest }: TabPanelProps) {
  return <div role="tabpanel" id={`${tabsId}-panel-${value}`} aria-labelledby={`${tabsId}-tab-${value}`} tabIndex={0}
    className={['fw-tab-panel', className].filter(Boolean).join(' ')} {...rest}>{children}</div>
}
