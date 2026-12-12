import { useId, useState, type ReactNode } from 'react'
import { ChevronDown } from 'lucide-react'
import './ui.css'

type DisclosureProps = {
  label: ReactNode
  /** 처음부터 펼쳐 둘지 (직접 관리하지 않을 때) */
  defaultOpen?: boolean
  /** 넘기면 펼침 상태를 바깥에서 관리한다. */
  open?: boolean
  onOpenChange?: (open: boolean) => void
  className?: string
  children: ReactNode
}

/** 접히는 묶음. 머리를 누르면 펼쳐지고, 접힌 내용은 그리지 않는다. */
export function Disclosure({ label, defaultOpen = false, open, onOpenChange, className, children }: DisclosureProps) {
  const id = useId()
  const [inner, setInner] = useState(defaultOpen)
  const expanded = open ?? inner
  const toggle = () => {
    setInner(!expanded)
    onOpenChange?.(!expanded)
  }
  return <div className={['fw-disclosure', className].filter(Boolean).join(' ')}>
    <button type="button" className="fw-disclosure__header" aria-expanded={expanded} aria-controls={expanded ? `${id}-content` : undefined} onClick={toggle}>
      <span>{label}</span>
      <ChevronDown size={16} strokeWidth={1.5} aria-hidden />
    </button>
    {expanded && <div id={`${id}-content`} className="fw-disclosure__content">{children}</div>}
  </div>
}
