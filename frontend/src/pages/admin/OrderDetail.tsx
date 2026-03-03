import { useState, useMemo } from 'react'
import { useParams, useNavigate } from 'react-router'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { ordersApi, adminApi, operationsApi, Order, OrderTransitionHistory, User } from '../../services/api'
import GroupComposition from '../../components/GroupComposition'
import OrderProgressTracker from '../../components/OrderProgressTracker'
import { ConfirmAction, useToast } from '../../components/admin/shared'
import { formatDate, formatGold, statusConfig, assemblyStatusConfig } from '../../utils/admin'
import { ArrowLeft, UserPlus, RefreshCw, CheckCircle, XCircle, CreditCard, Shield } from 'lucide-react'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const isCustomOrder = (order: Order) => order.total_gold === 0

function formatOrderPrice(order: Order): string {
  if (isCustomOrder(order)) return 'Price TBD'
  return `${formatGold(order.total_gold)}g`
}

function isMultiBoosterOrder(order: Order): boolean {
  return (order.required_boosters ?? 1) > 1
}

// ---------------------------------------------------------------------------
// Detail row helper
// ---------------------------------------------------------------------------

function DetailRow({
  label,
  value,
  children,
  mono,
  gold,
  green,
  className,
}: {
  label: string
  value?: string
  children?: React.ReactNode
  mono?: boolean
  gold?: boolean
  green?: boolean
  className?: string
}) {
  const valueClass = className ?? (gold ? 'text-wow-gold' : green ? 'text-green-400' : 'text-white')
  return (
    <div className="flex justify-between items-center">
      <span className="text-gray-400 text-sm">{label}</span>
      {children ?? <span className={`text-sm ${mono ? 'font-mono' : ''} ${valueClass}`}>{value}</span>}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export default function OrderDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()

  // UI state
  const [cancelTarget, setCancelTarget] = useState<Order | null>(null)
  const [showPaymentForm, setShowPaymentForm] = useState(false)
  const [showAssignForm, setShowAssignForm] = useState(false)
  const [confirmPaymentTarget, setConfirmPaymentTarget] = useState<Order | null>(null)
  const [showRejectForm, setShowRejectForm] = useState(false)
  const [rejectReason, setRejectReason] = useState('')
  const [showOverrideForm, setShowOverrideForm] = useState(false)
  const [overrideStatus, setOverrideStatus] = useState('')
  const [overrideReason, setOverrideReason] = useState('')
  const [overrideConfirmPending, setOverrideConfirmPending] = useState(false)
  const [showReassignForm, setShowReassignForm] = useState(false)
  const [reassignBoosterId, setReassignBoosterId] = useState('')
  const [reassignReason, setReassignReason] = useState('')
  const [showPartialReview, setShowPartialReview] = useState(false)
  const [partialDecision, setPartialDecision] = useState<'complete' | 'reassign' | 'continue'>('continue')
  const [partialReason, setPartialReason] = useState('')
  const [removeBoosterTarget, setRemoveBoosterTarget] = useState<{ id: string; name: string } | null>(null)
  const [showPartialApproveConfirm, setShowPartialApproveConfirm] = useState(false)
  const [extendMinutes, setExtendMinutes] = useState('')

  // -------------------------------------------------------------------------
  // Queries
  // -------------------------------------------------------------------------

  const { data: ordersData, isLoading: ordersLoading } = useQuery({
    queryKey: ['admin-orders'],
    queryFn: () => ordersApi.list({ page_size: 100 }),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: boostersData } = useQuery({
    queryKey: ['admin-boosters'],
    queryFn: () => adminApi.listBoosters(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const orders: Order[] = ordersData?.data?.orders || []
  const order = orders.find((o) => o.id === id) ?? null
  const boosters: User[] = boostersData?.data || []
  const boosterMap = useMemo(() => new Map(boosters.map(b => [b.id, b])), [boosters])

  const isAssemblyTimedOut = useMemo(() => {
    if (!order?.assembly_timeout_at || order.assembly_status !== 'assembling') return false
    return new Date(order.assembly_timeout_at) < new Date()
  }, [order?.assembly_timeout_at, order?.assembly_status])

  const filledSlots = useMemo(() => {
    if (!order?.order_boosters) return 0
    return order.order_boosters.filter(
      (ob) => ob.status.toLowerCase() === 'accepted' || ob.status.toLowerCase() === 'active'
    ).length
  }, [order?.order_boosters])

  const { data: recommendationsData, isLoading: recommendationsLoading } = useQuery({
    queryKey: ['booster-recommendations', id],
    queryFn: () => operationsApi.getBoosterRecommendations(id!),
    enabled: !!id && showAssignForm,
  })

  const { data: historyData } = useQuery({
    queryKey: ['order-history', id],
    queryFn: () => ordersApi.getHistory(id!),
    enabled: !!id && !!order,
  })
  const transitionHistory: OrderTransitionHistory[] = historyData?.data || []

  // -------------------------------------------------------------------------
  // Cross-page invalidation
  // -------------------------------------------------------------------------

  function invalidateAll() {
    queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
    queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
    queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    queryClient.invalidateQueries({ queryKey: ['order-history', id] })
  }

  // -------------------------------------------------------------------------
  // Mutations
  // -------------------------------------------------------------------------

  const completeOrderMutation = useMutation({
    mutationFn: (orderId: string) => ordersApi.complete(orderId),
    onSuccess: () => {
      invalidateAll()
      addToast({ type: 'success', title: 'Order completed' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Complete failed', message: error.message })
    },
  })

  const recordPaymentMutation = useMutation({
    mutationFn: (data: { order_id: string; gold_amount: number; character_received: string; realm_received: string; total_gold?: number }) =>
      adminApi.recordTransaction({ ...data, type: 'payment' }),
    onSuccess: () => {
      invalidateAll()
      setShowPaymentForm(false)
      addToast({ type: 'success', title: 'Payment recorded' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Payment failed', message: error.message })
    },
  })

  const assignBoosterMutation = useMutation({
    mutationFn: ({ orderId, boosterId, version }: { orderId: string; boosterId: string; version?: number }) =>
      adminApi.assignBooster(orderId, boosterId, version),
    onSuccess: () => {
      invalidateAll()
      setShowAssignForm(false)
      addToast({ type: 'success', title: 'Booster assigned' })
    },
    onError: (error: any) => {
      if (error.response?.status === 409) {
        addToast({ type: 'error', title: 'Conflict', message: 'This order was modified by another admin. Refreshing data.' })
        invalidateAll()
      } else {
        addToast({ type: 'error', title: 'Assign failed', message: error.response?.data?.detail || error.message })
      }
    },
  })

  const cancelOrderMutation = useMutation({
    mutationFn: (orderId: string) =>
      ordersApi.cancel(orderId),
    onSuccess: () => {
      invalidateAll()
      setCancelTarget(null)
      addToast({ type: 'success', title: 'Order cancelled' })
    },
    onError: (error: any) => {
      if (error.response?.status === 409) {
        addToast({ type: 'error', title: 'Conflict', message: 'This order was modified by another admin. Refreshing data.' })
        invalidateAll()
      } else {
        addToast({ type: 'error', title: 'Cancel failed', message: error.response?.data?.detail || error.message })
      }
    },
  })

  const confirmPaymentMutation = useMutation({
    mutationFn: (orderId: string) => adminApi.confirmPayment(orderId),
    onSuccess: () => {
      invalidateAll()
      setConfirmPaymentTarget(null)
      addToast({ type: 'success', title: 'Payment confirmed', message: 'Order advanced to CONFIRMED' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Confirm payment failed', message: error.message })
    },
  })

  const rejectPaymentMutation = useMutation({
    mutationFn: ({ orderId, reason }: { orderId: string; reason: string }) =>
      adminApi.rejectPayment(orderId, reason),
    onSuccess: () => {
      invalidateAll()
      setShowRejectForm(false)
      setRejectReason('')
      addToast({ type: 'success', title: 'Payment rejected', message: 'Customer will be notified' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Reject payment failed', message: error.message })
    },
  })

  const overrideStatusMutation = useMutation({
    mutationFn: ({ orderId, status, reason, version }: { orderId: string; status: string; reason: string; version: number }) =>
      adminApi.overrideOrderStatus(orderId, status, reason, version),
    onSuccess: () => {
      invalidateAll()
      setShowOverrideForm(false)
      setOverrideStatus('')
      setOverrideReason('')
      setOverrideConfirmPending(false)
      addToast({ type: 'success', title: 'Status overridden', message: 'Order status has been updated' })
    },
    onError: (error: any) => {
      if (error.response?.status === 409) {
        addToast({ type: 'error', title: 'Conflict', message: 'This order was modified by another admin. Refreshing data.' })
        invalidateAll()
        setOverrideConfirmPending(false)
      } else {
        addToast({ type: 'error', title: 'Override failed', message: error.response?.data?.detail || error.message })
      }
    },
  })

  const reassignBoosterMutation = useMutation({
    mutationFn: ({ orderId, boosterId, reason, version }: { orderId: string; boosterId: string; reason: string; version: number }) =>
      adminApi.reassignBooster(orderId, boosterId, reason, version),
    onSuccess: () => {
      invalidateAll()
      setShowReassignForm(false)
      setReassignBoosterId('')
      setReassignReason('')
      addToast({ type: 'success', title: 'Booster reassigned', message: 'Order has been reassigned to a new booster' })
    },
    onError: (error: any) => {
      if (error.response?.status === 409) {
        addToast({ type: 'error', title: 'Conflict', message: 'This order was modified by another admin. Refreshing data.' })
        invalidateAll()
      } else {
        addToast({ type: 'error', title: 'Reassign failed', message: error.response?.data?.detail || error.message })
      }
    },
  })

  const removeBoosterMutation = useMutation({
    mutationFn: ({ orderId, boosterId }: { orderId: string; boosterId: string }) =>
      adminApi.removeBooster(orderId, boosterId),
    onSuccess: () => {
      invalidateAll()
      setRemoveBoosterTarget(null)
      addToast({ type: 'success', title: 'Booster removed', message: 'The booster has been removed from the group' })
    },
    onError: (error: any) => {
      addToast({ type: 'error', title: 'Remove failed', message: error.response?.data?.detail || error.message })
    },
  })

  const extendTimeoutMutation = useMutation({
    mutationFn: ({ orderId, minutes }: { orderId: string; minutes: number }) =>
      adminApi.extendAssemblyTimeout(orderId, minutes),
    onSuccess: () => {
      invalidateAll()
      addToast({ type: 'success', title: 'Timeout extended', message: 'Assembly timeout has been extended' })
    },
    onError: (error: any) => {
      addToast({ type: 'error', title: 'Extend failed', message: error.response?.data?.detail || error.message })
    },
  })

  const partialApproveMutation = useMutation({
    mutationFn: (orderId: string) =>
      adminApi.partialApproveAssembly(orderId),
    onSuccess: () => {
      invalidateAll()
      setShowPartialApproveConfirm(false)
      addToast({ type: 'success', title: 'Partial approve', message: 'Assembly approved with current team' })
    },
    onError: (error: any) => {
      setShowPartialApproveConfirm(false)
      addToast({ type: 'error', title: 'Approve failed', message: error.response?.data?.detail || error.message })
    },
  })

  const partialCompletionMutation = useMutation({
    mutationFn: ({ orderId, decision, reason, version }: { orderId: string; decision: 'complete' | 'reassign' | 'continue'; reason: string; version: number }) =>
      adminApi.reviewPartialCompletion(orderId, decision, reason, version),
    onSuccess: (_data, variables) => {
      invalidateAll()
      setShowPartialReview(false)
      if (variables.decision === 'reassign') {
        // Pre-populate reassign reason and open the form
        setReassignReason(variables.reason)
        setShowReassignForm(true)
        addToast({ type: 'success', title: 'Review recorded', message: 'Now select a new booster to reassign.' })
      } else {
        addToast({ type: 'success', title: 'Review recorded', message: 'Partial completion review has been recorded' })
      }
      setPartialDecision('continue')
      setPartialReason('')
    },
    onError: (error: any) => {
      if (error.response?.status === 409) {
        addToast({ type: 'error', title: 'Conflict', message: 'This order was modified by another admin. Refreshing data.' })
        invalidateAll()
      } else {
        addToast({ type: 'error', title: 'Review failed', message: error.response?.data?.detail || error.message })
      }
    },
  })

  // -------------------------------------------------------------------------
  // Loading / Not Found states
  // -------------------------------------------------------------------------

  if (ordersLoading) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-32 bg-wow-accent animate-pulse rounded" />
        <div className="card p-6 space-y-4">
          <div className="h-6 w-48 bg-wow-accent/50 animate-pulse rounded" />
          <div className="h-4 w-full bg-wow-accent/50 animate-pulse rounded" />
          <div className="h-4 w-3/4 bg-wow-accent/50 animate-pulse rounded" />
          <div className="h-4 w-1/2 bg-wow-accent/50 animate-pulse rounded" />
        </div>
      </div>
    )
  }

  if (!order) {
    return (
      <div className="space-y-4">
        <button
          onClick={() => navigate('/admin/orders')}
          className="flex items-center gap-2 text-gray-400 hover:text-white transition-colors"
        >
          <ArrowLeft size={18} />
          <span className="text-sm">Back to Orders</span>
        </button>
        <div className="card p-8 text-center">
          <p className="text-gray-400 text-lg">Order not found</p>
          <p className="text-gray-500 text-sm mt-1">The order may have been deleted or the ID is invalid.</p>
        </div>
      </div>
    )
  }

  // -------------------------------------------------------------------------
  // Derived
  // -------------------------------------------------------------------------

  const cfg = statusConfig[order.status]
  const hasPaymentSubmission = order.status === 'pending' && !!order.payment_submitted_at
  const canRecordManualPayment = order.status === 'pending' && !order.payment_submitted_at
  const canAssign = !order.booster_id && order.status !== 'cancelled' && order.status !== 'completed'
  const canReassign = !!order.booster_id && ['confirmed', 'rolling', 'in_progress'].includes(order.status)
  const canComplete = order.status === 'in_progress'
  const canCancel = order.status !== 'cancelled' && order.status !== 'completed'

  return (
    <>
      <div className="space-y-6">
        {/* Back button */}
        <button
          onClick={() => navigate('/admin/orders')}
          className="flex items-center gap-2 text-gray-400 hover:text-white transition-colors"
        >
          <ArrowLeft size={18} />
          <span className="text-sm">Back to Orders</span>
        </button>

        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h1 className="text-xl sm:text-2xl font-bold flex items-center gap-3">
              <span className="font-mono">{order.order_number}</span>
              <span className={`px-2.5 py-1 rounded text-sm font-medium ${cfg?.bg ?? 'bg-gray-400/20'} ${cfg?.color ?? 'text-gray-400'}`}>
                {cfg?.label ?? order.status}
              </span>
              {order.assembly_status && assemblyStatusConfig[order.assembly_status] && (
                <span className={`px-2 py-0.5 rounded text-xs ${assemblyStatusConfig[order.assembly_status].bg} ${assemblyStatusConfig[order.assembly_status].color}`}>
                  {assemblyStatusConfig[order.assembly_status].label}
                </span>
              )}
            </h1>
            <p className="text-gray-400 text-sm mt-1">
              {order.service_name ?? 'Unknown Service'} &bull; {order.character_name}-{order.character_realm}
            </p>
          </div>

          {/* Action buttons */}
          <div className="flex flex-wrap gap-2">
            {hasPaymentSubmission && (
              <>
                <button
                  onClick={() => setConfirmPaymentTarget(order)}
                  className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
                >
                  <CheckCircle size={14} />
                  Confirm Payment
                </button>
                <button
                  onClick={() => {
                    setShowRejectForm(!showRejectForm)
                    if (showRejectForm) setRejectReason('')
                  }}
                  className="text-sm bg-red-600 hover:bg-red-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
                >
                  <XCircle size={14} />
                  Reject Payment
                </button>
              </>
            )}
            {canRecordManualPayment && (
              <button
                onClick={() => setShowPaymentForm(!showPaymentForm)}
                className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
              >
                <CreditCard size={14} />
                Record Payment
              </button>
            )}
            {canAssign && (
              <button
                onClick={() => setShowAssignForm(!showAssignForm)}
                className="text-sm bg-blue-600 hover:bg-blue-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
              >
                <UserPlus size={14} />
                Assign Booster
              </button>
            )}
            {canReassign && (
              <button
                onClick={() => setShowReassignForm(!showReassignForm)}
                className="text-sm bg-purple-600 hover:bg-purple-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
              >
                <RefreshCw size={14} />
                Reassign Booster
              </button>
            )}
            {canComplete && (
              <button
                onClick={() => completeOrderMutation.mutate(order.id)}
                disabled={completeOrderMutation.isPending}
                className="text-sm bg-wow-gold text-black px-4 py-2 rounded font-medium hover:bg-wow-gold/80 transition-colors disabled:opacity-50 flex items-center gap-1.5"
              >
                <CheckCircle size={14} />
                Complete
              </button>
            )}
            {canCancel && (
              <button
                onClick={() => setCancelTarget(order)}
                className="text-sm border border-red-500 text-red-400 px-4 py-2 rounded font-medium hover:bg-red-500/20 transition-colors flex items-center gap-1.5"
              >
                <XCircle size={14} />
                Cancel
              </button>
            )}
            {order.status === 'in_progress' && (
              <button
                onClick={() => setShowPartialReview(!showPartialReview)}
                className="text-sm border border-yellow-500 text-yellow-400 px-4 py-2 rounded font-medium hover:bg-yellow-500/20 transition-colors flex items-center gap-1.5"
              >
                <Shield size={14} />
                Review Partial
              </button>
            )}
            <button
              onClick={() => setShowOverrideForm(!showOverrideForm)}
              className="text-sm border border-orange-500 text-orange-400 px-4 py-2 rounded font-medium hover:bg-orange-500/20 transition-colors flex items-center gap-1.5"
            >
              <Shield size={14} />
              Override Status
            </button>
          </div>
        </div>

        {/* Main content grid */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Left column: Progress Tracker */}
          <div className="card p-5">
            <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-4">Progress</h2>
            <OrderProgressTracker order={order} history={transitionHistory} compact />
          </div>

          {/* Center column: Details + Financials */}
          <div className="space-y-6">
            <div className="card p-5">
              <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-4">Order Details</h2>
              <div className="space-y-3">
                <DetailRow label="Verification Code" value={order.verification_code} mono gold />
                <DetailRow label="Service" value={order.service_name ?? 'Unknown'} />
                <DetailRow label="Character" value={`${order.character_name}-${order.character_realm}`} />
                <DetailRow label="Faction" value={order.faction.toUpperCase()} />
                <DetailRow label="Region" value={order.region.toUpperCase()} />
                <DetailRow label="Created" value={formatDate(order.created_at)} />
                {order.payment_submitted_at && (
                  <DetailRow label="Payment Submitted">
                    <span className="text-sm text-blue-400 font-medium">
                      <time dateTime={order.payment_submitted_at}>{formatDate(order.payment_submitted_at)}</time>
                    </span>
                  </DetailRow>
                )}
                {order.payment_rejection_reason && (
                  <DetailRow label="Previous Rejection">
                    <span className="text-sm text-red-400">{order.payment_rejection_reason}</span>
                  </DetailRow>
                )}
                {order.completed_at && <DetailRow label="Completed" value={formatDate(order.completed_at)} green />}
                {order.notes && <DetailRow label="Notes" value={order.notes} />}
              </div>
            </div>

            <div className="card p-5">
              <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-4">Financials</h2>
              <div className="space-y-3">
                <DetailRow label="Total Price" value={formatOrderPrice(order)} gold={!isCustomOrder(order)} className={isCustomOrder(order) ? 'text-purple-400' : undefined} />
                <DetailRow label="Gold Paid" value={`${formatGold(order.gold_paid)}g`} green />
                <DetailRow label="Remaining" value={`${formatGold(Math.max(0, order.total_gold - order.gold_paid))}g`} className={order.total_gold - order.gold_paid > 0 ? 'text-yellow-400' : 'text-green-400'} />
                <DetailRow label="Booster" value={
                  order.booster_id
                    ? boosterMap.get(order.booster_id)?.discord_username ?? 'Unknown'
                    : 'Unassigned'
                } />
              </div>
            </div>
          </div>

          {/* Right column: Group Composition + Booster Payments */}
          <div className="space-y-6">
            {/* Assembly timeout warning */}
            {isAssemblyTimedOut && isMultiBoosterOrder(order) && (
              <div className="bg-amber-900/40 border border-amber-500/50 rounded-lg p-4">
                <div className="flex items-center justify-between flex-wrap gap-3">
                  <div>
                    <p className="text-amber-400 font-semibold">Assembly Timeout Reached</p>
                    <p className="text-amber-300/70 text-sm">
                      {filledSlots}/{order.required_boosters} slots filled. Choose an action below.
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <select
                      value={extendMinutes}
                      onChange={(e) => {
                        const val = e.target.value
                        if (val) {
                          setExtendMinutes('')
                          extendTimeoutMutation.mutate({ orderId: order.id, minutes: parseInt(val) })
                        }
                      }}
                      className="bg-wow-card border border-wow-gold/30 text-wow-gold rounded px-2 py-1 text-sm"
                      disabled={extendTimeoutMutation.isPending}
                    >
                      <option value="" disabled>Extend Timeout</option>
                      <option value="30">+30 minutes</option>
                      <option value="60">+1 hour</option>
                      <option value="120">+2 hours</option>
                    </select>
                    {filledSlots > 0 && (
                      <button
                        onClick={() => setShowPartialApproveConfirm(true)}
                        className="bg-green-700 hover:bg-green-600 text-white px-3 py-1 rounded text-sm"
                        disabled={partialApproveMutation.isPending}
                      >
                        Approve Partial
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* GroupComposition for multi-booster */}
            {isMultiBoosterOrder(order) && (
              <div className="card p-5">
                <GroupComposition
                  orderBoosters={order.order_boosters || []}
                  requiredBoosters={order.required_boosters || 1}
                  assemblyStatus={order.assembly_status}
                  showPayouts={true}
                  onRemoveBooster={
                    order.assembly_status === 'assembling' || order.assembly_status === 'ready'
                      ? (boosterId, boosterName) => setRemoveBoosterTarget({ id: boosterId, name: boosterName })
                      : undefined
                  }
                />
              </div>
            )}

            {/* Per-booster payment breakdown */}
            {order.order_boosters && order.order_boosters.length > 0 && (
              <div className="card p-5">
                <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-4">Booster Payments</h2>
                <div className="space-y-2">
                  {order.order_boosters
                    .filter((b) => b.status.toLowerCase() !== 'declined')
                    .map((ob) => (
                      <div key={ob.id} className="flex items-center justify-between bg-wow-accent/40 rounded-lg px-3 py-2">
                        <div className="flex items-center space-x-2">
                          {ob.booster_discord_avatar && (
                            <img src={ob.booster_discord_avatar} alt="" className="w-6 h-6 rounded-full" />
                          )}
                          <span className="text-sm">{ob.booster_discord_username ?? 'Unknown'}</span>
                        </div>
                        <div className="flex items-center gap-3">
                          {ob.payout_amount != null && (
                            <span className="text-sm text-wow-gold font-medium">
                              {formatGold(ob.payout_amount)}g
                            </span>
                          )}
                          <span className={`px-2 py-0.5 rounded text-xs font-medium ${
                            ob.payment_status === 'paid'
                              ? 'bg-green-500/20 text-green-400'
                              : 'bg-red-500/20 text-red-400'
                          }`}>
                            {ob.payment_status === 'paid' ? 'Paid' : 'Unpaid'}
                          </span>
                        </div>
                      </div>
                    ))}
                </div>
              </div>
            )}

            {/* Single booster info (non-multi) */}
            {!isMultiBoosterOrder(order) && order.booster_id && (
              <div className="card p-5">
                <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-4">Assigned Booster</h2>
                <div className="flex items-center space-x-3">
                  {boosterMap.get(order.booster_id)?.discord_avatar && (
                    <img
                      src={boosterMap.get(order.booster_id)?.discord_avatar ?? ''}
                      alt=""
                      className="w-10 h-10 rounded-full"
                    />
                  )}
                  <div>
                    <p className="font-medium text-blue-400">
                      {boosterMap.get(order.booster_id)?.discord_username ?? 'Unknown'}
                    </p>
                    <p className="text-xs text-gray-400">Booster ID: {order.booster_id.slice(0, 8)}</p>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Inline Payment Form */}
        {showPaymentForm && order && (
          <div className="card p-5">
            <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-4">Record Payment</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const form = e.target as HTMLFormElement
                const formData = new FormData(form)
                const totalGoldValue = formData.get('total_gold') as string
                const data: { order_id: string; gold_amount: number; character_received: string; realm_received: string; total_gold?: number } = {
                  order_id: order.id,
                  gold_amount: parseInt(formData.get('amount') as string),
                  character_received: formData.get('character') as string,
                  realm_received: formData.get('realm') as string,
                }
                if (totalGoldValue && parseInt(totalGoldValue) !== order.total_gold) {
                  data.total_gold = parseInt(totalGoldValue)
                }
                recordPaymentMutation.mutate(data)
              }}
              className="grid grid-cols-1 sm:grid-cols-2 gap-4"
            >
              <div>
                <label className="block text-xs text-gray-400 mb-1">Total Gold for Order</label>
                <input type="number" name="total_gold" defaultValue={order.total_gold} className="input w-full" />
                <p className="text-xs text-gray-500 mt-1">Change if final price differs (affects booster cut)</p>
              </div>
              <div>
                <label className="block text-xs text-gray-400 mb-1">Gold Amount Received Now</label>
                <input type="number" name="amount" defaultValue={order.total_gold - order.gold_paid} className="input w-full" required />
              </div>
              <div>
                <label className="block text-xs text-gray-400 mb-1">Character Received</label>
                <input type="text" name="character" className="input w-full" required placeholder="CharacterName" />
              </div>
              <div>
                <label className="block text-xs text-gray-400 mb-1">Realm</label>
                <input type="text" name="realm" className="input w-full" required placeholder="Realm" />
              </div>
              <div className="sm:col-span-2 flex gap-2">
                <button
                  type="button"
                  onClick={() => setShowPaymentForm(false)}
                  className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={recordPaymentMutation.isPending}
                  className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
                >
                  {recordPaymentMutation.isPending ? 'Saving...' : 'Confirm Payment'}
                </button>
              </div>
            </form>
          </div>
        )}

        {/* Payment Submission Info Panel */}
        {hasPaymentSubmission && order && (
          <div className="card p-5 border border-blue-500/30">
            <h2 className="text-sm font-semibold text-blue-400 uppercase tracking-wider mb-4">Customer Payment Submission</h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <span className="text-xs text-gray-400">Verification Code</span>
                <p className="font-mono text-wow-gold text-lg tracking-wider">{order.verification_code}</p>
              </div>
              <div>
                <span className="text-xs text-gray-400">Gold Amount</span>
                <p className="text-white font-bold">{formatGold(order.total_gold)}g</p>
              </div>
              <div>
                <span className="text-xs text-gray-400">Submitted</span>
                <p className="text-white">
                  <time dateTime={order.payment_submitted_at!}>{formatDate(order.payment_submitted_at!)}</time>
                </p>
              </div>
            </div>
          </div>
        )}

        {/* Inline Reject Payment Form */}
        {showRejectForm && order && (
          <div className="card p-5 border border-red-500/30">
            <h2 className="text-sm font-semibold text-red-400 uppercase tracking-wider mb-4">Reject Payment</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (rejectReason.trim()) {
                  rejectPaymentMutation.mutate({ orderId: order.id, reason: rejectReason.trim() })
                }
              }}
            >
              <label htmlFor="reject-reason" className="block text-xs text-gray-400 mb-1">
                Rejection Reason (required, max 500 characters)
              </label>
              <textarea
                id="reject-reason"
                aria-label="Rejection reason"
                aria-required="true"
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                maxLength={500}
                rows={3}
                className="input w-full mb-3"
                placeholder="Explain why the payment is being rejected..."
                required
              />
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setShowRejectForm(false)
                    setRejectReason('')
                  }}
                  className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={rejectPaymentMutation.isPending || !rejectReason.trim()}
                  className="text-sm bg-red-600 hover:bg-red-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
                >
                  {rejectPaymentMutation.isPending ? 'Rejecting...' : 'Confirm Rejection'}
                </button>
              </div>
            </form>
          </div>
        )}

        {/* Inline Override Status Form */}
        {showOverrideForm && order && (
          <div className="card p-5 border border-orange-500/30">
            <h2 className="text-sm font-semibold text-orange-400 uppercase tracking-wider mb-4">Override Order Status</h2>
            <p className="text-xs text-gray-400 mb-4">
              Admin override bypasses normal transition validation. A reason is required and will be recorded in the audit log.
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (overrideStatus && overrideReason.trim()) {
                  setOverrideConfirmPending(true)
                }
              }}
              className="space-y-4"
            >
              <div>
                <label htmlFor="override-status" className="block text-xs text-gray-400 mb-1">
                  Target Status
                </label>
                <select
                  id="override-status"
                  aria-label="Target status"
                  aria-required="true"
                  value={overrideStatus}
                  onChange={(e) => setOverrideStatus(e.target.value)}
                  className="input w-full"
                  required
                >
                  <option value="">Select status...</option>
                  {['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled']
                    .filter((s) => s !== order.status)
                    .map((s) => (
                      <option key={s} value={s}>
                        {statusConfig[s]?.label ?? s}
                      </option>
                    ))}
                </select>
              </div>
              <div>
                <label htmlFor="override-reason" className="block text-xs text-gray-400 mb-1">
                  Reason (required, max 500 characters)
                </label>
                <textarea
                  id="override-reason"
                  aria-label="Override reason"
                  aria-required="true"
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                  maxLength={500}
                  rows={3}
                  className="input w-full"
                  placeholder="Explain why this override is necessary..."
                  required
                />
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setShowOverrideForm(false)
                    setOverrideStatus('')
                    setOverrideReason('')
                  }}
                  className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={!overrideStatus || !overrideReason.trim()}
                  className="text-sm bg-orange-600 hover:bg-orange-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
                >
                  Override Status
                </button>
              </div>
            </form>
          </div>
        )}

        {/* Inline Assign Booster Form */}
        {showAssignForm && order && (
          <div className="card p-5">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider">Assign Booster</h2>
              <button
                onClick={() => setShowAssignForm(false)}
                className="text-xs text-gray-400 hover:text-white transition-colors"
              >
                Cancel
              </button>
            </div>

            {recommendationsData?.data && (
              <div className="bg-midnight-deep rounded-lg p-3 mb-4 text-sm">
                <p className="text-gray-400">
                  Service: <span className="text-white">{recommendationsData.data.service_name || 'Unknown'}</span>
                  {recommendationsData.data.service_category && (
                    <span className="ml-2 text-xs px-2 py-0.5 bg-gray-700 rounded">{recommendationsData.data.service_category}</span>
                  )}
                </p>
                <p className="text-gray-400">
                  Available: <span className="text-green-400">{recommendationsData.data.total_available}</span>
                </p>
              </div>
            )}

            {recommendationsLoading ? (
              <div className="space-y-2">
                {Array.from({ length: 3 }).map((_, i) => (
                  <div key={i} className="h-16 bg-wow-accent/50 animate-pulse rounded-lg" />
                ))}
              </div>
            ) : recommendationsData?.data?.recommendations.length === 0 ? (
              <div className="text-center py-6 text-gray-400 text-sm">No boosters available</div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {recommendationsData?.data?.recommendations.map((rec, index) => (
                  <div
                    key={rec.booster_id}
                    className={`flex items-center justify-between p-3 rounded-lg transition-colors ${
                      rec.flags.top_choice
                        ? 'bg-green-500/10 border border-green-500/30'
                        : rec.is_eligible
                          ? 'bg-wow-accent hover:bg-wow-accent/80'
                          : 'bg-gray-800/50 opacity-60'
                    }`}
                  >
                    <div className="flex items-center space-x-3 min-w-0">
                      <div className="text-sm font-bold text-gray-500 w-5 shrink-0">#{index + 1}</div>
                      {rec.booster_avatar ? (
                        <img src={rec.booster_avatar} alt="" className="w-8 h-8 rounded-full shrink-0" />
                      ) : (
                        <div className="w-8 h-8 rounded-full bg-gray-700 flex items-center justify-center shrink-0">
                          <span className="text-gray-400 text-sm">{rec.booster_name?.[0]?.toUpperCase()}</span>
                        </div>
                      )}
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-semibold text-sm truncate">{rec.booster_name}</span>
                          {rec.flags.top_choice && (
                            <span className="text-xs px-1.5 py-0.5 bg-green-500/20 text-green-400 rounded">Top</span>
                          )}
                          {rec.has_specialty && (
                            <span className="text-xs px-1.5 py-0.5 bg-purple-500/20 text-purple-400 rounded">Spec</span>
                          )}
                        </div>
                        <div className="flex items-center gap-2 text-xs text-gray-400 mt-0.5">
                          <span>Score: {rec.score}</span>
                          <span>Rating: {rec.rating ? rec.rating.toFixed(1) : 'N/A'}</span>
                          <span className={rec.flags.capacity_warning ? 'text-orange-400' : ''}>{rec.current_orders}/{rec.max_concurrent}</span>
                        </div>
                        {!rec.is_eligible && (
                          <div className="text-xs text-red-400 mt-0.5">
                            {rec.at_capacity && 'At capacity'}
                            {rec.below_min_rating && 'Below min rating'}
                          </div>
                        )}
                      </div>
                    </div>
                    <button
                      onClick={() => assignBoosterMutation.mutate({ orderId: order.id, boosterId: rec.booster_id, version: order.version })}
                      disabled={!rec.is_eligible || assignBoosterMutation.isPending}
                      className={`px-3 py-1.5 rounded text-xs font-semibold shrink-0 transition-colors ${
                        rec.is_eligible
                          ? 'bg-blue-600 hover:bg-blue-700 text-white'
                          : 'bg-gray-700 text-gray-500 cursor-not-allowed'
                      }`}
                    >
                      {assignBoosterMutation.isPending ? '...' : 'Assign'}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Inline Reassign Booster Form */}
        {showReassignForm && order && (
          <div className="card p-5 border border-purple-500/30">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-sm font-semibold text-purple-400 uppercase tracking-wider">Reassign Booster</h2>
              <button
                onClick={() => {
                  setShowReassignForm(false)
                  setReassignBoosterId('')
                  setReassignReason('')
                }}
                className="text-xs text-gray-400 hover:text-white transition-colors"
              >
                Cancel
              </button>
            </div>
            <p className="text-xs text-yellow-400/80 mb-4">
              This will reset the order to CONFIRMED status and notify both boosters.
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (reassignBoosterId && reassignReason.trim()) {
                  reassignBoosterMutation.mutate({
                    orderId: order.id,
                    boosterId: reassignBoosterId,
                    reason: reassignReason.trim(),
                    version: order.version,
                  })
                }
              }}
              className="space-y-4"
            >
              <div>
                <label htmlFor="reassign-booster" className="block text-xs text-gray-400 mb-1">
                  Select New Booster
                </label>
                <select
                  id="reassign-booster"
                  aria-label="New booster"
                  value={reassignBoosterId}
                  onChange={(e) => setReassignBoosterId(e.target.value)}
                  className="input w-full"
                  required
                >
                  <option value="">Select a booster...</option>
                  {boosters
                    .filter((b) => b.id !== order.booster_id)
                    .map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.discord_username}
                      </option>
                    ))}
                </select>
              </div>
              <div>
                <label htmlFor="reassign-reason" className="block text-xs text-gray-400 mb-1">
                  Reason (required, max 500 characters)
                </label>
                <textarea
                  id="reassign-reason"
                  aria-label="Reassignment reason"
                  aria-required="true"
                  value={reassignReason}
                  onChange={(e) => setReassignReason(e.target.value)}
                  maxLength={500}
                  rows={3}
                  className="input w-full"
                  placeholder="Explain why the booster is being reassigned..."
                  required
                />
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setShowReassignForm(false)
                    setReassignBoosterId('')
                    setReassignReason('')
                  }}
                  className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={reassignBoosterMutation.isPending || !reassignBoosterId || !reassignReason.trim()}
                  className="text-sm bg-purple-600 hover:bg-purple-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
                >
                  {reassignBoosterMutation.isPending ? 'Reassigning...' : 'Confirm Reassignment'}
                </button>
              </div>
            </form>
          </div>
        )}

        {/* Inline Partial Completion Review Form */}
        {showPartialReview && order && order.status === 'in_progress' && (
          <div className="card p-6">
            <div className="flex justify-between items-center mb-4">
              <h2 className="text-sm font-semibold text-yellow-400 uppercase tracking-wider">Review Partial Completion</h2>
              <button
                onClick={() => {
                  setShowPartialReview(false)
                  setPartialDecision('continue')
                  setPartialReason('')
                }}
                className="text-xs text-gray-400 hover:text-white transition-colors"
              >
                Cancel
              </button>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (partialReason.trim()) {
                  if (partialDecision === 'reassign') {
                    // Record the partial-completion review decision first, then open reassign form
                    partialCompletionMutation.mutate({
                      orderId: order.id,
                      decision: 'reassign',
                      reason: partialReason.trim(),
                      version: order.version,
                    })
                  } else {
                    partialCompletionMutation.mutate({
                      orderId: order.id,
                      decision: partialDecision,
                      reason: partialReason.trim(),
                      version: order.version,
                    })
                  }
                }
              }}
              className="space-y-4"
            >
              <div className="space-y-2">
                <label className="block text-xs text-gray-400 mb-1">Decision</label>
                {(['complete', 'reassign', 'continue'] as const).map((d) => (
                  <label key={d} className="flex items-center gap-2 text-sm text-white cursor-pointer">
                    <input
                      type="radio"
                      name="partial-decision"
                      value={d}
                      checked={partialDecision === d}
                      onChange={() => setPartialDecision(d)}
                      className="accent-wow-gold"
                    />
                    {d === 'complete' && 'Mark as Complete'}
                    {d === 'reassign' && 'Reassign to Another Booster'}
                    {d === 'continue' && 'Approve Continuation'}
                  </label>
                ))}
              </div>
              <div>
                <label htmlFor="partial-reason" className="block text-xs text-gray-400 mb-1">
                  Reason (required, max 500 characters)
                </label>
                <textarea
                  id="partial-reason"
                  value={partialReason}
                  onChange={(e) => setPartialReason(e.target.value)}
                  maxLength={500}
                  rows={3}
                  className="input w-full"
                  placeholder="Explain the review decision..."
                  required
                />
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setShowPartialReview(false)
                    setPartialDecision('continue')
                    setPartialReason('')
                  }}
                  className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={partialCompletionMutation.isPending || !partialReason.trim()}
                  className="text-sm bg-yellow-600 hover:bg-yellow-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
                >
                  {partialCompletionMutation.isPending ? 'Submitting...' : partialDecision === 'reassign' ? 'Open Reassign Form' : 'Submit Review'}
                </button>
              </div>
            </form>
          </div>
        )}
      </div>

      {/* Confirm Payment Confirmation */}
      <ConfirmAction
        isOpen={confirmPaymentTarget !== null}
        onConfirm={() => {
          if (confirmPaymentTarget) {
            confirmPaymentMutation.mutate(confirmPaymentTarget.id)
          }
        }}
        onCancel={() => setConfirmPaymentTarget(null)}
        title="Confirm Payment"
        message={`Confirm that gold was received for order ${confirmPaymentTarget?.order_number ?? ''}? This will advance the order to CONFIRMED status.`}
        confirmLabel="Confirm Payment"
        variant="warning"
        isPending={confirmPaymentMutation.isPending}
      />

      {/* Cancel Confirmation */}
      <ConfirmAction
        isOpen={cancelTarget !== null}
        onConfirm={() => {
          if (cancelTarget) {
            cancelOrderMutation.mutate(cancelTarget.id)
          }
        }}
        onCancel={() => setCancelTarget(null)}
        title="Cancel Order"
        message={`Are you sure you want to cancel order ${cancelTarget?.order_number ?? ''}? This action cannot be undone.`}
        confirmLabel="Cancel Order"
        variant="danger"
        requireConfirmText="CANCEL"
        isPending={cancelOrderMutation.isPending}
      />

      {/* Override Status Confirmation */}
      <ConfirmAction
        isOpen={overrideConfirmPending}
        onConfirm={() => {
          if (order && overrideStatus && overrideReason.trim()) {
            overrideStatusMutation.mutate({
              orderId: order.id,
              status: overrideStatus,
              reason: overrideReason.trim(),
              version: order.version,
            })
          }
        }}
        onCancel={() => setOverrideConfirmPending(false)}
        title="Override Order Status"
        message={`Override order ${order?.order_number ?? ''} from "${statusConfig[order?.status ?? '']?.label ?? order?.status}" to "${statusConfig[overrideStatus]?.label ?? overrideStatus}"? This bypasses normal transition validation.`}
        confirmLabel="Confirm Override"
        variant="warning"
        isPending={overrideStatusMutation.isPending}
      />

      <ConfirmAction
        isOpen={removeBoosterTarget !== null}
        onConfirm={() => {
          if (order && removeBoosterTarget) {
            removeBoosterMutation.mutate({ orderId: order.id, boosterId: removeBoosterTarget.id })
          }
        }}
        onCancel={() => setRemoveBoosterTarget(null)}
        title="Remove Booster"
        message={`Remove ${removeBoosterTarget?.name ?? 'this booster'} from the group? The slot will become vacant.`}
        confirmLabel="Remove"
        variant="danger"
        isPending={removeBoosterMutation.isPending}
      />
      <ConfirmAction
        isOpen={showPartialApproveConfirm}
        onConfirm={() => {
          if (order) {
            partialApproveMutation.mutate(order.id)
          }
        }}
        onCancel={() => setShowPartialApproveConfirm(false)}
        title="Approve Partial Assembly"
        message={`Approve assembly with ${filledSlots}/${order?.required_boosters ?? 0} slots filled? The required booster count will be reduced and pending invitations will be declined.`}
        confirmLabel="Approve Partial"
        variant="warning"
        isPending={partialApproveMutation.isPending}
      />
    </>
  )
}
