import Avatar from '../../../components/Avatar'
import { DetailRow } from '../../../components/admin/shared'
import { counted, formatGold } from '../../../utils/format'
import { CARD_GRID } from './CardGridSkeleton'

interface BoosterTotal {
  booster_id: string
  booster_name: string
  booster_avatar: string | null
  total_earnings: number
  total_paid: number
  total_unpaid: number
  in_progress?: number
  pending_payout?: number
  legacy_unpaid?: number
  order_count: number
  unpaid_order_ids: string[]
}

interface BoosterEarningsSummaryProps {
  boosterTotals: BoosterTotal[] | undefined
  earningsLoading: boolean
}

export default function BoosterEarningsSummary({ boosterTotals, earningsLoading }: BoosterEarningsSummaryProps) {
  return (
    <>
      {earningsLoading ? (
        <div className={CARD_GRID}>
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="bg-wow-accent rounded-lg p-4 animate-pulse">
              <div className="flex items-center space-x-3 mb-3">
                <div className="w-10 h-10 rounded-full bg-wow-accent/50" />
                <div className="space-y-2 flex-1">
                  <div className="h-4 bg-wow-accent/50 rounded w-2/3" />
                  <div className="h-3 bg-wow-accent/50 rounded w-1/3" />
                </div>
              </div>
              <div className="space-y-2">
                <div className="h-3 bg-wow-accent/50 rounded" />
                <div className="h-3 bg-wow-accent/50 rounded" />
                <div className="h-3 bg-wow-accent/50 rounded" />
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className={CARD_GRID}>
          {boosterTotals?.map((booster) => (
            <div key={booster.booster_id} className="bg-wow-accent rounded-lg p-4">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center space-x-3 min-w-0">
                  <Avatar src={booster.booster_avatar} name={booster.booster_name} className="w-10 h-10" />
                  <div className="min-w-0 break-words">
                    <div className="font-bold">{booster.booster_name}</div>
                    <div className="text-sm text-gray-400">{counted(booster.order_count, 'order')}</div>
                  </div>
                </div>
              </div>
              <div className="space-y-1">
                <DetailRow label="Earned" value={formatGold(booster.total_earnings)} gold />
                <DetailRow label="Paid" value={formatGold(booster.total_paid)} gold />
                {!!booster.in_progress && <DetailRow label="In Progress (estimate)" value={formatGold(booster.in_progress)} className="text-gray-400" />}
                {!!booster.legacy_unpaid && <DetailRow label="Old Orders to Check" value={formatGold(booster.legacy_unpaid)} className="text-amber-400" />}
                {/* What is on its way is not paid yet, as in the total of the page */}
                <DetailRow
                  label="Unpaid" value={formatGold(booster.total_unpaid + (booster.pending_payout ?? 0))}
                  className={`font-bold ${booster.total_unpaid + (booster.pending_payout ?? 0) > 0 ? 'text-red-400' : 'text-white'}`}
                />
                {!!booster.pending_payout && <p className="text-xs text-yellow-400 text-right">{formatGold(booster.pending_payout)} of it is in Active Payouts</p>}
              </div>
            </div>
          ))}
          {boosterTotals?.length === 0 && (
            <p className="col-span-full text-sm text-center py-4 text-gray-400">No booster earnings yet</p>
          )}
        </div>
      )}
    </>
  )
}
