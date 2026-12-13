import type { HTMLAttributes, ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'
import './ui.css'

type ModeBannerProps = HTMLAttributes<HTMLDivElement> & {
  icon: LucideIcon
  /** 지금 지도에서 무엇을 하면 되는지 */
  children: ReactNode
  /** 오른쪽 보조 글자 (예: Esc 취소) */
  hint?: ReactNode
  /** 넘기면 보조 글자가 누를 수 있는 취소 버튼이 된다. Esc 키 처리는 화면 쪽에서 한다. */
  onCancel?: () => void
}

/** 지도 조작 모드 안내. 한 번에 하나만 띄운다. */
export function ModeBanner({ icon: Icon, children, hint, onCancel, className, ...rest }: ModeBannerProps) {
  return <div role="status" className={['fw-mode-banner', className].filter(Boolean).join(' ')} {...rest}>
    <Icon size={16} strokeWidth={1.5} aria-hidden />
    <p className="fw-mode-banner__message">{children}</p>
    {hint && (onCancel
      ? <button type="button" className="fw-mode-banner__hint" onClick={onCancel}>{hint}</button>
      : <span className="fw-mode-banner__hint">{hint}</span>)}
  </div>
}
