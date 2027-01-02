import { Fragment } from 'react'
import { REGIONS, REGION_LABELS, getRegionPrice } from '../../../types/region'
import { formatGold } from '../../../utils/format'

interface RegionPricesProps {
  of: Parameters<typeof getRegionPrice>[0]
  /** They are the ones of its cheapest seat. */
  isFrom?: boolean
}

/** What something costs in each region where it is sold: "EU 80,000g · US 85,000g". A price does not break in two. */
export default function RegionPrices({ of, isFrom = false }: RegionPricesProps) {
  return REGIONS.filter((region) => getRegionPrice(of, region) > 0).map((region, at, sold) => (
    <Fragment key={region}>
      {at > 0 && ' '}
      <span className="whitespace-nowrap">
        <span>{REGION_LABELS[region]} {isFrom && 'from '}{formatGold(getRegionPrice(of, region))}</span>{at < sold.length - 1 && ' ·'}
      </span>
    </Fragment>
  ))
}
