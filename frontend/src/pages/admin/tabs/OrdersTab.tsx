import PageTitle from '../../../components/PageTitle'
import Avatar from '../../../components/Avatar'
import StatusBadge, { TeamStatusBadge } from '../../../components/ui/StatusBadge'
import { formatDateTime, formatGold, goldPaid, isPaidWithBalance, orderPrice } from '../../../utils/format'
import { orderStatus, soldAs } from '../../../utils/status'
import { useState, useEffect, useMemo, useCallback } from 'react'
import { keepPreviousData, useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link, useLocation, useNavigate } from 'react-router'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import { ROUTES } from '../../../constants/routes'
import { useAsked } from '../../../hooks/useAsked'
import { everyPage } from '../../../utils/everyPage'
import { useAuth } from '../../../context/AuthContext'
import { hasPermission, hasRole } from '../../../services/api/auth'
import { adminApi, categoryName, operationsApi, Order, OrderPayment, ordersApi, OrderTransitionHistory } from '../../../services/api'
import CurrentStage from '../../../components/admin/CurrentStage'
import OrderRefund, { RefundBadge } from '../../../components/OrderRefund'
import type { SLAActiveOrder } from '../../../services/api'
import OrderBoosters from '../../../components/admin/OrderBoosters'
import { DataTable, type Column, SlidePanel, useToast, SLABadge } from '../../../components/admin/shared'
import CancelOrderDialog from '../../../components/admin/CancelOrderDialog'
import CompleteOrderDialog from '../../../components/admin/CompleteOrderDialog'
import GoldCode, { NO_CODE, cameWith, saysCode } from '../../../components/admin/GoldCode'
import NoSeatLeft, { GAVE_IT_BACK, seatGone } from '../../../components/admin/NoSeatLeft'
import LateGold from '../../../components/admin/LateGold'
import HandOverForm from '../../../components/admin/HandOverForm'
import { isCollected } from '../../../utils/handOver'
import { ANOTHER_ADMIN_WRITES, hasGoldToWrite, leavesItsGold, whoGives } from '../../../utils/permissions'
import { formatLocalTime } from '../../../utils/orderTime'
import { canChangeTeam, canReassignBooster, isCurrentBooster, orderTeam } from '../../../utils/orderBoosters'
import { sameTeam, teamProblem, teamToSave, type Team } from '../../../utils/team'
import TeamFields from '../../../components/admin/TeamFields'
import { Maximize2, UserPlus, CheckCircle, XCircle, CreditCard, Plus } from 'lucide-react'
import CreateOrderModal from '../../../components/admin/CreateOrderModal'
import RecommendedBoosters from '../../../components/admin/RecommendedBoosters'
import { apiReason } from '../../../utils/apiError'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Not a seat of a raid run: whoever boosts in it is on the page of the run. */
function isMultiBoosterOrder(order: Order): boolean {
  return !order.seat && (order.required_boosters ?? 1) > 1
}

function getFilledBoosterCount(order: Order): number {
  if (!order.order_boosters) return 0
  return order.order_boosters.filter(b => isCurrentBooster(b) && b.status !== 'invited').length
}

// ---------------------------------------------------------------------------
// Timeline types & builder
// ---------------------------------------------------------------------------

interface TimelineStep {
  label: string
  timestamp: string | null
  active: boolean
  completed: boolean
  cancelled?: boolean
}

function buildTimeline(order: Order, history: OrderTransitionHistory[]): TimelineStep[] {
  // Only actual status transitions can date milestones. Editing an order also changes updated_at.
  const transitions = new Map(
    history.filter(event => event.transition_type === 'status').map(event => [event.to_value, event.created_at])
  )
  const steps: TimelineStep[] = [
    {
      label: 'Created',
      timestamp: order.created_at,
      active: order.status === 'pending',
      completed: true,
    },
    {
      label: 'Confirmed',
      timestamp: transitions.get('confirmed') ?? null,
      active: order.status === 'confirmed',
      completed: ['confirmed', 'rolling', 'in_progress', 'completed'].includes(order.status),
    },
    // Nobody is assigned to a seat: the boosters of its run do it
    ...(order.seat ? [] : [{
      label: 'Assigned',
      timestamp: null,
      active: order.status === 'rolling',
      completed: ['in_progress', 'completed'].includes(order.status) && !!order.booster_id,
    }]),
    {
      label: 'In Progress',
      timestamp: transitions.get('in_progress') ?? null,
      active: order.status === 'in_progress',
      completed: order.status === 'completed',
    },
  ]

  if (order.status === 'cancelled') {
    steps.push({
      label: 'Cancelled',
      timestamp: transitions.get('cancelled') ?? null,
      active: true,
      completed: false,
      cancelled: true,
    })
  } else {
    steps.push({
      label: 'Completed',
      timestamp: order.completed_at ?? transitions.get('completed') ?? null,
      active: false,
      completed: order.status === 'completed',
    })
  }

  return steps
}

// ---------------------------------------------------------------------------
// Detail row helper (consistent with other refactored tabs)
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

export default function OrdersTab() {
  const { user, isAuthenticated } = useAuth()
  const managesPayments = hasPermission(user, 'MANAGE_PAYMENTS')
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const { addToast } = useToast()
  const { asked, filters, forApi, ask } = useAsked('status', 'sla')
  const list = useLocation().search
  /** The page of an order goes back to the list as it was. */
  const openPage = (id: string, state: object = {}) => navigate(ROUTES.adminOrderDetail(id), { state: { ...state, list } })

  // Panel & UI state
  const [panelOrder, setPanelOrder] = useState<Order | null>(null)
  const [cancelTarget, setCancelTarget] = useState<Order | null>(null)
  const [completeTarget, setCompleteTarget] = useState<Order | null>(null)
  const [showPaymentForm, setShowPaymentForm] = useState(false)
  const [paymentTeam, setPaymentTeam] = useState<Team | null>(null)
  const [goldCode, setGoldCode] = useState(NO_CODE)
  const [showAssignForm, setShowAssignForm] = useState(false)
  const [showCreateModal, setShowCreateModal] = useState(false)

  // -------------------------------------------------------------------------
  // Queries
  // -------------------------------------------------------------------------

  const wanted = { ...forApi, status: filters.status || undefined, sla: filters.sla || undefined }
  const ordersQuery = useQuery({
    queryKey: ['admin-orders', wanted],
    queryFn: () => ordersApi.list(wanted),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    // Nobody says that an order got late: only the time does it
    refetchInterval: panelOrder?.refund?.status === 'awaiting_confirmation' ? 5000 : filters.sla ? 60_000 : false,
    placeholderData: keepPreviousData,
  })
  const { data: ordersData, isLoading: ordersLoading } = ordersQuery

  const { data: boosters = [] } = useQuery({
    queryKey: ['admin-boosters'],
    queryFn: () => adminApi.listBoosters(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })

  const { data: recommendationsData, isLoading: recommendationsLoading } = useQuery({
    queryKey: ['booster-recommendations', panelOrder?.id],
    queryFn: () => operationsApi.getBoosterRecommendations(panelOrder!.id),
    enabled: !!panelOrder && showAssignForm,
  })

  const { data: slaOrders } = useQuery({
    queryKey: ['sla-active', 'every'],
    queryFn: () => operationsApi.getEverySLA(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    refetchInterval: 60_000,
  })

  const orders: Order[] = ordersData?.data?.orders || []
  const boosterMap = useMemo(() => new Map(boosters.map(b => [b.id, b])), [boosters])
  /** Who did an order says it by itself: the list of the boosters does not have who was deleted or is not one any more. */
  const boosterOf = useCallback((order: Order) => {
    const listed = boosterMap.get(order.booster_id ?? '')
    return {
      name: order.booster_discord_username ?? listed?.discord_username ?? (order.booster_id ? 'Unknown' : 'Unassigned'),
      avatar: order.booster_discord_avatar ?? listed?.discord_avatar,
    }
  }, [boosterMap])
  const slaMap = useMemo(() => {
    const m = new Map<string, SLAActiveOrder>()
    for (const o of slaOrders ?? []) m.set(o.order_id, o)
    return m
  }, [slaOrders])

  // -------------------------------------------------------------------------
  // Sync panel order from fresh data after mutations
  // -------------------------------------------------------------------------

  const panelOrderId = panelOrder?.id ?? null
  const { data: historyData } = useQuery({
    queryKey: ['order-history', panelOrderId],
    queryFn: () => ordersApi.getHistory(panelOrderId!),
    enabled: !!panelOrderId,
  })
  const inList = orders.find((o) => o.id === panelOrderId)
  // What was done in the panel, or a new order, can take it out of the page of the list: it still has to say how the order is
  const { data: aloneData } = useQuery({
    queryKey: ['order', panelOrderId],
    queryFn: () => ordersApi.get(panelOrderId!),
    enabled: !!panelOrderId && !ordersLoading && !inList,
    refetchInterval: panelOrder?.refund?.status === 'awaiting_confirmation' ? 5000 : false,
  })
  const fresh: Order | undefined = inList ?? (aloneData?.data?.id === panelOrderId ? aloneData?.data : undefined)
  useEffect(() => {
    if (fresh) setPanelOrder((open) => (open?.id === fresh.id ? fresh : open))
  }, [fresh])

  // -------------------------------------------------------------------------
  // Cross-page invalidation helper
  // -------------------------------------------------------------------------

  function invalidateAll() {
    queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
    queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
    queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    queryClient.invalidateQueries({ queryKey: QUERY_KEYS.owed })
    queryClient.invalidateQueries({ queryKey: ['order', panelOrderId] })
  }

  // -------------------------------------------------------------------------
  // Mutations
  // -------------------------------------------------------------------------

  const completeOrderMutation = useMutation({
    mutationFn: (id: string) => ordersApi.complete(id),
    onSuccess: () => {
      invalidateAll()
      addToast({ type: 'success', title: 'Order completed' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Complete failed', message: apiReason(error, error.message) })
    },
    onSettled: () => setCompleteTarget(null),
  })

  const recordPaymentMutation = useMutation({
    mutationFn: (data: OrderPayment) => adminApi.recordPayment(data),
    onSuccess: (_answer, { give_back }) => {
      invalidateAll()
      setShowPaymentForm(false)
      addToast(give_back ? GAVE_IT_BACK : { type: 'success', title: 'Payment recorded' })
    },
    onError: (error: any) => {
      invalidateAll()  // the team goes first and can be saved already
      addToast({ type: 'error', title: 'Payment failed', message: apiReason(error, error.message) })
    },
  })

  const confirmPaymentMutation = useMutation({
    mutationFn: (orderId: string) => adminApi.confirmPayment(orderId),
    onSuccess: () => {
      invalidateAll()
      addToast({ type: 'success', title: 'Payment confirmed' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Confirm payment failed', message: apiReason(error, error.message) })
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
      addToast({ type: 'error', title: 'Assign failed', message: apiReason(error, error.message) })
    },
  })

  const cancelOrderMutation = useMutation({
    mutationFn: ({ orderId, reason }: { orderId: string; reason?: string }) =>
      ordersApi.update(orderId, { status: 'cancelled', reason }),
    onSuccess: () => {
      invalidateAll()
      setCancelTarget(null)
      addToast({ type: 'success', title: 'Order cancelled' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Cancel failed', message: apiReason(error, error.message) })
    },
  })

  // -------------------------------------------------------------------------
  // DataTable columns
  // -------------------------------------------------------------------------

  const columns: Column<Order>[] = useMemo(
    () => [
      {
        key: 'order_number',
        header: 'ID',
        sortable: true,
        render: (row) => <span className="font-mono text-sm">{row.order_number}</span>,
        csvValue: (row) => row.order_number,
      },
      {
        key: 'service_name',
        header: 'Service',
        sortable: true,
        render: (row) => (
          <span className="text-sm">{soldAs(row)}</span>
        ),
        csvValue: (row) => soldAs(row),
      },
      {
        key: 'customer_discord_username',
        header: 'Customer',
        sortable: true,
        render: (row) => (
          <div className="flex items-center space-x-2">
            <Avatar src={row.customer_discord_avatar} name={row.customer_discord_username} className="w-6 h-6 text-xs" />
            <span className="text-sm">{row.customer_discord_username || 'Unknown'}</span>
          </div>
        ),
        csvValue: (row) => row.customer_discord_username ?? '',
      },
      {
        key: 'status',
        header: 'Status',
        sortable: true,
        render: (row) => (
          <div className="flex flex-col gap-1">
            <StatusBadge status={row.status} />
            {row.refund && <RefundBadge refund={row.refund} />}
            {(row.hand_over?.state === 'handed_over' || (row.status === 'pending' && row.payment_submitted_at && !isCollected(row))) && (
              <span className="px-2 py-0.5 rounded text-xs font-medium bg-green-500/20 text-green-400 whitespace-nowrap">
                {row.hand_over?.state === 'handed_over' ? 'Hand-over to check' : 'Payment to check'}
              </span>
            )}
            <TeamStatusBadge order={row} />
          </div>
        ),
        csvValue: (row) => row.status,
      },
      {
        key: 'sla',
        header: 'SLA',
        sortable: false,
        render: (row) => {
          const sla = slaMap.get(row.id)
          if (!sla) return null
          const worstBreach = sla.breaches.find(b => b.status === sla.sla_status) ?? sla.breaches[0]
          return <SLABadge status={sla.sla_status} percentage={worstBreach?.percentage} />
        },
        csvValue: (row) => slaMap.get(row.id)?.sla_status ?? '',
      },
      {
        key: 'booster_id',
        header: 'Booster',
        sortable: false,
        render: (row) => {
          if (row.seat) return <span className="text-gray-400 text-sm">Its run: {row.seat.run_name}</span>
          if (isMultiBoosterOrder(row)) {
            const filled = getFilledBoosterCount(row)
            return (
              <span className="px-2 py-0.5 rounded text-xs bg-purple-500/20 text-purple-400 font-medium">
                {filled}/{row.required_boosters} boosters
              </span>
            )
          }
          if (row.booster_id) {
            const { name, avatar } = boosterOf(row)
            return (
              <div className="flex items-center space-x-2">
                <Avatar src={avatar} name={name} className="w-5 h-5 text-[10px]" />
                <span className="text-blue-400 text-sm">{name}</span>
              </div>
            )
          }
          return <span className="text-gray-500 text-sm">Unassigned</span>
        },
        csvValue: (row) => {
          if (row.seat) return row.seat.run_name
          if (isMultiBoosterOrder(row)) return `${getFilledBoosterCount(row)}/${row.required_boosters}`
          return boosterOf(row).name
        },
      },
      {
        key: 'total_gold',
        header: 'Gold',
        onlyOnCard: true,
        render: (row) => <span className="font-medium text-wow-gold">{orderPrice(row)}</span>,
      },
      {
        key: 'created_at',
        header: 'Date',
        sortable: true,
        render: (row) => <span className="text-sm text-gray-400">{formatDateTime(row.created_at)}</span>,
        csvValue: (row) => row.created_at,
      },
    ],
    [boosterOf, slaMap],
  )

  // -------------------------------------------------------------------------
  // Panel footer (admin actions)
  // -------------------------------------------------------------------------

  const closeRoll = useMutation({
    mutationFn: (id: string) => ordersApi.endRoll(id),
    onSuccess: ({ data }) => addToast({ type: 'success', title: data.winner_username
      ? 'Team leader: ' + data.winner_username : 'No rolls yet. The local bot will reopen the roll.' }),
    onError: () => addToast({ type: 'error', title: 'Roll could not be closed. Refresh the order.' }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['admin-orders'] }),
  })

  const isOwn = !!panelOrder && leavesItsGold(user, panelOrder)
  const writesGold = managesPayments && !isOwn

  function panelFooter(order: Order) {
    const canConfirmPayment = order.status === 'pending' && (
      isPaidWithBalance(order) || writesGold || (!isOwn && !!order.payment_submitted_at && !isCollected(order))
    )
    const canAssign = !order.seat && !isMultiBoosterOrder(order) && !order.booster_id && order.status !== 'cancelled' && order.status !== 'completed'
    const isPlayed = !!order.seat && order.status === 'in_progress' // a seat starts and ends with its run
    const canComplete = order.status === 'in_progress' && !isPlayed
    const canCancel = order.status !== 'cancelled' && order.status !== 'completed' && !isPlayed

    return (
      <div className="flex flex-wrap gap-2">
        {canConfirmPayment && (
          <button
            // A balance covers it: there is no gold to record
            onClick={() => {
              if (isPaidWithBalance(order)) return confirmPaymentMutation.mutate(order.id)
              // Writing down gold is for the payments. Saying that what the customer sent is right is not, and its page shows it.
              if (!managesPayments) return openPage(order.id)
              setPaymentTeam(null)
              setGoldCode(NO_CODE)
              setShowPaymentForm(true)
            }}
            disabled={confirmPaymentMutation.isPending}
            className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
          >
            <CreditCard size={14} />
            {order.hand_over && managesPayments ? 'Record Payment' : 'Confirm Payment'}
          </button>
        )}
        {order.status === 'pending' && isCollected(order) && !managesPayments && !isOwn && (
          <span className="text-xs text-gray-400 self-center">An admin of the payments writes down its gold. {whoGives('MANAGE_PAYMENTS')}</span>
        )}
        {isMultiBoosterOrder(order) && !order.booster_id && ['confirmed', 'rolling'].includes(order.status) && (
          <span className="text-sm text-purple-300 self-center">
            Active Orders · {order.status === 'rolling' ? 'Rolling for team leader' : 'Waiting for leader roll'}
          </span>
        )}
        {import.meta.env.VITE_LOCAL_DEMO === 'true' && order.status === 'rolling' && isMultiBoosterOrder(order) && (
          <button className="btn-primary text-sm" disabled={closeRoll.isPending} onClick={() => closeRoll.mutate(order.id)}>
            End Roll
          </button>
        )}
        {canAssign && (
          <button
            onClick={() => setShowAssignForm(true)}
            className="text-sm bg-blue-600 hover:bg-blue-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
          >
            <UserPlus size={14} />
            Assign Booster
          </button>
        )}
        {canReassignBooster(order) && (
          <button
            onClick={() => openPage(order.id, { reassign: true })}
            className="text-sm bg-purple-600 hover:bg-purple-700 px-4 py-2 rounded font-medium transition-colors flex items-center gap-1.5"
          >
            <UserPlus size={14} />
            Reassign Booster
          </button>
        )}
        {canComplete && (
          <button
            onClick={() => setCompleteTarget(order)}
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
            className="text-sm border border-red-500 text-red-400 px-4 py-2 rounded font-medium hover:bg-red-500/20 transition-colors flex items-center gap-1.5 ml-auto"
          >
            <XCircle size={14} />
            Cancel Order
          </button>
        )}
      </div>
    )
  }

  // A service says what it needs. Without one, whoever sets the price knows it.
  const teamWithPayment = panelOrder && canChangeTeam(panelOrder) && !panelOrder.service_id
    ? paymentTeam ?? orderTeam(panelOrder)
    : null

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  return (
    <>
      <div className="card p-4 sm:p-6">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 mb-4">
          <PageTitle className="shrink-0" />
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <button
              onClick={() => setShowCreateModal(true)}
              className="text-sm shrink-0 bg-wow-gold text-black px-4 py-2 rounded font-medium hover:bg-wow-gold/80 transition-colors flex items-center gap-1.5"
            >
              <Plus size={14} />
              Create Order
            </button>
            <div className="flex gap-2 w-full sm:w-auto min-w-0">
              <select
                value={filters.status}
                onChange={(e) => ask({ status: e.target.value })}
                aria-label="Status"
                className="select flex-1 sm:flex-none sm:w-40 min-w-0"
              >
                <option value="">All Statuses</option>
                {['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled'].map((status) => (
                  <option key={status} value={status}>{orderStatus(status).label}</option>
                ))}
              </select>
              <select
                value={filters.sla}
                onChange={(e) => ask({ sla: e.target.value })}
                aria-label="SLA"
                className="select flex-1 sm:flex-none sm:w-44 min-w-0"
              >
                <option value="">Any SLA</option>
                <option value="late">Late or at risk</option>
              </select>
            </div>
          </div>
        </div>

        <DataTable<Order>
          columns={columns}
          data={orders}
          isLoading={ordersLoading}
          from={{ query: ordersQuery, what: 'the orders' }}
          searchPlaceholder="Search by order, customer, or service..."
          searchKeys={['order_number', 'customer_discord_username', 'service_name']}
          onRowClick={setPanelOrder}
          emptyMessage="No orders found"
          emptyDescription="Try adjusting your search or filters"
          exportFilename="orders"
          pages={{
            asked, ask, total: ordersData?.data?.total ?? 0, isOld: ordersQuery.isPlaceholderData,
            every: () => everyPage<Order>(100, (page) => ordersApi.list({ ...wanted, page, page_size: 100 }).then(({ data }) => ({ rows: data.orders, total: data.total }))),
          }}
        />
      </div>

      {/* Order Detail SlidePanel */}
      <SlidePanel
        isOpen={panelOrder !== null}
        onClose={() => {
          setPanelOrder(null)
          setShowPaymentForm(false)
          setShowAssignForm(false)
        }}
        title={`Order ${panelOrder?.order_number ?? ''}`}
        width="lg"
        footer={panelOrder ? panelFooter(panelOrder) : undefined}
      >
        {panelOrder && (
          <div className="space-y-6">
            {/* Top row: expand button + status */}
            <div className="flex items-center justify-between">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={panelOrder.status} size="md" />
                <CurrentStage order={panelOrder} />
                <TeamStatusBadge order={panelOrder} />
              </div>
              <button
                onClick={() => openPage(panelOrder.id)}
                className="p-1.5 rounded hover:bg-wow-accent/50 text-gray-400 hover:text-white transition-colors"
                title="Open full page view"
              >
                <Maximize2 size={18} />
              </button>
            </div>

            {/* Vertical Timeline */}
            <div>
              <h3 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-3">Timeline</h3>
              <div className="space-y-0">
                {buildTimeline(panelOrder, historyData?.data ?? []).map((step, idx, arr) => {
                  const isLast = idx === arr.length - 1
                  return (
                    <div key={step.label} className="flex gap-3">
                      {/* Vertical line + dot */}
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
                          <div className={`w-0.5 flex-1 min-h-[24px] ${step.completed ? 'bg-green-400/40' : 'bg-gray-700'}`} />
                        )}
                      </div>
                      {/* Label + timestamp */}
                      <div className="pb-4">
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
                          <p className="text-xs text-gray-500 mt-0.5">{formatLocalTime(step.timestamp)}</p>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>

            {/* Order Details */}
            <div>
              <h3 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-3">Details</h3>
              <div className="space-y-3">
                <DetailRow label="Service" value={soldAs(panelOrder)} />
                {panelOrder.seat && (
                  <>
                    <DetailRow label="Seat" value={`${panelOrder.seat.seat}${panelOrder.seat.item ? ` with ${panelOrder.seat.item}` : ''}${panelOrder.seat.is_absent ? panelOrder.seat.bosses_total ? ' · did not come' : ' · cannot come' : ''}`} />
                    <DetailRow label="Run starts" value={formatLocalTime(panelOrder.seat.start_at)} />
                    {panelOrder.seat.run_status === 'scheduled' && <DetailRow label="Cancel for the gold until" value={formatLocalTime(panelOrder.seat.cancel_until)} />}
                    {!!panelOrder.seat.returned && <DetailRow label="Went back" value={`${formatGold(panelOrder.seat.returned)}. ${panelOrder.seat.return_why}`} />}
                    <Link to={ROUTES.adminRaidRun(panelOrder.seat.run_number)} className="text-sm text-wow-gold hover:underline">See {panelOrder.seat.run_name}</Link>
                  </>
                )}
                <DetailRow label="Character" value={`${panelOrder.character_name}-${panelOrder.character_realm}`} />
                <DetailRow label="Faction" value={panelOrder.faction.toUpperCase()} />
                <DetailRow label="Region" value={panelOrder.region.toUpperCase()} />
                {panelOrder.scheduled_for && (
                  <DetailRow label="Requested time" value={formatLocalTime(panelOrder.scheduled_for)} />
                )}
                {panelOrder.notes && <DetailRow label="Notes" value={panelOrder.notes} />}
              </div>
            </div>

            {/* Price Summary */}
            <div>
              <h3 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-3">Financials</h3>
              <div className="space-y-3">
                <DetailRow label="Total Price" value={orderPrice(panelOrder)} gold={!panelOrder.needs_price} className={panelOrder.needs_price ? 'text-purple-400' : undefined} />
                <DetailRow label={panelOrder.refund ? 'Net Gold Paid' : 'Gold Paid'} value={goldPaid(panelOrder)} green />
                {panelOrder.collected_by && !panelOrder.collected_by.until && <DetailRow label="Collected by" value={panelOrder.collected_by.name} />}
                {isCollected(panelOrder) && panelOrder.hand_over && ['to_collect', 'to_hand_over', 'handed_over'].includes(panelOrder.hand_over.state) && (
                  <DetailRow label="Left to hand over" value={formatGold(panelOrder.hand_over.left)} className="text-yellow-400" />
                )}
                {panelOrder.status !== 'cancelled' && !(isCollected(panelOrder) && panelOrder.hand_over?.state !== 'arrived') && <DetailRow label="Remaining" value={`${formatGold(Math.max(0, panelOrder.total_gold - panelOrder.gold_paid))}`} className={panelOrder.total_gold - panelOrder.gold_paid > 0 ? 'text-yellow-400' : 'text-green-400'} />}
                {isOwn && hasGoldToWrite(panelOrder) && !isPaidWithBalance(panelOrder) && <p className="text-sm text-gray-400">{ANOTHER_ADMIN_WRITES}</p>}
                <OrderRefund key={panelOrder.id} order={panelOrder} admin={writesGold} />
                {writesGold && <LateGold key={`late-${panelOrder.id}`} order={panelOrder} />}
                {!panelOrder.seat && <DetailRow label="Booster" value={boosterOf(panelOrder).name} />}
              </div>
            </div>

            <OrderBoosters order={panelOrder} />

            {/* Inline Payment Form */}
            {showPaymentForm && panelOrder.hand_over && (
              <HandOverForm key={panelOrder.id} order={panelOrder} onDone={() => setShowPaymentForm(false)} onCancel={() => setShowPaymentForm(false)} />
            )}
            {showPaymentForm && !panelOrder.hand_over && (
              <div className="border border-gray-700 rounded-lg p-4">
                <h3 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-3">Record Payment</h3>
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    const form = e.target as HTMLFormElement
                    const formData = new FormData(form)
                    const totalGoldValue = formData.get('total_gold') as string
                    const data: OrderPayment = {
                      order_id: panelOrder.id,
                      gold_amount: parseInt(formData.get('amount') as string),
                      character_received: formData.get('character') as string,
                      realm_received: formData.get('realm') as string,
                      ...cameWith(goldCode),
                      ...(seatGone(panelOrder) ? { give_back: true } : {}),
                    }
                    if (totalGoldValue && parseInt(totalGoldValue) !== panelOrder.total_gold) {
                      data.total_gold = parseInt(totalGoldValue)
                    }
                    if (teamWithPayment && !sameTeam(teamToSave(teamWithPayment), orderTeam(panelOrder))) {
                      data.team = teamToSave(teamWithPayment)
                    }
                    recordPaymentMutation.mutate(data)
                  }}
                  className="space-y-3"
                >
                  {/* An order that ends with its gold given back keeps its price */}
                  {!seatGone(panelOrder) && <div>
                    <label className="block text-xs text-gray-400 mb-1">Total Gold for Order</label>
                    <input
                      type="number"
                      name="total_gold"
                      defaultValue={panelOrder.total_gold}
                      className="input w-full"
                    />
                    <p className="text-xs text-gray-500 mt-1">Change if final price differs (affects booster cut)</p>
                  </div>}
                  <div>
                    <label className="block text-xs text-gray-400 mb-1">Gold Amount Received Now</label>
                    <input
                      type="number"
                      name="amount"
                      defaultValue={panelOrder.total_gold - panelOrder.gold_paid}
                      className="input w-full"
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-gray-400 mb-1">Character Received</label>
                    <input type="text" name="character" className="input w-full" required placeholder="CharacterName" />
                  </div>
                  <div>
                    <label className="block text-xs text-gray-400 mb-1">Realm</label>
                    <input type="text" name="realm" className="input w-full" required placeholder="Realm" />
                  </div>
                  <NoSeatLeft order={panelOrder} />
                  <GoldCode order={panelOrder} value={goldCode} onChange={setGoldCode} />
                  {teamWithPayment && <TeamFields value={teamWithPayment} onChange={setPaymentTeam} />}
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => setShowPaymentForm(false)}
                      className="flex-1 text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={recordPaymentMutation.isPending || !saysCode(goldCode) || (!!teamWithPayment && !!teamProblem(teamWithPayment))}
                      className="flex-1 text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
                    >
                      {recordPaymentMutation.isPending ? 'Saving...' : seatGone(panelOrder) ? 'Give the Gold Back' : 'Confirm Payment'}
                    </button>
                  </div>
                </form>
              </div>
            )}

            {/* Inline Assign Booster Form */}
            {showAssignForm && (
              <div className="border border-gray-700 rounded-lg p-4">
                <div className="flex items-center justify-between mb-3">
                  <h3 className="text-sm font-semibold text-gray-400 uppercase tracking-wider">Assign Booster</h3>
                  <button
                    onClick={() => setShowAssignForm(false)}
                    className="text-xs text-gray-400 hover:text-white transition-colors"
                  >
                    Cancel
                  </button>
                </div>

                {/* Recommendations Info */}
                {recommendationsData?.data && (
                  <div className="bg-midnight-deep rounded-lg p-3 mb-3 text-sm">
                    <p className="text-gray-400">
                      Service: <span className="text-white">{soldAs(recommendationsData.data)}</span>
                      {recommendationsData.data.service_category && (
                        <span className="ml-2 text-xs px-2 py-0.5 bg-gray-700 rounded">{categoryName(recommendationsData.data.service_category)}</span>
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
                ) : recommendationsData && (
                  <RecommendedBoosters
                    className="space-y-2 max-h-[400px] overflow-y-auto"
                    boosters={recommendationsData.data.recommendations}
                    assign={{
                      isPending: assignBoosterMutation.isPending,
                      can: (booster) => !booster.below_min_rating,
                      to: (boosterId) => assignBoosterMutation.mutate({ orderId: panelOrder.id, boosterId }),
                    }}
                  />
                )}
              </div>
            )}
          </div>
        )}
      </SlidePanel>

      <CancelOrderDialog
        order={cancelTarget}
        isPending={cancelOrderMutation.isPending}
        onConfirm={cancelOrderMutation.mutate}
        onClose={() => setCancelTarget(null)}
      />

      <CompleteOrderDialog
        order={completeTarget}
        isPending={completeOrderMutation.isPending}
        onConfirm={completeOrderMutation.mutate}
        onClose={() => setCompleteTarget(null)}
      />

      {/* Create Order Modal */}
      <CreateOrderModal
        isOpen={showCreateModal}
        onClose={() => setShowCreateModal(false)}
      />
    </>
  )
}
