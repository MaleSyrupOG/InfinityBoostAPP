import { Link } from 'react-router'
import type { Order } from '../../services/api'
import { ROUTES } from '../../constants/routes'

/** Why the payment of a seat of a run cannot be confirmed any more. Undefined: there is a seat for it, or it is no seat. */
export const seatGone = (order?: Order | null) => (order?.status === 'pending' && order.seat?.no_seat_left) || undefined

/** What an admin reads once they gave it back. The order did not go on, and somebody waits for their gold. */
export const GAVE_IT_BACK = {
  type: 'success' as const, title: 'Gold to give back', message: 'The order is cancelled, and its gold is written down. Return it in the game, and then in the order.',
}

/** What an admin does with gold that came for a seat that somebody else has. */
export default function NoSeatLeft({ order }: { order: Order }) {
  const why = seatGone(order)
  if (!why || !order.seat) return null
  return (
    <p role="status" className="rounded-lg border border-yellow-500/50 bg-yellow-500/10 p-3 text-sm text-yellow-300 break-words">
      <strong>{why}.</strong> If there is room for one more in{' '}
      <Link to={ROUTES.adminRaids} className="underline">{order.seat.run_name}</Link>, give it one seat more and confirm the payment. If not, give the
      gold back: it is written down, the order is cancelled, and its customer gets a receipt when you return it.
    </p>
  )
}
