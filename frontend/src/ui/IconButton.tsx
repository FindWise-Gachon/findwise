import type { ButtonHTMLAttributes } from 'react'
import type { LucideIcon } from 'lucide-react'
import { Tooltip, type TooltipSide } from './Tooltip'
import './ui.css'

type IconButtonProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'children' | 'aria-label' | 'aria-pressed' | 'title'> & {
  icon: LucideIcon
  /** 글자가 없으므로 이름이 꼭 필요하다. aria-label과 툴팁에 쓴다. */
  label: string
  /** 툴팁에 함께 보이는 단축키 (예: L) */
  shortcut?: string
  tooltipSide?: TooltipSide
  /** map은 지도 위에 얹는 버튼(흰 면 + 그림자) */
  variant?: 'ghost' | 'outline' | 'map'
  /** md 40(아이콘 20), sm 32(아이콘 16) */
  size?: 'md' | 'sm'
  /** 켜고 끄는 버튼일 때만 넘긴다. aria-pressed로 전달된다. */
  selected?: boolean
}

export function IconButton({ icon: Icon, label, shortcut, tooltipSide, variant = 'ghost', size = 'md', selected, className, type = 'button', ...rest }: IconButtonProps) {
  return <Tooltip label={label} shortcut={shortcut} side={tooltipSide}>
    <button type={type} aria-label={label} aria-pressed={selected} aria-keyshortcuts={shortcut}
      className={['fw-icon-button', `fw-icon-button--${variant}`, `fw-icon-button--${size}`, className].filter(Boolean).join(' ')} {...rest}>
      <Icon size={size === 'md' ? 20 : 16} strokeWidth={1.5} aria-hidden />
    </button>
  </Tooltip>
}
