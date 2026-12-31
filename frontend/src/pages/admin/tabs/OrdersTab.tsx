import PageTitle from '../../../components/PageTitle'
import Avatar from '../../../components/Avatar'
import StatusBadge, { RefundBadge, TeamStatusBadge } from '../../../components/ui/StatusBadge'
import { formatDateTime, formatGold, goldPaid, hasGoldToPay, orderPrice, regionAndFaction } from '../../../utils/format'
import { orderStatus, soldAs, stateOf } from '../../../utils/status'
import { useState, useMemo, useCallback } from 'react'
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
import type { SLAActiveOrder } from '../../../services/api'
import OrderBoosters from '../../../components/admin/OrderBoosters'
import ToCheck from '../../../components/admin/ToCheck'
import { DataTable, type Column, DetailRow, SlidePanel, SLABadge } from '../../../components/admin/shared'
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

/** Who does a seat: the boosters of its run, which is in the name of what was bought. */
const OF_A_RUN = 'Raid team'

/** What an admin wants to know of an order without opening it: who bought it, what it is, how it goes, its gold and who does it. Everything that
 *  can be done with it is on its page. */
function OrderAtAGlance({ order }: { order: Order }) {
  const { seat, hand_over: handOver } = order
  const isWithAdvertiser = isCollected(order) && !!handOver && handOver.state !== 'arrived'
  const heading = 'text-sm font-semibold text-gray-400 uppercase tracking-wider mb-3'
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={order.status} size="md" />
        <CurrentStage order={order} />
        <TeamStatusBadge order={order} />
        <ToCheck order={order} />
        <RefundBadge order={order} />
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
              <DetailRow label="Run Starts" value={formatLocalTime(seat.start_at)} />
              <Link to={ROUTES.adminRaidRun(seat.run_number)} className="block text-sm text-wow-gold hover:underline">See {seat.run_name}</Link>
            </>
          )}
          <DetailRow label="Character" value={`${order.character_name}-${order.character_realm}`} />
          <DetailRow label="Region and Faction" value={regionAndFaction(order)} />
        </div>
      </div>

      <div>
        <h3 className={heading}>Gold</h3>
        <div className="space-y-3">
          <DetailRow label="Total" value={orderPrice(order)} className={order.needs_price ? 'text-purple-400' : 'text-wow-gold'} />
          <DetailRow label={order.refund ? 'Net Gold Paid' : 'Gold Paid'} value={goldPaid(order)} gold />
          {isWithAdvertiser && handOver.state !== 'closed' && (
            <DetailRow label="Left to Hand Over" value={formatGold(handOver.left)} className="text-yellow-400" />
          )}
          {hasGoldToPay(order) && !isWithAdvertiser && (
            <DetailRow label="Remaining" value={formatGold(order.total_gold - order.gold_paid)} className="text-yellow-400" />
          )}
        </div>
      </div>

      {/* The boosters of a seat are the ones of its run */}
      {!seat && (isMultiBoosterOrder(order) || order.booster_id ? <OrderBoosters order={order} title={heading} /> : <DetailRow label="Booster" value="Unassigned" />)}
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
        header: 'Order',
        sortable: true,
        render: (row) => <span className="font-mono text-sm text-wow-gold">{row.order_number}</span>,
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
            <Avatar src={row.customer_discord_avatar} name={row.customer_discord_username} className="w-6 h-6 text-xs md:max-lg:w-5 md:max-lg:h-5" />
            <span className="text-sm">{row.customer_discord_username || 'Unknown'}</span>
          </div>
        ),
        csvValue: (row) => row.customer_discord_username ?? '',
      },
      {
        key: 'status',
        header: 'Status',
        sortable: true,
        render: (row) => {
          const late = slaMap.get(row.id)
          const worst = late?.breaches.find(b => b.status === late.sla_status) ?? late?.breaches[0]
          return (
            <div className="flex flex-col gap-1">
              <StatusBadge status={row.status} />
              <RefundBadge order={row} />
              <ToCheck order={row} />
              <TeamStatusBadge order={row} />
              {late && <SLABadge status={late.sla_status} percentage={worst?.percentage} />}
            </div>
          )
        },
        csvValue: (row) => {
          const late = slaMap.get(row.id)?.sla_status
          return [orderStatus(row.status).label, late && !['ok', 'no_sla'].includes(late) && stateOf('sla', late).label].filter(Boolean).join(' · ')
        },
      },
      {
        key: 'booster_id',
        header: 'Booster',
        sortable: false,
        render: (row) => {
          if (row.seat) return <span className="text-gray-400 text-sm">{OF_A_RUN}</span>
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
                <span className="text-sm">{name}</span>
              </div>
            )
          }
          return <span className="text-gray-500 text-sm">Unassigned</span>
        },
        csvValue: (row) => {
          if (row.seat) return OF_A_RUN
          if (isMultiBoosterOrder(row)) return `${getFilledBoosterCount(row)}/${row.required_boosters}`
          return boosterOf(row).name
        },
      },
      {
        key: 'total_gold',
        header: 'Total',
        render: (row) => <span className="font-medium text-wow-gold whitespace-nowrap">{orderPrice(row)}</span>,
        csvValue: (row) => String(row.total_gold),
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
              type="button"
              onClick={() => setShowCreateModal(true)}
              className="btn-primary text-sm shrink-0 inline-flex items-center justify-center gap-1.5"
            >
              <Plus size={14} />
              Create Order
            </button>
            <div className="flex gap-2 w-full sm:w-auto min-w-0">
              <select
                value={filters.status}
                onChange={(e) => ask({ status: e.target.value })}
                aria-label="Status"
                className="select text-sm flex-1 sm:flex-none sm:w-40 min-w-0"
              >
                <option value="">All Statuses</option>
                {['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled'].map((status) => (
                  <option key={status} value={status}>{orderStatus(status).label}</option>
                ))}
              </select>
              <select
                value={filters.sla}
                onChange={(e) => ask({ sla: e.target.value })}
                aria-label="Late orders"
                className="select text-sm flex-1 sm:flex-none sm:w-44 min-w-0"
              >
                <option value="">Late or On Time</option>
                <option value="late">Late or At Risk</option>
              </select>
            </div>
          </div>
        </div>

        <DataTable<Order>
          columns={columns}
          data={orders}
          isLoading={ordersLoading}
          from={{ query: ordersQuery, what: 'the orders' }}
          searchPlaceholder="Order, customer or service"
          searchKeys={['order_number', 'customer_discord_username', 'service_name']}
          onRowClick={(row) => setOpenId(row.id)}
          emptyMessage="No orders found"
          isFiltered={!!(filters.status || filters.sla)}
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
