import PageTitle from '../../../components/PageTitle'
import Avatar from '../../../components/Avatar'
import StatusBadge, { TeamStatusBadge } from '../../../components/ui/StatusBadge'
import { formatDateTime, formatGold, goldPaid, orderPrice, regionAndFaction } from '../../../utils/format'
import { orderStatus, soldAs } from '../../../utils/status'
import { useState, useMemo, useCallback, type ReactNode } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { ROUTES } from '../../../constants/routes'
import { useAsked } from '../../../hooks/useAsked'
import { useListPlace } from '../../../hooks/useListPlace'
import { everyPage } from '../../../utils/everyPage'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { adminApi, operationsApi, Order, ordersApi } from '../../../services/api'
import CurrentStage from '../../../components/admin/CurrentStage'
import { RefundBadge } from '../../../components/OrderRefund'
import type { SLAActiveOrder } from '../../../services/api'
import OrderBoosters from '../../../components/admin/OrderBoosters'
import { DataTable, type Column, SlidePanel, SLABadge } from '../../../components/admin/shared'
import { isCollected } from '../../../utils/handOver'
import { isCurrentBooster } from '../../../utils/orderBoosters'
import { formatLocalTime } from '../../../utils/orderTime'
import { seatText } from '../../../utils/raids'
import { Plus } from 'lucide-react'
import CreateOrderModal from '../../../components/admin/CreateOrderModal'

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

/** Somebody says that they sent gold of it, and an admin has to look. */
function ToCheck({ order }: { order: Order }) {
  const isHandOver = order.hand_over?.state === 'handed_over'
  if (!isHandOver && !(order.status === 'pending' && order.payment_submitted_at && !isCollected(order))) return null
  return (
    <span className="px-2 py-0.5 rounded text-xs font-medium bg-green-500/20 text-green-400 whitespace-nowrap">
      {isHandOver ? 'Hand-over to check' : 'Payment to check'}
    </span>
  )
}

// ---------------------------------------------------------------------------
// Detail row helper (consistent with other refactored tabs)
// ---------------------------------------------------------------------------

function DetailRow({ label, value, children, className = 'text-white' }: { label: string; value?: string; children?: ReactNode; className?: string }) {
  return (
    <div className="flex justify-between items-center gap-3">
      <span className="text-gray-400 text-sm">{label}</span>
      {children ?? <span className={`text-sm text-right min-w-0 break-words ${className}`}>{value}</span>}
    </div>
  )
}

/** What an admin wants to know of an order without opening it: who bought it, what it is, how it goes, its gold and who does it. Everything that
 *  can be done with it is on its page. */
function OrderAtAGlance({ order }: { order: Order }) {
  const { seat, hand_over: handOver } = order
  const isWithAdvertiser = isCollected(order) && !!handOver && handOver.state !== 'arrived'
  const left = Math.max(0, order.total_gold - order.gold_paid)
  const heading = 'text-sm font-semibold text-gray-400 uppercase tracking-wider mb-3'
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={order.status} size="md" />
        <CurrentStage order={order} />
        <TeamStatusBadge order={order} />
        <ToCheck order={order} />
        {order.refund && <RefundBadge refund={order.refund} />}
      </div>

      <div>
        <h3 className={heading}>Details</h3>
        <div className="space-y-3">
          <DetailRow label="Customer">
            <span className="flex items-center gap-2 min-w-0 text-sm text-white">
              <Avatar src={order.customer_discord_avatar} name={order.customer_discord_username} className="w-6 h-6 text-xs" />
              <span className="min-w-0 break-words">{order.customer_discord_username || 'Unknown'}</span>
            </span>
          </DetailRow>
          <DetailRow label="Service" value={soldAs(order)} />
          {seat && (
            <>
              <DetailRow label="Seat" value={seatText(seat)} />
              <DetailRow label="Run starts" value={formatLocalTime(seat.start_at)} />
              <Link to={ROUTES.adminRaidRun(seat.run_number)} className="block text-sm text-wow-gold hover:underline">See {seat.run_name}</Link>
            </>
          )}
          <DetailRow label="Character" value={`${order.character_name}-${order.character_realm}`} />
          <DetailRow label="Region and faction" value={regionAndFaction(order)} />
        </div>
      </div>

      <div>
        <h3 className={heading}>Gold</h3>
        <div className="space-y-3">
          <DetailRow label="Total Price" value={orderPrice(order)} className={order.needs_price ? 'text-purple-400' : 'text-wow-gold'} />
          <DetailRow label={order.refund ? 'Net Gold Paid' : 'Gold Paid'} value={goldPaid(order)} className="text-green-400" />
          {isWithAdvertiser && handOver.state !== 'closed' && (
            <DetailRow label="Left to hand over" value={formatGold(handOver.left)} className="text-yellow-400" />
          )}
          {order.status !== 'cancelled' && !isWithAdvertiser && (
            <DetailRow label="Remaining" value={formatGold(left)} className={left > 0 ? 'text-yellow-400' : 'text-green-400'} />
          )}
        </div>
      </div>

      {/* The boosters of a seat are the ones of its run */}
      {!seat && (isMultiBoosterOrder(order) || order.booster_id ? <OrderBoosters order={order} /> : <DetailRow label="Booster" value="Unassigned" />)}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export default function OrdersTab() {
  const { user, isAuthenticated } = useAuth()
  const { asked, filters, forApi, ask } = useAsked('status', 'sla')

  const [openId, setOpenId] = useState<string | null>(null)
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
    refetchInterval: filters.sla ? 60_000 : false,
    placeholderData: keepPreviousData,
  })
  const { data: ordersData, isLoading: ordersLoading } = ordersQuery

  const { data: boosters = [] } = useQuery({
    queryKey: ['admin-boosters'],
    queryFn: () => adminApi.listBoosters(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })

  const { data: slaOrders } = useQuery({
    queryKey: ['sla-active', 'every'],
    queryFn: () => operationsApi.getEverySLA(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    refetchInterval: 60_000,
  })

  const orders: Order[] = ordersData?.data?.orders || []
  const { list, leave } = useListPlace(!ordersLoading)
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

  // Another admin, or a new order, can take it out of the page of the list: the panel still says how it is
  const inList = orders.find((one) => one.id === openId)
  const { data: aloneData } = useQuery({
    queryKey: ['order', openId],
    queryFn: () => ordersApi.get(openId!),
    enabled: !!openId && !ordersLoading && !inList,
  })
  const [last, setLast] = useState<Order | null>(null)
  const fresh = inList ?? (aloneData?.data?.id === openId ? aloneData?.data : undefined)
  if (fresh && fresh !== last) setLast(fresh)
  const shown = openId ? fresh ?? (last?.id === openId ? last : null) : null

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
            <ToCheck order={row} />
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
  // Render
  // -------------------------------------------------------------------------

  return (
    <>
      <div ref={list} className="card p-4 sm:p-6">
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
          onRowClick={(row) => setOpenId(row.id)}
          emptyMessage="No orders found"
          emptyDescription="Try adjusting your search or filters"
          exportFilename="orders"
          pages={{
            asked, ask, total: ordersData?.data?.total ?? 0, isOld: ordersQuery.isPlaceholderData,
            every: () => everyPage<Order>(100, (page) => ordersApi.list({ ...wanted, page, page_size: 100 }).then(({ data }) => ({ rows: data.orders, total: data.total }))),
          }}
        />
      </div>

      <SlidePanel
        isOpen={shown !== null}
        onClose={() => setOpenId(null)}
        title={`Order ${shown?.order_number ?? ''}`}
        width="lg"
        footer={shown && (
          <Link to={ROUTES.adminOrderDetail(shown.id)} state={leave.state} onClick={leave.remember} className="btn-primary block w-full text-center text-sm">
            Open Order
          </Link>
        )}
      >
        {shown && <OrderAtAGlance order={shown} />}
      </SlidePanel>

      {/* Create Order Modal */}
      <CreateOrderModal
        isOpen={showCreateModal}
        onClose={() => setShowCreateModal(false)}
      />
    </>
  )
}
