import type { InputHTMLAttributes, ReactNode } from 'react'
import './ui.css'

type SwitchProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'role'> & {
  children: ReactNode
}

/** 켜는 순간 바로 반영되는 설정 하나에 쓴다. */
export function Switch({ className, children, ...rest }: SwitchProps) {
  return <label className={['fw-switch', className].filter(Boolean).join(' ')}>
    <input type="checkbox" role="switch" {...rest} />
    <span className="fw-switch__track" aria-hidden />
    <span>{children}</span>
  </label>
}
