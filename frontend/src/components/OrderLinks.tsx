import { Link, useNavigate } from 'react-router'
import type { Order } from '../services/api'
import { isBundleOrder } from '../utils/bundle'

/** What a customer can do with an order that they paid: order it again, and its dispute. In its row of My Orders and at the end of its page. */
export default function OrderLinks({ order }: { order: Order }) {
  const navigate = useNavigate(), isBundle = isBundleOrder(order)
  return (
    <>
      {/* A bundle is bought whole, on its page. The window of a service would sell the first one of its services. A seat is of one run. */}
      {order.status === 'completed' && !order.seat && (isBundle ? order.bundle_on_sale : order.service_id) && (
        <button
          type="button"
          onClick={() => navigate(isBundle ? `/bundle/${order.bundle_id}?region=${order.region}` : `/service/${order.service_id}?reorder=${order.id}`)}
          className="text-blue-400 hover:text-blue-300 hover:underline"
          aria-label={isBundle ? 'Reorder this bundle' : 'Reorder this service'}
        >
          Reorder
        </button>
      )}
      {order.open_dispute_id ? (
        <Link to={`/disputes?dispute=${order.open_dispute_id}`} className="text-red-400 hover:text-red-300 hover:underline">See the Dispute</Link>
      ) : order.status !== 'cancelled' && order.status !== 'pending' && (
        <Link to={`/disputes?order=${order.id}`} className="text-red-400 hover:text-red-300 hover:underline">Open a Dispute</Link>
      )}
    </>
  )
}
