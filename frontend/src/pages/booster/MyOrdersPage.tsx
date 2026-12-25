import { formatQuotedGold } from '../../utils/format'
import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import { ordersApi, customerExperienceApi, Order, LiveTracking } from '../../services/api'
import { toast } from 'sonner'
import { BOOST_STEPS } from './shared/boosterHelpers'
import { useBoosterEarningsRate, calculatePayout } from '../../hooks/useConfig'
import OrderDetailPanel from './shared/OrderDetailPanel'
import EmptyState from '../../components/EmptyState'
import { SEO } from '../../components/SEO'

export default function MyOrdersPage() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const earningsRate = useBoosterEarningsRate()
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null)

  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))

  // Fetch booster's orders by status
  const { data: myOrdersConfirmedData, isLoading: myOrdersConfirmedLoading } = useQuery({
    queryKey: ['booster-orders', 'confirmed'],
    queryFn: () => ordersApi.list({ status: 'confirmed', booster_orders: true }),
    enabled,
    refetchInterval: 30000,
  })

  const { data: myOrdersInProgressData, isLoading: myOrdersInProgressLoading } = useQuery({
    queryKey: ['booster-orders', 'in_progress'],
    queryFn: () => ordersApi.list({ status: 'in_progress', booster_orders: true }),
    enabled,
    refetchInterval: 30000,
  })

  const { data: myOrdersCompletedData, isLoading: myOrdersCompletedLoading } = useQuery({
    queryKey: ['booster-orders', 'completed'],
    queryFn: () => ordersApi.list({ status: 'completed', booster_orders: true }),
    enabled,
    refetchInterval: 30000,
  })

  const myOrdersLoading = myOrdersConfirmedLoading || myOrdersInProgressLoading || myOrdersCompletedLoading
  const myOrdersConfirmed: Order[] = myOrdersConfirmedData?.data?.orders || []
  const myOrdersInProgress: Order[] = myOrdersInProgressData?.data?.orders || []
  const myOrdersCompleted: Order[] = myOrdersCompletedData?.data?.orders || []
  const selectedOrder = [...myOrdersInProgress, ...myOrdersConfirmed, ...myOrdersCompleted]
    .find(order => order.id === selectedOrderId)
  const startOrder = useMutation({
    mutationFn: (id: string) => ordersApi.acceptAssignment(id),
    onError: (error: any) => toast.error(error.response?.data?.detail || 'Could not start this order.'),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
      queryClient.invalidateQueries({ queryKey: ['orders', 'assigned'] })
    },
  })

  // Fetch tracking for selected order
  const { data: trackingData, isLoading: trackingLoading } = useQuery({
    queryKey: ['tracking', selectedOrder?.id],
    queryFn: () => customerExperienceApi.getTracking(selectedOrder!.id),
    enabled: !!selectedOrder && selectedOrder.booster_id === user?.id && selectedOrder.status === 'in_progress',
  })

  // Fetch screenshots for selected order
  const { data: screenshotsData, refetch: refetchScreenshots } = useQuery({
    queryKey: ['screenshots', selectedOrder?.id],
    queryFn: () => customerExperienceApi.getScreenshots(selectedOrder!.id),
    enabled: !!selectedOrder && selectedOrder.booster_id === user?.id,
  })

  // Update tracking mutation
  const updateTrackingMutation = useMutation({
    mutationFn: ({ orderId, step }: { orderId: string; step: string }) =>
      customerExperienceApi.updateTracking(orderId, step),
    onSuccess: (_data, variables) => {
      const stepInfo = BOOST_STEPS.find((s) => s.value === variables.step)
      toast.success(`Stage updated: ${stepInfo?.label || variables.step}`)
      queryClient.invalidateQueries({ queryKey: ['tracking', selectedOrder?.id] })
      queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
    },
    onError: (err: any) => {
      const status = err.response?.status
      const detail = err.response?.data?.detail || 'Failed to update progress'
      if (status === 409) {
        toast.error('This order has been reassigned')
      } else {
        toast.error(detail)
      }
      queryClient.invalidateQueries({ queryKey: ['tracking', selectedOrder?.id] })
      queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
    },
  })

  // Upload screenshot mutation
  const uploadScreenshotMutation = useMutation({
    mutationFn: ({ orderId, file, caption }: { orderId: string; file: File; caption?: string }) =>
      customerExperienceApi.uploadScreenshot(orderId, file, caption),
    onSuccess: () => {
      refetchScreenshots()
    },
  })

  // Complete order mutation
  const completeMutation = useMutation({
    mutationFn: (orderId: string) => ordersApi.complete(orderId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
      queryClient.invalidateQueries({ queryKey: ['tracking', selectedOrder?.id] })
      toast.success('Order marked as completed! Payout has been queued.')
    },
    onError: (err: any) => {
      const detail = err?.response?.data?.detail || 'Failed to complete order'
      toast.error(detail)
    },
  })

  const tracking: LiveTracking | undefined = trackingData?.data
  const screenshots = screenshotsData?.data || []

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <SEO title="My Orders" description="View and manage your claimed boost orders." keywords="booster, my orders" noIndex />
      {/* Orders List */}
      <div className="lg:col-span-1">
        <div className="card p-4">
          <h2 className="text-lg font-bold mb-4">Your Assigned Orders</h2>

          {myOrdersLoading && (
            <div className="text-center py-8 text-gray-400">Loading...</div>
          )}

          {!myOrdersLoading && myOrdersConfirmed.length === 0 && myOrdersInProgress.length === 0 && myOrdersCompleted.length === 0 && (
            <EmptyState
              variant="orders"
              title="No Orders Yet"
              description="No active orders assigned to you. Roll for orders to get started!"
            />
          )}

          <div className="space-y-3">
            {/* Assembling / Assigned Orders */}
            {myOrdersConfirmed.length > 0 && (
              <div className="mb-4">
                <div className="text-xs text-blue-400 font-bold uppercase tracking-wide mb-2">
                  {'\uD83D\uDEE0\uFE0F'} Assigned ({myOrdersConfirmed.length})
                </div>
                {myOrdersConfirmed.map((order) => (
                  <div
                    key={order.id}
                    onClick={() => setSelectedOrderId(order.id)}
                    className={`p-4 rounded-lg cursor-pointer transition-all mb-2 ${
                      selectedOrder?.id === order.id
                        ? 'bg-blue-500/20 border border-blue-500'
                        : 'bg-midnight-void/50 hover:bg-midnight-void/70 border border-transparent'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex-1 min-w-0">
                        <div className="font-bold text-wow-gold">{order.order_number}</div>
                        <div className="text-sm text-gray-300 truncate">{order.service_name || '[Custom]'}</div>
                        <div className="text-xs text-gray-500 mt-1">
                          {order.character_name}-{order.character_realm} ({order.region.toUpperCase()})
                        </div>
                      </div>
                      <div className="text-right">
                        <div className="text-sm font-medium text-green-400">
                          {formatQuotedGold(order.my_payout ?? calculatePayout(order.total_gold, earningsRate, order.required_boosters || 1))}
                        </div>
                        <span className="text-xs px-2 py-0.5 rounded bg-blue-500/20 text-blue-400">
                          {order.required_boosters > 1 ? (order.assembly_status === 'ready' ? 'group ready' : 'assembling') : 'ready to start'}
                        </span>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* In Progress Orders */}
            {myOrdersInProgress.length > 0 && (
              <div className="mb-4">
                <div className="text-xs text-orange-400 font-bold uppercase tracking-wide mb-2">
                  {'\uD83D\uDD04'} In Progress ({myOrdersInProgress.length})
                </div>
                {myOrdersInProgress.map((order) => (
                  <div
                    key={order.id}
                    onClick={() => setSelectedOrderId(order.id)}
                    className={`p-4 rounded-lg cursor-pointer transition-all mb-2 ${
                      selectedOrder?.id === order.id
                        ? 'bg-orange-500/20 border border-orange-500'
                        : 'bg-midnight-void/50 hover:bg-midnight-void/70 border border-transparent'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex-1 min-w-0">
                        <div className="font-bold text-wow-gold">{order.order_number}</div>
                        <div className="text-sm text-gray-300 truncate">{order.service_name || '[Custom]'}</div>
                        <div className="text-xs text-gray-500 mt-1">
                          {order.character_name}-{order.character_realm} ({order.region.toUpperCase()})
                        </div>
                      </div>
                      <div className="text-right">
                        <div className="text-sm font-medium text-green-400">
                          {formatQuotedGold(order.my_payout ?? calculatePayout(order.total_gold, earningsRate, order.required_boosters || 1))}
                        </div>
                        <div className="text-xs text-gray-500">your cut</div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Completed Orders */}
            {myOrdersCompleted.length > 0 && (
              <div>
                <div className="text-xs text-green-400 font-bold uppercase tracking-wide mb-2">
                  {'\u2705'} Completed ({myOrdersCompleted.length})
                </div>
                {myOrdersCompleted.slice(0, 10).map((order) => (
                  <div
                    key={order.id}
                    onClick={() => setSelectedOrderId(order.id)}
                    className={`p-4 rounded-lg cursor-pointer transition-all mb-2 ${
                      selectedOrder?.id === order.id
                        ? 'bg-green-500/20 border border-green-500'
                        : 'bg-midnight-void/50 hover:bg-midnight-void/70 border border-transparent'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex-1 min-w-0">
                        <div className="font-bold text-gray-400">{order.order_number}</div>
                        <div className="text-sm text-gray-500 truncate">{order.service_name || '[Custom]'}</div>
                        <div className="text-xs text-gray-500 mt-1">
                          {order.character_name}-{order.character_realm}
                        </div>
                      </div>
                      <div className="text-right">
                        <div className="text-sm font-medium text-green-400">
                          +{formatQuotedGold(order.my_payout ?? calculatePayout(order.total_gold, earningsRate, order.required_boosters || 1))}
                        </div>
                        <span className="text-xs px-2 py-0.5 rounded bg-green-500/20 text-green-400">
                          completed
                        </span>
                      </div>
                    </div>
                  </div>
                ))}
                {myOrdersCompleted.length > 10 && (
                  <div className="text-center text-xs text-gray-500 mt-2">
                    +{myOrdersCompleted.length - 10} more completed orders
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Order Details & Actions */}
      <div className="lg:col-span-2">
        {!selectedOrder ? (
          <div className="card p-8">
            <EmptyState
              variant="generic"
              title="Select an Order"
              description="Click on an order from the list to view details and take action"
            />
          </div>
        ) : (
          <>
            {selectedOrder.status === 'confirmed' && selectedOrder.required_boosters === 1 && (
              <div className="card mb-4 p-4 flex flex-wrap gap-3 justify-between items-center">
                <div>
                  <h3 className="font-semibold text-wow-gold">Ready to start</h3>
                  <p className="text-sm text-gray-400">Start this order to begin tracking your progress.</p>
                </div>
                <button
                  className="btn-primary disabled:opacity-50"
                  onClick={() => startOrder.mutate(selectedOrder.id)}
                  disabled={startOrder.isPending}
                >
                  {startOrder.isPending ? 'Starting…' : 'Start Order'}
                </button>
              </div>
            )}
            <OrderDetailPanel
              selectedOrder={selectedOrder}
              userId={user!.id}
              tracking={tracking}
              trackingLoading={trackingLoading}
              screenshots={screenshots}
              updateTrackingMutation={updateTrackingMutation}
              uploadScreenshotMutation={uploadScreenshotMutation}
              onComplete={(orderId) => completeMutation.mutate(orderId)}
              completePending={completeMutation.isPending}
            />
          </>
        )}
      </div>
    </div>
  )
}
