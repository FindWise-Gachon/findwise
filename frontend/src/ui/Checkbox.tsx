import type { InputHTMLAttributes, ReactNode } from 'react'
import { Check } from 'lucide-react'
import './ui.css'

type CheckboxProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> & {
  /** 일부만 켜진 상태 (가로 막대) */
  mixed?: boolean
  children: ReactNode
}

export function Checkbox({ mixed = false, className, children, ...rest }: CheckboxProps) {
  return <label className={['fw-checkbox', className].filter(Boolean).join(' ')}>
    <input type="checkbox" ref={element => { if (element) element.indeterminate = mixed }} {...rest} />
    <span className="fw-checkbox__box" aria-hidden>
      <Check size={14} strokeWidth={1.5} />
      <span className="fw-checkbox__bar" />
    </span>
    <span>{children}</span>
  </label>
}
