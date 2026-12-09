import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Check, ChevronDown } from 'lucide-react'
import './ui.css'

export type SelectOption<T extends string = string> = { value: T; label: string; disabled?: boolean }

type SelectProps<T extends string> = {
  options: readonly SelectOption<T>[]
  value: T
  onChange: (value: T) => void
  /** 상자 위에 보이는 이름. 없으면 aria-label을 넘긴다. */
  label?: string
  'aria-label'?: string
  /** 고른 값이 목록에 없을 때 보이는 글자 */
  placeholder?: string
  disabled?: boolean
  /** 넘기면 폼 제출에 값이 실린다. */
  name?: string
  id?: string
  className?: string
}

/**
 * 직접 그린 선택 상자. 펼치면 Select menu가 화면 맨 위 층에 뜬다.
 * 키보드: ↑↓ Home End로 이동, Enter·Space로 고르기, Esc로 닫기, 글자를 치면 그 글자로 시작하는 항목으로 간다.
 */
export function Select<T extends string>({ options, value, onChange, label, 'aria-label': ariaLabel, placeholder, disabled = false, name, id, className }: SelectProps<T>) {
  const autoId = useId()
  const buttonId = id ?? autoId
  const listId = `${buttonId}-list`
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const button = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const typed = useRef({ text: '', at: 0 })
  const selectedIndex = options.findIndex(option => option.value === value)

  const edge = (direction: 1 | -1) => {
    const indexes = options.map((_, index) => index)
    return (direction === 1 ? indexes : indexes.reverse()).find(index => !options[index].disabled) ?? -1
  }
  const step = (from: number, direction: 1 | -1) => {
    for (let index = from + direction; index >= 0 && index < options.length; index += direction) {
      if (!options[index].disabled) return index
    }
    return from
  }
  const show = (index = selectedIndex) => {
    if (disabled) return
    setActive(index >= 0 && !options[index].disabled ? index : edge(1))
    setOpen(true)
  }
  const choose = (index: number) => {
    const option = options[index]
    if (!option || option.disabled) return
    if (option.value !== value) onChange(option.value)
    setOpen(false)
  }
  const search = (key: string) => {
    const now = Date.now()
    const text = (now - typed.current.at < 500 ? typed.current.text : '') + key.toLowerCase()
    typed.current = { text, at: now }
    const start = text.length > 1 ? Math.max(active, 0) : active + 1
    return options.map((_, index) => (index + start) % options.length)
      .find(index => !options[index].disabled && options[index].label.toLowerCase().startsWith(text)) ?? -1
  }

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    const { key } = event
    const character = key.length === 1 && key !== ' ' && !event.ctrlKey && !event.metaKey && !event.altKey
    if (!open) {
      if (key === 'ArrowDown' || key === 'ArrowUp' || key === 'Enter' || key === ' ') { event.preventDefault(); show() }
      else if (key === 'Home') { event.preventDefault(); show(edge(1)) }
      else if (key === 'End') { event.preventDefault(); show(edge(-1)) }
      else if (character) { const match = search(key); if (match >= 0) { event.preventDefault(); show(match) } }
      return
    }
    if (key === 'Tab') { setOpen(false); return }
    if (key === 'ArrowDown') setActive(step(active, 1))
    else if (key === 'ArrowUp') setActive(step(active, -1))
    else if (key === 'Home') setActive(edge(1))
    else if (key === 'End') setActive(edge(-1))
    else if (key === 'Enter' || key === ' ') choose(active)
    else if (key === 'Escape') { setOpen(false); event.stopPropagation() }
    else if (character) { const match = search(key); if (match >= 0) setActive(match) }
    else return
    event.preventDefault()
  }

  // 열릴 때: 상자 아래(자리가 모자라면 위)에 놓고, 바깥을 누르거나 화면이 움직이면 닫는다.
  useLayoutEffect(() => {
    const menu = list.current
    const trigger = button.current
    if (!open || !menu || !trigger) return
    menu.showPopover?.()
    const rect = trigger.getBoundingClientRect()
    const below = window.innerHeight - rect.bottom
    const up = below < menu.scrollHeight + 16 && rect.top > below
    menu.style.left = `${rect.left}px`
    menu.style.width = `${rect.width}px`
    menu.style.top = up ? 'auto' : `${rect.bottom}px`
    menu.style.bottom = up ? `${window.innerHeight - rect.top}px` : 'auto'
    menu.style.setProperty('--fw-select-room', `${up ? rect.top : below}px`)

    const close = () => setOpen(false)
    const outside = (event: Event) => {
      const target = event.target as Node | null
      if (target && (menu.contains(target) || trigger.contains(target))) return
      close()
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('scroll', outside, true)
    window.addEventListener('resize', close)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('scroll', outside, true)
      window.removeEventListener('resize', close)
    }
  }, [open])

  useEffect(() => {
    if (open && active >= 0) list.current?.children[active]?.scrollIntoView({ block: 'nearest' })
  }, [open, active])

  const selected = options[selectedIndex]
  return <div className={['fw-field', className].filter(Boolean).join(' ')}>
    {label && <label className="fw-field__label" htmlFor={buttonId}>{label}</label>}
    <div className="fw-select">
      <button ref={button} id={buttonId} type="button" role="combobox" className="fw-select__trigger" disabled={disabled}
        aria-label={ariaLabel} aria-haspopup="listbox" aria-expanded={open} aria-controls={open ? listId : undefined}
        aria-activedescendant={open && active >= 0 ? `${listId}-${active}` : undefined}
        onClick={() => open ? setOpen(false) : show()} onKeyDown={onKeyDown} onBlur={() => setOpen(false)}>
        <span className={selected ? 'fw-select__value' : 'fw-select__value fw-select__value--placeholder'}>{selected?.label ?? placeholder}</span>
        <ChevronDown size={16} strokeWidth={1.5} aria-hidden />
      </button>
      {name && <input type="hidden" name={name} value={value} />}
      {open && <ul ref={list} id={listId} role="listbox" popover="manual" className="fw-select__menu" aria-label={label ?? ariaLabel}
        onPointerDown={event => event.preventDefault()}>
        {options.map((option, index) => <li key={option.value} id={`${listId}-${index}`} role="option" className="fw-select__option"
          aria-selected={index === selectedIndex} aria-disabled={option.disabled || undefined} data-active={index === active || undefined}
          onPointerMove={() => { if (!option.disabled) setActive(index) }} onClick={() => choose(index)}>
          <span>{option.label}</span>
          {index === selectedIndex && <Check size={16} strokeWidth={1.5} aria-hidden />}
        </li>)}
      </ul>}
    </div>
  </div>
}
