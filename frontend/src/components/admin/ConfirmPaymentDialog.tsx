import { useEffect, useState } from 'react'
import type { Order, PaymentConfirmed } from '../../services/api'
import { isPaidWithBalance } from '../../utils/format'
import GoldCode, { NO_CODE, cameWith, saysCode } from './GoldCode'
import NoSeatLeft, { seatGone } from './NoSeatLeft'
import { ConfirmAction } from './shared'

interface ConfirmPaymentDialogProps {
  /** Null: it is closed. */
  order: Order | null
  /** What the admin has to know of its boosters before its roll opens. */
  team: string
  isPending: boolean
  onConfirm: (payment: { orderId: string; came?: PaymentConfirmed }) => void
  onClose: () => void
}

/** The payment that a customer says they sent. If no gold arrives, because a balance covers it or it was written down before,
 *  there is no code to ask for. */
export default function ConfirmPaymentDialog({ order, team, isPending, onConfirm, onClose }: ConfirmPaymentDialogProps) {
  const [value, setValue] = useState(NO_CODE)
  const gold = order ? order.total_gold - order.gold_paid : 0
  // Another price, or gold that somebody else wrote down while it is open: they look at it again
  const isOpen = order !== null
  useEffect(() => setValue(NO_CODE), [isOpen, gold])

  const isGone = !!seatGone(order)  // somebody else has the seat: this gold goes back
  const what = !order ? '' : isPaidWithBalance(order)
    ? `The balance of the customer covers order ${order.order_number}. There is no gold to receive.`
    : `Confirm that gold was received for order ${order.order_number}?`

  return (
    <ConfirmAction
      isOpen={isOpen}
      onConfirm={() => order && onConfirm({ orderId: order.id, came: gold > 0 ? { ...cameWith(value), left: gold, ...(isGone ? { give_back: true } : {}) } : undefined })}
      onCancel={onClose}
      title={isGone ? 'Give the Gold Back' : 'Confirm Payment'}
      message={isGone ? `No seat is left for order ${order?.order_number}.` : `${what} ${order?.seat ? 'Its seat is reserved then.' : `This will advance the order to Confirmed.${team}`}`}
      confirmLabel={isGone ? 'Give the Gold Back' : 'Confirm Payment'}
      variant="warning"
      isReady={gold <= 0 || saysCode(value)}
      isPending={isPending}
    >
      {order && gold > 0 && (
        <div className="mt-4 text-left space-y-3">
          <NoSeatLeft order={order} />
          <GoldCode order={order} gold={gold} value={value} onChange={setValue} />
        </div>
      )}
    </ConfirmAction>
  )
}
