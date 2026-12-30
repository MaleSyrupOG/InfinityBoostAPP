import { formatPercent, payoutEach } from '../../utils/format'
import type { RecommendedOrder } from '../../services/api'
import { ROLE_DISPLAY } from '../../pages/booster/shared/boosterHelpers'
import { soldAs } from '../../utils/status'
function matchBadgeColor(score: number): string {
  if (score >= 80) return 'text-wow-gold'
  if (score >= 60) return 'text-green-400'
  return 'text-blue-400'
}

function totalSlots(roles: Record<string, number>): number {
  return Object.values(roles).reduce((sum, n) => sum + n, 0)
}

function totalFilled(filled: Record<string, number> | null): number {
  if (!filled) return 0
  return Object.values(filled).reduce((sum, n) => sum + n, 0)
}

interface RecommendedOrdersProps {
  orders: RecommendedOrder[]
  onOrderClick?: (orderNumber: string) => void
}

function RecommendedOrders({ orders, onOrderClick }: RecommendedOrdersProps) {
  if (orders.length === 0) return null

  return (
    <div className="bg-wow-accent rounded-lg p-5">
      <h3 className="text-sm font-bold text-white uppercase tracking-wide mb-4">
        Recommended For You
      </h3>
      <div className="space-y-3">
        {orders.map((order) => (
          <button
            type="button"
            key={order.id}
            onClick={() => onOrderClick?.(order.order_number)}
            className="block w-full text-left p-3 rounded-lg bg-midnight-void/50 border border-transparent hover:border-blue-500/50 transition-all"
          >
            <div className="flex items-start justify-between gap-2 mb-2">
              <div className="flex-1 min-w-0">
                <div className="font-bold text-white truncate text-sm">
                  {soldAs(order)}
                </div>
                <div className="text-xs text-gray-500">{order.order_number}</div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <span className="text-sm font-medium text-green-400">
                  {payoutEach(order.payout_gold, order.required_boosters)}
                </span>
                <span className={`text-sm font-bold ${matchBadgeColor(order.match_score)}`}>
                  {formatPercent(order.match_score)}
                </span>
              </div>
            </div>

            {order.reasons.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {order.reasons.map((reason) => (
                  <span
                    key={reason}
                    className="bg-gray-700/50 text-xs px-2 py-0.5 rounded-full text-gray-300"
                  >
                    {reason}
                  </span>
                ))}
              </div>
            )}

            {order.required_roles && (
              <div className="flex flex-wrap items-center gap-1.5 mt-1.5">
                {Object.entries(order.required_roles).map(([role, count]) => (
                  <span
                    key={role}
                    className="bg-purple-500/20 text-xs px-2 py-0.5 rounded-full text-purple-300"
                  >
                    {ROLE_DISPLAY[role] || role} x{count}
                  </span>
                ))}
                <span className="text-xs text-gray-500">
                  {totalFilled(order.filled_roles)}/{totalSlots(order.required_roles)} filled
                </span>
              </div>
            )}
          </button>
        ))}
      </div>
    </div>
  )
}

export default RecommendedOrders
