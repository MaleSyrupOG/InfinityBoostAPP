export type Region = 'eu' | 'us' | 'kr' | 'tw'

export const REGIONS: Region[] = ['eu', 'us', 'kr', 'tw']

export const REGION_LABELS: Record<Region, string> = {
  eu: 'EU',
  us: 'US',
  kr: 'KR',
  tw: 'TW',
}

export function getRegionPrice(service: { price_eu: number; price_us: number; price_kr: number; price_tw: number }, region: Region): number {
  switch (region) {
    case 'eu': return service.price_eu
    case 'us': return service.price_us
    case 'kr': return service.price_kr
    case 'tw': return service.price_tw
  }
}
