import { readFile } from 'node:fs/promises'
import type { Plugin } from 'vite'
import { regions, type Region } from './src/map/regions.ts'
import { assertTimelineGrid, readTimeline } from './src/map/timeline.ts'

// Only explicitly registered public demos are emitted. No arbitrary dataset path is accepted.
export async function loadModelDemo(region: Region) {
  if (!region.modelDemo) throw new Error('이 지역에는 등록된 ABM 데모가 없습니다.')
  const root = new URL(`../data/demo/${region.modelDemo.directory}/`, import.meta.url)
  const [grid, timeline, metadata] = await Promise.all(['grid', 'timeline', 'metadata'].map(async name =>
    JSON.parse(await readFile(new URL(`${name}.json`, root), 'utf8'))))
  const source = metadata.probability_metadata
  assertTimelineGrid(grid, region.grid)
  assertTimelineGrid(source.grid, region.grid)
  if (source.model_version !== timeline.model_version ||
      JSON.stringify(metadata.case.ipp_lonlat) !== JSON.stringify(timeline.lkp) ||
      metadata.case.reference_utc !== timeline.last_seen_utc || metadata.case.reference_kind !== timeline.reference_kind ||
      metadata.case.ipp_type !== timeline.ipp_type) throw new Error('ABM 데모의 입력·출력 메타데이터가 일치하지 않습니다.')
  const document = { ...timeline, grid, abm_simulation: { schema_version: 1,
    num_agents: source.num_agents, master_seed: source.master_seed, run_id: source.run_id, pmf: source.pmf } }
  readTimeline(document, region.grid)
  return document
}

export function modelAssets(): Plugin {
  const demos = Object.values(regions).filter(region => region.modelDemo)
  return {
    name: 'findwise-model-demos',
    configureServer(server) {
      for (const region of demos) {
        server.middlewares.use(server.config.base + 'models/' + region.modelDemo!.asset, async (request, response, next) => {
          if (new URL(request.url || '/', 'http://localhost').pathname !== '/') return next()
          response.setHeader('Content-Type', 'application/json; charset=utf-8')
          try { response.end(JSON.stringify(await loadModelDemo(region))) }
          catch { response.statusCode = 503; response.end(JSON.stringify({ error: '등록된 ABM 데모를 준비하지 못했습니다.' })) }
        })
      }
    },
    async generateBundle() {
      for (const region of demos) {
        this.emitFile({ type: 'asset', fileName: 'models/' + region.modelDemo!.asset,
          source: JSON.stringify(await loadModelDemo(region)) })
      }
    },
  }
}
