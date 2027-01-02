import type { PayTo } from '../services/api'
import { formatLocalTime } from '../utils/orderTime'

/** Until when an unpaid order can be paid. The backend sets the deadline and cancels the order. While no character receives its
 *  gold no time runs, and the backend gives no date (services/payment_deadline.py). */
export default function PaymentDeadline({ dueAt, payTo }: { dueAt?: string | null; payTo?: PayTo | null }) {
  if (!dueAt) {
    return payTo ? null : (
      <p className="text-yellow-300 text-sm mb-3">Your time to pay starts when an admin tells you which character receives the gold.</p>
    )
  }
  return (
    <p className="text-yellow-300 text-sm mb-3">
      Pay before <time dateTime={dueAt + 'Z'}>{formatLocalTime(dueAt)}</time>. After that the order is cancelled automatically.
    </p>
  )
}
