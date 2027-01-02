import { DetailRow, SlidePanel } from '../../../components/admin/shared'
import Field from '../../../components/ui/Field'
import { formatGold, goldColor } from '../../../utils/format'
import type { WhoWaits } from './PayoutQueue'

interface StartPayoutPanelProps {
  kind: 'booster' | 'advertiser'
  /** Whose payout is about to start, as they were when it was opened. Null: it is closed. */
  payee: WhoWaits | null
  onStart: (payout: { amount: number; notes?: string }) => void
  isStarting: boolean
  /** Why it could not start. The form stays, with what they wrote. */
  error?: string
  onClose: () => void
}

/** The form that starts one payout. A booster is paid for whole orders, and an advertiser can get a part of what they are owed. */
export default function StartPayoutPanel({ kind, payee, onStart, isStarting, error, onClose }: StartPayoutPanelProps) {
  return (
    <SlidePanel isOpen={payee !== null} onClose={onClose} title={`Start Payout: ${payee?.name ?? ''}`}>
      {payee && (
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            const form = new FormData(event.currentTarget)
            onStart({ amount: kind === 'booster' ? payee.gold : parseInt(form.get('amount') as string), notes: (form.get('notes') as string) || undefined })
          }}
        >
          <div className="space-y-2">
            <DetailRow label={kind === 'booster' ? 'Booster' : 'Advertiser'} value={payee.name} />
            <DetailRow label="Unpaid" value={formatGold(payee.gold)} className={`font-bold ${goldColor(payee.gold, true)}`} />
            {payee.problem && <p role="alert" className="text-sm text-red-400">{payee.problem}. Look at it in Users before you pay them.</p>}
            {payee.warns}
          </div>
          {payee.orders && (
            <div className="border-y border-gray-700 py-3 space-y-2">
              {payee.orders.map(([name, gold]) => <DetailRow key={name} label={name} value={formatGold(gold)} gold />)}
            </div>
          )}
          <p className="text-sm text-gray-400">
            This reserves {kind === 'booster' ? 'these orders' : 'their unpaid orders'} and creates the payout code. Mark it as sent only after you have given the gold.
          </p>
          {kind === 'booster' ? (
            <Field label="Notes" optional>
              {(control) => <input {...control} type="text" name="notes" placeholder="e.g., Weekly payout" className="input" />}
            </Field>
          ) : (
            <Field label="Amount to Pay" required>
              {(control) => <input {...control} type="number" name="amount" defaultValue={payee.gold} max={payee.gold} min={1} required className="input" />}
            </Field>
          )}
          {error && <p role="alert" className="text-sm text-red-400 bg-red-500/10 border border-red-500/30 rounded p-2 break-words">Failed to start the payout. {error}</p>}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={onClose} className="btn-secondary text-sm">Cancel</button>
            <button type="submit" disabled={isStarting} className="btn-primary text-sm">{isStarting ? 'Starting...' : 'Start Payout'}</button>
          </div>
        </form>
      )}
    </SlidePanel>
  )
}
