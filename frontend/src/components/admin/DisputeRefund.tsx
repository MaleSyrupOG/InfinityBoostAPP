import { useMutation, useQueryClient } from '@tanstack/react-query'
import { adminApi, type Order } from '../../services/api'
import { goldReason } from '../../utils/apiError'
import { formatGold } from '../../utils/format'
import { ANOTHER_ADMIN_WRITES, whoGives } from '../../utils/permissions'

/** Gold that a dispute gave back of an order that goes on, or is done: an admin gives it in the game, all at once or in parts, and writes it
 *  down here, on the page of the order or in Transactions. What is cancelled and a seat of a raid run have a receipt instead (OrderRefund). */
export default function DisputeRefund({ order, canWrite, isOwn }: {
  order: Pick<Order, 'id' | 'gold_to_give' | 'gold_paid' | 'character_name' | 'character_realm'>
  canWrite: boolean
  isOwn: boolean
}) {
  const queryClient = useQueryClient()
  const gold = order.gold_to_give ?? 0
  const save = useMutation({
    mutationFn: (form: FormData) => adminApi.recordTransaction({
      order_id: order.id, type: 'refund', gold_amount: parseInt(form.get('amount') as string),
      character_received: form.get('character') as string, realm_received: form.get('realm') as string, arrived_before: order.gold_paid,
    }),
    onSettled: () => {
      for (const key of ['order', 'admin-orders', 'admin-transactions', 'admin-transaction-stats']) {
        queryClient.invalidateQueries({ queryKey: [key] })
      }
    },
  })

  if (!gold) return null
  const says = `A dispute gave back ${formatGold(gold)} of this order, and nobody has written down that its customer has it.`
  if (!canWrite) {
    return (
      <p className="rounded-lg border border-wow-gold/30 bg-wow-gold/5 p-4 text-sm text-gray-300 break-words">
        {says} {isOwn ? ANOTHER_ADMIN_WRITES : `An admin of the payments writes it down in Transactions. ${whoGives('MANAGE_PAYMENTS')}`}
      </p>
    )
  }
  const fields = [
    { name: 'amount', label: 'Gold that you gave', type: 'number', value: gold, min: 1, max: gold },
    { name: 'character', label: 'Character that got it', type: 'text', value: order.character_name, maxLength: 50 },
    { name: 'realm', label: 'Its realm', type: 'text', value: order.character_realm, maxLength: 100 },
  ]
  return (
    <form
      key={`${gold} of ${order.gold_paid}`}  // after a part of it, the rest, whoever wrote that part down
      aria-label="Gold of a dispute"
      className="rounded-lg border border-wow-gold/30 bg-wow-gold/5 p-4 space-y-3 text-sm break-words"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate(new FormData(e.currentTarget))
      }}
    >
      <p className="text-gray-300">{says} Give it in the game first: this only writes it down.</p>
      {fields.map(({ name, label, value, ...limits }) => (
        <div key={name}>
          <label htmlFor={`given-${name}-${order.id}`} className="block text-xs text-gray-400 mb-1">{label}</label>
          <input id={`given-${name}-${order.id}`} name={name} defaultValue={value} required className="input w-full" {...limits} />
        </div>
      ))}
      {save.isError && <p role="alert" className="text-red-400">{goldReason(save.error)}</p>}
      <button type="submit" disabled={save.isPending} className="btn-primary w-full disabled:opacity-50">
        {save.isPending ? 'Saving…' : 'Write Down the Refund'}
      </button>
    </form>
  )
}
