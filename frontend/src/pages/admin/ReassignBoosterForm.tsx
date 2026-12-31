import type { BoosterToChoose, Order } from '../../services/api'

interface ReassignBoosterFormProps {
  order: Order
  boosters: BoosterToChoose[]
  reassignBoosterId: string
  setReassignBoosterId: (v: string) => void
  reassignReason: string
  setReassignReason: (v: string) => void
  reassignBoosterMutation: {
    isPending: boolean
    mutate: (args: { orderId: string; boosterId: string; reason: string; version: number }) => void
  }
  onClose: () => void
}

export default function ReassignBoosterForm({
  order,
  boosters,
  reassignBoosterId,
  setReassignBoosterId,
  reassignReason,
  setReassignReason,
  reassignBoosterMutation,
  onClose,
}: ReassignBoosterFormProps) {
  return (
    <div className="card p-5 border border-purple-500/30">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-sm font-semibold text-purple-400 uppercase tracking-wider">Reassign Booster</h2>
        <button
          onClick={onClose}
          className="text-xs text-gray-400 hover:text-white transition-colors"
        >
          Cancel
        </button>
      </div>
      <p className="text-xs text-yellow-400/80 mb-4">
        {order.status === 'pending'
          ? 'The order starts with the new booster when it is paid.'
          : 'The order starts at once with the new booster, from its first stage.'}
        {' '}Both boosters and the customer are told, and the Discord ticket changes hands. What the customer paid stays on the order.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (reassignBoosterId && reassignReason.trim()) {
            reassignBoosterMutation.mutate({
              orderId: order.id,
              boosterId: reassignBoosterId,
              reason: reassignReason.trim(),
              version: order.version,
            })
          }
        }}
        className="space-y-4"
      >
        <div>
          <label htmlFor="reassign-booster" className="block text-xs text-gray-400 mb-1">
            Select New Booster
          </label>
          <select
            id="reassign-booster"
            aria-label="New booster"
            value={reassignBoosterId}
            onChange={(e) => setReassignBoosterId(e.target.value)}
            className="input w-full"
            required
          >
            <option value="">Select a booster...</option>
            {boosters
              .filter((b) => b.id !== order.booster_id)
              .map((b) => (
                <option key={b.id} value={b.id}>
                  {b.discord_username}
                </option>
              ))}
          </select>
        </div>
        <div>
          <label htmlFor="reassign-reason" className="block text-xs text-gray-400 mb-1">
            Reason (required, max 500 characters)
          </label>
          <textarea
            id="reassign-reason"
            aria-label="Reassignment reason"
            aria-required="true"
            value={reassignReason}
            onChange={(e) => setReassignReason(e.target.value)}
            maxLength={500}
            rows={3}
            className="input w-full"
            placeholder="Explain why the booster is being reassigned..."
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
            disabled={reassignBoosterMutation.isPending || !reassignBoosterId || !reassignReason.trim()}
            className="text-sm bg-purple-600 hover:bg-purple-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            {reassignBoosterMutation.isPending ? 'Reassigning...' : 'Confirm Reassignment'}
          </button>
        </div>
      </form>
    </div>
  )
}
