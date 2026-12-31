import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { adminApi, type Order } from '../../services/api'
import { goldReason } from '../../utils/apiError'
import GoldCode, { NO_CODE, cameWith, saysCode } from './GoldCode'
import HandOverForm from './HandOverForm'

const FIELDS = [
  { name: 'amount', label: 'Gold that arrived', type: 'number' },
  { name: 'character', label: 'Character that received it', type: 'text' },
  { name: 'realm', label: 'Its realm', type: 'text' },
]

/** Gold that arrives for an order that is cancelled already. It does not pay the order: once it is written down, OrderRefund
 *  gives it back with its receipt. While a return waits for its customer the API takes no more. */
export default function LateGold({ order }: { order: Order }) {
  const queryClient = useQueryClient()
  const [isOpen, setIsOpen] = useState(false)
  const [code, setCode] = useState(NO_CODE)
  const save = useMutation({
    mutationFn: (form: FormData) => adminApi.recordPayment({
      order_id: order.id,
      gold_amount: parseInt(form.get('amount') as string),
      character_received: form.get('character') as string,
      realm_received: form.get('realm') as string,
      arrived_before: order.gold_paid,
      ...cameWith(code),
    }),
    onSuccess: () => close(),
    onSettled: () => {
      for (const key of ['order', 'admin-orders', 'admin-transactions', 'admin-transaction-stats']) {
        queryClient.invalidateQueries({ queryKey: [key] })
      }
    },
  })
  function close() {
    setIsOpen(false)
    setCode(NO_CODE)
    save.reset()
  }

  if (order.status !== 'cancelled' || ['awaiting_confirmation', 'expired'].includes(order.refund?.status ?? '')) return null
  if (!isOpen) {
    return (
      <button type="button" onClick={() => setIsOpen(true)} className="btn-secondary w-full text-sm">
        Record Gold That Arrived
      </button>
    )
  }
  // Of an order that its advertiser collected, the gold can be theirs or of the customer
  if (order.hand_over) return <HandOverForm order={order} title="Record Gold That Arrived" onDone={close} onCancel={close} />
  return (
    <form
      key={order.gold_paid}  // what somebody else wrote down can be this gold: they look at it again
      aria-label="Gold for a cancelled order"
      className="border border-gray-700 rounded-lg p-4 space-y-3 text-sm"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate(new FormData(e.currentTarget))
      }}
    >
      <p className="text-gray-300">
        This order is cancelled, and stays so. Write down the gold that arrived for it, and then give it back to the customer.
      </p>
      {FIELDS.map(({ name, label, type }) => (
        <div key={name}>
          <label htmlFor={`late-${name}`} className="block text-xs text-gray-400 mb-1">{label}</label>
          <input id={`late-${name}`} name={name} type={type} min={type === 'number' ? 1 : undefined} required className="input w-full" />
        </div>
      ))}
      <GoldCode order={order} value={code} onChange={setCode} />
      {save.isError && <p role="alert" className="text-red-400">{goldReason(save.error)}</p>}
      <div className="flex gap-2">
        <button type="button" onClick={close} className="btn-secondary flex-1">Cancel</button>
        <button type="submit" disabled={save.isPending || !saysCode(code)} className="btn-primary flex-1 disabled:opacity-50">
          {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}
