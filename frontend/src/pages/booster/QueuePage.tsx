import StatusBadge from '../../components/ui/StatusBadge'
import { formatQuotedGold } from '../../utils/format'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import { ordersApi, QueueOrder, CATEGORY_DISPLAY } from '../../services/api'
import { ROLE_DISPLAY } from './shared/boosterHelpers'
import EmptyState from '../../components/EmptyState'
import BoosterPageSkeleton from '../../components/booster/BoosterPageSkeleton'
import RecommendedOrders from '../../components/booster/RecommendedOrders'
import { SEO } from '../../components/SEO'
import { deadline } from './shared/RollCountdown'

function formatDuration(minutes: number): string {
  if (minutes >= 60) {
    const h = Math.floor(minutes / 60)
    const m = minutes % 60
    return m > 0 ? `~${h}h ${m}m` : `~${h}h`
  }
  return `~${minutes}m`
}

function formatRelativeTime(dateString: string): string {
  const now = Date.now()
  const then = deadline(dateString).getTime()
  const diffMs = now - then
  const diffMin = Math.floor(diffMs / 60000)
  if (diffMin < 1) return 'just now'
  if (diffMin < 60) return `${diffMin}m ago`
  const diffHours = Math.floor(diffMin / 60)
  if (diffHours < 24) return `${diffHours}h ago`
  const diffDays = Math.floor(diffHours / 24)
  return `${diffDays}d ago`
}

function FactionIcon({ faction }: { faction: string }) {
  if (faction === 'horde') {
    return <span className="text-red-400 font-bold text-xs">H</span>
  }
  return <span className="text-blue-400 font-bold text-xs">A</span>
}

export default function QueuePage() {
  const { isAuthenticated, user } = useAuth()
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null)
  const [sortNewestFirst, setSortNewestFirst] = useState(true)

  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))

  const { data: queueData, isLoading, isError } = useQuery({
    queryKey: ['orders', 'queue'],
    queryFn: () => ordersApi.getQueue(),
    enabled,
    refetchInterval: 15000,
  })

  const { data: recommendedData, isLoading: isRecLoading } = useQuery({
    queryKey: ['booster-recommended'],
    queryFn: () => ordersApi.getRecommended(),
    enabled,
    staleTime: 60000,
    refetchInterval: 30000,
  })

  const queueOrders: QueueOrder[] = queueData?.data || []
  const recommendedOrders = recommendedData?.data || []

  const sortedOrders = sortNewestFirst
    ? [...queueOrders].reverse()
    : queueOrders

  const selectedOrder = sortedOrders.find((o) => o.id === selectedOrderId) || null

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <SEO
        title="Available Queue"
        description="Browse available boost orders and find your next job."
        keywords="booster, queue, orders"
        noIndex
      />

      {/* Order List */}
      <div className="lg:col-span-1">
        {isRecLoading && (
          <div className="bg-wow-accent rounded-lg p-5 mb-6 animate-pulse" data-testid="recommendations-skeleton">
            <div className="h-4 bg-gray-700 rounded w-40 mb-4" />
            <div className="space-y-3">
              <div className="h-16 bg-midnight-void/50 rounded-lg" />
              <div className="h-16 bg-midnight-void/50 rounded-lg" />
            </div>
          </div>
        )}
        {!isRecLoading && recommendedOrders.length > 0 && (
          <RecommendedOrders
            orders={recommendedOrders}
            onOrderClick={(id) => {
              setSelectedOrderId(id)
              document.getElementById(`queue-order-${id}`)?.scrollIntoView({
                behavior: 'smooth',
                block: 'nearest',
              })
            }}
          />
        )}
        <div className="card p-4">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-lg font-bold">Available Orders</h2>
            <button
              onClick={() => setSortNewestFirst((v) => !v)}
              className="text-xs text-gray-400 hover:text-white transition-colors px-2 py-1 rounded border border-gray-700 hover:border-gray-500"
            >
              {sortNewestFirst ? 'Newest first' : 'Oldest first'}
            </button>
          </div>

          {isLoading && <BoosterPageSkeleton />}

          {!isLoading && isError && (
            <div className="p-4 bg-red-500/10 border border-red-500/30 rounded-lg text-sm text-red-400">
              Failed to load queue. Retrying automatically...
            </div>
          )}

          {!isLoading && !isError && queueOrders.length === 0 && (
            <EmptyState
              variant="rolling"
              title="No Orders Available"
              description="No orders available right now. Check back soon!"
            />
          )}

          <div className="space-y-3 max-h-[calc(100vh-280px)] overflow-y-auto">
            {sortedOrders.map((order) => (
              <div
                key={order.id}
                id={`queue-order-${order.id}`}
                onClick={() => setSelectedOrderId(order.id)}
                className={`p-4 rounded-lg cursor-pointer transition-all border-2 ${
                  selectedOrderId === order.id
                    ? 'bg-blue-500/20 border-blue-500'
                    : 'bg-midnight-void/50 border-transparent hover:border-blue-500/50'
                }`}
              >
                <div className="flex items-start justify-between gap-2 mb-2">
                  <div className="flex-1 min-w-0">
                    <div className="font-bold text-white truncate">
                      {order.service_name || 'Custom Order'}
                    </div>
                    <div className="text-xs text-gray-500">{order.order_number}</div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="text-xs text-wow-gold">
                      {formatQuotedGold(order.total_gold)}
                    </div>
                    <div className="text-sm font-medium text-green-400">
                      {formatQuotedGold(order.payout_gold)}
                    </div>
                    {order.required_boosters > 1 && (
                      <div className="text-xs text-gray-500">per booster</div>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-between text-xs text-gray-500">
                  <div className="flex items-center gap-2">
                    <span className="px-1.5 py-0.5 rounded bg-gray-700 text-gray-300 uppercase">
                      {order.region}
                    </span>
                    <FactionIcon faction={order.faction} />
                    {order.estimated_minutes != null && (
                      <span>{formatDuration(order.estimated_minutes)}</span>
                    )}
                  </div>
                  <span>{formatRelativeTime(order.created_at)}</span>
                </div>

                {/* Mobile: show extra info inline */}
                <div className="mt-2 flex items-center gap-2 text-xs text-gray-500 lg:hidden">
                  <span>{order.character_name}</span>
                  <span>-</span>
                  <span>{order.character_realm}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Detail Panel — hidden on mobile unless selected */}
      <div className="lg:col-span-2 hidden lg:block">
        {!selectedOrder ? (
          <div className="card p-8">
            <EmptyState
              variant="generic"
              title="Select an Order"
              description="Click on an order from the list to view details"
            />
          </div>
        ) : (
          <QueueOrderDetail order={selectedOrder} />
        )}
      </div>

      {/* Mobile detail: show below list when selected */}
      {selectedOrder && (
        <div className="lg:hidden">
          <QueueOrderDetail order={selectedOrder} />
        </div>
      )}
    </div>
  )
}

function QueueOrderDetail({ order }: { order: QueueOrder }) {
  const filledTotal = order.filled_roles
    ? Object.values(order.filled_roles).reduce((s, n) => s + n, 0)
    : 0
  const requiredTotal = order.required_roles
    ? Object.values(order.required_roles).reduce((s, n) => s + n, 0)
    : 0

  return (
    <div className="card p-6">
      <div className="flex items-start justify-between gap-4 mb-6">
        <div>
          <h2 className="text-xl font-bold text-wow-gold">{order.order_number}</h2>
          <p className="text-gray-400">{order.service_name || 'Custom Order'}</p>
          {order.service_category && (
            <span className="text-xs px-2 py-0.5 rounded bg-purple-500/20 text-purple-400 mt-1 inline-block">
              {CATEGORY_DISPLAY[order.service_category] || order.service_category}
            </span>
          )}
        </div>
        <StatusBadge status={order.status} size="md" />
      </div>

      <div className="grid grid-cols-2 gap-4 text-sm">
        <div>
          <span className="text-gray-500">Character:</span>
          <div className="font-medium">{order.character_name}</div>
        </div>
        <div>
          <span className="text-gray-500">Realm:</span>
          <div className="font-medium">{order.character_realm}</div>
        </div>
        <div>
          <span className="text-gray-500">Region:</span>
          <div className="font-medium uppercase">{order.region}</div>
        </div>
        <div>
          <span className="text-gray-500">Faction:</span>
          <div className="font-medium capitalize">{order.faction}</div>
        </div>
        <div>
          <span className="text-gray-500">Total Gold:</span>
          <div className="font-medium text-wow-gold">{formatQuotedGold(order.total_gold)}</div>
        </div>
        <div>
          <span className="text-gray-500">Your Payout:</span>
          <div className="font-medium text-green-400">{formatQuotedGold(order.payout_gold)}</div>
        </div>
        {order.estimated_minutes != null && (
          <div>
            <span className="text-gray-500">Est. Duration:</span>
            <div className="font-medium">{formatDuration(order.estimated_minutes)}</div>
          </div>
        )}
        {order.required_boosters > 1 && (
          <div>
            <span className="text-gray-500">Boosters Needed:</span>
            <div className="font-medium">{order.required_boosters}</div>
          </div>
        )}
        {order.required_roles && (
          <div className="col-span-2">
            <span className="text-gray-500">Roles Required:</span>
            <div className="flex flex-wrap items-center gap-2 mt-1">
              {Object.entries(order.required_roles).map(([role, count]) => {
                const filled = order.filled_roles?.[role] ?? 0
                return (
                  <span
                    key={role}
                    className="bg-purple-500/20 text-xs px-2 py-1 rounded text-purple-300"
                  >
                    {ROLE_DISPLAY[role] || role} x{count}
                    {filled > 0 && (
                      <span className="text-green-400 ml-1">({filled} filled)</span>
                    )}
                  </span>
                )
              })}
              <span className="text-xs text-gray-500">
                {filledTotal}/{requiredTotal} slots filled
              </span>
            </div>
          </div>
        )}
        <div className="col-span-2">
          <span className="text-gray-500">Created:</span>
          <div className="font-medium">
            {new Date(order.created_at).toLocaleDateString('en-US', {
              month: 'short',
              day: 'numeric',
              hour: '2-digit',
              minute: '2-digit',
            })}
          </div>
        </div>
      </div>

      <div className="mt-6 p-4 bg-blue-500/10 border border-blue-500/30 rounded-lg">
        <p className="text-sm text-gray-300">
          {order.required_boosters > 1
            ? 'The highest roll leads the group. When the round opens, roll once in Rolling or Discord Active Orders.'
            : 'This order is waiting for an admin to start the roll period. Once rolling begins, head to Discord to roll for assignment.'}
        </p>
      </div>
    </div>
  )
}
