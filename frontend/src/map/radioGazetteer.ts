import seorak from '../../../data/samples/radio-gazetteer-seorak.json'

/** 무전 해석(extract)에 보낼 구역명 사전. 사전이 없는 지역은 undefined → 상대 위치("북쪽 300m")만 해석된다 */
const gazetteers: Record<string, unknown> = {
  'seorak-20km': seorak,
}

export const radioGazetteer = (regionId: string) => gazetteers[regionId]
