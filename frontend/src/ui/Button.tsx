import type { ButtonHTMLAttributes } from 'react'
import type { LucideIcon } from 'lucide-react'
import './ui.css'

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  /** 주 동작(primary)은 한 화면에 하나만 쓴다. */
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger'
  /** md 40, sm 32, xs 26 (칸 이름 줄 오른쪽의 보조 버튼) */
  size?: 'md' | 'sm' | 'xs'
  /** 글자 앞에 붙는 lucide 아이콘 */
  icon?: LucideIcon
}

export function Button({ variant = 'secondary', size = 'md', icon: Icon, className, type = 'button', children, ...rest }: ButtonProps) {
  return <button type={type} className={['fw-button', `fw-button--${variant}`, `fw-button--${size}`, className].filter(Boolean).join(' ')} {...rest}>
    {Icon && <Icon size={16} strokeWidth={1.5} aria-hidden />}
    {children}
  </button>
}
