import { useState } from 'react'
import { Copy, Check } from 'lucide-react'
import { SlidePanel } from '../../../components/admin/shared'
import { formatGold } from '../../../utils/admin'
import { DetailRow } from './BoosterPaysHelpers'
import type { BoosterTotalForPay } from './PayoutQueue'

interface PayBoosterPanelProps {
  payBooster: BoosterTotalForPay | null
  onClose: () => void
  generatedPaymentCode: string | null
  onInitiatePayment: (data: { booster_id: string; amount: number; notes?: string; order_ids?: string[] }) => void
  initiatePending: boolean
  onMarkSent: () => void
  markSentPending: boolean
}

export default function PayBoosterPanel({
  payBooster,
  onClose,
  generatedPaymentCode,
  onInitiatePayment,
  initiatePending,
  onMarkSent,
  markSentPending,
}: PayBoosterPanelProps) {
  const [paymentCodeCopied, setPaymentCodeCopied] = useState(false)

  function payBoosterPanelFooter() {
    if (generatedPaymentCode) {
      return (
        <div className="flex gap-2">
          <button
            onClick={onClose}
            className="flex-1 text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
          >
            Close
          </button>
          <button
            onClick={onMarkSent}
            disabled={markSentPending}
            className="flex-1 text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            {markSentPending ? 'Saving...' : 'Payment Sent'}
          </button>
        </div>
      )
    }
    return null // form has its own buttons
  }

  return (
    <SlidePanel
      isOpen={payBooster !== null}
      onClose={onClose}
      title={`Pay Booster: ${payBooster?.booster_name ?? ''}`}
      footer={payBoosterPanelFooter()}
    >
      {payBooster && !generatedPaymentCode && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const formData = new FormData(e.target as HTMLFormElement)
            onInitiatePayment({
              booster_id: payBooster.booster_id,
              amount: parseInt(formData.get('amount') as string),
              notes: (formData.get('notes') as string) || undefined,
              order_ids: payBooster.unpaid_order_ids || [],
            })
          }}
          className="space-y-4"
        >
          <div className="space-y-2">
            <DetailRow label="Booster" value={payBooster.booster_name} />
            <DetailRow
              label="Unpaid Balance"
              value={`${formatGold(payBooster.total_unpaid)}g`}
              className="text-red-400 font-bold"
            />
          </div>

          <div>
            <label className="block text-sm text-gray-400 mb-1">Amount to Pay</label>
            <input
              type="number"
              name="amount"
              defaultValue={payBooster.total_unpaid}
              className="w-full bg-wow-accent border border-gray-600 rounded px-3 py-2"
              required
            />
          </div>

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

      {payBooster && generatedPaymentCode && (
        <div className="space-y-4">
          <div className="p-4 bg-wow-accent rounded-lg text-center">
            <p className="text-sm text-gray-400 mb-2">Payment Code</p>
            <div className="flex items-center justify-center gap-2">
              <span className="text-3xl font-mono font-bold text-wow-gold tracking-wider">
                {generatedPaymentCode}
              </span>
              <button
                onClick={() => {
                  navigator.clipboard.writeText(generatedPaymentCode)
                  setPaymentCodeCopied(true)
                  setTimeout(() => setPaymentCodeCopied(false), 2000)
                }}
                className="p-2 hover:bg-gray-600 rounded transition-colors"
                title="Copy to clipboard"
              >
                {paymentCodeCopied ? (
                  <Check size={18} className="text-green-400" />
                ) : (
                  <Copy size={18} className="text-gray-400" />
                )}
              </button>
            </div>
          </div>

          <div className="p-4 bg-blue-900/30 border border-blue-500/30 rounded-lg">
            <h3 className="font-bold text-blue-400 mb-2">Instructions:</h3>
            <ol className="text-sm text-gray-300 space-y-1 list-decimal list-inside">
              <li>Trade the gold to the booster in-game</li>
              <li>Share this code with them (whisper or trade note)</li>
              <li>Click &quot;Payment Sent&quot; below to enable booster confirmation</li>
              <li>Booster enters the code on their dashboard or Discord</li>
            </ol>
          </div>
        </div>
      )}
    </SlidePanel>
  )
}
