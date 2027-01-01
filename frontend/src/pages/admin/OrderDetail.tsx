import { orderStatus, soldAs } from '../../utils/status'
import StatusBadge, { RefundBadge, TeamStatusBadge } from '../../components/ui/StatusBadge'
import { counted, formatGold, goldPaid, hasGoldToPay, isPaidWithBalance, orderPrice, receiverName, regionAndFaction, utcDate } from '../../utils/format'
import { ROUTES } from '../../constants/routes'
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { canChangeTeam, canReassignBooster, isCurrentBooster } from '../../utils/orderBoosters'
import { seatText } from '../../utils/raids'
import { cancellationMessage } from '../../utils/admin'
import { pageName } from '../../utils/panels'
import { rolesText } from '../../utils/team'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { hasPermission, hasRole } from '../../services/api/auth'
import { ordersApi, adminApi, operationsApi, Order, OrderTransitionHistory } from '../../services/api'
import OrderBoosters from '../../components/admin/OrderBoosters'
import TeamPanel from '../booster/shared/TeamPanel'
import OrderProgressTracker from '../../components/OrderProgressTracker'
import CurrentStage from '../../components/admin/CurrentStage'
import ToCheck from '../../components/admin/ToCheck'
import OrderRefund from '../../components/OrderRefund'
import ScreenshotGallery from '../../components/ScreenshotGallery'
import { StillToChoose } from '../../components/Choice'
import BlockTitle from '../../components/ui/BlockTitle'
import Field from '../../components/ui/Field'
import { FailedQuery } from '../../components/ui/QueryError'
import { ConfirmAction, DetailRow, useToast } from '../../components/admin/shared'
import CancelOrderDialog from '../../components/admin/CancelOrderDialog'
import CompleteOrderDialog from '../../components/admin/CompleteOrderDialog'
import HandOverDecision, { type Deciding } from '../../components/admin/HandOverDecision'
import HandOverForm from '../../components/admin/HandOverForm'
import { PAYMENT_CODE } from '../../components/admin/GoldCode'
import ConfirmPaymentDialog from '../../components/admin/ConfirmPaymentDialog'
import DisputeRefund from '../../components/admin/DisputeRefund'
import LateGold from '../../components/admin/LateGold'
import { formatLocalTime } from '../../utils/orderTime'
import { isCollected, isWhole } from '../../utils/handOver'
import { ANOTHER_ADMIN_CANCELS, hasGoldToWrite, isTheirOwn, whoGives } from '../../utils/permissions'
import { useOrderDetailMutations } from './useOrderDetailMutations'
import OrderActionButtons, { type OrderForm } from './OrderActionButtons'
import { SEO } from '../../components/SEO'
import AssignBoosterForm from './AssignBoosterForm'
import BoostersNeededForm from './BoostersNeededForm'
import OpenDisputeForm from './OpenDisputeForm'
import ReassignBoosterForm from './ReassignBoosterForm'
import RecordPaymentForm from './RecordPaymentForm'
import PartialCompletionReview from './PartialCompletionReview'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Not a seat of a raid run: whoever boosts in it is on the page of the run. */
function isMultiBoosterOrder(order: Order): boolean {
  return !order.seat && (order.required_boosters ?? 1) > 1
}

/** What an admin who changes the status by hand reads before they do it. */
function whatItDoes(order: Order, to: string): string {
  if (to === 'cancelled') return `${cancellationMessage(order)} It is done without the usual checks.`
  const does = { completed: 'Whoever boosted it is owed their gold from now, and the customer is told.', pending: 'It waits for its payment again, and the customer is told.' }[to]
  return [`${order.order_number} goes from ${orderStatus(order.status).label} to ${orderStatus(to).label}, without the usual checks.`, does].filter(Boolean).join(' ')
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export default function OrderDetail() {
  const { id } = useParams<{ id: string }>()
  const location = useLocation()
  const { user, isAuthenticated } = useAuth()
  const { addToast } = useToast()

  // To the list as it was, with its filters and where it was, for whoever comes from it
  const back = (
    <Link to={`${ROUTES.adminOrders}${location.state?.list ?? ''}`} state={{ isBack: true }} className="text-sm text-gray-400 hover:text-wow-gold min-h-[44px] inline-flex items-center">
      ← {pageName(ROUTES.adminOrders)}
    </Link>
  )

  // UI state
  const [cancelTarget, setCancelTarget] = useState<Order | null>(null)
  const [completeTarget, setCompleteTarget] = useState<Order | null>(null)
  const [openForm, setOpenForm] = useState<OrderForm | null>(null)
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

  const recommendations = useQuery({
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
  }, [openForm, recommendations.isLoading])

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
        {back}
        {isMissing ? (
          <div className="card p-8 text-center">
            <p className="text-gray-400 text-lg">Order not found</p>
            <p className="text-gray-400 text-sm mt-1">The order may have been deleted or the ID is invalid.</p>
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
  const isOwn = isTheirOwn(user, order), another = order.another_writes ?? null
  const writesGold = managesPayments && !another
  // Also of a payment that its customer marked as sent: what arrived can be only a part of it
  const canRecordManualPayment = writesGold && order.status === 'pending' && !isWaitingWithBalance
  const canUndo = writesGold && !!gold && order.gold_paid > 0 && !order.refund?.sent_at && ['pending', 'confirmed', 'rolling', 'cancelled'].includes(order.status)
  // Somebody paid the advertiser, and an admin collects it since
  const canBePaid = writesGold && !!gold && !order.gold_paid && !order.refund?.sent_at && ['to_collect', 'moved', 'closed'].includes(gold.state) && ['pending', 'cancelled'].includes(order.status)
  const canAssign = !order.seat && !(order.required_boosters > 1) && !order.booster_id && order.status !== 'cancelled' && order.status !== 'completed'
  const canReassign = canReassignBooster(order)
  const canSetTeam = canChangeTeam(order)
  // The customer can say that they paid before anybody has looked at the team, and only a service says what it needs
  const teamToCheck = canSetTeam && !order.service_id
    ? ` Its roll opens at once, for ${counted(order.required_boosters, 'booster')}. If that is wrong, press Change Boosters Needed first.`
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
  const cannotConfirm = !!another && order.status === 'pending' && order.gold_paid < order.total_gold
  // And that it ends once it has begun, or after the limit of a seat. The API refuses one that was taken back since then too
  const cannotCancel = isOwn && (['in_progress', 'completed'].includes(order.status)
    || !!order.seat && order.status !== 'pending' && utcDate(order.seat.cancel_until) <= new Date())
  // A part of a seat goes back once its run is closed
  const isToGiveBack = !!order.refund && order.refund.status !== 'refunded'
  const isBeingDone = order.status === 'in_progress' && !order.seat
  const canEnd = !['cancelled', 'completed'].includes(order.status) && !(order.seat && order.status === 'in_progress')
  const canCancel = canEnd && !cannotCancel
  const canDispute = !order.open_dispute_id && !['pending', 'cancelled'].includes(order.status)

  return (
    <>
      <SEO title={order.order_number} description="An order, for the admins." keywords="order" noIndex />
      <div className="space-y-6">
        {/* Where it is, and what it is */}
        <div className="space-y-4">
          <div>
            {back}
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
              <h1 className="text-xl sm:text-2xl font-bold">{order.order_number}</h1>
              <StatusBadge status={order.status} size="md" />
              <CurrentStage order={order} />
              <TeamStatusBadge order={order} />
              <ToCheck order={order} />
              <RefundBadge order={order} />
            </div>
            <p className="text-gray-400 text-sm mt-1 break-words">
              {soldAs(order)} · {order.character_name}-{order.character_realm}
            </p>
          </div>

          <OrderActionButtons
            order={order}
            hasPaymentSubmission={hasPaymentSubmission && !another}
            isWaitingWithBalance={isWaitingWithBalance}
            canRecordManualPayment={canRecordManualPayment}
            canChangeTeam={canSetTeam}
            canAssign={canAssign}
            canReassign={canReassign}
            isBeingDone={isBeingDone}
            canCancel={canCancel}
            canDispute={canDispute}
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
                recommendations={recommendations}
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
            {openForm === 'dispute' && canDispute && <OpenDisputeForm key={order.id} order={order} onDone={() => formIsDone('dispute')} onClose={closeForm} />}
            {openForm === 'payment' && order.hand_over && (
              <div className="card p-4 sm:p-6">
                <BlockTitle>Record Payment</BlockTitle>
                <HandOverForm order={order} onDone={() => formIsDone('payment')} onCancel={closeForm} />
              </div>
            )}
            {openForm === 'payment' && !order.hand_over && (
              <RecordPaymentForm
                order={order}
                isPending={mutations.recordPaymentMutation.isPending}
                onSave={mutations.recordPaymentMutation.mutate}
                onClose={closeForm}
              />
            )}
            {openForm === 'reject' && (
              <div className="card p-4 sm:p-6">
                <BlockTitle>Reject Payment</BlockTitle>
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    if (rejectReason.trim()) {
                      mutations.rejectPaymentMutation.mutate({ orderId: order.id, reason: rejectReason.trim() })
                    }
                  }}
                  className="space-y-4"
                >
                  <Field label="Reason" required hint="The customer reads it.">
                    {(control) => (
                      <textarea {...control} value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} maxLength={500} rows={3} className="input w-full" required />
                    )}
                  </Field>
                  <StillToChoose names={[!rejectReason.trim() && 'Reason']} />
                  <div className="flex gap-2">
                    <button type="button" onClick={closeForm} className="btn-secondary text-sm">Cancel</button>
                    <button type="submit" disabled={mutations.rejectPaymentMutation.isPending || !rejectReason.trim()} className="btn-danger text-sm">
                      {mutations.rejectPaymentMutation.isPending ? 'Rejecting...' : 'Reject Payment'}
                    </button>
                  </div>
                </form>
              </div>
            )}
            {openForm === 'override' && (
              <div className="card p-4 sm:p-6">
                <BlockTitle>Change Status</BlockTitle>
                <p className="text-sm text-gray-300 mb-4">It changes the status without the usual checks. The reason goes to the Audit Log.</p>
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    if (overrideStatus && overrideReason.trim()) {
                      setOverrideConfirmPending(true)
                    }
                  }}
                  className="space-y-4"
                >
                  <Field label="New Status" required hint={needsBooster && 'Nobody has this order yet: assign a booster to start it.'}>
                    {(control) => (
                      <select {...control} value={overrideStatus} onChange={(e) => setOverrideStatus(e.target.value)} className="select w-full" required>
                        <option value="">Choose the new status</option>
                        {['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled']
                          .filter((s) => s !== order.status && !refusedTargets.includes(s) && !(cannotConfirm && s === 'confirmed') && !(cannotCancel && s === 'cancelled'))
                          .map((s) => (
                            <option key={s} value={s}>
                              {orderStatus(s).label}
                            </option>
                          ))}
                      </select>
                    )}
                  </Field>
                  <Field label="Reason" required hint={overrideStatus === 'cancelled' && 'The customer and the boosters of the order read it.'}>
                    {(control) => (
                      <textarea {...control} value={overrideReason} onChange={(e) => setOverrideReason(e.target.value)} maxLength={500} rows={3} className="input w-full" required />
                    )}
                  </Field>
                  <StillToChoose names={[!overrideStatus && 'New Status', !overrideReason.trim() && 'Reason']} />
                  <div className="flex gap-2">
                    <button type="button" onClick={closeForm} className="btn-secondary text-sm">Cancel</button>
                    <button type="submit" disabled={!overrideStatus || !overrideReason.trim()} className="btn-primary text-sm">Change Status</button>
                  </div>
                </form>
              </div>
            )}
          </div>
        )}

        {/* Each card is as tall as what it says, and without a booster there are two columns */}
        <div className={`grid grid-cols-1 gap-6 items-start ${hasBoosters ? 'lg:grid-cols-3' : 'lg:grid-cols-2'}`}>
          {/* Left column: Progress Tracker */}
          <div className="card p-4 sm:p-6">
            <BlockTitle>Progress</BlockTitle>
            <OrderProgressTracker order={order} history={transitionHistory} audience="staff" />
          </div>

          {/* Center column: Details + Financials */}
          <div className="space-y-6">
            <div className="card p-4 sm:p-6">
              <BlockTitle>Order Details</BlockTitle>
              <div className="space-y-3">
                <DetailRow label="Customer" value={order.customer_discord_username || 'Unknown'} />
                <DetailRow label={PAYMENT_CODE} value={order.verification_code} mono gold />
                <DetailRow label="Service" value={soldAs(order)} />
                {order.seat ? (
                  <>
                    <DetailRow label="Seat" value={seatText(order.seat)} />
                    <DetailRow label="Run Starts" value={formatLocalTime(order.seat.start_at)} />
                    {order.seat.run_status === 'scheduled' && <DetailRow label="Cancel With a Refund Until" value={formatLocalTime(order.seat.cancel_until)} />}
                    {!!order.seat.returned && <DetailRow label="Given Back" value={`${formatGold(order.seat.returned)}. ${order.seat.return_why}`} />}
                    <Link to={ROUTES.adminRaidRun(order.seat.run_number)} className="block text-sm text-wow-gold hover:underline">See {order.seat.run_name}</Link>
                  </>
                ) : (
                  <DetailRow label="Boosters Needed" value={order.required_boosters > 1 && order.role_template_override
                    ? `${order.required_boosters} (${rolesText(order.role_template_override)})`
                    : String(order.required_boosters || 1)} />
                )}
                {!order.seat && !hasBoosters && <DetailRow label="Booster" value="Unassigned" />}
                <DetailRow label="Character" value={`${order.character_name}-${order.character_realm}`} />
                <DetailRow label="Region and Faction" value={regionAndFaction(order)} />
                <DetailRow label="Created" value={formatLocalTime(order.created_at)} />
                {order.scheduled_for && (
                  <DetailRow label="Requested Time" value={formatLocalTime(order.scheduled_for)} />
                )}
                {order.payment_submitted_at && (
                  <DetailRow label="Payment Submitted">
                    <span className="text-sm text-white text-right">
                      <time dateTime={order.payment_submitted_at + 'Z'}>{formatLocalTime(order.payment_submitted_at)}</time>
                    </span>
                  </DetailRow>
                )}
                {order.payment_rejection_reason && (
                  <DetailRow label="Previous Rejection">
                    <span className="text-sm text-red-400 text-right min-w-0 break-words">{order.payment_rejection_reason}</span>
                  </DetailRow>
                )}
                {order.notes && <DetailRow label="Notes" value={order.notes} />}
              </div>
            </div>

            <div className="card p-4 sm:p-6">
              <BlockTitle>Financials</BlockTitle>
              <div className="space-y-3">
                <DetailRow label="Total" value={orderPrice(order)} gold={!order.needs_price} className={order.needs_price ? 'text-purple-400' : undefined} />
                <DetailRow label={order.refund ? 'Net Gold Paid' : 'Gold Paid'} value={goldPaid(order)} gold />
                {who && <DetailRow label={who.until ? 'Collected Until' : 'Collected By'}
                  value={who.until ? `${formatLocalTime(who.until)} by ${who.name}` : who.name} />}
                {gold && collected && gold.state !== 'arrived' && gold.state !== 'closed' && (
                  <DetailRow label="Left to Hand Over" value={formatGold(gold.left)} className={gold.is_late ? 'text-red-400' : 'text-yellow-400'} />
                )}
                {gold?.state === 'handed_over' && <p className="text-sm text-gray-300">{names.advertiser} says that they handed it over.</p>}
                {gold && gold.kept > 0 && <DetailRow label="Kept by Its Advertiser" value={formatGold(gold.kept)} />}
                {another && (hasGoldToWrite(order) || isToGiveBack) && !isPaidWithBalance(order) && <p className="text-sm text-gray-400">{another}</p>}
                {gold && !managesPayments && !another && (collected ? gold.state !== 'arrived' : gold.can_say_paid) && (
                  <p className="text-xs text-gray-400">An admin with Manage Payments records this gold. {whoGives('MANAGE_PAYMENTS')}</p>
                )}
                {hasGoldToPay(order) && !(collected && gold && gold.state !== 'arrived') && (
                  <DetailRow label="Remaining" value={formatGold(order.total_gold - order.gold_paid)} className="text-yellow-400" />
                )}
                <OrderRefund key={order.id} order={order} admin={writesGold} />
                {writesGold && <LateGold key={`late-${order.id}`} order={order} />}
                <DisputeRefund key={`dispute-${order.id}`} order={order} canWrite={writesGold} another={another} />
                {order.status === 'pending' && !order.needs_price && order.total_gold > order.gold_paid && (
                  <DetailRow label="Gold Goes To">
                    {order.pay_to ? (
                      <span className="text-sm text-white text-right break-words min-w-0">
                        {receiverName(order.pay_to)}
                        {collected && gold?.to && receiverName(gold.to) !== receiverName(order.pay_to) && <>, and then to {receiverName(gold.to)}</>}
                      </span>
                    ) : order.payment_submitted_at ? ( // a new character is not for them: they paid somewhere already
                      <span className="text-sm text-yellow-400">The customer was not shown any</span>
                    ) : !managesPayments ? (
                      <span className="text-sm text-yellow-400 text-right min-w-0">None for {regionAndFaction(order)}</span>
                    ) : (
                      <Link to={ROUTES.adminPaymentsReceivers} className="text-sm text-yellow-400 text-right min-w-0 hover:underline">
                        None for {regionAndFaction(order)}: add one
                      </Link>
                    )}
                  </DetailRow>
                )}
                {(canBePaid || canUndo) && (
                  <div className="flex flex-wrap gap-2">
                    {canBePaid && (
                      <button type="button" onClick={() => setDeciding({ what: 'paid', ...names })} className="btn-secondary text-sm">
                        It Was Paid to {names.advertiser}
                      </button>
                    )}
                    {canUndo && (
                      <button type="button" onClick={() => setDeciding({ what: 'undo', ...names })} className="btn-danger text-sm">
                        This Was a Mistake
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Right column: who does it, with their gold. The admins build a team with the panel of its leader, and change it once it plays */}
          {hasBoosters && (
            <div className="card p-4 sm:p-6">{hasOpenTeam ? <TeamPanel order={order} showGold /> : <OrderBoosters order={order} />}</div>
          )}
        </div>

        <ScreenshotGallery orderId={order.id} />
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
        title="Change Status"
        message={whatItDoes(order, overrideStatus)}
        confirmLabel="Change Status"
        cancelLabel={overrideStatus === 'cancelled' ? 'Keep It' : 'Cancel'}
        variant="warning"
        isPending={mutations.overrideStatusMutation.isPending}
      />
    </>
  )
}
