import PageTitle from '../../components/PageTitle'
import StatusBadge from '../../components/ui/StatusBadge'
import { FailedQuery } from '../../components/ui/QueryError'
import { counted, orderPrice, formatDateTime, formatDuration, payoutEach, timeAgo } from '../../utils/format'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import { ordersApi, Order, QueueOrder, categoryName } from '../../services/api'
import { ROLE_DISPLAY } from './shared/boosterHelpers'
import ListAndDetail from './shared/ListAndDetail'
import OrderDetailPanel from './shared/OrderDetailPanel'
import { OrderGroup, OrderRow } from './shared/OrderRow'
import RollCountdown from './shared/RollCountdown'
import { useOpenedOrder } from './shared/useOpenedOrder'
import EmptyState from '../../components/EmptyState'
import BoosterPageSkeleton from '../../components/booster/BoosterPageSkeleton'
import RecommendedOrders from '../../components/booster/RecommendedOrders'
import SayWhatYouBoost from '../../components/booster/SayWhatYouBoost'
import { orderStatus, soldAs } from '../../utils/status'

function FactionIcon({ faction }: { faction: string }) {
  if (faction === 'horde') {
    return <span className="text-red-400 font-bold text-xs">H</span>
  }
  return <span className="text-blue-400 font-bold text-xs">A</span>
}

/** One of the orders of the page: it is open for a roll, or it will be. */
interface Listed { order_number: string; rolling?: Order; next?: QueueOrder }

/** The orders that a booster can take: first the ones that are open for a roll, and then the ones that will be. */
export default function QueuePage() {
  const { isAuthenticated, user } = useAuth()
  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))

  const rolling = useQuery({
    queryKey: ['rolling-orders'],
    queryFn: () => ordersApi.getActiveRolls(),
    enabled,
    refetchInterval: 10000,
  })
  const queue = useQuery({
    queryKey: ['orders', 'queue'],
    queryFn: () => ordersApi.getQueue(),
    enabled,
    refetchInterval: 15000,
  })
  const { data: recommendedData, isLoading: isRecLoading } = useQuery({
    queryKey: ['booster-recommended'],
    queryFn: () => ordersApi.getRecommended(),
    enabled,
    staleTime: 60000,
    refetchInterval: 30000,
  })

  const openForRoll: Order[] = rolling.data?.data ?? []
  // The list of before can still have an order that has just opened
  const comingNext: QueueOrder[] = (queue.data?.data ?? []).filter(({ id }) => !openForRoll.some((order) => order.id === id))
  const recommendedOrders = recommendedData?.data ?? []
  const { opened, open, close } = useOpenedOrder<Listed>([
    ...openForRoll.map((order) => ({ order_number: order.order_number, rolling: order })),
    ...comingNext.map((order) => ({ order_number: order.order_number, next: order })),
  ], rolling.isFetching || queue.isFetching)
  const number = opened?.order_number

  const failed = [rolling, queue].find((query) => query.isLoadingError)
  const isEmpty = openForRoll.length + comingNext.length === 0

  return (
    <>
      <SayWhatYouBoost className={`mb-6 ${opened ? 'max-lg:hidden' : ''}`} />
      <ListAndDetail
        opened={number}
        onBack={close}
        list={<>
          <div className="card p-4">
            <PageTitle className="mb-4" />
            {/* If one of the lists cannot be read, the other one is still good */}
            {failed && <FailedQuery query={failed} what={failed === rolling ? 'the orders that are open for a roll' : 'the orders that come next'} />}
            {isEmpty && (rolling.isLoading || queue.isLoading) ? <BoosterPageSkeleton />
              : isEmpty ? !failed && (
                <EmptyState variant="rolling" title="No Orders Available" description="No orders available right now. Check back soon!" />
              ) : failed !== rolling && (
                <div className={failed ? 'mt-4' : ''}>
                  <OrderGroup name="Open for roll" count={openForRoll.length} icon={orderStatus('rolling').icon} tone="purple">
                    {openForRoll.length === 0 && <p className="text-sm text-gray-400">No order is open for a roll now.</p>}
                    {openForRoll.map((order) => (
                      <OrderRow
                        key={order.id} number={order.order_number} name={soldAs(order)} about={`${order.character_realm} (${order.region.toUpperCase()})`}
                        gold={payoutEach(order.my_payout ?? 0, order.required_boosters)} tone="purple"
                        isOpen={number === order.order_number} onOpen={() => open(order.order_number)}
                      >
                        {order.required_boosters > 1 && <span className="block text-xs text-purple-300 mt-1">Leader roll · Team of {order.required_boosters}</span>}
                        <span className="flex items-center justify-between gap-2 text-xs text-gray-500 mt-2">
                          {order.roll_ends_at && <span>Time left: <RollCountdown endTime={order.roll_ends_at} /></span>}
                          <span className="ml-auto">{counted(order.roll_count || 0, 'roll')}</span>
                        </span>
                      </OrderRow>
                    ))}
                  </OrderGroup>
                </div>
              )}
          </div>

          {isRecLoading && (
            <div className="bg-wow-accent rounded-lg p-5 animate-pulse" data-testid="recommendations-skeleton">
              <div className="h-4 bg-gray-700 rounded w-40 mb-4" />
              <div className="space-y-3">
                <div className="h-16 bg-midnight-void/50 rounded-lg" />
                <div className="h-16 bg-midnight-void/50 rounded-lg" />
              </div>
            </div>
          )}
          {!isRecLoading && <RecommendedOrders orders={recommendedOrders} onOrderClick={open} />}

          {comingNext.length > 0 && (
            <div className="card p-4">
              <OrderGroup name="Coming next" count={comingNext.length} tone="blue">
                {comingNext.map((order) => (
                  <OrderRow
                    key={order.id} number={order.order_number} name={soldAs(order)} about={`${order.character_name}-${order.character_realm}`}
                    gold={payoutEach(order.payout_gold, order.required_boosters)} corner={<span className="text-xs text-wow-gold">{orderPrice(order)}</span>} tone="blue"
                    isOpen={number === order.order_number} onOpen={() => open(order.order_number)}
                  >
                    <span className="flex items-center justify-between gap-2 text-xs text-gray-500 mt-2">
                      <span className="flex items-center gap-2">
                        <span className="px-1.5 py-0.5 rounded bg-gray-700 text-gray-300 uppercase">
                          {order.region}
                        </span>
                        <FactionIcon faction={order.faction} />
                        {order.estimated_minutes != null && (
                          <span>{formatDuration(order.estimated_minutes)}</span>
                        )}
                      </span>
                      <span>{timeAgo(order.created_at)}</span>
                    </span>
                  </OrderRow>
                ))}
              </OrderGroup>
            </div>
          )}
        </>}
      >
        {opened?.rolling ? <OrderDetailPanel key={opened.rolling.id} selectedOrder={opened.rolling} userId={user!.id} />
          : opened?.next && <QueueOrderDetail order={opened.next} />}
      </ListAndDetail>
    </>
  )
}

function QueueOrderDetail({ order }: { order: QueueOrder }) {
  const filledTotal = order.filled_roles
    ? Object.values(order.filled_roles).reduce((s, n) => s + n, 0)
    : 0
  const requiredTotal = order.required_roles
    ? Object.values(order.required_roles).reduce((s, n) => s + n, 0)
    : 0

  return (
    <div className="card p-6">
      <div className="flex items-start justify-between gap-4 mb-6">
        <div className="min-w-0 break-words">
          <h2 className="text-xl font-bold text-wow-gold">{order.order_number}</h2>
          <p className="text-gray-400">{soldAs(order)}</p>
          {order.service_category && (
            <span className="text-xs px-2 py-0.5 rounded bg-purple-500/20 text-purple-400 mt-1 inline-block">
              {categoryName(order.service_category)}
            </span>
          )}
        </div>
        <StatusBadge status={order.status} size="md" />
      </div>

      <div className="grid grid-cols-2 gap-4 text-sm [&_.font-medium]:break-words">
        <div>
          <span className="text-gray-500">Character:</span>
          <div className="font-medium">{order.character_name}</div>
        </div>
        <div>
          <span className="text-gray-500">Realm:</span>
          <div className="font-medium">{order.character_realm}</div>
        </div>
        <div>
          <span className="text-gray-500">Region:</span>
          <div className="font-medium uppercase">{order.region}</div>
        </div>
        <div>
          <span className="text-gray-500">Faction:</span>
          <div className="font-medium capitalize">{order.faction}</div>
        </div>
        <div>
          <span className="text-gray-500">Total Gold:</span>
          <div className="font-medium text-wow-gold">{orderPrice(order)}</div>
        </div>
        <div>
          <span className="text-gray-500">Your Payout:</span>
          <div className="font-medium text-green-400">{payoutEach(order.payout_gold, order.required_boosters)}</div>
        </div>
        {order.estimated_minutes != null && (
          <div>
            <span className="text-gray-500">Est. Duration:</span>
            <div className="font-medium">{formatDuration(order.estimated_minutes)}</div>
          </div>
        )}
        {order.required_boosters > 1 && (
          <div>
            <span className="text-gray-500">Boosters Needed:</span>
            <div className="font-medium">{order.required_boosters}</div>
          </div>
        )}
        {order.required_roles && (
          <div className="col-span-2">
            <span className="text-gray-500">Roles Required:</span>
            <div className="flex flex-wrap items-center gap-2 mt-1">
              {Object.entries(order.required_roles).map(([role, count]) => {
                const filled = order.filled_roles?.[role] ?? 0
                return (
                  <span
                    key={role}
                    className="bg-purple-500/20 text-xs px-2 py-1 rounded text-purple-300"
                  >
                    {ROLE_DISPLAY[role] || role} x{count}
                    {filled > 0 && (
                      <span className="text-green-400 ml-1">({filled} filled)</span>
                    )}
                  </span>
                )
              })}
              <span className="text-xs text-gray-500">
                {filledTotal}/{requiredTotal} slots filled
              </span>
            </div>
          </div>
        )}
        <div className="col-span-2">
          <span className="text-gray-500">Created:</span>
          <div className="font-medium">
            {formatDateTime(order.created_at)}
          </div>
        </div>
      </div>

      <div className="mt-6 p-4 bg-blue-500/10 border border-blue-500/30 rounded-lg">
        <p className="text-sm text-gray-300">
          When it opens for a roll, the buttons to roll are here. The highest roll {order.required_boosters > 1 ? 'leads the team' : 'gets the order'}.
        </p>
      </div>
    </div>
  )
}
