import PageTitle from '../../components/PageTitle'
import BlockTitle from '../../components/ui/BlockTitle'
import StatusBadge, { CustomerStatusBadge } from '../../components/ui/StatusBadge'
import { characterOf, formatDateTime, formatGold, goldColor } from '../../utils/format'
import { useEffect, useRef, useState } from 'react'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router'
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
import Field from '../../components/ui/Field'
import PreviousNext from '../../components/ui/PreviousNext'
import { FailedQuery } from '../../components/ui/QueryError'
import RowCard, { pressed } from '../../components/ui/RowCard'
import StatCard, { StatCards, THREE } from '../../components/ui/StatCard'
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
        <span className={`font-medium ${goldColor(gold)}`}>{formatGold(gold)}</span>{' '}
        {gold > 0 && <span className="text-xs text-gray-400">{order.commission_rate_display}</span>}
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
  const navigate = useNavigate()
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
  const earningsQuery = useQuery({ queryKey: ['advertiser-earnings'], queryFn: () => advertiserApi.getEarnings(), enabled: hasAccess })
  const earnings = earningsQuery.data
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

  const openOrder = (order: AdvertiserOrder) => navigate(ROUTES.order(order.order_number))
  // Another page is read from its beginning
  const top = useRef<HTMLDivElement>(null)
  const goTo = (page: number) => {
    ask({ page })
    top.current?.scrollIntoView({ block: 'start', behavior: 'instant' })
  }

  return (
    <div className="space-y-6">
      <div ref={top} className="scroll-mt-6"><PageTitle /></div>

      <section aria-labelledby="your-commissions">
        <BlockTitle id="your-commissions">Your Commissions</BlockTitle>
        {earningsQuery.isLoadingError ? <FailedQuery query={earningsQuery} what="your commissions" /> : (
          <StatCards className={THREE}>
            {COMMISSION_STATES.map((state) => {
              const { label } = stateOf('commission', state)
              return <StatCard key={state} label={label} value={gold && formatGold(gold[state])} color={goldColor(gold?.[state])} />
            })}
          </StatCards>
        )}
      </section>

      {(canCopy || isChecked || wasSaid) && (
        <div className="card p-4 sm:p-6">
          <p className="text-sm text-gray-400 mb-2">The addon of the game mails the gold of your customers to the admins, one mail for each order:</p>
          <GoldByMail load={() => addonApi.handOvers()} canCopy={canCopy} onSaid={() => { setWasSaid(true); refreshHandOvers(queryClient) }} />
        </div>
      )}

      <div className="card p-4 lg:p-6">
        {/* They would filter nothing */}
        {!(isEmpty && !isFiltered) && (
          <div className="grid grid-cols-2 sm:max-w-md gap-3 mb-4">
            <Field label="Status">
              {(control) => (
                <select {...control} value={filters.status} onChange={(e) => ask({ status: e.target.value })} className="select text-sm">
                  <option value="">All Statuses</option>
                  {STATUSES.map((status) => <option key={status} value={status}>{orderStatus(status, 'customer').label}</option>)}
                </select>
              )}
            </Field>
            <Field label="Commission">
              {(control) => (
                <select {...control} value={filters.commission} onChange={(e) => ask({ commission: e.target.value })} className="select text-sm">
                  <option value="">All Commissions</option>
                  {COMMISSION_STATES.map((state) => <option key={state} value={state}>{stateOf('commission', state).label}</option>)}
                </select>
              )}
            </Field>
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
                corner={<CustomerStatusBadge order={order} />}
                onOpen={() => openOrder(order)}
                lines={[
                  { name: 'Service', value: soldAs(order) },
                  { name: 'Character', value: characterOf(order) },
                  { name: 'Customer', value: order.customer_name },
                  { name: 'Total', value: <span className={goldColor(order.total_gold)}>{formatGold(order.total_gold)}</span> },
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
                  <th className="pb-3 pr-4 text-right max-lg:hidden">Total</th>
                  <th className="pb-3 text-right">Commission</th>
                </tr>
              </thead>
              <tbody>
                {orders.map((order: AdvertiserOrder) => (
                  <tr key={order.id} onClick={pressed(() => openOrder(order))} className="border-b border-gray-700/50 cursor-pointer hover:bg-wow-accent/40 transition-colors">
                    <td className="py-3 pr-2 lg:pr-4">
                      <OrderNumber number={order.order_number} />
                      <div className="text-xs text-gray-400">{formatDateTime(order.created_at)}</div>
                      {/* On a tablet the menu leaves no room for its column, nor for the ones of the customer and the total */}
                      <div className="lg:hidden mt-1"><CustomerStatusBadge order={order} /></div>
                    </td>
                    <td className="py-3 pr-2 lg:pr-4 [overflow-wrap:anywhere]">
                      <div className="text-sm">{soldAs(order)}</div>
                      <div className="text-xs text-gray-400">{characterOf(order)}</div>
                      <div className="lg:hidden text-xs text-gray-400">for {order.customer_name}</div>
                      <div className="lg:hidden text-xs text-gray-300">Total <span className={goldColor(order.total_gold)}>{formatGold(order.total_gold)}</span></div>
                    </td>
                    <td className="py-3 pr-4 text-sm [overflow-wrap:anywhere] max-lg:hidden">{order.customer_name}</td>
                    <td className="py-3 pr-4 max-lg:hidden">
                      <CustomerStatusBadge order={order} />
                    </td>
                    <td className={`py-3 pr-4 text-right font-medium max-lg:hidden ${goldColor(order.total_gold)}`}>{formatGold(order.total_gold)}</td>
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
    </div>
  )
}

export default MyOrdersPage
