import type { HTMLAttributes, ReactNode } from 'react'
import { History } from 'lucide-react'
import { Button } from './Button'
import './ui.css'

type StaleBannerProps = HTMLAttributes<HTMLDivElement> & {
  /** 무엇이 바뀌었는지 (예: 통행 조건이 바뀌었습니다) */
  children: ReactNode
  /** 없으면 버튼을 그리지 않는다. 패널 하단 버튼이 이미 다시 계산일 때 뺀다. */
  onRerun?: () => void
  rerunLabel?: string
  rerunDisabled?: boolean
}

/** 입력이 바뀌어 지금 결과가 오래됐음을 알린다. */
export function StaleBanner({ children, onRerun, rerunLabel = '다시 계산', rerunDisabled, className, ...rest }: StaleBannerProps) {
  return <div className={['fw-stale-banner', className].filter(Boolean).join(' ')} {...rest}>
    <History size={16} strokeWidth={1.5} aria-hidden />
    <p className="fw-stale-banner__message">{children}</p>
    {onRerun && <Button size="sm" onClick={onRerun} disabled={rerunDisabled}>{rerunLabel}</Button>}
  </div>
}
