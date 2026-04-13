import { Send } from 'lucide-react'
import { formatGold } from '../../../utils/admin'
import type { PayoutQueueItem, BulkInitiateResult } from '../../../services/api'

interface BoosterTotalForPay {
  booster_id: string
  booster_name: string
  booster_avatar: string | null
  total_earnings: number
  total_paid: number
  total_unpaid: number
  order_count: number
  unpaid_order_ids: string[]
}

interface PayoutQueueProps {
  payoutQueue: PayoutQueueItem[]
  queueLoading: boolean
  selectedQueueIds: Set<string>
  onSelectedQueueIdsChange: (ids: Set<string>) => void
  bulkResults: BulkInitiateResult[] | null
  onBulkResultsDismiss: () => void
  onBulkInitiate: (items: { booster_id: string; amount: number; order_ids: string[] }[]) => void
  bulkInitiating: boolean
  onPayBooster: (booster: BoosterTotalForPay) => void
}

export default function PayoutQueue({
  payoutQueue,
  queueLoading,
  selectedQueueIds,
  onSelectedQueueIdsChange,
  bulkResults,
  onBulkResultsDismiss,
  onBulkInitiate,
  bulkInitiating,
  onPayBooster,
}: PayoutQueueProps) {
  return (
    <div className="card p-4 sm:p-6">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-lg sm:text-xl font-bold">Payout Queue</h2>
        {selectedQueueIds.size > 0 && (
          <button
            onClick={() => {
              const items = payoutQueue
                .filter((q) => selectedQueueIds.has(q.booster_id))
                .map((q) => ({
                  booster_id: q.booster_id,
                  amount: q.total_unpaid_gold,
                  order_ids: q.unpaid_orders.map((o) => o.order_id),
                }))
              onBulkInitiate(items)
            }}
            disabled={bulkInitiating}
            className="flex items-center gap-2 bg-green-600 hover:bg-green-700 px-4 py-2 rounded text-sm font-medium disabled:opacity-50 transition-colors"
          >
            <Send size={14} />
            {bulkInitiating ? 'Initiating...' : `Initiate Selected (${selectedQueueIds.size})`}
          </button>
        )}
      </div>

      {queueLoading ? (
        <div className="animate-pulse space-y-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="h-12 bg-wow-accent/50 rounded" />
          ))}
        </div>
      ) : payoutQueue.length === 0 ? (
        <p className="text-gray-400 text-center py-6">No unpaid completed orders in the queue</p>
      ) : (
        <>
          <div className="mb-2">
            <label className="flex items-center gap-2 text-sm text-gray-400 cursor-pointer">
              <input
                type="checkbox"
                checked={selectedQueueIds.size === payoutQueue.length && payoutQueue.length > 0}
                onChange={(e) => {
                  if (e.target.checked) {
                    onSelectedQueueIdsChange(new Set(payoutQueue.map((q) => q.booster_id)))
                  } else {
                    onSelectedQueueIdsChange(new Set())
                  }
                }}
                className="rounded border-gray-600 bg-wow-accent"
              />
              Select All
            </label>
          </div>

          <div className="space-y-2">
            {payoutQueue.map((item) => (
              <div
                key={item.booster_id}
                className={`flex items-center gap-3 p-3 rounded-lg border transition-colors ${
                  selectedQueueIds.has(item.booster_id)
                    ? 'border-green-500/50 bg-green-900/10'
                    : 'border-gray-700/50 bg-wow-accent/40'
                }`}
              >
                <input
                  type="checkbox"
                  checked={selectedQueueIds.has(item.booster_id)}
                  onChange={(e) => {
                    const next = new Set(selectedQueueIds)
                    if (e.target.checked) {
                      next.add(item.booster_id)
                    } else {
                      next.delete(item.booster_id)
                    }
                    onSelectedQueueIdsChange(next)
                  }}
                  className="rounded border-gray-600 bg-wow-accent"
                />
                <div className="flex-1 min-w-0">
                  <div className="font-medium truncate">{item.booster_name}</div>
                  <div className="text-xs text-gray-400">{item.order_count} order{item.order_count !== 1 ? 's' : ''}</div>
                </div>
                <div className="text-right">
                  <div className="text-wow-gold font-bold">{formatGold(item.total_unpaid_gold)}g</div>
                </div>
                <button
                  onClick={() => {
                    onPayBooster({
                      booster_id: item.booster_id,
                      booster_name: item.booster_name,
                      booster_avatar: null,
                      total_earnings: 0,
                      total_paid: 0,
                      total_unpaid: item.total_unpaid_gold,
                      order_count: item.order_count,
                      unpaid_order_ids: item.unpaid_orders.map((o) => o.order_id),
                    })
                  }}
                  className="text-xs bg-wow-accent hover:bg-gray-600 px-3 py-1.5 rounded font-medium transition-colors whitespace-nowrap"
                >
                  Pay Now
                </button>
              </div>
            ))}
          </div>
        </>
      )}

      {/* Bulk initiation results modal */}
      {bulkResults && (
        <div className="mt-4 p-4 bg-wow-accent rounded-lg border border-gray-700/50">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-bold">Initiation Results</h3>
            <button
              onClick={onBulkResultsDismiss}
              className="text-xs text-gray-400 hover:text-white"
            >
              Dismiss
            </button>
          </div>
          <div className="space-y-2">
            {bulkResults.map((r, i) => (
              <div key={i} className="flex items-center justify-between text-sm gap-2">
                <span className={r.success ? 'text-green-400' : 'text-red-400'}>
                  {r.success ? 'OK' : 'Failed'}
                </span>
                <span className="text-gray-300 truncate flex-1">{r.booster_name ?? 'Unknown'}</span>
                {r.payment_code && (
                  <span className="font-mono text-wow-gold">{r.payment_code}</span>
                )}
                {r.error && <span className="text-red-400">{r.error}</span>}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export type { BoosterTotalForPay }
