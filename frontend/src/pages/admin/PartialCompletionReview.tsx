import { Order } from '../../services/api'

interface PartialCompletionReviewProps {
  order: Order
  partialDecision: 'complete' | 'reassign' | 'continue'
  setPartialDecision: (v: 'complete' | 'reassign' | 'continue') => void
  partialReason: string
  setPartialReason: (v: string) => void
  partialCompletionMutation: {
    isPending: boolean
    mutate: (args: { orderId: string; decision: 'complete' | 'reassign' | 'continue'; reason: string; version: number }) => void
  }
  onClose: () => void
}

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
  return (
    <div className="card p-6">
      <div className="flex justify-between items-center mb-4">
        <h2 className="text-sm font-semibold text-yellow-400 uppercase tracking-wider">Review Partial Completion</h2>
        <button
          onClick={onClose}
          className="text-xs text-gray-400 hover:text-white transition-colors"
        >
          Cancel
        </button>
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (partialReason.trim()) {
            if (partialDecision === 'reassign') {
              partialCompletionMutation.mutate({
                orderId: order.id,
                decision: 'reassign',
                reason: partialReason.trim(),
                version: order.version,
              })
            } else {
              partialCompletionMutation.mutate({
                orderId: order.id,
                decision: partialDecision,
                reason: partialReason.trim(),
                version: order.version,
              })
            }
          }
        }}
        className="space-y-4"
      >
        <div className="space-y-2">
          <label className="block text-xs text-gray-400 mb-1">Decision</label>
          {(['complete', 'reassign', 'continue'] as const).filter((d) => d !== 'reassign' || !isTeam).map((d) => (
            <label key={d} className="flex items-center gap-2 text-sm text-white cursor-pointer">
              <input
                type="radio"
                name="partial-decision"
                value={d}
                checked={partialDecision === d}
                onChange={() => setPartialDecision(d)}
                className="accent-wow-gold"
              />
              {d === 'complete' && 'Mark as Complete'}
              {d === 'reassign' && 'Reassign to Another Booster'}
              {d === 'continue' && 'Approve Continuation'}
            </label>
          ))}
          {isTeam && (
            <p className="text-xs text-gray-400">To replace somebody or change the leader, use the team of this order.</p>
          )}
        </div>
        <div>
          <label htmlFor="partial-reason" className="block text-xs text-gray-400 mb-1">
            Reason (required, max 500 characters)
          </label>
          <textarea
            id="partial-reason"
            value={partialReason}
            onChange={(e) => setPartialReason(e.target.value)}
            maxLength={500}
            rows={3}
            className="input w-full"
            placeholder="Explain the review decision..."
            required
          />
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={onClose}
            className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={partialCompletionMutation.isPending || !partialReason.trim()}
            className="text-sm bg-yellow-600 hover:bg-yellow-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            {partialCompletionMutation.isPending ? 'Submitting...' : partialDecision === 'reassign' ? 'Open Reassign Form' : 'Submit Review'}
          </button>
        </div>
      </form>
    </div>
  )
}
