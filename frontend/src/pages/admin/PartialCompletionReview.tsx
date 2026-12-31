import { useState } from 'react'
import type { Order } from '../../services/api'
import CompleteOrderDialog from '../../components/admin/CompleteOrderDialog'
import { StillToChoose } from '../../components/Choice'
import BlockTitle from '../../components/ui/BlockTitle'
import Field from '../../components/ui/Field'

type Decision = 'complete' | 'reassign' | 'continue'

interface PartialCompletionReviewProps {
  order: Order
  partialDecision: Decision
  setPartialDecision: (v: Decision) => void
  partialReason: string
  setPartialReason: (v: string) => void
  partialCompletionMutation: {
    isPending: boolean
    mutate: (args: { orderId: string; decision: Decision; reason: string; version: number }, options?: { onSettled: () => void }) => void
  }
  onClose: () => void
}

const DECISIONS: [Decision, string][] = [['complete', 'Mark as Complete'], ['reassign', 'Reassign to Another Booster'], ['continue', 'Let It Go On']]

export default function PartialCompletionReview({
  order,
  partialDecision,
  setPartialDecision,
  partialReason,
  setPartialReason,
  partialCompletionMutation,
  onClose,
}: PartialCompletionReviewProps) {
  // The form that names another booster is for the orders of one. A team is changed in its own panel.
  const isTeam = order.required_boosters > 1
  // To end it is the same here as with the button Complete, and asks the same first
  const [isAsking, setIsAsking] = useState(false)
  const save = () => partialCompletionMutation.mutate(
    { orderId: order.id, decision: partialDecision, reason: partialReason.trim(), version: order.version }, { onSettled: () => setIsAsking(false) },
  )
  return (
    <div className="card p-4 sm:p-6">
      <BlockTitle>Partly Done</BlockTitle>
      <p className="text-sm text-gray-300 mb-4">
        Use it when only a part of the order was done: it can end as it is{isTeam ? '' : ', go to another booster'} or go on. The reason goes to the Audit Log.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (!partialReason.trim()) return
          if (partialDecision === 'complete') setIsAsking(true)
          else save()
        }}
        className="space-y-4"
      >
        <fieldset>
          <legend className="text-sm font-medium mb-1">Decision</legend>
          {DECISIONS.filter(([decision]) => decision !== 'reassign' || !isTeam).map(([decision, name]) => (
            <label key={decision} className="flex w-fit items-center gap-2 min-h-[44px] md:min-h-8 text-sm text-white cursor-pointer">
              <input type="radio" name="partial-decision" value={decision} checked={partialDecision === decision} onChange={() => setPartialDecision(decision)} />
              {name}
            </label>
          ))}
          {isTeam && (
            <p className="text-xs text-gray-400">To replace somebody or change the leader, use the team of this order.</p>
          )}
        </fieldset>
        <Field label="Reason" required>
          {(control) => (
            <textarea {...control} value={partialReason} onChange={(e) => setPartialReason(e.target.value)} maxLength={500} rows={3} className="input w-full" required />
          )}
        </Field>
        <StillToChoose names={[!partialReason.trim() && 'Reason']} />
        <div className="flex gap-2">
          <button type="button" onClick={onClose} className="btn-secondary text-sm">Cancel</button>
          <button type="submit" disabled={partialCompletionMutation.isPending || !partialReason.trim()} className="btn-primary text-sm">
            {partialCompletionMutation.isPending ? 'Saving...' : partialDecision === 'reassign' ? 'Choose the Booster' : 'Save'}
          </button>
        </div>
      </form>
      <CompleteOrderDialog order={isAsking ? order : null} isPending={partialCompletionMutation.isPending} onConfirm={save} onClose={() => setIsAsking(false)} />
    </div>
  )
}
