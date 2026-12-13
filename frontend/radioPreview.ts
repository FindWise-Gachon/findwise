import { execFile } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import type { IncomingMessage, ServerResponse } from 'node:http'
import type { Plugin } from 'vite'
import { defaultRegionId, findRegion } from './src/map/regions.ts'
import { gridManifest } from './src/map/grid.ts'

/**
 * 개발 서버에서 다연님 무전 함수(api/radio.py, api/transcribe.py)와 같은 일을 한다.
 * 배포(Vercel)에서는 api/*.py가 직접 받으므로 이 플러그인은 `npm run dev`에서만 쓴다.
 * 키(SONIOX_API_KEY, OPENAI_API_KEY)는 셸 환경 변수나 frontend/.env.local에서 읽어 Python에 넘기기만 한다.
 */
const backendPath = fileURLToPath(new URL('../backend/', import.meta.url))
const radioLimit = 64 * 1024
const audioLimit = 4 * 1024 * 1024
const transcribeScript = [
  'import json, sys',
  'from app.radio.soniox_probe import ProbeError',
  'from app.radio_transcribe import TranscribeInputError, transcribe',
  'try:',
  '    print(json.dumps(transcribe(sys.stdin.buffer.read(), sys.argv[1]), ensure_ascii=False))',
  'except TranscribeInputError as error:',
  '    print(json.dumps({"error": str(error), "status": 422}, ensure_ascii=False))',
  'except ProbeError:',
  '    print(json.dumps({"error": "변환 서비스에 문제가 있습니다. 잠시 뒤 다시 시도해 주세요.", "status": 502}, ensure_ascii=False))',
].join('\n')

type Send = (status: number, payload: unknown) => void

function sender(response: ServerResponse): Send {
  return (status, payload) => {
    if (response.destroyed || response.headersSent) return
    response.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
    response.end(typeof payload === 'string' ? payload : JSON.stringify(payload))
  }
}

function sameSite(request: IncomingMessage) {
  const origin = request.headers.origin
  return !origin || origin === `http://${request.headers.host}` || origin === `https://${request.headers.host}`
}

async function readBody(request: IncomingMessage, limit: number) {
  const chunks: Buffer[] = []
  let size = 0
  for await (const chunk of request) {
    size += chunk.length
    if (size > limit) return null
    chunks.push(chunk)
  }
  return Buffer.concat(chunks)
}

function runPython(python: string, args: string[], input: Buffer | string, env: NodeJS.ProcessEnv, timeout: number) {
  return new Promise<string>((resolve, reject) => {
    const child = execFile(python, args, { cwd: backendPath, env, timeout, maxBuffer: 2 * 1024 * 1024, encoding: 'utf8' },
      (error, stdout) => error ? reject(error) : resolve(stdout))
    child.stdin?.on('error', () => { /* 결과 콜백이 조기 종료를 처리한다. */ })
    child.stdin?.end(input)
  })
}

export function radioPreview(python: string, keys: Record<string, string>): Plugin {
  return {
    name: 'findwise-radio-preview',
    configureServer(server) {
      const env: NodeJS.ProcessEnv = { ...process.env, ...keys, PYTHONIOENCODING: 'utf-8' }
      server.middlewares.use(server.config.base + 'api/radio', async (request, response) => {
        const send = sender(response)
        if (request.method !== 'POST') return send(405, { error: 'POST 요청이 필요합니다.' })
        if (!sameSite(request)) return send(403, { error: '같은 사이트에서 요청해 주세요.' })
        if ((request.headers['content-type'] ?? '').split(';')[0].trim() !== 'application/json') return send(400, { error: '모델 입력 형식을 확인해 주세요.' })
        const region = findRegion(new URL(request.url ?? '/', 'http://localhost').searchParams.get('region') ?? defaultRegionId)
        if (!region) return send(400, { error: '작업 지역을 확인해 주세요.' })
        const body = await readBody(request, radioLimit)
        if (!body) return send(413, { error: '요청이 너무 큽니다.' })
        let payload: Record<string, unknown>
        try {
          payload = JSON.parse(body.toString('utf8'))
          if (!payload || typeof payload !== 'object' || Array.isArray(payload)) throw new Error()
        } catch {
          return send(400, { error: '모델 입력을 읽을 수 없습니다.' })
        }
        // 배포 함수와 같은 모양으로 받되, 격자는 화면이 보낸 값 대신 서버가 아는 지역 격자를 쓴다.
        delete payload.grid
        try {
          const stdout = await runPython(python, ['-B', '-m', 'app.radio_preview', JSON.stringify(gridManifest(region.grid))],
            JSON.stringify(payload), env, 60_000)
          send(typeof JSON.parse(stdout)?.error === 'string' ? 422 : 200, stdout)
        } catch (error) {
          server.config.logger.error(`radio preview failed: ${(error as NodeJS.ErrnoException).code ?? 'Python process error'}`)
          send(503, { error: '무전 해석을 실행하지 못했습니다. 백엔드 Python 환경을 확인해 주세요.' })
        }
      })
      server.middlewares.use(server.config.base + 'api/transcribe', async (request, response) => {
        const send = sender(response)
        if (request.method !== 'POST') return send(405, { error: 'POST 요청이 필요합니다.' })
        if (!sameSite(request)) return send(403, { error: '같은 사이트에서 요청해 주세요.' })
        if (!env.SONIOX_API_KEY) return send(503, { error: '변환 서비스 키가 없습니다. SONIOX_API_KEY를 frontend/.env.local이나 환경 변수에 넣어 주세요.' })
        const type = (request.headers['content-type'] ?? '').split(';')[0].trim()
        if (!/^(audio|video)\/[\w.+-]+$/.test(type)) return send(415, { error: '지원하지 않는 녹음 형식입니다.' })
        const audio = await readBody(request, audioLimit)
        if (!audio) return send(413, { error: '녹음이 너무 큽니다. 더 짧게 녹음해 주세요.' })
        if (!audio.length) return send(400, { error: '녹음이 비어 있습니다.' })
        try {
          const stdout = await runPython(python, ['-B', '-c', transcribeScript, type], audio, env, 70_000)
          const result = JSON.parse(stdout)
          send(typeof result?.error === 'string' ? result.status ?? 422 : 200, typeof result?.error === 'string' ? { error: result.error } : result)
        } catch (error) {
          server.config.logger.error(`transcribe failed: ${(error as NodeJS.ErrnoException).code ?? 'Python process error'}`)
          send(503, { error: '녹음을 변환하지 못했습니다. 백엔드 Python 환경을 확인해 주세요.' })
        }
      })
    },
  }
}
