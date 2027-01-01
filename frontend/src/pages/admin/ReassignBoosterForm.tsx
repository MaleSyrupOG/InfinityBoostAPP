import type { BoosterToChoose, Order } from '../../services/api'
import { StillToChoose } from '../../components/Choice'
import BlockTitle from '../../components/ui/BlockTitle'
import Field from '../../components/ui/Field'
import { useAuth } from '../../context/AuthContext'
import { paysThemselves } from '../../utils/permissions'
import { availability, stateOf } from '../../utils/status'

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

/** If they take orders now, for whoever chooses one of all of them. */
const howTheyAre = ({ is_banned, is_available }: BoosterToChoose) => (is_banned ? stateOf('user', 'banned') : stateOf('booster', availability(is_available))).label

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
  const { user } = useAuth()
  // Whoever gives the order of somebody else does not take it: another admin does
  const others = boosters.filter((b) => b.id !== order.booster_id), canGet = others.filter((b) => !paysThemselves(user, b.id))
  return (
    <div className="card p-4 sm:p-6">
      <BlockTitle>Reassign Booster</BlockTitle>
      <p className="text-sm text-gray-300 mb-4">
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
        <Field
          label="New Booster" required
          hint={`Whoever said that it was paid, raised its price after that, or lowered how many boosters share it, cannot do it.${canGet.length < others.length ? ' If it is for you, another admin, or the owner, gives it to you.' : ''}`}
        >
          {(control) => (
            <select {...control} value={reassignBoosterId} onChange={(e) => setReassignBoosterId(e.target.value)} className="select w-full" required>
              <option value="">Choose the booster</option>
              {canGet.map((b) => (
                <option key={b.id} value={b.id}>{b.discord_username} · {howTheyAre(b)}</option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Reason" required>
          {(control) => (
            <textarea {...control} value={reassignReason} onChange={(e) => setReassignReason(e.target.value)} maxLength={500} rows={3} className="input w-full" required />
          )}
        </Field>
        <StillToChoose names={[!reassignBoosterId && 'New Booster', !reassignReason.trim() && 'Reason']} />
        <div className="flex gap-2">
          <button type="button" onClick={onClose} className="btn-secondary text-sm">Cancel</button>
          <button type="submit" disabled={reassignBoosterMutation.isPending || !reassignBoosterId || !reassignReason.trim()} className="btn-primary text-sm">
            {reassignBoosterMutation.isPending ? 'Reassigning...' : 'Reassign Booster'}
          </button>
        </div>
      </form>
    </div>
  )
}
