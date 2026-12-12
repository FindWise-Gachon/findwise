import type { HTMLAttributes } from 'react'
import './ui.css'

type BadgeProps = HTMLAttributes<HTMLSpanElement> & {
  /** 글자색이 바뀌는 것은 warning·danger뿐이다. 나머지는 점 색만 다르다. */
  tone?: 'neutral' | 'accent' | 'success' | 'warning' | 'danger'
  dot?: boolean
}

export function Badge({ tone = 'neutral', dot = true, className, children, ...rest }: BadgeProps) {
  return <span className={['fw-badge', `fw-badge--${tone}`, className].filter(Boolean).join(' ')} {...rest}>
    {dot && <span className="fw-badge__dot" aria-hidden />}
    {children}
  </span>
}
