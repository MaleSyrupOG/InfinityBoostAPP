import { untilWhen } from '../components/raids/SeatOfOrder'
import { CANCEL_SEAT, orderStatus, soldAs } from '../utils/status'
import { CustomerStatusBadge } from '../components/ui/StatusBadge'
import { dayBegins, dayEnds, formatDate, formatGold, formatMoment, goldPaid, hasGoldToPay, orderPrice, formatDateTime } from '../utils/format'
import { isBundleOrder } from '../utils/bundle'
import { Fragment, useState, useRef } from 'react'
import { useIsFetching, useQuery } from '@tanstack/react-query'
import { useAuth } from '../context/AuthContext'
import { ordersApi, Order } from '../services/api'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'
import OrderFavorites from '../components/OrderFavorites'
import OrderNumber from '../components/OrderNumber'
import ScreenshotGallery from '../components/ScreenshotGallery'
import FriendRewardCard from '../components/customer/FriendRewardCard'
import RewardsCard, { type RewardsSection } from '../components/customer/RewardsCard'
import { SEO } from '../components/SEO'
import PreviousNext from '../components/ui/PreviousNext'
import { FailedQuery } from '../components/ui/QueryError'
import { RefundBadge } from '../components/OrderRefund'
import RowCard, { pressed } from '../components/ui/RowCard'
import { ROUTES } from '../constants/routes'
import { useWritten } from '../hooks/useAsked'
import { useIsPhone } from '../hooks/useIsPhone'

const SMALLEST_PAGE = 10

const statusFilterOptions = [
  { value: '', label: 'All Statuses' },
  ...['pending', 'confirmed', 'in_progress', 'completed', 'cancelled']
    .map(value => ({ value, label: orderStatus(value, 'customer').label })),
]

/** What was bought, and of a seat of a raid run what is told of it. */
function WhatWasBought({ order }: { order: Order }) {
  return (
    <>
      {soldAs(order)}
      {order.seat && (
        <div className="text-xs text-gray-400">
          {order.seat.seat}{order.seat.item && ` with ${order.seat.item}`} · {formatMoment(order.seat.start_at)}
          {['pending', 'confirmed'].includes(order.status) && order.seat.run_status === 'scheduled' && (
            <span className="block">Cancel for your gold: {untilWhen(order.seat)}</span>
          )}
          {order.seat.is_absent && <span className="block text-yellow-400">{order.seat.bosses_total ? 'You did not come' : 'You cannot come'}</span>}
          {!!order.seat.returned && <span className="block text-gray-300">{formatGold(order.seat.returned)} goes back to you</span>}
          {order.seat.can_object && <span className="block text-yellow-400">Read how it went</span>}
          {order.seat.hold && order.status === 'pending' && <span className="block text-yellow-400">Do not send the gold yet</span>}
        </div>
      )}
    </>
  )
}

/** A seat has the boosters of its run, and somebody leads them. */
const whoDoesIt = ({ seat, booster_discord_username, status }: Order) =>
  seat ? seat.leader ?? 'No leader yet' : booster_discord_username || (status === 'cancelled' ? '—' : 'Not assigned yet')

function HowItIs({ order }: { order: Order }) {
  return (
    <>
      <CustomerStatusBadge order={order} />
      <div className="mt-1 empty:hidden"><RefundBadge order={order} audience="customer" /></div>
    </>
  )
}

function ItsGold({ order }: { order: Order }) {
  return (
    <>
      <div className={`font-bold ${order.needs_price ? 'text-purple-400' : 'text-wow-gold'}`}>
        {orderPrice(order)}
      </div>
      {hasGoldToPay(order) && (
        <div className="text-xs text-yellow-400">
          Paid: {goldPaid(order)}
        </div>
      )}
      {!!order.given_back && (
        <div className="text-xs text-gray-300">
          Given back: {formatGold(order.given_back)}
        </div>
      )}
      {!!order.loyalty_discount_gold && (
        <div className="text-xs text-green-400">
          -{formatGold(order.loyalty_discount_gold)} loyalty
        </div>
      )}
    </>
  )
}

function Dashboard() {
  const { user, isAuthenticated, isLoading: isSessionLoading, isUnread } = useAuth()
  const navigate = useNavigate()
  const isPhone = useIsPhone()
  const [searchParams] = useSearchParams()
  const asked = searchParams.get('section')
  const section = (['milestones', 'tier-history'] as RewardsSection[]).find((one) => one === asked)
  const top = useRef<HTMLHeadingElement>(null)

  const [statusFilter, setStatusFilter] = useState<string>('')
  const [dateFrom, setDateFrom] = useState<string>('')
  const [dateTo, setDateTo] = useState<string>('')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(25)
  const [picturesOf, setPicturesOf] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [written, setWritten] = useWritten(search, (text) => { setSearch(text); setPage(1) })

  const ordersQuery = useQuery({
    queryKey: ['my-orders', { status: statusFilter, date_from: dateFrom, date_to: dateTo, search, page, page_size: pageSize }],
    queryFn: () => ordersApi.list({
      page,
      page_size: pageSize,
      my_orders: true,
      ...(search.trim() ? { search: search.trim() } : {}),
      ...(statusFilter ? { status: statusFilter } : {}),
      ...(dateFrom ? { date_from: dayBegins(dateFrom) } : {}),
      ...(dateTo ? { date_to: dayEnds(dateTo) } : {}),
    }),
    enabled: isAuthenticated,
  })
  const { data: ordersData, isLoading } = ordersQuery
  // The favorites are over the rewards too, and nothing says that they are on their way
  const isReadingFavorites = useIsFetching({ queryKey: ['favorites'], predicate: ({ state }) => !state.data }) > 0

  if (!isAuthenticated) {
    // Nobody goes out before the API says it. If it could not, the website says so over the page
    return isSessionLoading || isUnread ? null : <Navigate to="/" replace />
  }

  const orders: Order[] = ordersData?.data?.orders || []
  const totalOrders = ordersData?.data?.total || 0
  const isFiltered = !!(search.trim() || statusFilter || dateFrom || dateTo)

  const handleFilterChange = (setter: (v: string) => void) => (e: React.ChangeEvent<HTMLSelectElement | HTMLInputElement>) => {
    setter(e.target.value)
    setPage(1)
  }

  const openOrder = (order: Order) => navigate(ROUTES.order(order.order_number))
  const buttonsOf = (order: Order) => (
    <div className="flex items-center gap-3 max-lg:flex-wrap max-md:gap-x-5 max-md:[&>*]:py-1.5 max-md:[&>*]:text-sm">
      <Link
        to={ROUTES.order(order.order_number)}
        className="text-wow-gold hover:underline"
      >
        View
      </Link>
      {order.seat?.can_cancel && (
        <Link to={ROUTES.order(order.order_number)} className="text-xs text-red-400 hover:text-red-300 hover:underline">{CANCEL_SEAT}</Link>
      )}
      {/* A bundle is bought whole, on its page. The window of a service would sell the first one of its services. A seat is of one run. */}
      {order.status === 'completed' && !order.seat && (isBundleOrder(order) ? order.bundle_on_sale : order.service_id) && (
        <button
          onClick={() => navigate(isBundleOrder(order)
            ? `/bundle/${order.bundle_id}?region=${order.region}`
            : `/service/${order.service_id}?reorder=${order.id}`)}
          className="text-xs text-blue-400 hover:text-blue-300 hover:underline"
          aria-label={isBundleOrder(order) ? 'Reorder this bundle' : 'Reorder this service'}
        >
          Reorder
        </button>
      )}
      {order.status !== 'cancelled' && order.status !== 'pending' && (
        <Link
          to={`/disputes?order=${order.id}`}
          className="text-xs text-red-400 hover:text-red-300 hover:underline"
        >
          Open a Dispute
        </Link>
      )}
      {!!order.screenshot_count && (
        <button
          onClick={() => setPicturesOf(current => current === order.id ? null : order.id)}
          className="text-xs text-blue-400 hover:text-blue-300 hover:underline"
          aria-expanded={picturesOf === order.id}
        >
          Screenshots ({order.screenshot_count})
        </button>
      )}
    </div>
  )

  return (
    <div className="py-8 sm:py-12">
      <SEO
        title="My Orders"
        description="Your orders, and what they give you."
        keywords="orders, WoW boost"
        noIndex
      />
      <div className="container mx-auto px-4">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6 sm:mb-8">
          <div>
            <h1 ref={top} className="text-2xl sm:text-3xl font-bold scroll-mt-20">My Orders</h1>
            <p className="text-sm sm:text-base text-gray-400">
              Welcome back, {user?.discord_username}
              {user?.created_at && (
                <span className="ml-2 text-gray-500">· Member since {formatDate(user.created_at)}</span>
              )}
            </p>
          </div>
          <Link to="/services" className="btn-primary w-full sm:w-auto text-center">
            New Order
          </Link>
        </div>

        {/* Orders List */}
        <div className="card p-4 sm:p-6">
          {/* Filters */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-4 text-sm">
            <div className="flex flex-col gap-1 min-w-0">
              <label htmlFor="orders-search" className="text-gray-400">Search</label>
              <input id="orders-search" type="search" value={written} onChange={(e) => setWritten(e.target.value)} placeholder="Number or service" className="input" />
            </div>
            <div className="flex flex-col gap-1 min-w-0">
              <label htmlFor="orders-status" className="text-gray-400">Status</label>
              <select id="orders-status" value={statusFilter} onChange={handleFilterChange(setStatusFilter)} className="input">
                {statusFilterOptions.map(opt => (
                  <option key={opt.value} value={opt.value}>{opt.label}</option>
                ))}
              </select>
            </div>
            <div className="flex flex-col gap-1 min-w-0">
              <label htmlFor="orders-from" className="text-gray-400">Ordered from</label>
              <input id="orders-from" type="date" value={dateFrom} onChange={handleFilterChange(setDateFrom)} className="input" />
            </div>
            <div className="flex flex-col gap-1 min-w-0">
              <label htmlFor="orders-until" className="text-gray-400">Ordered until</label>
              <input id="orders-until" type="date" value={dateTo} onChange={handleFilterChange(setDateTo)} className="input" />
            </div>
          </div>

          {isLoading ? (
            <div className="text-center py-8 text-gray-400">Loading orders...</div>
          ) : ordersQuery.isLoadingError ? (
            <FailedQuery query={ordersQuery} what="your orders" />
          ) : orders.length === 0 ? (
            <div className="text-center py-8">
              <p className="text-sm sm:text-base text-gray-400 mb-4">
                {isFiltered
                  ? 'No orders match your filters.'
                  : "You haven't placed any orders yet."}
              </p>
              {!isFiltered && (
                <Link to="/services" className="btn-primary">
                  Browse Services
                </Link>
              )}
            </div>
          ) : (
            <>
              {isPhone ? (
                <ul className="space-y-3">
                  {orders.map((order) => (
                    <RowCard
                      key={order.id}
                      title={<OrderNumber number={order.order_number} className="font-bold" />}
                      corner={<div className="text-right"><HowItIs order={order} /></div>}
                      lines={[
                        { name: 'Service', value: <WhatWasBought order={order} /> },
                        { name: 'Booster', value: whoDoesIt(order) },
                        { name: 'Total', value: <ItsGold order={order} /> },
                        { name: 'Date', value: formatDateTime(order.created_at) },
                      ]}
                      onOpen={() => openOrder(order)}
                    >
                      {buttonsOf(order)}
                      {picturesOf === order.id && !!order.screenshot_count && <div className="mt-4"><ScreenshotGallery orderId={order.id} /></div>}
                    </RowCard>
                  ))}
                </ul>
              ) : <div className="overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="text-left text-gray-400 border-b border-gray-700">
                      <th className="pb-3 pr-4">Order</th>
                      <th className="pb-3 pr-4">Service</th>
                      <th className="pb-3 pr-4">Booster</th>
                      <th className="pb-3 pr-4">Status</th>
                      <th className="pb-3 pr-4">Total</th>
                      <th className="pb-3">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {orders.map((order) => (
                      <Fragment key={order.id}>
                      <tr onClick={pressed(() => openOrder(order))} className="border-b border-gray-800 hover:bg-white/5 transition-colors duration-200 cursor-pointer">
                        <td className="py-4 pr-4">
                          <OrderNumber number={order.order_number} className="font-bold" />
                          <div className="text-xs text-gray-400">{formatDateTime(order.created_at)}</div>
                        </td>
                        <td className="py-4 pr-4 text-sm">
                          <WhatWasBought order={order} />
                        </td>
                        <td className="py-4 pr-4 text-sm [overflow-wrap:anywhere]">
                          {whoDoesIt(order)}
                        </td>
                        <td className="py-4 pr-4">
                          <HowItIs order={order} />
                        </td>
                        <td className="py-4 pr-4">
                          <ItsGold order={order} />
                        </td>
                        <td className="py-4">
                          {buttonsOf(order)}
                        </td>
                      </tr>
                      {picturesOf === order.id && !!order.screenshot_count && (
                        <tr>
                          <td colSpan={6} className="py-4">
                            <ScreenshotGallery orderId={order.id} />
                          </td>
                        </tr>
                      )}
                      </Fragment>
                    ))}
                  </tbody>
                </table>
              </div>}

              {totalOrders > SMALLEST_PAGE && (
                <PreviousNext
                  page={page} size={pageSize} total={totalOrders} what="order"
                  onPage={(next) => { setPage(next); top.current?.scrollIntoView({ block: 'start', behavior: 'instant' }) }}
                >
                  <label className="flex items-center gap-2 text-sm text-gray-400">
                    Show
                    <select
                      value={pageSize}
                      onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1) }}
                      className="input w-auto text-sm py-1"
                    >
                      <option value={SMALLEST_PAGE}>{SMALLEST_PAGE}</option>
                      <option value={25}>25</option>
                      <option value={50}>50</option>
                    </select>
                    per page
                  </label>
                </PreviousNext>
              )}
            </>
          )}
        </div>

        <div className="mt-6 sm:mt-8 space-y-6 sm:space-y-8">
          <OrderFavorites />
          <RewardsCard section={section} isSettled={!isLoading && !isReadingFavorites} />
          <FriendRewardCard />
        </div>
      </div>
    </div>
  )
}

export default Dashboard
