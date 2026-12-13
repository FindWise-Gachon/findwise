import { useState } from 'react'
import { Layers, MapPin, Ruler, Scan } from 'lucide-react'
import { Button } from '../Button'
import { Callout } from '../Callout'
import { ConfirmDialog } from '../ConfirmDialog'
import { IconButton } from '../IconButton'
import { ModeBanner } from '../ModeBanner'
import { StaleBanner } from '../StaleBanner'
import { Tooltip } from '../Tooltip'

export function FeedbackPreview() {
  const [confirm, setConfirm] = useState<'region' | 'delete' | null>(null)
  const [log, setLog] = useState('아직 누른 것이 없습니다.')
  return <>
    <section className="preview-section">
      <h2>Callout</h2>
      <p>Tone 4. 면은 모두 같고 톤 색은 아이콘에만 들어갑니다. 마지막은 제목만 있는 경우입니다.</p>
      <div className="preview-row preview-row--top">
        <Callout className="preview-cell-wide" title="입력이 더 필요합니다">마지막 확인 위치와 시각을 넣으면 분석할 수 있습니다.</Callout>
        <Callout className="preview-cell-wide" tone="success" title="보고를 반영했습니다">구역 B 확률이 32%에서 18%로 내려갔습니다.</Callout>
        <Callout className="preview-cell-wide" tone="warning" title="경사 데이터가 일부 비어 있습니다">북동쪽 사면은 경사 없이 계산했습니다.</Callout>
        <Callout className="preview-cell-wide" tone="danger" title="분석하지 못했습니다">분석 범위가 작업 지역 밖에 있습니다.</Callout>
        <Callout className="preview-cell-wide" tone="warning" title="유형은 자동 제안입니다. 수정에서 확인하세요" />
      </div>
    </section>

    <section className="preview-section">
      <h2>Stale banner</h2>
      <p>버튼 있음, 버튼 없음(패널 하단 버튼이 이미 다시 계산일 때).</p>
      <div className="preview-row preview-row--top">
        <StaleBanner className="preview-cell-wide" onRerun={() => setLog('다시 계산을 눌렀습니다.')}>통행 조건이 바뀌었습니다</StaleBanner>
        <StaleBanner className="preview-cell-wide">마지막 확인 정보가 바뀌었습니다</StaleBanner>
      </div>
    </section>

    <section className="preview-section">
      <h2>Mode banner</h2>
      <p>지도 위 안내 띠. 취소 동작을 넘기면 오른쪽 글자가 누를 수 있는 버튼이 됩니다.</p>
      <div className="preview-row preview-map">
        <ModeBanner icon={MapPin} hint="Esc 취소">지도를 눌러 마지막 확인 위치를 지정하세요</ModeBanner>
        <ModeBanner icon={Scan} hint="Esc 취소" onCancel={() => setLog('구역 그리기를 취소했습니다.')}>반대쪽 모서리를 누르세요</ModeBanner>
        <ModeBanner icon={Ruler}>지도를 눌러 측정할 지점을 추가하세요</ModeBanner>
      </div>
    </section>

    <section className="preview-section">
      <h2>Confirm dialog</h2>
      <p>버튼을 누르면 열립니다. Tab은 대화상자 안에서만 돌고, Esc·취소·바깥 누름으로 닫힙니다.</p>
      <div className="preview-row">
        <Button onClick={() => setConfirm('region')}>지역 바꾸기 확인 열기</Button>
        <Button variant="danger" onClick={() => setConfirm('delete')}>삭제 확인 열기</Button>
        <span className="preview-label">{log}</span>
      </div>
      <ConfirmDialog open={confirm === 'region'} title="작업 지역을 북한산으로 바꿀까요?" confirmLabel="지역 바꾸기"
        onCancel={() => { setConfirm(null); setLog('지역 바꾸기를 취소했습니다.') }}
        onConfirm={() => { setConfirm(null); setLog('지역을 바꿨습니다.') }}>
        저장되지 않은 분석 결과, 후보 구역 3개, 거리 측정 2개가 사라집니다. 승인된 보고와 지도 마커는 남습니다.
      </ConfirmDialog>
      <ConfirmDialog open={confirm === 'delete'} title="후보 구역 2를 삭제할까요?" confirmLabel="삭제" confirmVariant="danger"
        onCancel={() => { setConfirm(null); setLog('삭제를 취소했습니다.') }}
        onConfirm={() => { setConfirm(null); setLog('후보 구역 2를 삭제했습니다.') }} />
    </section>

    <section className="preview-section">
      <h2>Tooltip</h2>
      <p>마우스를 올리거나 Tab으로 초점을 옮기면 뜹니다. 아이콘 버튼에는 기본으로 붙습니다. 방향은 아래, 위, 오른쪽, 왼쪽 순서입니다.</p>
      <div className="preview-row preview-tooltips">
        <IconButton variant="outline" icon={Layers} label="레이어" shortcut="L" />
        <IconButton variant="outline" icon={Ruler} label="거리 측정" tooltipSide="top" />
        <IconButton variant="outline" icon={MapPin} label="확인 위치" tooltipSide="right" />
        <IconButton variant="outline" icon={Scan} label="구역 그리기" shortcut="A" tooltipSide="left" />
        <Tooltip label="승인한 보고만 반영합니다" side="top"><Button size="sm">글자 버튼에 붙인 툴팁</Button></Tooltip>
      </div>
    </section>
  </>
}
