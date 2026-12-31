import { orderStatus, soldAs } from '../../utils/status'
import StatusBadge, { TeamStatusBadge } from '../../components/ui/StatusBadge'
import { counted, formatGold, goldPaid, isPaidWithBalance, orderPrice, receiverName, regionAndFaction, utcDate } from '../../utils/format'
import { ROUTES } from '../../constants/routes'
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useParams, useNavigate } from 'react-router'
import { canChangeTeam, canReassignBooster, isCurrentBooster, orderTeam } from '../../utils/orderBoosters'
import { seatText } from '../../utils/raids'
import { rolesText, sameTeam, teamProblem, teamToSave, type Team } from '../../utils/team'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { hasPermission, hasRole } from '../../services/api/auth'
import { ordersApi, adminApi, operationsApi, Order, OrderPayment, OrderTransitionHistory } from '../../services/api'
import OrderBoosters from '../../components/admin/OrderBoosters'
import TeamPanel from '../booster/shared/TeamPanel'
import OrderProgressTracker from '../../components/OrderProgressTracker'
import CurrentStage from '../../components/admin/CurrentStage'
import OrderRefund from '../../components/OrderRefund'
import ScreenshotGallery from '../../components/ScreenshotGallery'
import { FailedQuery } from '../../components/ui/QueryError'
import { ConfirmAction, useToast } from '../../components/admin/shared'
import CancelOrderDialog from '../../components/admin/CancelOrderDialog'
import CompleteOrderDialog from '../../components/admin/CompleteOrderDialog'
import HandOverDecision, { type Deciding } from '../../components/admin/HandOverDecision'
import HandOverForm from '../../components/admin/HandOverForm'
import ConfirmPaymentDialog from '../../components/admin/ConfirmPaymentDialog'
import GoldCode, { NO_CODE, cameWith, saysCode } from '../../components/admin/GoldCode'
import NoSeatLeft, { seatGone } from '../../components/admin/NoSeatLeft'
import DisputeRefund from '../../components/admin/DisputeRefund'
import LateGold from '../../components/admin/LateGold'
import { formatLocalTime } from '../../utils/orderTime'
import { isCollected, isWhole } from '../../utils/handOver'
import { ANOTHER_ADMIN_CANCELS, ANOTHER_ADMIN_WRITES, hasGoldToWrite, leavesItsGold, whoGives } from '../../utils/permissions'
import { ArrowLeft } from 'lucide-react'
import { useOrderDetailMutations } from './useOrderDetailMutations'
import OrderActionButtons, { type OrderForm } from './OrderActionButtons'
import { SEO } from '../../components/SEO'
import AssignBoosterForm from './AssignBoosterForm'
import BoostersNeededForm from './BoostersNeededForm'
import TeamFields from '../../components/admin/TeamFields'
import ReassignBoosterForm from './ReassignBoosterForm'
import PartialCompletionReview from './PartialCompletionReview'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Not a seat of a raid run: whoever boosts in it is on the page of the run. */
function isMultiBoosterOrder(order: Order): boolean {
  return !order.seat && (order.required_boosters ?? 1) > 1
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
    <div className="flex justify-between items-center gap-3">
      <span className="text-gray-400 text-sm">{label}</span>
      {children ?? <span className={`text-sm text-right min-w-0 break-words ${mono ? 'font-mono' : ''} ${valueClass}`}>{value}</span>}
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

  // To the list as it was, with its filters and where it was, for whoever comes from it
  const backToOrders = () => navigate(`${ROUTES.adminOrders}${location.state?.list ?? ''}`, { state: { isBack: true } })

  // UI state
  const [cancelTarget, setCancelTarget] = useState<Order | null>(null)
  const [completeTarget, setCompleteTarget] = useState<Order | null>(null)
  const [openForm, setOpenForm] = useState<OrderForm | null>(null)
  const [paymentTeam, setPaymentTeam] = useState<Team | null>(null)
  const [goldCode, setGoldCode] = useState(NO_CODE)
  const [deciding, setDeciding] = useState<Deciding | null>(null)
  const [confirmPaymentTarget, setConfirmPaymentTarget] = useState<Order | null>(null)
  const [rejectReason, setRejectReason] = useState('')
  const [overrideStatus, setOverrideStatus] = useState('')
  const [overrideReason, setOverrideReason] = useState('')
  const [overrideConfirmPending, setOverrideConfirmPending] = useState(false)
  const [reassignBoosterId, setReassignBoosterId] = useState('')
  const [reassignReason, setReassignReason] = useState('')
  const [partialDecision, setPartialDecision] = useState<'complete' | 'reassign' | 'continue'>('continue')
  const [partialReason, setPartialReason] = useState('')

  /** What was written in a form goes with it: another day it would be about something else. */
  const closeForm = () => {
    setOpenForm(null)
    setPaymentTeam(null)
    setGoldCode(NO_CODE)
    setRejectReason('')
    setOverrideStatus('')
    setOverrideReason('')
    setReassignBoosterId('')
    setReassignReason('')
    setPartialDecision('continue')
    setPartialReason('')
  }
  const openNow = useRef(openForm)
  openNow.current = openForm
  /** A form that was sent and is done. Another one can be open by now, and nobody has finished with that one. */
  const formIsDone = (form: OrderForm) => {
    if (openNow.current === form) closeForm()
  }
  /** One at a time, so that the one that was asked for is under the buttons. */
  const toggleForm = (form: OrderForm) => {
    closeForm()
    if (openForm !== form) setOpenForm(form)
  }

  // -------------------------------------------------------------------------
  // Queries
  // -------------------------------------------------------------------------

  const orderQuery = useQuery({
    queryKey: ['order', id],
    queryFn: () => ordersApi.get(id!),
    enabled: isAuthenticated && hasRole(user, 'admin') && !!id,
    refetchInterval: query => query.state.data?.data.refund?.status === 'awaiting_confirmation' ? 5000 : false,
  })
  const { data: orderData, isLoading: ordersLoading } = orderQuery

  const { data: boosters = [] } = useQuery({
    queryKey: ['admin-boosters'],
    queryFn: () => adminApi.listBoosters(),
    enabled: isAuthenticated && hasRole(user, 'admin') && (openForm === 'assign' || openForm === 'reassign'),
  })

  const order: Order | null = orderData?.data || null

  const { data: recommendationsData, isLoading: recommendationsLoading } = useQuery({
    queryKey: ['booster-recommendations', id],
    queryFn: () => operationsApi.getBoosterRecommendations(id!),
    enabled: !!id && openForm === 'assign',
  })

  const { data: historyData } = useQuery({
    queryKey: ['order-history', id],
    queryFn: () => ordersApi.getHistory(id!),
    enabled: !!id && !!order,
  })
  const transitionHistory: OrderTransitionHistory[] = historyData?.data || []

  // The buttons take some lines on a phone, and the list of the boosters grows when it comes
  const formRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (openForm) formRef.current?.scrollIntoView({ block: 'nearest' })
  }, [openForm, recommendationsLoading])

  // -------------------------------------------------------------------------
  // Mutations
  // -------------------------------------------------------------------------

  const mutations = useOrderDetailMutations({
    orderId: id,
    addToast,
    setCancelTarget,
    setCompleteTarget,
    setConfirmPaymentTarget,
    setOverrideConfirmPending,
    formIsDone,
    reassignInstead: (reason) => {
      if (openNow.current && openNow.current !== 'partial') return
      closeForm()
      setReassignReason(reason)
      setOpenForm('reassign')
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
    // There is no such order, or its address is wrong. Any other failure says nothing about it.
    const status = (orderQuery.error as { response?: { status?: number } } | null)?.response?.status
    const isMissing = status === 404 || status === 422 || !orderQuery.isError
    return (
      <div className="space-y-4">
        <button
          onClick={backToOrders}
          className="flex items-center gap-2 text-gray-400 hover:text-white transition-colors"
        >
          <ArrowLeft size={18} />
          <span className="text-sm">Back to Orders</span>
        </button>
        {isMissing ? (
          <div className="card p-8 text-center">
            <p className="text-gray-400 text-lg">Order not found</p>
            <p className="text-gray-500 text-sm mt-1">The order may have been deleted or the ID is invalid.</p>
          </div>
        ) : (
          <FailedQuery query={orderQuery} what="this order" />
        )}
      </div>
    )
  }

  // -------------------------------------------------------------------------
  // Derived
  // -------------------------------------------------------------------------

  // The gold is with its advertiser, or has to be: nobody confirms it with a button, and it is written down with who gave it
  const collected = isCollected(order)
  const who = order.collected_by
  const gold = isWhole(order.hand_over) ? order.hand_over : null
  const names = { orderNumber: order.order_number, customer: order.customer_discord_username ?? gold?.customer ?? 'The customer', advertiser: who?.name ?? 'its advertiser' }
  const hasPaymentSubmission = order.status === 'pending' && !!order.payment_submitted_at && !collected
  // Only orders from before the checkout confirmed these by itself
  const isWaitingWithBalance = order.status === 'pending' && isPaidWithBalance(order)
  const managesPayments = hasPermission(user, 'MANAGE_PAYMENTS')
  const isOwn = leavesItsGold(user, order)
  const writesGold = managesPayments && !isOwn
  // Also of a payment that its customer marked as sent: what arrived can be only a part of it
  const canRecordManualPayment = writesGold && order.status === 'pending' && !isWaitingWithBalance
  const canUndo = writesGold && !!gold && order.gold_paid > 0 && !order.refund?.sent_at && ['pending', 'confirmed', 'rolling', 'cancelled'].includes(order.status)
  // Somebody paid the advertiser, and an admin collects it since
  const canBePaid = writesGold && !!gold && !order.gold_paid && !order.refund?.sent_at && ['to_collect', 'moved', 'closed'].includes(gold.state) && ['pending', 'cancelled'].includes(order.status)
  const canAssign = !order.seat && !(order.required_boosters > 1) && !order.booster_id && order.status !== 'cancelled' && order.status !== 'completed'
  const canReassign = canReassignBooster(order)
  const canSetTeam = canChangeTeam(order)
  // A service says what it needs. Without one, whoever sets the price knows it.
  const teamWithPayment = canSetTeam && !order.service_id ? paymentTeam ?? orderTeam(order) : null
  // The customer can say that they paid before anybody has looked at the team.
  const teamToCheck = teamWithPayment
    ? ` Its roll opens at once, for ${counted(order.required_boosters, 'booster')}. If that is wrong, change Boosters Needed first.`
    : ''
  // While it can be changed, a team is shown with the panel that changes it.
  const hasOpenTeam = isMultiBoosterOrder(order) && !!order.booster_id && ['confirmed', 'in_progress'].includes(order.status)
  const hasBoosters = isMultiBoosterOrder(order) || !!order.booster_id || !!order.order_boosters?.some(isCurrentBooster)
  // A team starts when its leader says so, and any other order with whoever does it: the API refuses these.
  const needsBooster = !order.seat && !isMultiBoosterOrder(order) && !order.booster_id && ['confirmed', 'rolling'].includes(order.status)
  // A seat starts and ends with its run, and one that is reserved does not go back
  const refusedTargets = order.seat ? ['pending', 'rolling', 'in_progress', 'completed'] : needsBooster ? ['in_progress'] : !isMultiBoosterOrder(order) ? []
    : order.status === 'in_progress' ? ['rolling'] : ['rolling', 'in_progress', 'completed']
  // Without its gold, that it is paid is for another admin to say
  const cannotConfirm = isOwn && order.status === 'pending' && order.gold_paid < order.total_gold
  // And that it ends once it has begun, or after the limit of a seat. The API refuses one that was taken back since then too
  const cannotCancel = isOwn && (['in_progress', 'completed'].includes(order.status)
    || !!order.seat && order.status !== 'pending' && utcDate(order.seat.cancel_until) <= new Date())
  const isBeingDone = order.status === 'in_progress' && !order.seat
  const canEnd = !['cancelled', 'completed'].includes(order.status) && !(order.seat && order.status === 'in_progress')
  const canCancel = canEnd && !cannotCancel

  return (
    <>
      <SEO title={order.order_number} description="An order, for the admins." keywords="order" noIndex />
      <div className="space-y-6">
        {/* Back button */}
        <button
          onClick={backToOrders}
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
              {soldAs(order)} &bull; {order.character_name}-{order.character_realm}
            </p>
          </div>

          <OrderActionButtons
            order={order}
            hasPaymentSubmission={hasPaymentSubmission && !isOwn}
            isWaitingWithBalance={isWaitingWithBalance}
            canRecordManualPayment={canRecordManualPayment}
            canChangeTeam={canSetTeam}
            canAssign={canAssign}
            canReassign={canReassign}
            isBeingDone={isBeingDone}
            canCancel={canCancel}
            completeOrderIsPending={mutations.completeOrderMutation.isPending}
            onConfirmPayment={() => setConfirmPaymentTarget(order)}
            openForm={openForm}
            onForm={toggleForm}
            advanceIsPending={mutations.advanceStageMutation.isPending}
            onEndRoll={import.meta.env.VITE_LOCAL_DEMO === 'true' && order.status === 'rolling' && isMultiBoosterOrder(order)
              ? () => mutations.endRollMutation.mutate(order.id) : undefined}
            endRollIsPending={mutations.endRollMutation.isPending}
            onAdvance={(step) => mutations.advanceStageMutation.mutate({ orderId: order.id, step })}
            onComplete={() => setCompleteTarget(order)}
            onCancel={() => setCancelTarget(order)}
          />
        </div>
        {canEnd && cannotCancel && <p className="text-sm text-gray-400">{ANOTHER_ADMIN_CANCELS}</p>}

        {/* The form of a button, under the buttons */}
        {openForm && (
          <div ref={formRef} id="order-form" className="scroll-my-4">
            {openForm === 'reassign' && canReassign && (
              <ReassignBoosterForm
                order={order}
                boosters={boosters}
                reassignBoosterId={reassignBoosterId}
                setReassignBoosterId={setReassignBoosterId}
                reassignReason={reassignReason}
                setReassignReason={setReassignReason}
                reassignBoosterMutation={mutations.reassignBoosterMutation}
                onClose={closeForm}
              />
            )}
            {openForm === 'team' && canSetTeam && (
              <BoostersNeededForm
                order={order}
                isPending={mutations.changeTeamMutation.isPending}
                onSave={(team) => mutations.changeTeamMutation.mutate({ orderId: order.id, team })}
                onClose={closeForm}
              />
            )}
            {openForm === 'assign' && (
              <AssignBoosterForm
                order={order}
                recommendationsData={recommendationsData}
                recommendationsLoading={recommendationsLoading}
                assignBoosterMutation={mutations.assignBoosterMutation}
                onClose={closeForm}
              />
            )}
            {openForm === 'partial' && order.status === 'in_progress' && (
              <PartialCompletionReview
                order={order}
                partialDecision={partialDecision}
                setPartialDecision={setPartialDecision}
                partialReason={partialReason}
                setPartialReason={setPartialReason}
                partialCompletionMutation={mutations.partialCompletionMutation}
                onClose={closeForm}
              />
            )}
            {openForm === 'payment' && order.hand_over && (
              <HandOverForm order={order} onDone={() => formIsDone('payment')} onCancel={closeForm} />
            )}
            {openForm === 'payment' && !order.hand_over && (
              <div className="card p-5">
                <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-4">Record Payment</h2>
                <form
                  key={`${order.gold_paid} of ${order.total_gold}`}  // another admin changed it meanwhile: they look at it again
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
                      arrived_before: order.gold_paid,
                      ...cameWith(goldCode),
                      ...(seatGone(order) ? { give_back: true } : {}),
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
                  {/* An order that ends with its gold given back keeps its price */}
                  {!seatGone(order) && <div>
                    <label className="block text-xs text-gray-400 mb-1">Total Gold for Order</label>
                    <input type="number" name="total_gold" defaultValue={order.total_gold} className="input w-full" />
                    <p className="text-xs text-gray-500 mt-1">Change if final price differs (affects booster cut)</p>
                  </div>}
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
                  <div className="sm:col-span-2 space-y-3">
                    <NoSeatLeft order={order} />
                    <GoldCode order={order} value={goldCode} onChange={setGoldCode} />
                  </div>
                  {teamWithPayment && (
                    <div className="sm:col-span-2">
                      <TeamFields value={teamWithPayment} onChange={setPaymentTeam} />
                    </div>
                  )}
                  <div className="sm:col-span-2 flex gap-2">
                    <button
                      type="button"
                      onClick={closeForm}
                      className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={mutations.recordPaymentMutation.isPending || !saysCode(goldCode) || (!!teamWithPayment && !!teamProblem(teamWithPayment))}
                      className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
                    >
                      {mutations.recordPaymentMutation.isPending ? 'Saving...' : seatGone(order) ? 'Give the Gold Back' : 'Record Payment'}
                    </button>
                  </div>
                </form>
              </div>
            )}
            {openForm === 'reject' && (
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
                      onClick={closeForm}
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
            {openForm === 'override' && (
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
                        .filter((s) => s !== order.status && !refusedTargets.includes(s) && !(cannotConfirm && s === 'confirmed') && !(cannotCancel && s === 'cancelled'))
                        .map((s) => (
                          <option key={s} value={s}>
                            {orderStatus(s).label}
                          </option>
                        ))}
                    </select>
                    {needsBooster && (
                      <p className="text-xs text-gray-400 mt-1">Nobody has this order yet: assign a booster to start it.</p>
                    )}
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
                    {overrideStatus === 'cancelled' && (
                      <p className="text-xs text-gray-400 mt-1">The customer and the boosters of the order read this reason.</p>
                    )}
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={closeForm}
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
          </div>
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
                <DetailRow label="Customer" value={order.customer_discord_username || 'Unknown'} />
                <DetailRow label="Verification Code" value={order.verification_code} mono gold />
                <DetailRow label="Service" value={soldAs(order)} />
                {order.seat ? (
                  <>
                    <DetailRow label="Seat" value={seatText(order.seat)} />
                    <DetailRow label="Run starts" value={formatLocalTime(order.seat.start_at)} />
                    {order.seat.run_status === 'scheduled' && <DetailRow label="Cancel for the gold until" value={formatLocalTime(order.seat.cancel_until)} />}
                    {!!order.seat.returned && <DetailRow label="Went back" value={`${formatGold(order.seat.returned)}. ${order.seat.return_why}`} />}
                    <Link to={ROUTES.adminRaidRun(order.seat.run_number)} className="block text-sm text-wow-gold hover:underline">See {order.seat.run_name}</Link>
                  </>
                ) : (
                  <DetailRow label="Boosters needed" value={order.required_boosters > 1 && order.role_template_override
                    ? `${order.required_boosters} (${rolesText(order.role_template_override)})`
                    : String(order.required_boosters || 1)} />
                )}
                {!order.seat && !hasBoosters && <DetailRow label="Booster" value="Unassigned" />}
                <DetailRow label="Character" value={`${order.character_name}-${order.character_realm}`} />
                <DetailRow label="Faction" value={order.faction.toUpperCase()} />
                <DetailRow label="Region" value={order.region.toUpperCase()} />
                <DetailRow label="Created" value={formatLocalTime(order.created_at)} />
                {order.scheduled_for && (
                  <DetailRow label="Requested time" value={formatLocalTime(order.scheduled_for)} />
                )}
                {order.payment_submitted_at && (
                  <DetailRow label="Payment Submitted">
                    <span className="text-sm text-blue-400 font-medium">
                      <time dateTime={order.payment_submitted_at + 'Z'}>{formatLocalTime(order.payment_submitted_at)}</time>
                    </span>
                  </DetailRow>
                )}
                {order.payment_rejection_reason && (
                  <DetailRow label="Previous Rejection">
                    <span className="text-sm text-red-400">{order.payment_rejection_reason}</span>
                  </DetailRow>
                )}
                {order.notes && <DetailRow label="Notes" value={order.notes} />}
              </div>
            </div>

            <div className="card p-5">
              <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-4">Financials</h2>
              <div className="space-y-3">
                <DetailRow label="Total Price" value={orderPrice(order)} gold={!order.needs_price} className={order.needs_price ? 'text-purple-400' : undefined} />
                <DetailRow label={order.refund ? 'Net Gold Paid' : 'Gold Paid'} value={goldPaid(order)} green />
                {who && <DetailRow label={who.until ? 'Collected until' : 'Collected by'}
                  value={who.until ? `${formatLocalTime(who.until)} by ${who.name}` : who.name} />}
                {gold && collected && gold.state !== 'arrived' && gold.state !== 'closed' && (
                  <DetailRow label="Left to hand over" value={formatGold(gold.left)} className={gold.is_late ? 'text-red-400' : 'text-yellow-400'} />
                )}
                {gold?.state === 'handed_over' && <p className="text-sm text-blue-400">{names.advertiser} says that they handed it over.</p>}
                {gold && gold.kept > 0 && <DetailRow label="Kept by its advertiser" value={formatGold(gold.kept)} />}
                {isOwn && hasGoldToWrite(order) && !isPaidWithBalance(order) && <p className="text-sm text-gray-400">{ANOTHER_ADMIN_WRITES}</p>}
                {gold && !managesPayments && !isOwn && (collected ? gold.state !== 'arrived' : gold.can_say_paid) && (
                  <p className="text-xs text-gray-400">An admin of the payments writes down this gold. {whoGives('MANAGE_PAYMENTS')}</p>
                )}
                {order.status !== 'cancelled' && !(collected && gold && gold.state !== 'arrived') && <DetailRow label="Remaining" value={`${formatGold(Math.max(0, order.total_gold - order.gold_paid))}`} className={order.total_gold - order.gold_paid > 0 ? 'text-yellow-400' : 'text-green-400'} />}
                <OrderRefund key={order.id} order={order} admin={writesGold} />
                {writesGold && <LateGold key={`late-${order.id}`} order={order} />}
                <DisputeRefund key={`dispute-${order.id}`} order={order} canWrite={writesGold} isOwn={isOwn} />
                {order.status === 'pending' && !order.needs_price && order.total_gold > order.gold_paid && (
                  <DetailRow label="Gold goes to">
                    {order.pay_to ? (
                      <span className="text-sm text-white text-right break-words min-w-0">
                        {receiverName(order.pay_to)}
                        {collected && gold?.to && receiverName(gold.to) !== receiverName(order.pay_to) && <>, and then to {receiverName(gold.to)}</>}
                      </span>
                    ) : order.payment_submitted_at ? ( // a new character is not for them: they paid somewhere already
                      <span className="text-sm text-yellow-400">The customer was not shown any</span>
                    ) : !managesPayments ? (
                      <span className="text-sm text-yellow-400">None for {regionAndFaction(order)}</span>
                    ) : (
                      <Link to={ROUTES.adminPaymentsReceivers} className="text-sm text-yellow-400 hover:underline">
                        None for {regionAndFaction(order)}: add one
                      </Link>
                    )}
                  </DetailRow>
                )}
                {(canBePaid || canUndo) && (
                  <div className="flex flex-wrap gap-2">
                    {canBePaid && (
                      <button type="button" onClick={() => setDeciding({ what: 'paid', ...names })} className="text-sm bg-wow-accent hover:bg-gray-600 px-3 py-1.5 rounded font-medium transition-colors">
                        It Was Paid to {names.advertiser}
                      </button>
                    )}
                    {canUndo && (
                      <button type="button" onClick={() => setDeciding({ what: 'undo', ...names })} className="text-sm border border-orange-500 text-orange-400 hover:bg-orange-500/20 px-3 py-1.5 rounded font-medium transition-colors">
                        This Was a Mistake
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Right column: who does it, with their gold */}
          <div className="space-y-6">
            {/* The admins build a team with the panel of its leader, and change it once it plays */}
            {hasOpenTeam ? (
              <div className="card p-5"><TeamPanel order={order} showGold /></div>
            ) : hasBoosters && (
              <div className="card p-5"><OrderBoosters order={order} /></div>
            )}
          </div>
        </div>

        <ScreenshotGallery orderId={order.id} />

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
                  <time dateTime={order.payment_submitted_at + 'Z'}>{formatLocalTime(order.payment_submitted_at!)}</time>
                </p>
              </div>
            </div>
          </div>
        )}

      </div>

      {/* Confirm Payment Confirmation */}
      <ConfirmPaymentDialog
        order={confirmPaymentTarget && order}
        team={teamToCheck}
        isPending={mutations.confirmPaymentMutation.isPending}
        onConfirm={mutations.confirmPaymentMutation.mutate}
        onClose={() => setConfirmPaymentTarget(null)}
      />

      <HandOverDecision deciding={deciding} onClose={() => setDeciding(null)} />

      <CancelOrderDialog
        order={cancelTarget}
        isPending={mutations.cancelOrderMutation.isPending}
        onConfirm={mutations.cancelOrderMutation.mutate}
        onClose={() => setCancelTarget(null)}
      />

      <CompleteOrderDialog
        order={completeTarget}
        isPending={mutations.completeOrderMutation.isPending}
        onConfirm={mutations.completeOrderMutation.mutate}
        onClose={() => setCompleteTarget(null)}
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
    </>
  )
}
