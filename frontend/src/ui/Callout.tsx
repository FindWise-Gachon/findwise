import type { HTMLAttributes, ReactNode } from 'react'
import { Check, Info, TriangleAlert } from 'lucide-react'
import './ui.css'

const icons = { info: Info, success: Check, warning: TriangleAlert, danger: TriangleAlert }

type CalloutProps = Omit<HTMLAttributes<HTMLDivElement>, 'title'> & {
  tone?: keyof typeof icons
  title: ReactNode
  /** 설명 한두 줄. 없으면 제목만 나온다. */
  children?: ReactNode
}

/** 패널 안 안내·경고. 면은 모든 톤이 같고 톤 색은 아이콘에만 들어간다. */
export function Callout({ tone = 'info', title, className, children, ...rest }: CalloutProps) {
  const Icon = icons[tone]
  return <div className={['fw-callout', `fw-callout--${tone}`, className].filter(Boolean).join(' ')} {...rest}>
    <Icon size={16} strokeWidth={1.5} aria-hidden />
    <div className="fw-callout__text">
      <p className="fw-callout__title">{title}</p>
      {children && <p className="fw-callout__body">{children}</p>}
    </div>
  </div>
}
