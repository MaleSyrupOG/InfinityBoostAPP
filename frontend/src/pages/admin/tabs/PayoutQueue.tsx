import { formatGold } from '../../../utils/format'
import { Send } from 'lucide-react'
import { addonApi, type PayoutQueueItem, type BulkInitiateResult } from '../../../services/api'
import GoldByMail from '../../../components/addon/GoldByMail'
import { PaidOrders } from '../../../components/admin/OrderLink'
import { useAuth } from '../../../context/AuthContext'
import { ANOTHER_ADMIN_PAYS, paysThemselves } from '../../../utils/permissions'
import type { AdminPayout } from '../../../services/api/payments'

interface PayoutQueueProps {
  payoutQueue: PayoutQueueItem[]
  /** The payouts that are open and whose gold nobody has sent: their boosters wait too, and Command Center counts them. */
  toSend: AdminPayout[]
  onManage: (payout: AdminPayout) => void
  queueLoading: boolean
  selectedQueueIds: Set<string>
  onSelectedQueueIdsChange: (ids: Set<string>) => void
  bulkResults: BulkInitiateResult[] | null
  onBulkResultsDismiss: () => void
  onBulkInitiate: (items: { booster_id: string; amount: number; order_ids: string[] }[]) => void
  bulkInitiating: boolean
  onPayBooster: (booster: PayoutQueueItem) => void
  /** Some of them were marked as sent with the code of the addon. */
  onSent: () => void
}

export default function PayoutQueue({
  payoutQueue,
  toSend,
  onManage,
  queueLoading,
  selectedQueueIds,
  onSelectedQueueIdsChange,
  bulkResults,
  onBulkResultsDismiss,
  onBulkInitiate,
  bulkInitiating,
  onPayBooster,
  onSent,
}: PayoutQueueProps) {
  const { user } = useAuth()
  const payable = payoutQueue.filter(q => !paysThemselves(user, q.booster_id))
  const selected = payable.filter(q => selectedQueueIds.has(q.booster_id))
  const theirs = new Map(toSend.map((payout) => [payout.booster_id, payout]))
  const onlyPrepared = [...theirs.values()].filter((payout) => !payoutQueue.some((item) => item.booster_id === payout.booster_id))
  const opened = (bulkResults ?? []).flatMap(r => (r.success && r.payment_id ? [r.payment_id] : []))

  return (
    <div className="card p-4 sm:p-6">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-lg sm:text-xl font-bold">Payout Queue</h2>
        {selected.length > 0 && (
          <button
            onClick={() => {
              const items = selected
                .map((q) => ({
                  booster_id: q.booster_id,
                  amount: q.total_unpaid_gold,
                  order_ids: q.unpaid_orders.flatMap((o) => o.order_ids),
                }))
              onBulkInitiate(items)
            }}
            disabled={bulkInitiating || selected.length > 20}
            className="flex items-center gap-2 bg-green-600 hover:bg-green-700 px-4 py-2 rounded text-sm font-medium disabled:opacity-50 transition-colors"
          >
            <Send size={14} />
            {bulkInitiating ? 'Initiating...' : `Initiate Selected (${selected.length})`}
          </button>
        )}
      </div>

      {selected.length > 20 && <p className="text-sm text-yellow-400">Select up to 20 boosters per batch.</p>}
      {queueLoading ? (
        <div className="animate-pulse space-y-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="h-12 bg-wow-accent/50 rounded" />
          ))}
        </div>
      ) : payoutQueue.length + onlyPrepared.length === 0 ? (
        <p className="text-gray-400 text-center py-6">No completed orders ready for a new payout.</p>
      ) : (
        <>
          {payoutQueue.length > 0 && <div className="mb-2">
            <label className="flex items-center gap-2 text-sm text-gray-400 cursor-pointer">
              <input
                type="checkbox"
                checked={selected.length === payable.length && payable.length > 0}
                disabled={payable.length === 0}
                onChange={(e) => {
                  if (e.target.checked) {
                    onSelectedQueueIdsChange(new Set(payable.map((q) => q.booster_id)))
                  } else {
                    onSelectedQueueIdsChange(new Set())
                  }
                }}
                className="rounded border-gray-600 bg-wow-accent"
              />
              Select All
            </label>
          </div>}

          <ul aria-label="Payout Queue" className="space-y-2">
            {payoutQueue.map((item) => (
              <li
                key={item.booster_id}
                className={`flex flex-wrap items-center gap-3 p-3 rounded-lg border transition-colors ${
                  selectedQueueIds.has(item.booster_id)
                    ? 'border-green-500/50 bg-green-900/10'
                    : 'border-gray-700/50 bg-wow-accent/40'
                }`}
              >
                <input
                  type="checkbox"
                  aria-label={`Select ${item.booster_name}`}
                  checked={selectedQueueIds.has(item.booster_id) && !paysThemselves(user, item.booster_id)}
                  disabled={paysThemselves(user, item.booster_id)}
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
                <div className="flex-1 min-w-36">
                  <div className="font-medium truncate">{item.booster_name}</div>
                  <div className="text-xs text-gray-400 break-words"><PaidOrders orders={item.unpaid_orders.map(({ order_ids, order_number, run_number }) => ({ order_number, order_id: order_ids[0], run_number }))} /></div>
                  {item.problem && <div className="text-xs text-red-400">{item.problem}</div>}
                  {theirs.has(item.booster_id) && <div className="text-xs text-yellow-400">Another payout is started and not sent: it is in Active Payouts.</div>}
                </div>
                <div className="text-right">
                  <div className="text-wow-gold font-bold">{formatGold(item.total_unpaid_gold)}</div>
                </div>
                {paysThemselves(user, item.booster_id) ? (
                  <span className="text-xs text-gray-400 max-w-32 text-right">{ANOTHER_ADMIN_PAYS}</span>
                ) : (
                  <button
                    disabled={bulkInitiating}
                    onClick={() => onPayBooster(item)}
                    className="text-xs bg-wow-accent hover:bg-gray-600 px-3 py-1.5 rounded font-medium transition-colors whitespace-nowrap"
                  >
                    Pay Now
                  </button>
                )}
              </li>
            ))}
            {onlyPrepared.map((payout) => (
              <li key={payout.booster_id} className="flex flex-wrap items-center gap-3 p-3 rounded-lg border border-gray-700/50 bg-wow-accent/40">
                <div className="flex-1 min-w-36">
                  <div className="font-medium truncate">{payout.booster_name}</div>
                  <div className="text-xs text-yellow-400">A payout is started and not sent</div>
                </div>
                <div className="text-wow-gold font-bold">
                  {formatGold(toSend.filter((one) => one.booster_id === payout.booster_id).reduce((sum, one) => sum + one.amount, 0))}
                </div>
                <button
                  onClick={() => onManage(payout)}
                  className="text-xs bg-wow-accent hover:bg-gray-600 px-3 py-1.5 rounded font-medium transition-colors whitespace-nowrap"
                >
                  Manage
                </button>
              </li>
            ))}
          </ul>
        </>
      )}

      {/* Bulk initiation results modal */}
      {bulkResults && (
        <section aria-label="Initiation Results" className="mt-4 p-4 bg-wow-accent rounded-lg border border-gray-700/50">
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
                {r.success && <span className="text-gray-400">Open Active Payouts to view the code</span>}
                {r.error && <span className="text-red-400">{r.error}</span>}
              </div>
            ))}
          </div>
          {opened.length > 0 && (
            <div className="mt-3">
              <GoldByMail key={opened.join()} load={() => addonApi.payouts('booster', opened)} onSaid={onSent} />
            </div>
          )}
        </section>
      )}
    </div>
  )
}
