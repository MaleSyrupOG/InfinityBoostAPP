import { useState, useMemo } from 'react'
import { useParams, useNavigate } from 'react-router'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { ordersApi, adminApi, operationsApi, Order, User } from '../../services/api'
import GroupComposition from '../../components/GroupComposition'
import { ConfirmAction, useToast } from '../../components/admin/shared'
import { formatDate, formatGold, statusConfig, assemblyStatusConfig } from '../../utils/admin'
import { ArrowLeft, UserPlus, CheckCircle, XCircle, CreditCard } from 'lucide-react'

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
// Timeline
// ---------------------------------------------------------------------------

interface TimelineStep {
  label: string
  timestamp: string | null
  active: boolean
  completed: boolean
  cancelled?: boolean
}

function buildTimeline(order: Order): TimelineStep[] {
  const steps: TimelineStep[] = [
    {
      label: 'Created',
      timestamp: order.created_at,
      active: order.status === 'pending',
      completed: true,
    },
    {
      label: 'Confirmed',
      timestamp: order.status !== 'pending' && order.status !== 'cancelled' ? order.updated_at : null,
      active: order.status === 'confirmed',
      completed: ['confirmed', 'rolling', 'in_progress', 'completed'].includes(order.status),
    },
    {
      label: 'Assigned',
      timestamp: order.booster_id ? order.updated_at : null,
      active: order.status === 'rolling',
      completed: ['in_progress', 'completed'].includes(order.status) && !!order.booster_id,
    },
    {
      label: 'In Progress',
      timestamp: order.status === 'in_progress' || order.status === 'completed' ? order.updated_at : null,
      active: order.status === 'in_progress',
      completed: order.status === 'completed',
    },
  ]

  if (order.status === 'cancelled') {
    steps.push({
      label: 'Cancelled',
      timestamp: order.updated_at,
      active: true,
      completed: false,
      cancelled: true,
    })
  } else {
    steps.push({
      label: 'Completed',
      timestamp: order.completed_at,
      active: false,
      completed: order.status === 'completed',
    })
  }

  return steps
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

  const { data: recommendationsData, isLoading: recommendationsLoading } = useQuery({
    queryKey: ['booster-recommendations', id],
    queryFn: () => operationsApi.getBoosterRecommendations(id!),
    enabled: !!id && showAssignForm,
  })

  // -------------------------------------------------------------------------
  // Cross-page invalidation
  // -------------------------------------------------------------------------

  function invalidateAll() {
    queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
    queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
    queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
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
    mutationFn: ({ orderId, boosterId }: { orderId: string; boosterId: string }) =>
      adminApi.assignBooster(orderId, boosterId),
    onSuccess: () => {
      invalidateAll()
      setShowAssignForm(false)
      addToast({ type: 'success', title: 'Booster assigned' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Assign failed', message: error.message })
    },
  })

  const cancelOrderMutation = useMutation({
    mutationFn: (orderId: string) =>
      ordersApi.update(orderId, { status: 'cancelled' }),
    onSuccess: () => {
      invalidateAll()
      setCancelTarget(null)
      addToast({ type: 'success', title: 'Order cancelled' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Cancel failed', message: error.message })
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
          </div>
        </div>

        {/* Main content grid */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Left column: Timeline */}
          <div className="card p-5">
            <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-4">Timeline</h2>
            <div className="space-y-0">
              {buildTimeline(order).map((step, idx, arr) => {
                const isLast = idx === arr.length - 1
                return (
                  <div key={step.label} className="flex gap-3">
                    <div className="flex flex-col items-center">
                      <div
                        className={`w-3 h-3 rounded-full shrink-0 mt-0.5 ${
                          step.cancelled
                            ? 'bg-red-400'
                            : step.completed
                              ? 'bg-green-400'
                              : step.active
                                ? 'bg-blue-400 animate-pulse'
                                : 'bg-gray-600'
                        }`}
                      />
                      {!isLast && (
                        <div className={`w-0.5 flex-1 min-h-[28px] ${step.completed ? 'bg-green-400/40' : 'bg-gray-700'}`} />
                      )}
                    </div>
                    <div className="pb-5">
                      <p className={`text-sm font-medium ${
                        step.cancelled
                          ? 'text-red-400'
                          : step.completed || step.active
                            ? 'text-white'
                            : 'text-gray-500'
                      }`}>
                        {step.label}
                      </p>
                      {step.timestamp && (
                        <p className="text-xs text-gray-500 mt-0.5">{formatDate(step.timestamp)}</p>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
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
            {/* GroupComposition for multi-booster */}
            {isMultiBoosterOrder(order) && (
              <div className="card p-5">
                <GroupComposition
                  orderBoosters={order.order_boosters || []}
                  requiredBoosters={order.required_boosters || 1}
                  assemblyStatus={order.assembly_status}
                  showPayouts={true}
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
                      onClick={() => assignBoosterMutation.mutate({ orderId: order.id, boosterId: rec.booster_id })}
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
    </>
  )
}
