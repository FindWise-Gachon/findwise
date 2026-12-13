import { useCallback, useState } from 'react'
import { readRadioItems, type RadioItem } from './radio'

/** 사건마다 받은 무전 보고와 처리 기록을 브라우저에 둔다. 서버는 상태를 갖지 않는다. */
const storageKey = (caseKey: string) => `findwise.radio.v1:${caseKey}`

function load(caseKey: string): RadioItem[] {
  if (!caseKey) return []
  try {
    return readRadioItems(JSON.parse(localStorage.getItem(storageKey(caseKey)) ?? '[]'))
  } catch {
    return []
  }
}

export function useRadioItems(caseKey: string) {
  const [state, setState] = useState(() => ({ caseKey, items: load(caseKey) }))
  let current = state
  if (state.caseKey !== caseKey) {
    current = { caseKey, items: load(caseKey) }
    setState(current)
  }
  const update = useCallback((change: (items: RadioItem[]) => RadioItem[]) => {
    setState(previous => {
      const items = change(previous.caseKey === caseKey ? previous.items : load(caseKey))
      if (caseKey) {
        try { localStorage.setItem(storageKey(caseKey), JSON.stringify(items)) } catch { /* 저장 공간이 없으면 이번 화면에서만 유지한다. */ }
      }
      return { caseKey, items }
    })
  }, [caseKey])
  return [current.items, update] as const
}
