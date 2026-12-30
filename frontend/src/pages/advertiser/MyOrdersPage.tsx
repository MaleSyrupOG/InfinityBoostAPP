import StatusBadge from '../../components/ui/StatusBadge'
import { formatDateTime, formatGold } from '../../utils/format'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { advertiserApi } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { parseDiscordRoles } from '../../utils/discord'
import { hasRole } from '../../services/api/auth'
import type { AdvertiserOrder } from '../../services/api'
import EmptyState from '../../components/EmptyState'
import QueryError from '../../components/ui/QueryError'
import { SEO } from '../../components/SEO'

/** What they have to do with the gold of an order that they collect, or did, with the page that says how. */
function CollectedMark({ order }: { order: AdvertiserOrder }) {
  const gold = order.hand_over
  if (!gold) return null
  const page = `/lookup?order=${order.order_number}`
  if (gold.state === 'to_hand_over' || gold.state === 'to_collect') {
    return (
      <Link to={page} className={`block text-xs hover:underline ${gold.state === 'to_hand_over' ? 'text-red-400' : 'text-yellow-400'}`}>
        {gold.state === 'to_hand_over' ? `Hand over ${formatGold(gold.left)}` : 'You collect it'}
      </Link>
    )
  }
  if (gold.state === 'handed_over') return <Link to={page} className="block text-xs text-blue-400 hover:underline">Being checked</Link>
  return gold.kept > 0 ? <Link to={page} className="block text-xs text-gray-400 hover:underline">Kept {formatGold(gold.kept)}</Link> : null
}

function MyOrdersPage() {
  const { isAuthenticated, user } = useAuth()
  const [orderStatusFilter, setOrderStatusFilter] = useState<string>('')

  const hasAccess = isAuthenticated && (
    hasRole(user, 'advertiser') || hasRole(user, 'admin') ||
    parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID)
  )

  const { data: ordersData, isLoading: ordersLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['advertiser-orders', orderStatusFilter],
    queryFn: () => advertiserApi.getMyOrders({ status: orderStatusFilter || undefined }),
    enabled: hasAccess,
  })

  const orders = ordersData?.data?.orders || []

  return (
    <div>
      <SEO title="My Orders" description="View orders you created as an advertiser." keywords="advertiser, orders" noIndex />
      <div className="flex justify-between items-center mb-4">
        <h2 className="text-xl font-bold">Orders You Created</h2>
        <select
          value={orderStatusFilter}
          onChange={(e) => setOrderStatusFilter(e.target.value)}
          className="bg-gray-700 border border-gray-600 rounded px-3 py-2 text-sm"
        >
          <option value="">All Statuses</option>
          <option value="pending">Pending</option>
          <option value="confirmed">Confirmed</option>
          <option value="rolling">Rolling</option>
          <option value="in_progress">In Progress</option>
          <option value="completed">Completed</option>
        </select>
      </div>

      {ordersLoading ? (
        <div className="text-center py-8 text-gray-400">Loading orders...</div>
      ) : isError ? (
        <QueryError error={error} onRetry={() => refetch()} what="your orders" retrying={isFetching} />
      ) : orders.length === 0 && orderStatusFilter ? (
        <EmptyState
          variant="orders"
          title="No orders match this filter"
          description="None of your orders has this status."
          action={{ label: 'Clear filter', onClick: () => setOrderStatusFilter('') }}
        />
      ) : orders.length === 0 ? (
        <EmptyState
          variant="orders"
          title="No Orders Found"
          description="You haven't created any orders yet. Create your first order to get started!"
        />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="text-left text-gray-400 border-b border-gray-700">
                <th className="pb-3 pr-4">Order</th>
                <th className="pb-3 pr-4">Service</th>
                <th className="pb-3 pr-4">Customer</th>
                <th className="pb-3 pr-4">Status</th>
                <th className="pb-3 pr-4 text-right">Gold</th>
                <th className="pb-3 text-right">Your Cut</th>
              </tr>
            </thead>
            <tbody>
              {orders.map((order: AdvertiserOrder) => (
                <tr key={order.id} className="border-b border-gray-700/50">
                  <td className="py-3 pr-4">
                    <div className="font-mono text-wow-gold">{order.order_number}</div>
                    <div className="text-xs text-gray-500">{formatDateTime(order.created_at)}</div>
                  </td>
                  <td className="py-3 pr-4">
                    <div className="text-sm">{order.service_name || '[Custom]'}</div>
                    <div className="text-xs text-gray-500">
                      {order.character_name} - {order.character_realm}
                    </div>
                  </td>
                  <td className="py-3 pr-4 text-sm">{order.customer_name}</td>
                  <td className="py-3 pr-4">
                    <StatusBadge status={order.status} />
                  </td>
                  <td className="py-3 pr-4 text-right font-medium">{formatGold(order.total_gold)}</td>
                  <td className="py-3 text-right font-medium text-green-400" title={`${order.commission_rate_display} rate`}>
                    {formatGold(order.advertiser_cut)}
                    <div className="text-xs text-gray-500">{order.commission_rate_display}</div>
                    <CollectedMark order={order} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export default MyOrdersPage
