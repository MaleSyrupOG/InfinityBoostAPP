import { useState, type ReactNode } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { adminApi, type Order } from '../../services/api'
import { goldReason } from '../../utils/apiError'
import { StillToChoose } from '../Choice'
import ArrivedGold, { NOTHING_YET, missingOf, whatArrived } from './ArrivedGold'
import GoldCode, { NO_CODE, PAYMENT_CODE, cameWith, saysCode } from './GoldCode'
import HandOverForm from './HandOverForm'

/** Where the form of a payment opens inside of a card. On the page of an order it has its own. */
export const PaymentBox = ({ children }: { children: ReactNode }) => (
  <section className="border border-gray-700 rounded-lg p-4">
    <h3 className="text-base font-bold mb-3">Record Payment</h3>
    {children}
  </section>
)

/** Gold that arrives for an order that is cancelled already. It does not pay the order: once it is written down, OrderRefund
 *  gives it back with its receipt. While a return waits for its customer the API takes no more. */
export default function LateGold({ order }: { order: Order }) {
  const queryClient = useQueryClient()
  const [isOpen, setIsOpen] = useState(false)
  const [code, setCode] = useState(NO_CODE)
  const [arrived, setArrived] = useState(NOTHING_YET)
  // What somebody else wrote down can be this gold: they look at it again
  const [seen, setSeen] = useState(order.gold_paid)
  if (seen !== order.gold_paid) {
    setSeen(order.gold_paid)
    setArrived(NOTHING_YET)
  }
  const save = useMutation({
    mutationFn: () => adminApi.recordPayment({
      order_id: order.id,
      ...whatArrived(arrived),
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
    setArrived(NOTHING_YET)
    save.reset()
  }

  const left = [...missingOf(arrived), !saysCode(code) && PAYMENT_CODE]

  if (order.status !== 'cancelled' || ['awaiting_confirmation', 'expired'].includes(order.refund?.status ?? '')) return null
  if (!isOpen) {
    return (
      <button type="button" onClick={() => setIsOpen(true)} className="btn-secondary w-full text-sm">
        Record Payment
      </button>
    )
  }
  // Of an order that its advertiser collected, the gold can be theirs or of the customer
  if (order.hand_over) return <PaymentBox><HandOverForm order={order} onDone={close} onCancel={close} /></PaymentBox>
  return (
    <PaymentBox>
      <form
        aria-label="Record Payment"
        className="space-y-4 text-sm"
        onSubmit={(e) => {
          e.preventDefault()
          save.mutate()
        }}
      >
        <p className="text-gray-300">
          This order is cancelled, and stays so. Write down the gold that arrived for it, and then give it back to the customer.
        </p>
        <ArrivedGold value={arrived} onChange={setArrived} />
        <GoldCode order={order} value={code} onChange={setCode} />
        {save.isError && <p role="alert" className="text-red-400">{goldReason(save.error)}</p>}
        <StillToChoose names={left} />
        <div className="flex gap-2">
          <button type="button" onClick={close} className="btn-secondary text-sm">Cancel</button>
          <button type="submit" disabled={save.isPending || left.some(Boolean)} className="btn-primary text-sm">
            {save.isPending ? 'Saving...' : 'Record Payment'}
          </button>
        </div>
      </form>
    </PaymentBox>
  )
}
