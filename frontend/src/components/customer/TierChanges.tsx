import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import TierBadge from '../advertiser/TierBadge'
import PreviousNext from '../ui/PreviousNext'
import { FailedQuery } from '../ui/QueryError'
import { formatLocalTime } from '../../utils/orderTime'

interface Change { id: string; old_tier: string; new_tier: string; reason: string | null; created_at: string }

interface TierChangesProps {
  /** How each tier is called now, and its colour. */
  tiers: { tier: string; display_name: string; color: string }[]
  /** The changes of a customer, or of an advertiser: the name of the query of each page, and how it is read. */
  name: (page: number) => readonly unknown[]
  read: (page: number) => Promise<{ data: { items: Change[]; total_count: number; page_size: number } }>
}

/** Each change of the tier of somebody, the last one first, and why. */
export default function TierChanges({ tiers, name, read }: TierChangesProps) {
  const [page, setPage] = useState(1)
  const changes = useQuery({
    queryKey: name(page),
    queryFn: () => read(page),
    placeholderData: keepPreviousData,
  })
  const history = changes.data?.data
  const badge = (tier: string) => {
    const now = tiers.find((one) => one.tier === tier)
    return <TierBadge tier={now?.display_name ?? tier.charAt(0).toUpperCase() + tier.slice(1)} color={now?.color ?? '#888'} size="sm" />
  }

  if (changes.isLoadingError) return <FailedQuery query={changes} what="the changes of your tier" />
  if (!history) return <p className="text-sm text-gray-400">Loading...</p>
  if (history.items.length === 0) return <p className="text-sm text-gray-400">Your tier has not changed yet</p>
  return (
    <div>
      <ul className="space-y-3">
        {history.items.map((change) => (
          <li key={change.id} className="bg-midnight-void/50 rounded-lg p-3 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
              <span className="flex items-center gap-2">{badge(change.old_tier)}<span className="text-gray-400">&rarr;</span>{badge(change.new_tier)}</span>
              <span className="text-gray-400">{formatLocalTime(change.created_at)}</span>
            </div>
            {change.reason && <p className="mt-2 text-gray-400 break-words">{change.reason}</p>}
          </li>
        ))}
      </ul>
      <PreviousNext page={page} size={history.page_size} total={history.total_count} what="change" onPage={setPage} />
    </div>
  )
}
