import type { Order } from '../../services/api'
import { formatGold } from '../../utils/format'
import { ConfirmAction } from './shared'

interface CompleteOrderDialogProps {
  /** Null: it is closed. */
  order: Order | null
  isPending: boolean
  onConfirm: (orderId: string) => void
  onClose: () => void
}

/** What they kept of the gold of the customer is paid to them already: nobody has to pay it again. */
const itsAdvertiser = ({ advertiser_id, hand_over }: Order) =>
  !advertiser_id ? '.' : !hand_over?.kept ? ', and its advertiser their commission.'
    : `. Its advertiser has ${formatGold(hand_over.kept)} of their commission already, and is only owed the rest, if there is any.`

/** An admin says that an order is done, at any stage: its booster is asked too before they say it. */
export default function CompleteOrderDialog({ order, isPending, onConfirm, onClose }: CompleteOrderDialogProps) {
  return (
    <ConfirmAction
      isOpen={order !== null}
      onConfirm={() => order && onConfirm(order.id)}
      onCancel={onClose}
      title="Complete Order"
      message={order ? `Whoever boosted ${order.order_number} is owed their gold from now${itsAdvertiser(order)} Then the customer hears it, and is asked for a review. It cannot be undone.` : ''}
      confirmLabel="Complete Order"
      variant="warning"
      isPending={isPending}
    />
  )
}
