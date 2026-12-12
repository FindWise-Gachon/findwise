import { useState, type CSSProperties } from 'react'
import { Layers, Paperclip, Play, RotateCw, Ruler, Trash2, X } from 'lucide-react'
import { Badge } from '../Badge'
import { Button } from '../Button'
import { IconButton } from '../IconButton'
import { FeedbackPreview } from './Feedback'
import { InputsPreview } from './Inputs'
import { NavigationPreview } from './Navigation'

const buttonVariants = ['primary', 'secondary', 'ghost', 'danger'] as const
const buttonSizes = [['md', 'Medium 40'], ['sm', 'Small 32'], ['xs', 'XSmall 26']] as const
const buttonText = { primary: '분석 실행', secondary: '다시 해석', ghost: '구역 그리기', danger: '삭제' }
const buttonIcon = { primary: Play, secondary: RotateCw, ghost: Ruler, danger: Trash2 }

const iconVariants = ['ghost', 'outline', 'map'] as const
const iconSizes = [['md', 'Medium 40'], ['sm', 'Small 32']] as const

export function Preview() {
  const [dark, setDark] = useState(false)
  const [layers, setLayers] = useState(true)
  return <main className="preview" data-theme={dark ? 'dark' : undefined}>
    <header className="preview-head">
      <div>
        <h1>FindWise 컴포넌트 미리보기</h1>
        <p>마우스를 올리거나 Tab으로 초점을 옮겨 Hover·Focus 상태를 확인합니다.</p>
      </div>
      <div className="preview-theme">
        <Button size="sm" variant={dark ? 'ghost' : 'secondary'} aria-pressed={!dark} onClick={() => setDark(false)}>Light</Button>
        <Button size="sm" variant={dark ? 'secondary' : 'ghost'} aria-pressed={dark} onClick={() => setDark(true)}>Dark</Button>
      </div>
    </header>

    <section className="preview-section">
      <h2>Button</h2>
      <p>Style 4 × Size 3. 줄마다 기본, 아이콘, 비활성 순서입니다.</p>
      <div className="preview-grid" style={{ '--preview-columns': buttonSizes.length } as CSSProperties}>
        <span />
        {buttonSizes.map(([, name]) => <span key={name} className="preview-column">{name}</span>)}
        {buttonVariants.map(variant => [
          <span key={variant} className="preview-label">{variant}</span>,
          ...buttonSizes.map(([size]) => <div key={variant + size} className="preview-row">
            <Button variant={variant} size={size}>{buttonText[variant]}</Button>
            <Button variant={variant} size={size} icon={buttonIcon[variant]}>{buttonText[variant]}</Button>
            <Button variant={variant} size={size} disabled>{buttonText[variant]}</Button>
          </div>),
        ])}
      </div>
    </section>

    <section className="preview-section">
      <h2>Icon button</h2>
      <p>Style 3 × Size 2. 줄마다 기본, 선택됨, 비활성 순서입니다. Map은 지도 바탕색 위에 놓았습니다.</p>
      <div className="preview-grid" style={{ '--preview-columns': iconSizes.length } as CSSProperties}>
        <span />
        {iconSizes.map(([, name]) => <span key={name} className="preview-column">{name}</span>)}
        {iconVariants.map(variant => [
          <span key={variant} className="preview-label">{variant}</span>,
          ...iconSizes.map(([size]) => <div key={variant + size} className={variant === 'map' ? 'preview-row preview-map' : 'preview-row'}>
            <IconButton variant={variant} size={size} icon={X} label="닫기" />
            <IconButton variant={variant} size={size} icon={Layers} label="레이어" selected={layers} onClick={() => setLayers(!layers)} />
            <IconButton variant={variant} size={size} icon={Paperclip} label="파일 첨부" disabled />
          </div>),
        ])}
      </div>
    </section>

    <section className="preview-section">
      <h2>Badge</h2>
      <p>점과 글자만 있습니다. 글자색이 바뀌는 것은 Warning과 Danger뿐입니다.</p>
      <div className="preview-grid" style={{ '--preview-columns': 1 } as CSSProperties}>
        <span className="preview-label">점 있음</span>
        <div className="preview-row">
          <Badge>저장됨</Badge>
          <Badge tone="accent">지금 결과</Badge>
          <Badge tone="success">반영됨</Badge>
          <Badge tone="warning">검토 대기</Badge>
          <Badge tone="danger">통행 불가</Badge>
        </div>
        <span className="preview-label">점 없음</span>
        <div className="preview-row">
          <Badge dot={false}>저장됨</Badge>
          <Badge tone="warning" dot={false}>검토 대기</Badge>
          <Badge tone="danger" dot={false}>통행 불가</Badge>
        </div>
      </div>
    </section>
    <InputsPreview />
    <FeedbackPreview />
    <NavigationPreview />
  </main>
}

