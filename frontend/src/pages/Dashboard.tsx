import { untilWhen } from '../components/raids/SeatOfOrder'
import { CANCEL_SEAT, orderStatus } from '../utils/status'
import { CustomerStatusBadge } from '../components/ui/StatusBadge'
import { dayBegins, dayEnds, formatGold, formatMoment, goldPaid, orderPrice, utcDate, formatDateTime } from '../utils/format'
import { isBundleOrder } from '../utils/bundle'
import { Fragment, useState, useEffect, useRef } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../context/AuthContext'
import { ordersApi, customerApi, Order } from '../services/api'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'
import SavedCharacters from '../components/SavedCharacters'
import OrderFavorites from '../components/OrderFavorites'
import ScreenshotGallery from '../components/ScreenshotGallery'
import CustomerTierCard from '../components/customer/CustomerTierCard'
import CustomerMilestoneCard from '../components/customer/CustomerMilestoneCard'
import FriendRewardCard from '../components/customer/FriendRewardCard'
import { SEO } from '../components/SEO'
import { RefundBadge } from '../components/OrderRefund'

const statusFilterOptions = [
  { value: '', label: 'All Statuses' },
  ...['pending', 'confirmed', 'in_progress', 'completed', 'cancelled']
    .map(value => ({ value, label: orderStatus(value, 'customer').label })),
]

function Dashboard() {
  const { user, isAuthenticated } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const milestoneRef = useRef<HTMLDivElement>(null)

  const section = searchParams.get('section')

  useEffect(() => {
    if (section === 'milestones' && milestoneRef.current) {
      milestoneRef.current.scrollIntoView({ behavior: 'smooth' })
    }
  }, [section])

  const [statusFilter, setStatusFilter] = useState<string>('')
  const [dateFrom, setDateFrom] = useState<string>('')
  const [dateTo, setDateTo] = useState<string>('')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(25)
  const [picturesOf, setPicturesOf] = useState<string | null>(null)

  const { data: statsData } = useQuery({
    queryKey: ['customer-stats'],
    queryFn: () => customerApi.getStats(),
    enabled: isAuthenticated,
  })

  const { data: ordersData, isLoading } = useQuery({
    queryKey: ['my-orders', { status: statusFilter, date_from: dateFrom, date_to: dateTo, page, page_size: pageSize }],
    queryFn: () => ordersApi.list({
      page,
      page_size: pageSize,
      my_orders: true,
      ...(statusFilter ? { status: statusFilter } : {}),
      ...(dateFrom ? { date_from: dayBegins(dateFrom) } : {}),
      ...(dateTo ? { date_to: dayEnds(dateTo) } : {}),
    }),
    enabled: isAuthenticated,
  })

  if (!isAuthenticated) {
    return <Navigate to="/" replace />
  }

  const orders: Order[] = ordersData?.data?.orders || []
  const totalOrders = ordersData?.data?.total || 0
  const totalPages = Math.ceil(totalOrders / pageSize) || 1
  const stats = statsData?.data

  const formatMemberSince = (dateString: string) => {
    return utcDate(dateString).toLocaleDateString('en-US', {
      month: 'short',
      year: 'numeric',
    })
  }

  const handleFilterChange = (setter: (v: string) => void) => (e: React.ChangeEvent<HTMLSelectElement | HTMLInputElement>) => {
    setter(e.target.value)
    setPage(1)
  }

  return (
    <div className="py-8 sm:py-12">
      <SEO
        title="Dashboard"
        description="Your Infinity Boost dashboard."
        keywords="dashboard, orders, WoW boost"
        noIndex
      />
      <div className="container mx-auto px-4">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6 sm:mb-8">
          <div>
            <h1 className="text-2xl sm:text-3xl font-bold">Dashboard</h1>
            <p className="text-sm sm:text-base text-gray-400">
              Welcome back, {user?.discord_username}
              {stats?.member_since && (
                <span className="ml-2 text-gray-500">· Member since {formatMemberSince(stats.member_since)}</span>
              )}
            </p>
          </div>
          <Link to="/services" className="btn-primary w-full sm:w-auto text-center">
            New Order
          </Link>
        </div>

        {/* Stats */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4 mb-6 sm:mb-8">
          <div className="card p-4 sm:p-6">
            <div className="text-xl sm:text-3xl font-black drop-shadow-md text-wow-gold">
              {stats?.total_orders ?? '—'}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm font-medium uppercase tracking-wider">Total Orders</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-xl sm:text-3xl font-black drop-shadow-md text-green-400">
              {stats?.completed_orders ?? '—'}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm font-medium uppercase tracking-wider">Completed</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-xl sm:text-3xl font-black drop-shadow-md text-yellow-400">
              {stats?.average_rating_given != null ? (
                <span className="flex items-center gap-1">
                  <span>★</span>
                  <span>{stats.average_rating_given.toFixed(1)}</span>
                </span>
              ) : (
                <span className="text-base text-gray-500">No reviews</span>
              )}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm font-medium uppercase tracking-wider">Avg Rating Given</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-3xl font-black drop-shadow-md text-wow-gold">
              {stats ? `${formatGold(stats.total_gold_spent)}` : '—'}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm font-medium uppercase tracking-wider">Total Gold Spent</div>
          </div>
        </div>

        {/* Loyalty Tier */}
        <div className="mb-6 sm:mb-8 space-y-4">
          <CustomerTierCard />
          <div ref={milestoneRef}>
            <CustomerMilestoneCard />
          </div>
          <FriendRewardCard />
        </div>

        {/* Orders List */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Order History</h2>

          {/* Filters */}
          <div className="flex flex-wrap gap-3 mb-4">
            <select
              value={statusFilter}
              onChange={handleFilterChange(setStatusFilter)}
              className="input w-auto min-w-[140px]"
            >
              {statusFilterOptions.map(opt => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
            <input
              type="date"
              value={dateFrom}
              onChange={handleFilterChange(setDateFrom)}
              className="input w-auto"
              aria-label="From date"
            />
            <input
              type="date"
              value={dateTo}
              onChange={handleFilterChange(setDateTo)}
              className="input w-auto"
              aria-label="To date"
            />
          </div>

          {isLoading ? (
            <div className="text-center py-8 text-gray-400">Loading orders...</div>
          ) : orders.length === 0 ? (
            <div className="text-center py-8">
              <p className="text-sm sm:text-base text-gray-400 mb-4">
                {statusFilter || dateFrom || dateTo
                  ? 'No orders match your filters.'
                  : "You haven't placed any orders yet."}
              </p>
              {!statusFilter && !dateFrom && !dateTo && (
                <Link to="/services" className="btn-primary">
                  Browse Services
                </Link>
              )}
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="text-left text-gray-400 border-b border-gray-700">
                      <th className="pb-3 pr-4">Order</th>
                      <th className="pb-3 pr-4">Service</th>
                      <th className="pb-3 pr-4">Booster</th>
                      <th className="pb-3 pr-4">Status</th>
                      <th className="pb-3 pr-4">Total</th>
                      <th className="pb-3 pr-4">Date</th>
                      <th className="pb-3">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {orders.map((order) => (
                      <Fragment key={order.id}>
                      <tr className="border-b border-gray-800 hover:bg-white/5 transition-colors duration-200 cursor-pointer">
                        <td className="py-4 pr-4">
                          <span className="font-mono font-bold">{order.order_number}</span>
                        </td>
                        <td className="py-4 pr-4 text-sm">
                          {order.service_name || 'Custom Order'}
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
                        </td>
                        <td className="py-4 pr-4 text-sm">
                          {/* A seat has the boosters of its run, and somebody leads them */}
                          {order.seat ? order.seat.leader ?? 'No leader yet' : order.booster_discord_username || (order.status === 'cancelled' ? '—' : 'Not assigned yet')}
                        </td>
                        <td className="py-4 pr-4">
                          <CustomerStatusBadge order={order} />
                          {order.refund && <div><RefundBadge refund={order.refund} /></div>}
                        </td>
                        <td className="py-4 pr-4">
                          <div className={`font-bold ${order.needs_price ? 'text-purple-400' : 'text-wow-gold'}`}>
                            {orderPrice(order)}
                          </div>
                          {!order.needs_price && order.gold_paid < order.total_gold && (
                            <div className="text-xs text-yellow-400">
                              Paid: {goldPaid(order)}
                            </div>
                          )}
                          {order.loyalty_discount_gold && order.loyalty_discount_gold > 0 && (
                            <div className="text-xs text-green-400">
                              -{formatGold(order.loyalty_discount_gold)} loyalty
                            </div>
                          )}
                        </td>
                        <td className="py-4 pr-4 text-gray-400">
                          {formatDateTime(order.created_at)}
                        </td>
                        <td className="py-4">
                          <div className="flex items-center gap-3">
                            <Link
                              to={`/lookup?order=${order.order_number}`}
                              className="text-wow-gold hover:underline"
                            >
                              View
                            </Link>
                            {order.seat?.can_cancel && (
                              <Link to={`/lookup?order=${order.order_number}`} className="text-xs text-red-400 hover:text-red-300 hover:underline">{CANCEL_SEAT}</Link>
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
                                Report Issue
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
                        </td>
                      </tr>
                      {picturesOf === order.id && !!order.screenshot_count && (
                        <tr>
                          <td colSpan={7} className="py-4">
                            <ScreenshotGallery orderId={order.id} />
                          </td>
                        </tr>
                      )}
                      </Fragment>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Pagination */}
              <div className="flex flex-wrap items-center justify-between gap-3 mt-4 pt-4 border-t border-gray-800">
                <div className="flex items-center gap-2">
                  <span className="text-sm text-gray-400">Show</span>
                  <select
                    value={pageSize}
                    onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1) }}
                    className="input w-auto text-sm py-1"
                  >
                    <option value={10}>10</option>
                    <option value={25}>25</option>
                    <option value={50}>50</option>
                  </select>
                  <span className="text-sm text-gray-400">per page</span>
                </div>
                <div className="flex items-center gap-3">
                  <button
                    onClick={() => setPage(p => Math.max(1, p - 1))}
                    disabled={page <= 1}
                    className="text-sm px-3 py-1 rounded bg-gray-700 hover:bg-gray-600 disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    Previous
                  </button>
                  <span className="text-sm text-gray-400">
                    Page {page} of {totalPages}
                  </span>
                  <button
                    onClick={() => setPage(p => Math.min(totalPages, p + 1))}
                    disabled={page >= totalPages}
                    className="text-sm px-3 py-1 rounded bg-gray-700 hover:bg-gray-600 disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    Next
                  </button>
                </div>
              </div>
            </>
          )}
        </div>

        {/* Quick Reorder (Favorites) Section */}
        <div className="mt-8">
          <OrderFavorites />
        </div>

        {/* Saved Characters Section */}
        <div className="mt-8">
          <SavedCharacters />
        </div>

        {/* Profile Section */}
        <div className="card mt-6 sm:mt-8 p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Profile</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-6">
            <div>
              <label className="block text-sm text-gray-400 mb-1">Discord</label>
              <div className="flex items-center space-x-3">
                {user?.discord_avatar && (
                  <img
                    src={user.discord_avatar}
                    alt=""
                    className="w-8 h-8 sm:w-10 sm:h-10 rounded-full"
                  />
                )}
                <span className="font-medium text-sm sm:text-base">{user?.discord_username}</span>
              </div>
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Battle Tag</label>
              <div className="input bg-midnight-deep/50 text-gray-300 cursor-default">
                {user?.battle_tag || <span className="text-gray-500">Not set — <a href="/settings" className="text-accent-primary hover:underline">update in Settings</a></span>}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default Dashboard
