import { formatLocalTime } from '../utils/orderTime'

/** Until when an unpaid order can be paid. The backend sets the deadline and cancels the order. */
export default function PaymentDeadline({ dueAt }: { dueAt?: string | null }) {
  if (!dueAt) return null
  return (
    <p className="text-yellow-300 text-sm mb-3">
      Pay before <time dateTime={dueAt + 'Z'}>{formatLocalTime(dueAt)}</time>. After that the order is cancelled automatically.
    </p>
  )
}
