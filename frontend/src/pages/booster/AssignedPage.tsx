import { formatDateTime, formatQuotedGold, orderPrice } from '../../utils/format'
import { useState, useEffect } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import { ordersApi, AssignedOrder, CATEGORY_DISPLAY } from '../../services/api'
import { dismissAssigned, dismissInvitation } from '../../utils/liveNotices'
import { GAME_ROLE_LABELS } from '../../utils/wow-constants'
import RollCountdown, { deadline } from './shared/RollCountdown'
import EmptyState from '../../components/EmptyState'
import BoosterPageSkeleton from '../../components/booster/BoosterPageSkeleton'
import { SEO } from '../../components/SEO'

function isExpired(expiresAt: string | null): boolean {
  if (!expiresAt) return false
  return deadline(expiresAt).getTime() < Date.now()
}

/** Re-renders every second so isExpired() transitions buttons to disabled at the exact moment. */
function useExpiryTick(expiresAt: string | null): boolean {
  const [expired, setExpired] = useState(() => isExpired(expiresAt))
  useEffect(() => {
    if (!expiresAt || expired) return
    const check = () => {
      if (isExpired(expiresAt)) setExpired(true)
    }
    const id = setInterval(check, 1000)
    return () => clearInterval(id)
  }, [expiresAt, expired])
  // Reset when a different order is selected
  useEffect(() => { setExpired(isExpired(expiresAt)) }, [expiresAt])
  return expired
}

export default function AssignedPage() {
  const { isAuthenticated, user } = useAuth()
  const queryClient = useQueryClient()
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null)
  const [showDeclineConfirm, setShowDeclineConfirm] = useState<string | null>(null)

  // Whoever is here, or opens an order, has seen it: the pop-up would only be in the way.
  useEffect(() => {
    dismissAssigned()
    dismissInvitation()
  }, [selectedOrderId])

  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))

  const { data: assignedData, isLoading, isError } = useQuery({
    queryKey: ['orders', 'assigned'],
    queryFn: () => ordersApi.getAssigned(),
    enabled,
    refetchInterval: 10000,
  })

  const assignedOrders: AssignedOrder[] = assignedData?.data || []

  function respond(orderId: string, action: 'accept' | 'decline') {
    const order = assignedOrders.find(item => item.id === orderId)
    if (!order) throw new Error('This invitation is no longer available')
    if (order.required_boosters > 1 && order.invitation_id) {
      return ordersApi.teamAction(orderId, order.invitation_id + '/' + action)
    }
    return action === 'accept' ? ordersApi.acceptAssignment(orderId) : ordersApi.declineAssignment(orderId)
  }

  const acceptMutation = useMutation({
    mutationFn: (orderId: string) => respond(orderId, 'accept'),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['orders'] })
      queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
      toast.success('Accepted. Open My Orders to follow the team.')
    },
    onError: (err: any) => {
      const msg = err.response?.data?.detail || 'Failed to accept assignment'
      toast.error(msg)
    },
  })

  const declineMutation = useMutation({
    mutationFn: (orderId: string) => respond(orderId, 'decline'),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['orders'] })
      setSelectedOrderId(null)
      setShowDeclineConfirm(null)
      toast.info('Invitation declined.')
    },
    onError: (err: any) => {
      const msg = err.response?.data?.detail || 'Failed to decline assignment'
      toast.error(msg)
      setShowDeclineConfirm(null)
    },
  })

  const selectedOrder = assignedOrders.find((o) => o.id === selectedOrderId) || null

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <SEO
        title="Assigned Orders"
        description="Review and accept or decline your assigned boost orders."
        keywords="booster, assigned, orders"
        noIndex
      />

      {/* Order List */}
      <div className="lg:col-span-1">
        <div className="card p-4">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-lg font-bold">Pending Assignments</h2>
            <span className="text-xs px-2 py-1 rounded bg-amber-500/20 text-amber-400">
              {assignedOrders.length}
            </span>
          </div>

          {isLoading && <BoosterPageSkeleton />}

          {!isLoading && isError && (
            <div className="p-4 bg-red-500/10 border border-red-500/30 rounded-lg text-sm text-red-400">
              Failed to load assignments. Retrying automatically...
            </div>
          )}

          {!isLoading && !isError && assignedOrders.length === 0 && (
            <EmptyState
              variant="generic"
              title="No Pending Assignments"
              description="No orders are waiting for your acceptance. Check the queue for available orders!"
            />
          )}

          <div className="space-y-3 max-h-[calc(100vh-280px)] overflow-y-auto">
            {assignedOrders.map((order) => {
              const expired = isExpired(order.invitation_expires_at)
              return (
                <div
                  key={order.id}
                  onClick={() => setSelectedOrderId(order.id)}
                  className={`p-4 rounded-lg cursor-pointer transition-all border-2 ${
                    selectedOrderId === order.id
                      ? 'bg-amber-500/20 border-amber-500'
                      : expired
                        ? 'bg-red-500/10 border-red-500/30 opacity-60'
                        : 'bg-midnight-void/50 border-transparent hover:border-amber-500/50'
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
                      <div className="text-sm font-medium text-green-400">
                        {formatQuotedGold(order.payout_amount)}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2 text-gray-500">
                      <span className="px-1.5 py-0.5 rounded bg-gray-700 text-gray-300 uppercase">
                        {order.region}
                      </span>
                      <span className={order.faction === 'horde' ? 'text-red-400 font-bold' : 'text-blue-400 font-bold'}>
                        {order.faction === 'horde' ? 'H' : 'A'}
                      </span>
                    </div>
                    {order.invitation_expires_at && (
                      <div className={expired ? 'text-red-400' : 'text-amber-400'}>
                        {expired ? 'Expired' : <RollCountdown endTime={order.invitation_expires_at} />}
                      </div>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </div>

      {/* Detail Panel */}
      <div className="lg:col-span-2 hidden lg:block">
        {!selectedOrder ? (
          <div className="card p-8">
            <EmptyState
              variant="generic"
              title="Select an Assignment"
              description="Click on an assignment to view details and accept or decline"
            />
          </div>
        ) : (
          <AssignedOrderDetail
            order={selectedOrder}
            onAccept={() => acceptMutation.mutate(selectedOrder.id)}
            onDecline={() => setShowDeclineConfirm(selectedOrder.id)}
            isAccepting={acceptMutation.isPending}
            isDeclining={declineMutation.isPending}
          />
        )}
      </div>

      {/* Mobile detail */}
      {selectedOrder && (
        <div className="lg:hidden">
          <AssignedOrderDetail
            order={selectedOrder}
            onAccept={() => acceptMutation.mutate(selectedOrder.id)}
            onDecline={() => setShowDeclineConfirm(selectedOrder.id)}
            isAccepting={acceptMutation.isPending}
            isDeclining={declineMutation.isPending}
          />
        </div>
      )}

      {/* Decline Confirmation Dialog */}
      {showDeclineConfirm && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="card p-6 max-w-md w-full">
            <h3 className="text-lg font-bold text-red-400 mb-3">Decline Assignment?</h3>
            <p className="text-sm text-gray-300 mb-6">
              Declining frees your place for another booster.
            </p>
            <div className="flex gap-3">
              <button
                onClick={() => setShowDeclineConfirm(null)}
                className="flex-1 py-2 px-4 rounded-lg border border-gray-600 text-gray-300 hover:bg-gray-700 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={() => declineMutation.mutate(showDeclineConfirm)}
                disabled={declineMutation.isPending}
                className="flex-1 py-2 px-4 rounded-lg bg-red-600 hover:bg-red-500 text-white font-medium transition-colors disabled:opacity-50"
              >
                {declineMutation.isPending ? 'Declining...' : 'Decline Order'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

interface AssignedOrderDetailProps {
  order: AssignedOrder
  onAccept: () => void
  onDecline: () => void
  isAccepting: boolean
  isDeclining: boolean
}

function AssignedOrderDetail({ order, onAccept, onDecline, isAccepting, isDeclining }: AssignedOrderDetailProps) {
  const expired = useExpiryTick(order.invitation_expires_at)

  return (
    <div className="card p-6">
      <div className="flex items-start justify-between gap-4 mb-6">
        <div>
          <h2 className="text-xl font-bold text-wow-gold">{order.order_number}</h2>
          <p className="text-gray-400">{order.service_name || 'Custom Order'}</p>
          {order.required_boosters > 1 && (
            <p className="text-sm text-wow-gold mt-1">
              {order.invited_by ? `${order.invited_by} invites you` : 'Team invitation'} as {GAME_ROLE_LABELS[order.invitation_role ?? '']} · {order.required_boosters} boosters
            </p>
          )}
          {order.service_category && (
            <span className="text-xs px-2 py-0.5 rounded bg-purple-500/20 text-purple-400 mt-1 inline-block">
              {CATEGORY_DISPLAY[order.service_category] || order.service_category}
            </span>
          )}
        </div>
        {expired ? (
          <span className="px-3 py-1 rounded bg-red-500/20 text-red-400 text-sm font-medium">
            EXPIRED
          </span>
        ) : (
          <span className="px-3 py-1 rounded bg-amber-500/20 text-amber-400 text-sm font-medium">
            AWAITING ACCEPTANCE
          </span>
        )}
      </div>

      {/* Countdown Timer */}
      {order.invitation_expires_at && (
        <div className={`mb-6 p-4 rounded-lg text-center ${expired ? 'bg-red-500/10 border border-red-500/30' : 'bg-amber-500/10 border border-amber-500/30'}`}>
          <div className="text-sm text-gray-400 mb-1">
            {expired ? 'Assignment Expired' : 'Accept within'}
          </div>
          <div className="text-3xl font-bold">
            {expired ? (
              <span className="text-red-400">Assignment Expired</span>
            ) : (
              <RollCountdown endTime={order.invitation_expires_at} />
            )}
          </div>
        </div>
      )}

      {/* Payout Highlight */}
      <div className="mb-6 p-4 bg-green-500/10 border border-green-500/30 rounded-lg text-center">
        <div className="text-sm text-gray-400 mb-1">Your Payout</div>
        <div className="text-3xl font-bold text-green-400">
          {formatQuotedGold(order.payout_amount)}
        </div>
      </div>

      {/* Order Details */}
      <div className="grid grid-cols-2 gap-4 text-sm mb-6">
        <div>
          <span className="text-gray-500">Character:</span>
          <div className="font-medium">{order.character_name}</div>
        </div>
        <div>
          <span className="text-gray-500">Realm:</span>
          <div className="font-medium">{order.character_realm}</div>
        </div>
        {order.character_class && (
          <div>
            <span className="text-gray-500">Class:</span>
            <div className="font-medium capitalize">{order.character_class}</div>
          </div>
        )}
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
          <div className="font-medium text-wow-gold">{orderPrice(order)}</div>
        </div>
        {order.estimated_minutes != null && (
          <div>
            <span className="text-gray-500">Est. Duration:</span>
            <div className="font-medium">
              {order.estimated_minutes >= 60
                ? `~${Math.floor(order.estimated_minutes / 60)}h ${order.estimated_minutes % 60 > 0 ? `${order.estimated_minutes % 60}m` : ''}`
                : `~${order.estimated_minutes}m`}
            </div>
          </div>
        )}
        <div className="col-span-2">
          <span className="text-gray-500">Created:</span>
          <div className="font-medium">{formatDateTime(order.created_at)}</div>
        </div>
        {order.notes && (
          <div className="col-span-2">
            <span className="text-gray-500">Notes:</span>
            <div className="mt-1 p-3 bg-midnight-void/50 rounded text-gray-300">
              {order.notes}
            </div>
          </div>
        )}
      </div>

      {/* Accept/Decline Buttons */}
      <div className="flex gap-3">
        <button
          onClick={onDecline}
          disabled={expired || isDeclining}
          className="flex-1 py-3 px-6 rounded-lg font-medium text-sm border border-red-500/40 text-red-400 hover:bg-red-500/10 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
        >
          Decline
        </button>
        <button
          onClick={onAccept}
          disabled={expired || isAccepting}
          className="flex-[2] py-3 px-6 rounded-lg font-bold text-lg bg-green-600 hover:bg-green-500 text-white transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {isAccepting ? 'Accepting...' : order.required_boosters > 1 ? 'Accept Invitation' : 'Accept Order'}
        </button>
      </div>
    </div>
  )
}
