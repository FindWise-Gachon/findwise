import { useId, type InputHTMLAttributes, type ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'
import './ui.css'

type TextFieldProps = InputHTMLAttributes<HTMLInputElement> & {
  label: string
  /** 입력칸 아래 도움말 */
  helper?: ReactNode
  /** 있으면 오류 상태가 되고 도움말 자리에 이 문구가 나온다. */
  error?: ReactNode
  /** 입력칸 앞에 붙는 lucide 아이콘 (clock, map-pin 등) */
  icon?: LucideIcon
}

export function TextField({ label, helper, error, icon: Icon, id, className, ...rest }: TextFieldProps) {
  const autoId = useId()
  const inputId = id ?? autoId
  const note = error || helper
  return <div className={['fw-field', error ? 'fw-field--error' : '', className].filter(Boolean).join(' ')}>
    <label className="fw-field__label" htmlFor={inputId}>{label}</label>
    <div className="fw-field__control">
      {Icon && <Icon size={16} strokeWidth={1.5} aria-hidden />}
      <input id={inputId} className="fw-field__input" aria-invalid={error ? true : undefined}
        aria-describedby={note ? `${inputId}-note` : undefined} {...rest} />
    </div>
    {note && <p id={`${inputId}-note`} className="fw-field__note">{note}</p>}
  </div>
}
