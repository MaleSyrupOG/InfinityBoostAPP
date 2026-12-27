import StatusBadge from '../../components/ui/StatusBadge'
import { formatQuotedGold } from '../../utils/format'
import { useState, useEffect } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import { ordersApi, customerExperienceApi, Order, OrderRoll, LiveTracking } from '../../services/api'
import { useBoosterEarningsRate, calculatePayout } from '../../hooks/useConfig'
import RollCountdown from './shared/RollCountdown'
import OrderDetailPanel from './shared/OrderDetailPanel'
import EmptyState from '../../components/EmptyState'
import { SEO } from '../../components/SEO'
import { GAME_ROLE_LABELS, GameRole } from '../../utils/wow-constants'

export default function RollingPage() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const earningsRate = useBoosterEarningsRate()
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null)

  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))

  // Fetch orders in rolling state
  const { data: rollingOrdersData, isLoading: rollingLoading } = useQuery({
    queryKey: ['rolling-orders'],
    queryFn: () => ordersApi.getActiveRolls(),
    enabled,
    refetchInterval: 10000,
  })

  // Fetch tracking for selected order
  const { data: trackingData, isLoading: trackingLoading } = useQuery({
    queryKey: ['tracking', selectedOrder?.id],
    queryFn: () => customerExperienceApi.getTracking(selectedOrder!.id),
    enabled: !!selectedOrder && selectedOrder.status === 'in_progress',
  })

  // Fetch screenshots for selected order
  const { data: screenshotsData, refetch: refetchScreenshots } = useQuery({
    queryKey: ['screenshots', selectedOrder?.id],
    queryFn: () => customerExperienceApi.getScreenshots(selectedOrder!.id),
    enabled: !!selectedOrder && selectedOrder.status === 'in_progress',
  })

  // Update tracking mutation
  const updateTrackingMutation = useMutation({
    mutationFn: ({ orderId, step }: { orderId: string; step: string }) =>
      customerExperienceApi.updateTracking(orderId, step),
    onSuccess: () => {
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

  // Roll mutation
  const rollMutation = useMutation({
    mutationFn: ({ orderId, role }: { orderId: string; role: GameRole }) => ordersApi.roll(orderId, role),
    onSuccess: (response, { orderId, role }) => {
      toast.success(`You rolled ${response.data.roll_value} as ${GAME_ROLE_LABELS[role]}!`)
      // The answer has the whole list: if the next one fails, the buttons must not come back for a second roll.
      queryClient.setQueryData(['rolls', orderId], { ...response, data: response.data.current_rolls })
      queryClient.invalidateQueries({ queryKey: ['rolls', orderId] })
      queryClient.invalidateQueries({ queryKey: ['rolling-orders'] })
    },
    onError: (error: any) => {
      const msg = error.response?.data?.detail || 'Failed to roll'
      toast.error(msg)
    },
  })

  // Rolls query for selected order
  const { data: rollsData, isLoading: rollsLoading } = useQuery({
    queryKey: ['rolls', selectedOrder?.id],
    queryFn: () => ordersApi.getRolls(selectedOrder!.id),
    enabled: !!selectedOrder && selectedOrder.status === 'rolling',
    refetchInterval: 5000,
  })

  const rollingOrders: Order[] = rollingOrdersData?.data || []
  const tracking: LiveTracking | undefined = trackingData?.data
  const screenshots = screenshotsData?.data || []
  const allRolls: OrderRoll[] = rollsData?.data || []
  const myRoll = allRolls.find(r => r.booster_id === user?.id) || null

  // Clear stale selectedOrder when it's no longer in the rolling list
  // (e.g., admin ended the roll, order transitioned away from ROLLING)
  useEffect(() => {
    if (selectedOrder && rollingOrdersData) {
      const current = rollingOrders.find(o => o.id === selectedOrder.id)
      if (!current) setSelectedOrder(null)
      else if (current.roll_ends_at !== selectedOrder.roll_ends_at) setSelectedOrder(current)
    }
  }, [rollingOrdersData, rollingOrders, selectedOrder])

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <SEO title="Available Orders" description="Browse and claim available boost orders." keywords="booster, orders" noIndex />
      {/* Orders List */}
      <div className="lg:col-span-1">
        <div className="card p-4">
          <h2 className="text-lg font-bold mb-4">
            {'\uD83C\uDFB2'} Orders Open for Roll
          </h2>

          {rollingLoading && (
            <div className="text-center py-8 text-gray-400">Loading...</div>
          )}

          {!rollingLoading && rollingOrders.length === 0 && (
            <EmptyState
              variant="rolling"
              title="No Orders Rolling"
              description="No orders are currently open for roll. Check back soon!"
            />
          )}

          <div className="space-y-3">
            {rollingOrders.map((order) => (
              <div
                key={order.id}
                onClick={() => setSelectedOrder(order)}
                className={`p-4 rounded-lg cursor-pointer transition-all border-2 ${
                  selectedOrder?.id === order.id
                    ? 'bg-purple-500/20 border-purple-500'
                    : 'bg-midnight-void/50 border-transparent hover:border-purple-500/50'
                }`}
              >
                <div className="flex items-start justify-between gap-2 mb-2">
                  <div className="flex-1 min-w-0">
                    <div className="font-bold text-wow-gold">{order.order_number}</div>
                    <div className="text-sm text-gray-300 truncate">{order.service_name || '[Custom]'}</div>
                    {order.required_boosters > 1 && <div className="text-xs text-purple-300 mt-1">Leader roll · Team of {order.required_boosters}</div>}
                  </div>
                  <div className="text-right">
                    <div className="text-sm font-medium text-green-400">
                      {formatQuotedGold(calculatePayout(order.total_gold, earningsRate, order.required_boosters || 1))}
                    </div>
                    <StatusBadge status={order.status} />
                  </div>
                </div>
                {order.roll_ends_at && (
                  <div className="flex items-center justify-between text-sm">
                    <span className="text-gray-500">Time left:</span>
                    <RollCountdown endTime={order.roll_ends_at} />
                  </div>
                )}
                <div className="flex items-center justify-between text-xs text-gray-500 mt-1">
                  <span>{order.character_realm} ({order.region.toUpperCase()})</span>
                  <span>{order.roll_count || 0} rolls</span>
                </div>
              </div>
            ))}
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
          <OrderDetailPanel
            selectedOrder={selectedOrder}
            userId={user!.id}
            tracking={tracking}
            trackingLoading={trackingLoading}
            screenshots={screenshots}
            updateTrackingMutation={updateTrackingMutation}
            uploadScreenshotMutation={uploadScreenshotMutation}
            onRoll={(orderId, role) => rollMutation.mutate({ orderId, role })}
            isRolling={rollMutation.isPending}
            myRoll={myRoll}
            allRolls={allRolls}
            rollsLoading={rollsLoading}
          />
        )}
      </div>
    </div>
  )
}
