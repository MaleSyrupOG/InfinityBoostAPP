import PageTitle from '../../components/PageTitle'
import StatusBadge from '../../components/ui/StatusBadge'
import { formatDateTime, formatGold } from '../../utils/format'
import { useEffect, useRef, useState } from 'react'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { addonApi, advertiserApi } from '../../services/api'
import GoldByMail from '../../components/addon/GoldByMail'
import { refreshHandOvers } from '../../utils/handOver'
import { useAuth } from '../../context/AuthContext'
import { parseDiscordRoles } from '../../utils/discord'
import { hasRole } from '../../services/api/auth'
import type { AdvertiserOrder } from '../../services/api'
import EmptyState from '../../components/EmptyState'
import { Loading } from '../../components/InfinityLoader'
import OrderNumber from '../../components/OrderNumber'
import PreviousNext from '../../components/ui/PreviousNext'
import { FailedQuery } from '../../components/ui/QueryError'
import RowCard from '../../components/ui/RowCard'
import { ROUTES } from '../../constants/routes'
import { useAsked } from '../../hooks/useAsked'
import { useIsPhone } from '../../hooks/useIsPhone'
import { COMMISSION_STATES, orderStatus, soldAs, stateOf } from '../../utils/status'

const STATUSES = ['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled']

/** What they have to do with the gold of an order that they collect, or did, with the page that says how. Null if there is nothing to say:
 *  it is not a component, so that a card knows it. */
function collectedMark(order: AdvertiserOrder) {
  const gold = order.hand_over
  if (!gold) return null
  const page = ROUTES.order(order.order_number)
  // It has 24 hours: it is what they have to do first
  if (gold.state === 'to_hand_over') return <Link to={page} className="btn-primary text-sm px-3 py-1.5 max-md:w-full md:mt-2">Hand Over {formatGold(gold.left)}</Link>
  const [says, color] = gold.state === 'to_collect' ? ['You collect it', 'text-yellow-400'] : gold.state === 'handed_over' ? ['Being checked', 'text-blue-400']
    : gold.kept > 0 ? [`Kept ${formatGold(gold.kept)}`, 'text-gray-400'] : []
  return says ? <Link to={page} className={`inline-flex items-center max-md:min-h-[44px] text-sm md:text-xs hover:underline ${color}`}>{says}</Link> : null
}

/** What the order gives them, and if they have it. */
function Commission({ order }: { order: AdvertiserOrder }) {
  const { advertiser_cut: gold, commission_paid: paid, commission_state: state } = order
  const isPart = paid > 0 && paid < gold && !order.hand_over?.kept  // what they kept has its own line
  return (
    <>
      <span className="whitespace-nowrap">
        <span className="font-medium text-green-400">{formatGold(gold)}</span>{' '}
        {gold > 0 && <span className="text-xs text-gray-500">{order.commission_rate_display}</span>}
      </span>
      {state && <div className="mt-1"><StatusBadge kind="commission" status={state} /></div>}
      {isPart && <div className="mt-1 text-xs text-gray-400">{formatGold(paid)} of it is paid</div>}
    </>
  )
}

/** The orders that an advertiser booked, with what each one gives them. */
function MyOrdersPage() {
  const { isAuthenticated, user } = useAuth()
  const queryClient = useQueryClient()
  const isPhone = useIsPhone()
  const { asked, filters, forApi, ask } = useAsked('status', 'commission')
  const which = { status: filters.status || undefined, commission: filters.commission || undefined, page: forApi.page, page_size: forApi.page_size }
  const isFiltered = !!(filters.status || filters.commission)

  const hasAccess = isAuthenticated && (
    hasRole(user, 'advertiser') || hasRole(user, 'admin') ||
    parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID)
  )

  const ordersQuery = useQuery({
    queryKey: ['advertiser-orders', which],
    queryFn: () => advertiserApi.getMyOrders(which),
    placeholderData: keepPreviousData,
    enabled: hasAccess,
  })

  const { data: ordersData, isPlaceholderData } = ordersQuery
  const orders = ordersData?.data?.orders || []
  const total = ordersData?.data?.total ?? 0

  // The gold that they have is of all their orders, whatever the filter says. The menu and the list without a filter ask for the same
  const { data: earnings } = useQuery({ queryKey: ['advertiser-earnings'], queryFn: () => advertiserApi.getEarnings(), enabled: hasAccess })
  const first = { status: undefined, commission: undefined, page: 1, page_size: forApi.page_size }
  const { data: latest } = useQuery({ queryKey: ['advertiser-orders', first], queryFn: () => advertiserApi.getMyOrders(first), enabled: hasAccess })
  const [wasSaid, setWasSaid] = useState(false) // what the addon sent: its answer stays there
  const canCopy = !!earnings?.data.to_hand_over?.orders
  const isChecked = !!latest?.data.orders.some((order) => order.hand_over?.state === 'handed_over')
  const gold = earnings?.data.commissions

  // An address can have a page that is not there any more
  const last = Math.max(1, Math.ceil(total / asked.size))
  const isTooFar = !!ordersData && !isPlaceholderData && asked.page > last
  useEffect(() => {
    if (isTooFar) ask({ page: last })
  }, [isTooFar, last, ask])

  const isEmpty = ordersQuery.isSuccess && orders.length === 0 && !isTooFar

  // Another page is read from its beginning
  const top = useRef<HTMLDivElement>(null)
  const goTo = (page: number) => {
    ask({ page })
    top.current?.scrollIntoView({ block: 'start', behavior: 'instant' })
  }

  return (
    <div>
      <div ref={top} className="scroll-mt-6"><PageTitle className="mb-4" /></div>

      {gold && (
        <section aria-label="Your commissions" className="mb-6">
          <dl className="grid grid-cols-1 lg:grid-cols-3 gap-3">
            {COMMISSION_STATES.map((state) => {
              const { label, className } = stateOf('commission', state)
              return (
                <div key={state} className="bg-wow-accent rounded-lg px-4 py-3 flex lg:flex-col-reverse items-center justify-between lg:justify-center gap-x-3">
                  <dt className="text-sm text-gray-400">{label}</dt>
                  <dd className={`text-xl xl:text-2xl font-bold whitespace-nowrap ${className.split(' ')[1]}`}>{formatGold(gold[state])}</dd>
                </div>
              )
            })}
          </dl>
        </section>
      )}

      {/* They would filter nothing */}
      {!(isEmpty && !isFiltered) && <div className="flex flex-wrap gap-3 mb-4 text-sm">
        <div className="flex flex-col gap-1 min-w-0 max-sm:flex-1">
          <label htmlFor="orders-status" className="text-gray-400">Status</label>
          <select id="orders-status" value={filters.status} onChange={(e) => ask({ status: e.target.value })} className="bg-gray-700 border border-gray-600 rounded px-3 py-2">
            <option value="">All Statuses</option>
            {STATUSES.map((status) => <option key={status} value={status}>{orderStatus(status).label}</option>)}
          </select>
        </div>
        <div className="flex flex-col gap-1 min-w-0 max-sm:flex-1">
          <label htmlFor="orders-commission" className="text-gray-400">Commission</label>
          <select id="orders-commission" value={filters.commission} onChange={(e) => ask({ commission: e.target.value })} className="bg-gray-700 border border-gray-600 rounded px-3 py-2">
            <option value="">All Commissions</option>
            {COMMISSION_STATES.map((state) => <option key={state} value={state}>{stateOf('commission', state).label}</option>)}
          </select>
        </div>
      </div>}

      {(canCopy || isChecked || wasSaid) && (
        <div className="mb-4">
          <p className="text-sm text-gray-400 mb-2">The addon of the game mails the gold of your customers to the admins, one mail for each order:</p>
          <GoldByMail load={() => addonApi.handOvers()} canCopy={canCopy} onSaid={() => { setWasSaid(true); refreshHandOvers(queryClient) }} />
        </div>
      )}

      {ordersQuery.isLoading || isTooFar ? (
        <Loading>Loading your orders...</Loading>
      ) : ordersQuery.isLoadingError ? (
        <FailedQuery query={ordersQuery} what="your orders" />
      ) : isEmpty && isFiltered ? (
        <EmptyState variant="orders" title="No Orders Match Your Filters" action={{ label: 'Clear Filters', onClick: () => ask({ status: '', commission: '' }) }} />
      ) : isEmpty ? (
        <EmptyState
          variant="orders" title="No Orders Yet" description="Each order that you book is here, with your commission."
          action={{ label: 'Book Order', href: ROUTES.advertiserCreate }}
        />
      ) : isPhone ? (
        <ul className="space-y-3">
          {orders.map((order: AdvertiserOrder) => (
            <RowCard
              key={order.id}
              title={<OrderNumber number={order.order_number} />}
              corner={<StatusBadge status={order.status} />}
              lines={[
                { name: 'Service', value: soldAs(order) },
                { name: 'Character', value: `${order.character_name} - ${order.character_realm}` },
                { name: 'Customer', value: order.customer_name },
                { name: 'Gold', value: formatGold(order.total_gold) },
                { name: 'Commission', value: <Commission order={order} /> },
                { name: 'Date', value: formatDateTime(order.created_at) },
              ]}
            >
              {collectedMark(order)}
            </RowCard>
          ))}
        </ul>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="text-left text-gray-400 border-b border-gray-700">
                <th className="pb-3 pr-2 lg:pr-4">Order</th>
                <th className="pb-3 pr-2 lg:pr-4">Service</th>
                <th className="pb-3 pr-4 max-lg:hidden">Customer</th>
                <th className="pb-3 pr-4 max-lg:hidden">Status</th>
                <th className="pb-3 pr-2 lg:pr-4 text-right">Gold</th>
                <th className="pb-3 text-right">Commission</th>
              </tr>
            </thead>
            <tbody>
              {orders.map((order: AdvertiserOrder) => (
                <tr key={order.id} className="border-b border-gray-700/50">
                  <td className="py-3 pr-2 lg:pr-4">
                    <OrderNumber number={order.order_number} />
                    <div className="text-xs text-gray-500">{formatDateTime(order.created_at)}</div>
                    {/* On a tablet the menu leaves no room for its column, nor for the one of the customer */}
                    <div className="lg:hidden mt-1"><StatusBadge status={order.status} /></div>
                  </td>
                  <td className="py-3 pr-2 lg:pr-4 [overflow-wrap:anywhere]">
                    <div className="text-sm">{soldAs(order)}</div>
                    <div className="text-xs text-gray-500">
                      {order.character_name} - {order.character_realm}
                    </div>
                    <div className="lg:hidden text-xs text-gray-400">for {order.customer_name}</div>
                  </td>
                  <td className="py-3 pr-4 text-sm [overflow-wrap:anywhere] max-lg:hidden">{order.customer_name}</td>
                  <td className="py-3 pr-4 max-lg:hidden">
                    <StatusBadge status={order.status} />
                  </td>
                  <td className="py-3 pr-2 lg:pr-4 text-right font-medium">{formatGold(order.total_gold)}</td>
                  <td className="py-3 text-right">
                    <Commission order={order} />
                    {collectedMark(order)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!isTooFar && <PreviousNext page={asked.page} size={asked.size} total={total} what="order" onPage={goTo} />}
    </div>
  )
}

export default MyOrdersPage
