import { formatGold } from '../../../utils/admin'

interface BoosterTotal {
  booster_id: string
  booster_name: string
  booster_avatar: string | null
  total_earnings: number
  total_paid: number
  total_unpaid: number
  in_progress?: number
  legacy_unpaid?: number
  order_count: number
  unpaid_order_ids: string[]
}

interface BoosterEarningsSummaryProps {
  boosterTotals: BoosterTotal[] | undefined
  earningsLoading: boolean
  onPayBooster: (booster: BoosterTotal) => void
}

export default function BoosterEarningsSummary({ boosterTotals, earningsLoading, onPayBooster }: BoosterEarningsSummaryProps) {
  return (
    <div className="card p-4 sm:p-6">
      <h2 className="text-lg sm:text-xl font-bold mb-4">Booster Earnings Summary</h2>
      {earningsLoading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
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
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {boosterTotals?.map((booster) => (
            <div key={booster.booster_id} className="bg-wow-accent rounded-lg p-4">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center space-x-3">
                  {booster.booster_avatar && (
                    <img
                      src={booster.booster_avatar}
                      alt={booster.booster_name}
                      className="w-10 h-10 rounded-full"
                    />
                  )}
                  <div>
                    <div className="font-bold">{booster.booster_name}</div>
                    <div className="text-sm text-gray-400">{booster.order_count} orders</div>
                  </div>
                </div>
                {booster.total_unpaid > 0 && (
                  <button
                    onClick={() => onPayBooster(booster)}
                    className="text-xs bg-green-600 hover:bg-green-700 px-3 py-1.5 rounded font-medium transition-colors"
                  >
                    Pay Now
                  </button>
                )}
              </div>
              <div className="space-y-1 text-sm">
                <div className="flex justify-between">
                  <span className="text-gray-400">Total Earnings:</span>
                  <span className="text-wow-gold">{formatGold(booster.total_earnings)}g</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-400">Paid Out:</span>
                  <span className="text-green-400">{formatGold(booster.total_paid)}g</span>
                </div>
                {!!booster.in_progress && (
                  <div className="flex justify-between text-gray-400">
                    <span>In progress (estimate)</span>
                    <span>{formatGold(booster.in_progress)}g</span>
                  </div>
                )}
                {!!booster.legacy_unpaid && (
                  <div className="flex justify-between text-amber-400">
                    <span>Legacy orders · manual review</span>
                    <span>{formatGold(booster.legacy_unpaid)}g</span>
                  </div>
                )}
                <div className="flex justify-between font-bold">
                  <span className="text-gray-400">Ready to pay</span>
                  <span className={booster.total_unpaid > 0 ? 'text-red-400' : 'text-green-400'}>
                    {formatGold(booster.total_unpaid)}g
                  </span>
                </div>
              </div>
            </div>
          ))}
          {boosterTotals?.length === 0 && (
            <div className="col-span-full text-center py-4 text-gray-400">
              No booster earnings yet
            </div>
          )}
        </div>
      )}
    </div>
  )
}
