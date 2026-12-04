import { useEffect, useState } from 'react'
import { analysisGrid, region } from './config'
import { readAnalysisStatus, type AnalysisStatus } from './analysisStatus'

export function useAnalysisStatus() {
  const [status, setStatus] = useState<AnalysisStatus>({ state: import.meta.env.DEV ? 'loading' : 'unavailable',
    message: import.meta.env.DEV ? '분석용 고도 자료를 확인하고 있습니다.' : '분석 자료 확인은 모델 실행 서버에서 지원합니다.' })
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    if (!import.meta.env.DEV) return
    let active = true
    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 12_000)
    async function check() {
      try {
        const response = await fetch(`${import.meta.env.BASE_URL}api/analysis-status?region=${region.id}`, { signal: controller.signal })
        const payload = await response.json()
        if (!response.ok) throw new Error(typeof payload?.error === 'string' ? payload.error : '분석 자료를 확인하지 못했습니다.')
        const next = readAnalysisStatus(payload, analysisGrid)
        if (active) setStatus(next)
      } catch {
        if (active) setStatus({ state: 'error', message: '분석용 고도 자료를 확인하지 못했습니다. 자료 다시 확인을 눌러 주세요.' })
      } finally {
        clearTimeout(timeout)
      }
    }
    void check()
    return () => { active = false; clearTimeout(timeout); controller.abort() }
  }, [revision])
  return { status, refresh: () => {
    if (!import.meta.env.DEV) return
    setStatus({ state: 'loading', message: '분석용 고도 자료를 확인하고 있습니다.' })
    setRevision(value => value + 1)
  } }
}
