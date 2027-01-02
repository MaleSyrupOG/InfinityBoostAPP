import type { Order } from '../../services/api'
import { isCollected } from '../../utils/handOver'
import StatusBadge from '../ui/StatusBadge'

/** Somebody says that they sent gold of an order, and an admin has to look. In the lists and on its page. */
export default function ToCheck({ order }: { order: Order }) {
  const isHandOver = order.hand_over?.state === 'handed_over'
  if (!isHandOver && !(order.status === 'pending' && order.payment_submitted_at && !isCollected(order))) return null
  return <StatusBadge kind="to_check" status={isHandOver ? 'hand_over' : 'payment'} />
}
