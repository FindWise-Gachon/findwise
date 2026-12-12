/**
 * 24시간제 시각 입력을 HH:MM 모양으로 맞춘다. 숫자만 쳐도 콜론이 들어간다.
 * - "10" → "10:", "1030" → "10:30", "9" → "09:" (3–9로 시작하면 한 자리 시), "25" → "02:5"
 * - 분의 첫 자리가 6–9면 받지 않는다.
 * - 지우는 중(previous보다 짧아짐)에는 끝 콜론을 다시 붙이지 않는다.
 */
export function formatClockInput(next: string, previous = ''): string {
  const deleting = next.length < previous.length
  const colon = next.indexOf(':')
  let digits = next.replace(/\D/g, '')
  if (colon === 1 && /^\d/.test(next)) digits = '0' + digits
  else if (/^[3-9]/.test(digits)) digits = '0' + digits
  // 24 이상이면 첫 자리를 한 자리 시로 본다 (25 → 02:5)
  if (digits.length >= 2 && Number(digits.slice(0, 2)) > 23) digits = '0' + digits
  // 분의 첫 자리는 0–5만 받는다
  if (digits.length >= 3 && digits[2] > '5') digits = digits.slice(0, 2)
  digits = digits.slice(0, 4)
  if (digits.length > 2) return `${digits.slice(0, 2)}:${digits.slice(2)}`
  if (digits.length === 2 && !deleting) return `${digits}:`
  return digits
}

/** 완성된 HH:MM인지 (00:00–23:59) */
export const clockPattern = '([01][0-9]|2[0-3]):[0-5][0-9]'
export const isClock = (value: string) => new RegExp(`^${clockPattern}$`).test(value)
