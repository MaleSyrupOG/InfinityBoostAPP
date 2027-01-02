import StatusBadge from '../../components/ui/StatusBadge'
import { FailedQuery } from '../../components/ui/QueryError'
import { counted, formatDuration, formatPercent, payoutEach, timeAgo } from '../../utils/format'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { useAskEvery } from '../../context/WebSocketContext'
import { hasRole } from '../../services/api/auth'
import { ordersApi, QueueOrder, RecommendedOrder, RollingOrder } from '../../services/api'
import { characterInRow } from './shared/boosterHelpers'
import ListAndDetail from './shared/ListAndDetail'
import OrderDetailPanel from './shared/OrderDetailPanel'
import OrderFacts, { OrderHeading } from './shared/OrderFacts'
import { GreyRows, OrderGroup, OrderRow } from './shared/OrderRow'
import { RollTimeLeft } from './shared/RollCountdown'
import { useOpenedOrder } from './shared/useOpenedOrder'
import EmptyState from '../../components/EmptyState'
import SayWhatYouBoost from '../../components/booster/SayWhatYouBoost'
import { soldAs } from '../../utils/status'

/** One of the orders of the page: it is open for a roll, or it will be. */
interface Listed { order_number: string; rolling?: RollingOrder; next?: QueueOrder }

/** Of an order for more than one booster: whoever wins the roll leads its team. */
const LeaderRoll = ({ boosters }: { boosters: number }) => (
  boosters > 1 ? <span className="block text-xs text-gray-300 mt-1">Leader roll · Team of {boosters}</span> : null
)

/** The orders that a booster can take: first the ones that are open for a roll, and then the ones that will be. */
export default function QueuePage() {
  const { isAuthenticated, user } = useAuth()
  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))

  const rolling = useQuery({
    queryKey: ['rolling-orders'],
    queryFn: () => ordersApi.getActiveRolls(),
    enabled,
    refetchInterval: useAskEvery(10000),
  })
  const queue = useQuery({
    queryKey: ['orders', 'queue'],
    queryFn: () => ordersApi.getQueue(),
    enabled,
    refetchInterval: useAskEvery(15000),
  })
  const { data: suits } = useQuery({
    queryKey: ['booster-recommended'],
    queryFn: () => ordersApi.getRecommended(),
    enabled,
    staleTime: 60000,
    refetchInterval: 30000,
  })

  const openForRoll: RollingOrder[] = rolling.data?.data ?? []
  // The ones that suit them go first, the best one before the others
  const recommended: RecommendedOrder[] = suits?.data ?? [], best = new Map(recommended.map(({ id }, place) => [id, place]))
  const placeOf = ({ id }: QueueOrder) => best.get(id) ?? recommended.length
  // The list of before can still have an order that has just opened
  const comingNext: QueueOrder[] = (queue.data?.data ?? []).filter(({ id }) => !openForRoll.some((order) => order.id === id)).sort((a, b) => placeOf(a) - placeOf(b))
  const { opened, open, close } = useOpenedOrder<Listed>([
    ...openForRoll.map((order) => ({ order_number: order.order_number, rolling: order })),
    ...comingNext.map((order) => ({ order_number: order.order_number, next: order })),
  ], rolling.isFetching || queue.isFetching)
  const number = opened?.order_number

  const failed = [rolling, queue].find((query) => query.isLoadingError)
  const count = openForRoll.length + comingNext.length, isEmpty = count === 0
  const isLoading = isEmpty && (rolling.isLoading || queue.isLoading)

  return (
    <ListAndDetail
      underTitle={<SayWhatYouBoost className="mt-6" />}
      opened={number}
      count={isLoading ? undefined : count}
      onBack={close}
      list={<>
        <div className="card p-4">
          {/* If one of the lists cannot be read, the other one is still good */}
          {failed && <FailedQuery query={failed} what={failed === rolling ? 'the orders that are open for a roll' : 'the orders that come next'} />}
          {isLoading ? <GreyRows />
            : isEmpty ? !failed && (
              <EmptyState variant="rolling" title="No Orders Available" description="The ones that open for a roll are shown here and in Discord." />
            ) : failed !== rolling && (
              <div className={failed ? 'mt-4' : ''}>
                <OrderGroup name="Open for roll" count={openForRoll.length} tone="purple">
                  {openForRoll.length === 0 && <p className="text-sm text-gray-400">No order is open for a roll now.</p>}
                  {openForRoll.map((order) => (
                    <OrderRow
                      key={order.id} number={order.order_number} name={soldAs(order)} about={characterInRow(order)}
                      gold={payoutEach(order.my_payout ?? 0, order.required_boosters)} tone="purple"
                      isOpen={number === order.order_number} onOpen={() => open(order.order_number)}
                    >
                      <LeaderRoll boosters={order.required_boosters} />
                      <span className="flex items-center justify-between gap-2 text-xs text-gray-400 mt-2">
                        {order.roll_ends_at && <RollTimeLeft endTime={order.roll_ends_at} />}
                        <span className="ml-auto">{counted(order.roll_count || 0, 'roll')}</span>
                      </span>
                    </OrderRow>
                  ))}
                </OrderGroup>
              </div>
            )}
        </div>

        {comingNext.length > 0 && (
          <div className="card p-4">
            <OrderGroup name="Coming next" count={comingNext.length} tone="blue">
              {comingNext.map((order) => {
                const suited = recommended[placeOf(order)]
                return (
                  <OrderRow
                    key={order.id} number={order.order_number} name={soldAs(order)} about={characterInRow(order)}
                    gold={payoutEach(order.payout_gold, order.required_boosters)} tone="blue"
                    isOpen={number === order.order_number} onOpen={() => open(order.order_number)}
                  >
                    <LeaderRoll boosters={order.required_boosters} />
                    {suited && (
                      <span className="block text-xs text-wow-gold mt-1">
                        Recommended for you, {formatPercent(suited.match_score)} match{suited.reasons.length > 0 && `: ${suited.reasons.join(', ')}`}
                      </span>
                    )}
                    <span className="flex items-center justify-between gap-2 text-xs text-gray-400 mt-2">
                      <span>{order.estimated_minutes != null && formatDuration(order.estimated_minutes)}</span>
                      <span>{timeAgo(order.created_at)}</span>
                    </span>
                  </OrderRow>
                )
              })}
            </OrderGroup>
          </div>
        )}
      </>}
    >
      {opened?.rolling ? <OrderDetailPanel key={opened.rolling.id} selectedOrder={opened.rolling} userId={user!.id} />
        : opened?.next && <QueueOrderDetail order={opened.next} />}
    </ListAndDetail>
  )
}

function QueueOrderDetail({ order }: { order: QueueOrder }) {
  return (
    <div className="card p-4 sm:p-6">
      <OrderHeading order={order}><StatusBadge status={order.status} size="md" /></OrderHeading>
      <OrderFacts order={order} payout={order.payout_gold} />
      <div className="mt-6 p-4 bg-blue-500/10 border border-blue-500/30 rounded-lg">
        <p className="text-sm text-gray-300">
          When it opens for a roll, the buttons to roll are here. The highest roll {order.required_boosters > 1 ? 'leads the team' : 'gets the order'}.
        </p>
      </div>
    </div>
  )
}
