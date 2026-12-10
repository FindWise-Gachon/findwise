import { useId, type ReactNode } from 'react'
import './ui.css'

type SegmentedProps<T extends string> = {
  /** 묶음의 이름 (화면 낭독기용) */
  label: string
  /** 2–4개 */
  options: readonly { value: T; label: ReactNode; disabled?: boolean }[]
  value: T
  onChange: (value: T) => void
  disabled?: boolean
  className?: string
}

/** 2–4개 중 하나. 라디오 묶음이라 방향키로 옮길 수 있다. */
export function Segmented<T extends string>({ label, options, value, onChange, disabled = false, className }: SegmentedProps<T>) {
  const name = useId()
  return <div role="radiogroup" aria-label={label} className={['fw-segmented', className].filter(Boolean).join(' ')}>
    {options.map(option => <label key={option.value} className="fw-segmented__item">
      <input type="radio" name={name} value={option.value} checked={option.value === value} disabled={disabled || option.disabled}
        onChange={() => onChange(option.value)} />
      <span>{option.label}</span>
    </label>)}
  </div>
}
