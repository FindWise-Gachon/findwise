import { useEffect, useId, useRef, type ReactNode } from 'react'
import { Button } from './Button'
import './ui.css'

type ConfirmDialogProps = {
  open: boolean
  title: ReactNode
  /** 무엇이 사라지고 무엇이 남는지 */
  children?: ReactNode
  /** 무엇을 하는지 보이는 말 (예: 지역 바꾸기, 삭제) */
  confirmLabel: string
  cancelLabel?: string
  /** 삭제처럼 되돌릴 수 없는 일은 danger */
  confirmVariant?: 'primary' | 'danger'
  onConfirm: () => void
  /** 취소 버튼, Esc, 바깥 누름 */
  onCancel: () => void
}

/** 삭제·확정 전 확인. 네이티브 dialog라 초점이 안에 갇히고 Esc로 닫힌다. */
export function ConfirmDialog({ open, title, children, confirmLabel, cancelLabel = '취소', confirmVariant = 'primary', onConfirm, onCancel }: ConfirmDialogProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    const element = dialog.current
    if (!element) return
    if (open && !element.open) element.showModal()
    if (!open && element.open) element.close()
  }, [open])
  return <dialog ref={dialog} className="fw-dialog" aria-labelledby={`${id}-title`} aria-describedby={children ? `${id}-body` : undefined}
    onCancel={event => { event.preventDefault(); onCancel() }}
    onClick={event => { if (event.target === event.currentTarget) onCancel() }}>
    <h2 id={`${id}-title`} className="fw-dialog__title">{title}</h2>
    {children && <p id={`${id}-body`} className="fw-dialog__body">{children}</p>}
    <div className="fw-dialog__actions">
      <Button variant="ghost" onClick={onCancel}>{cancelLabel}</Button>
      <Button variant={confirmVariant} onClick={onConfirm}>{confirmLabel}</Button>
    </div>
  </dialog>
}
