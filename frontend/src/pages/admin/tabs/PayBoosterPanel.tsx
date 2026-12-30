import { formatGold } from '../../../utils/format'
import { SlidePanel } from '../../../components/admin/shared'
import { DetailRow } from './BoosterPaysHelpers'
import type { PayoutQueueItem } from '../../../services/api'

interface PayBoosterPanelProps {
  payBooster: PayoutQueueItem | null
  onClose: () => void
  onInitiatePayment: (data: { booster_id: string; amount: number; notes?: string; order_ids: string[] }) => void
  initiatePending: boolean
}

export default function PayBoosterPanel({
  payBooster,
  onClose,
  onInitiatePayment,
  initiatePending,
}: PayBoosterPanelProps) {
  return (
    <SlidePanel
      isOpen={payBooster !== null}
      onClose={onClose}
      title={`Pay Booster: ${payBooster?.booster_name ?? ''}`}
    >
      {payBooster && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const formData = new FormData(e.target as HTMLFormElement)
            onInitiatePayment({
              booster_id: payBooster.booster_id,
              amount: payBooster.total_unpaid_gold,
              notes: (formData.get('notes') as string) || undefined,
              order_ids: payBooster.unpaid_orders.flatMap(order => order.order_ids),
            })
          }}
          className="space-y-4"
        >
          <div className="space-y-2">
            <DetailRow label="Booster" value={payBooster.booster_name} />
            <DetailRow
              label="Amount to Pay"
              value={`${formatGold(payBooster.total_unpaid_gold)}`}
              className="text-red-400 font-bold"
            />
            {payBooster.problem && <p role="alert" className="text-sm text-red-400">{payBooster.problem}. Look at it in Users before you pay them.</p>}
          </div>

          <div className="border-y border-gray-700 py-3 space-y-2">
            {payBooster.unpaid_orders.map(order => (
              <DetailRow key={order.order_ids[0]} label={order.order_number} value={`${formatGold(order.payout_amount)}`} />
            ))}
          </div>
          <p className="text-sm text-gray-400">Generating a code reserves these orders. Mark the payout as sent only after delivering the gold.</p>

          <div>
            <label className="block text-sm text-gray-400 mb-1">Notes (optional)</label>
            <input
              type="text"
              name="notes"
              placeholder="e.g., Weekly payout"
              className="w-full bg-wow-accent border border-gray-600 rounded px-3 py-2"
            />
          </div>

          <div className="flex gap-3">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={initiatePending}
              className="flex-1 bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
            >
              {initiatePending ? 'Generating...' : 'Generate Code'}
            </button>
          </div>
        </form>
      )}

    </SlidePanel>
  )
}
