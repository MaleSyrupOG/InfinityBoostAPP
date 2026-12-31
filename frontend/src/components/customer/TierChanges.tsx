import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { customerApi } from '../../services/api'
import type { CustomerTierBenefit } from '../../services/api'
import { QUERY_KEYS } from '../../constants/queryKeys'
import TierBadge from '../advertiser/TierBadge'
import PreviousNext from '../ui/PreviousNext'
import { FailedQuery } from '../ui/QueryError'
import { formatLocalTime } from '../../utils/orderTime'

/** Each change of tier of a customer, the last one first. `tiers`: how each one is called now, and its colour. */
export default function TierChanges({ tiers }: { tiers: CustomerTierBenefit[] }) {
  const [page, setPage] = useState(1)
  const changes = useQuery({
    queryKey: QUERY_KEYS.customerTierHistory(page),
    queryFn: () => customerApi.getTierHistory(page),
    placeholderData: keepPreviousData,
  })
  const history = changes.data?.data
  const badge = (tier: string) => {
    const now = tiers.find((one) => one.tier === tier)
    return <TierBadge tier={now?.display_name ?? tier.charAt(0).toUpperCase() + tier.slice(1)} color={now?.color ?? '#888'} size="sm" />
  }

  if (changes.isLoadingError) return <FailedQuery query={changes} what="the changes of your tier" />
  if (!history) return <p className="text-sm text-gray-400">Loading...</p>
  if (history.items.length === 0) return <p className="text-sm text-gray-400">Your tier has not changed yet.</p>
  return (
    <div>
      <ul className="space-y-3">
        {history.items.map((change) => (
          <li key={change.id} className="bg-midnight-void/50 rounded-lg p-3 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
              <span className="flex items-center gap-2">{badge(change.old_tier)}<span className="text-gray-400">&rarr;</span>{badge(change.new_tier)}</span>
              <span className="text-gray-500">{formatLocalTime(change.created_at)}</span>
            </div>
            {change.reason && <p className="mt-2 text-gray-400 break-words">{change.reason}</p>}
          </li>
        ))}
      </ul>
      <PreviousNext page={page} size={history.page_size} total={history.total_count} what="change" onPage={setPage} />
    </div>
  )
}
