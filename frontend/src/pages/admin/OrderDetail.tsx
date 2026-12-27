import { orderStatus } from '../../utils/status'
import StatusBadge, { TeamStatusBadge } from '../../components/ui/StatusBadge'
import { formatGold, isPaidWithBalance, orderPrice } from '../../utils/format'
import { useState, useMemo } from 'react'
import { useLocation, useParams, useNavigate } from 'react-router'
import { canChangeTeam, canReassignBooster, isCurrentBooster, orderTeam } from '../../utils/orderBoosters'
import { rolesText, sameTeam, teamProblem, teamToSave, type Team } from '../../utils/team'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { ordersApi, adminApi, operationsApi, Order, OrderPayment, OrderTransitionHistory, User } from '../../services/api'
import GroupComposition from '../../components/GroupComposition'
import OrderProgressTracker from '../../components/OrderProgressTracker'
import CurrentStage from '../../components/admin/CurrentStage'
import OrderRefund from '../../components/OrderRefund'
import { ConfirmAction, useToast } from '../../components/admin/shared'
import { cancellationMessage } from '../../utils/admin'
import { formatUtcTime } from '../../utils/orderTime'
import { ArrowLeft } from 'lucide-react'
import { useOrderDetailMutations } from './useOrderDetailMutations'
import OrderActionButtons from './OrderActionButtons'
import AssignBoosterForm from './AssignBoosterForm'
import BoostersNeededForm from './BoostersNeededForm'
import TeamFields from '../../components/admin/TeamFields'
import ReassignBoosterForm from './ReassignBoosterForm'
import PartialCompletionReview from './PartialCompletionReview'
import { deadline } from '../booster/shared/RollCountdown'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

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
  const location = useLocation()
  const { user, isAuthenticated } = useAuth()
  const { addToast } = useToast()

  // UI state
  const [cancelTarget, setCancelTarget] = useState<Order | null>(null)
  const [showPaymentForm, setShowPaymentForm] = useState(false)
  const [paymentTeam, setPaymentTeam] = useState<Team | null>(null)
  const [showTeamForm, setShowTeamForm] = useState(false)
  const [showAssignForm, setShowAssignForm] = useState(false)
  const [confirmPaymentTarget, setConfirmPaymentTarget] = useState<Order | null>(null)
  const [showRejectForm, setShowRejectForm] = useState(false)
  const [rejectReason, setRejectReason] = useState('')
  const [showOverrideForm, setShowOverrideForm] = useState(false)
  const [overrideStatus, setOverrideStatus] = useState('')
  const [overrideReason, setOverrideReason] = useState('')
  const [overrideConfirmPending, setOverrideConfirmPending] = useState(false)
  const [showReassignForm, setShowReassignForm] = useState(location.state?.reassign === true)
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

  const { data: orderData, isLoading: ordersLoading } = useQuery({
    queryKey: ['order', id],
    queryFn: () => ordersApi.get(id!),
    enabled: isAuthenticated && user?.role === 'admin' && !!id,
    refetchInterval: query => query.state.data?.data.refund?.status === 'awaiting_confirmation' ? 5000 : false,
  })

  const { data: boostersData } = useQuery({
    queryKey: ['admin-boosters'],
    queryFn: () => adminApi.listBoosters(),
    enabled: isAuthenticated && user?.role === 'admin' && (showAssignForm || showReassignForm),
  })

  const order: Order | null = orderData?.data || null
  const boosters: User[] = boostersData?.data || []
  const boosterMap = useMemo(() => new Map(boosters.map(b => [b.id, b])), [boosters])

  const isAssemblyTimedOut = useMemo(() => {
    if (!order?.assembly_timeout_at || order.assembly_status !== 'assembling') return false
    return deadline(order.assembly_timeout_at) < new Date()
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
  // Mutations
  // -------------------------------------------------------------------------

  const mutations = useOrderDetailMutations({
    orderId: id,
    addToast,
    setShowPaymentForm,
    setShowTeamForm,
    setCancelTarget,
    setConfirmPaymentTarget,
    setShowRejectForm,
    setRejectReason,
    setShowOverrideForm,
    setOverrideStatus,
    setOverrideReason,
    setOverrideConfirmPending,
    setShowAssignForm,
    setShowReassignForm,
    setReassignBoosterId,
    setReassignReason,
    setRemoveBoosterTarget,
    setShowPartialApproveConfirm,
    setShowPartialReview,
    setPartialDecision,
    setPartialReason,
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

  const hasPaymentSubmission = order.status === 'pending' && !!order.payment_submitted_at
  // Only orders from before the checkout confirmed these by itself
  const isWaitingWithBalance = order.status === 'pending' && isPaidWithBalance(order)
  const canRecordManualPayment = order.status === 'pending' && !order.payment_submitted_at && !isWaitingWithBalance
  const canAssign = !(order.required_boosters > 1) && !order.booster_id && order.status !== 'cancelled' && order.status !== 'completed'
  const canReassign = canReassignBooster(order)
  const canSetTeam = canChangeTeam(order)
  // A service says what it needs. Without one, whoever sets the price knows it.
  const teamWithPayment = canSetTeam && !order.service_id ? paymentTeam ?? orderTeam(order) : null
  // The customer can say that they paid before anybody has looked at the team.
  const teamToCheck = teamWithPayment
    ? ` Its roll opens at once, for ${order.required_boosters} booster${order.required_boosters > 1 ? 's' : ''}. If that is wrong, change Boosters Needed first.`
    : ''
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
            <h1 className="text-xl sm:text-2xl font-bold flex flex-wrap items-center gap-3">
              <span className="font-mono">{order.order_number}</span>
              <StatusBadge status={order.status} size="md" />
              <CurrentStage order={order} />
              <TeamStatusBadge order={order} />
            </h1>
            <p className="text-gray-400 text-sm mt-1">
              {order.service_name ?? 'Unknown Service'} &bull; {order.character_name}-{order.character_realm}
            </p>
          </div>

          <OrderActionButtons
            order={order}
            hasPaymentSubmission={hasPaymentSubmission}
            isWaitingWithBalance={isWaitingWithBalance}
            canRecordManualPayment={canRecordManualPayment}
            canChangeTeam={canSetTeam}
            canAssign={canAssign}
            canReassign={canReassign}
            canComplete={canComplete}
            canCancel={canCancel}
            completeOrderIsPending={mutations.completeOrderMutation.isPending}
            onConfirmPayment={() => setConfirmPaymentTarget(order)}
            onRejectPayment={() => {
              setShowRejectForm(!showRejectForm)
              if (showRejectForm) setRejectReason('')
            }}
            onRecordPayment={() => {
              setPaymentTeam(null)
              setShowPaymentForm(!showPaymentForm)
            }}
            onChangeTeam={() => setShowTeamForm(!showTeamForm)}
            onAssignBooster={() => setShowAssignForm(!showAssignForm)}
            onReassignBooster={() => setShowReassignForm(!showReassignForm)}
            onComplete={() => mutations.completeOrderMutation.mutate(order.id)}
            onCancel={() => setCancelTarget(order)}
            onPartialReview={() => setShowPartialReview(!showPartialReview)}
            onOverrideStatus={() => setShowOverrideForm(!showOverrideForm)}
          />
        </div>

        {/* Inline Reassign Booster Form */}
        {showReassignForm && canReassign && (
          <ReassignBoosterForm
            order={order}
            boosters={boosters}
            reassignBoosterId={reassignBoosterId}
            setReassignBoosterId={setReassignBoosterId}
            reassignReason={reassignReason}
            setReassignReason={setReassignReason}
            reassignBoosterMutation={mutations.reassignBoosterMutation}
            onClose={() => {
              setShowReassignForm(false)
              setReassignBoosterId('')
              setReassignReason('')
            }}
          />
        )}

        {/* Inline Boosters Needed Form */}
        {showTeamForm && canSetTeam && (
          <BoostersNeededForm
            order={order}
            isPending={mutations.changeTeamMutation.isPending}
            onSave={(team) => mutations.changeTeamMutation.mutate({ orderId: order.id, team })}
            onClose={() => setShowTeamForm(false)}
          />
        )}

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
                <DetailRow label="Boosters needed" value={order.required_boosters > 1 && order.role_template_override
                  ? `${order.required_boosters} (${rolesText(order.role_template_override)})`
                  : String(order.required_boosters || 1)} />
                <DetailRow label="Character" value={`${order.character_name}-${order.character_realm}`} />
                <DetailRow label="Faction" value={order.faction.toUpperCase()} />
                <DetailRow label="Region" value={order.region.toUpperCase()} />
                <DetailRow label="Created" value={formatUtcTime(order.created_at)} />
                {order.scheduled_for && (
                  <DetailRow label="Requested time" value={formatUtcTime(order.scheduled_for)} />
                )}
                {order.payment_submitted_at && (
                  <DetailRow label="Payment Submitted">
                    <span className="text-sm text-blue-400 font-medium">
                      <time dateTime={order.payment_submitted_at}>{formatUtcTime(order.payment_submitted_at)}</time>
                    </span>
                  </DetailRow>
                )}
                {order.payment_rejection_reason && (
                  <DetailRow label="Previous Rejection">
                    <span className="text-sm text-red-400">{order.payment_rejection_reason}</span>
                  </DetailRow>
                )}
                {order.completed_at && <DetailRow label="Completed" value={formatUtcTime(order.completed_at)} green />}
                {order.notes && <DetailRow label="Notes" value={order.notes} />}
              </div>
            </div>

            <div className="card p-5">
              <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-4">Financials</h2>
              <div className="space-y-3">
                <DetailRow label="Total Price" value={orderPrice(order)} gold={!order.needs_price} className={order.needs_price ? 'text-purple-400' : undefined} />
                <DetailRow label={order.refund ? 'Net Gold Paid' : 'Gold Paid'} value={`${formatGold(order.gold_paid)}`} green />
                {order.status !== 'cancelled' && <DetailRow label="Remaining" value={`${formatGold(Math.max(0, order.total_gold - order.gold_paid))}`} className={order.total_gold - order.gold_paid > 0 ? 'text-yellow-400' : 'text-green-400'} />}
                <OrderRefund key={order.id} order={order} admin />
                <DetailRow label="Booster" value={
                  order.booster_id
                    ? order.booster_discord_username ?? boosterMap.get(order.booster_id)?.discord_username ?? 'Unknown'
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
                          mutations.extendTimeoutMutation.mutate({ orderId: order.id, minutes: parseInt(val) })
                        }
                      }}
                      className="bg-wow-card border border-wow-gold/30 text-wow-gold rounded px-2 py-1 text-sm"
                      disabled={mutations.extendTimeoutMutation.isPending}
                    >
                      <option value="" disabled>Extend Timeout</option>
                      <option value="30">+30 minutes</option>
                      <option value="60">+1 hour</option>
                      <option value="120">+2 hours</option>
                    </select>
                    {!order.roll_winner_id && filledSlots > 0 && (
                      <button
                        onClick={() => setShowPartialApproveConfirm(true)}
                        className="bg-green-700 hover:bg-green-600 text-white px-3 py-1 rounded text-sm"
                        disabled={mutations.partialApproveMutation.isPending}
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
                    .filter(isCurrentBooster)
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
                              {formatGold(ob.payout_amount)}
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
                      {order.booster_discord_username ?? boosterMap.get(order.booster_id)?.discord_username ?? 'Unknown'}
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
                const data: OrderPayment = {
                  order_id: order.id,
                  gold_amount: parseInt(formData.get('amount') as string),
                  character_received: formData.get('character') as string,
                  realm_received: formData.get('realm') as string,
                }
                if (totalGoldValue && parseInt(totalGoldValue) !== order.total_gold) {
                  data.total_gold = parseInt(totalGoldValue)
                }
                if (teamWithPayment && !sameTeam(teamToSave(teamWithPayment), orderTeam(order))) {
                  data.team = teamToSave(teamWithPayment)
                }
                mutations.recordPaymentMutation.mutate(data)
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
              {teamWithPayment && (
                <div className="sm:col-span-2">
                  <TeamFields value={teamWithPayment} onChange={setPaymentTeam} />
                </div>
              )}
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
                  disabled={mutations.recordPaymentMutation.isPending || (!!teamWithPayment && !!teamProblem(teamWithPayment))}
                  className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
                >
                  {mutations.recordPaymentMutation.isPending ? 'Saving...' : 'Confirm Payment'}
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
                <p className="text-white font-bold">{formatGold(order.total_gold)}</p>
              </div>
              <div>
                <span className="text-xs text-gray-400">Submitted</span>
                <p className="text-white">
                  <time dateTime={order.payment_submitted_at!}>{formatUtcTime(order.payment_submitted_at!)}</time>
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
                  mutations.rejectPaymentMutation.mutate({ orderId: order.id, reason: rejectReason.trim() })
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
                  disabled={mutations.rejectPaymentMutation.isPending || !rejectReason.trim()}
                  className="text-sm bg-red-600 hover:bg-red-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
                >
                  {mutations.rejectPaymentMutation.isPending ? 'Rejecting...' : 'Confirm Rejection'}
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
                        {orderStatus(s).label}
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
          <AssignBoosterForm
            order={order}
            recommendationsData={recommendationsData}
            recommendationsLoading={recommendationsLoading}
            assignBoosterMutation={mutations.assignBoosterMutation}
            onClose={() => setShowAssignForm(false)}
          />
        )}

        {/* Inline Partial Completion Review Form */}
        {showPartialReview && order && order.status === 'in_progress' && (
          <PartialCompletionReview
            order={order}
            partialDecision={partialDecision}
            setPartialDecision={setPartialDecision}
            partialReason={partialReason}
            setPartialReason={setPartialReason}
            partialCompletionMutation={mutations.partialCompletionMutation}
            onClose={() => {
              setShowPartialReview(false)
              setPartialDecision('continue')
              setPartialReason('')
            }}
          />
        )}
      </div>

      {/* Confirm Payment Confirmation */}
      <ConfirmAction
        isOpen={confirmPaymentTarget !== null}
        onConfirm={() => {
          if (confirmPaymentTarget) {
            mutations.confirmPaymentMutation.mutate(confirmPaymentTarget.id)
          }
        }}
        onCancel={() => setConfirmPaymentTarget(null)}
        title="Confirm Payment"
        message={`${isWaitingWithBalance ? 'The balance of the customer covers' : 'Confirm that gold was received for'} order ${confirmPaymentTarget?.order_number ?? ''}${isWaitingWithBalance ? '. There is no gold to receive.' : '?'} This will advance the order to Confirmed.${teamToCheck}`}
        confirmLabel="Confirm Payment"
        variant="warning"
        isPending={mutations.confirmPaymentMutation.isPending}
      />

      {/* Cancel Confirmation */}
      <ConfirmAction
        isOpen={cancelTarget !== null}
        onConfirm={() => {
          if (cancelTarget) {
            mutations.cancelOrderMutation.mutate(cancelTarget.id)
          }
        }}
        onCancel={() => setCancelTarget(null)}
        title="Cancel Order"
        message={cancellationMessage(cancelTarget)}
        confirmLabel="Cancel Order"
        variant="danger"
        requireConfirmText="CANCEL"
        isPending={mutations.cancelOrderMutation.isPending}
      />

      {/* Override Status Confirmation */}
      <ConfirmAction
        isOpen={overrideConfirmPending}
        onConfirm={() => {
          if (order && overrideStatus && overrideReason.trim()) {
            mutations.overrideStatusMutation.mutate({
              orderId: order.id,
              status: overrideStatus,
              reason: overrideReason.trim(),
              version: order.version,
            })
          }
        }}
        onCancel={() => setOverrideConfirmPending(false)}
        title="Override Order Status"
        message={`Override order ${order?.order_number ?? ''} from "${orderStatus(order?.status ?? '').label}" to "${orderStatus(overrideStatus).label}"? This bypasses normal transition validation.`}
        confirmLabel="Confirm Override"
        variant="warning"
        isPending={mutations.overrideStatusMutation.isPending}
      />

      <ConfirmAction
        isOpen={removeBoosterTarget !== null}
        onConfirm={() => {
          if (order && removeBoosterTarget) {
            mutations.removeBoosterMutation.mutate({ orderId: order.id, boosterId: removeBoosterTarget.id })
          }
        }}
        onCancel={() => setRemoveBoosterTarget(null)}
        title="Remove Booster"
        message={`Remove ${removeBoosterTarget?.name ?? 'this booster'} from the group? The slot will become vacant.`}
        confirmLabel="Remove"
        variant="danger"
        isPending={mutations.removeBoosterMutation.isPending}
      />
      <ConfirmAction
        isOpen={showPartialApproveConfirm}
        onConfirm={() => {
          if (order) {
            mutations.partialApproveMutation.mutate(order.id)
          }
        }}
        onCancel={() => setShowPartialApproveConfirm(false)}
        title="Approve Partial Assembly"
        message={`Approve assembly with ${filledSlots}/${order?.required_boosters ?? 0} slots filled? The required booster count will be reduced and pending invitations will be declined.`}
        confirmLabel="Approve Partial"
        variant="warning"
        isPending={mutations.partialApproveMutation.isPending}
      />
    </>
  )
}
