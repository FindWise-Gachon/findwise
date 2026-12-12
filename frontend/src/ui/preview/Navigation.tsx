import { useState } from 'react'
import { Button } from '../Button'
import { Disclosure } from '../Disclosure'
import { TabPanel, Tabs } from '../Tabs'

const incidentTabs = [{ value: 'facts', label: '확인 정보' }, { value: 'flow', label: '사건 흐름' }] as const
const reportTabs = [{ value: 'entry', label: '보고 작성' }, { value: 'records', label: '승인 기록 2' }] as const
const analysisTabs = [{ value: 'conditions', label: '조건' }, { value: 'result', label: '결과' }, { value: 'compare', label: '비교' }] as const

export function NavigationPreview() {
  const [incident, setIncident] = useState<typeof incidentTabs[number]['value']>('facts')
  const [report, setReport] = useState<typeof reportTabs[number]['value']>('entry')
  const [analysis, setAnalysis] = useState<typeof analysisTabs[number]['value']>('result')
  return <>
    <section className="preview-section">
      <h2>Tabs</h2>
      <p>패널 폭(380) 안에 놓았습니다. 눌러서 바꾸거나, Tab으로 초점을 옮긴 뒤 ←→·Home·End로 옮깁니다.</p>
      <div className="preview-row preview-row--top">
        <div className="preview-panel">
          <Tabs id="preview-incident" label="사건" tabs={incidentTabs} value={incident} onChange={setIncident} />
          <TabPanel className="preview-panel-body" tabsId="preview-incident" value={incident}>
            {incident === 'facts' ? '마지막 확인 위치, 확인 시각, 단서 목록이 들어갑니다.' : '단서·보고·조건 변경이 시간순으로 들어갑니다.'}
          </TabPanel>
        </div>
        <div className="preview-panel">
          <Tabs id="preview-report" label="현장 보고" tabs={reportTabs} value={report} onChange={setReport} />
          <TabPanel className="preview-panel-body" tabsId="preview-report" value={report}>
            {report === 'entry' ? '보고 유형, 무전 내용, 위치가 들어갑니다.' : '승인 대기 카드와 기록 목록이 들어갑니다.'}
          </TabPanel>
        </div>
        <div className="preview-panel">
          <Tabs id="preview-analysis" label="분석" tabs={analysisTabs} value={analysis} onChange={setAnalysis} />
          <TabPanel className="preview-panel-body" tabsId="preview-analysis" value={analysis}>
            {analysis === 'conditions' ? '분석 모델과 통행 조건이 들어갑니다.' : analysis === 'result' ? '실행 요약 행이 들어갑니다.' : '최근 실행 목록이 들어갑니다.'}
          </TabPanel>
        </div>
      </div>
    </section>

    <section className="preview-section">
      <h2>Accordion header</h2>
      <p>접힘과 펼침. 머리를 누르거나 Enter·Space로 바꿉니다.</p>
      <div className="preview-row preview-row--top">
        <div className="preview-cell-wide">
          <Disclosure label="결과 가져오기">
            <div className="preview-row">
              <Button size="xs">열기</Button>
              <Button size="xs">보기</Button>
            </div>
          </Disclosure>
          <Disclosure label="자료 추가·백업" defaultOpen>
            <div className="preview-row">
              <Button size="xs">자료 추가</Button>
              <Button size="xs">백업</Button>
            </div>
          </Disclosure>
        </div>
      </div>
    </section>
  </>
}
