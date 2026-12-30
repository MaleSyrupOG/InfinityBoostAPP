import PageTitle from '../../components/PageTitle'
import { formatDate, formatGold, payoutEach } from '../../utils/format'
import { useEffect, useState } from 'react'
import { keepPreviousData, useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import { ordersApi, AssignedOrder, CompletedJob, Order } from '../../services/api'
import { toast } from 'sonner'
import { ROUTES } from '../../constants/routes'
import ListAndDetail from './shared/ListAndDetail'
import OrderDetailPanel from './shared/OrderDetailPanel'
import { OrderGroup, OrderRow, type Tone } from './shared/OrderRow'
import { useOpenedOrder } from './shared/useOpenedOrder'
import WaitingOrder, { WaitingRow } from './shared/WaitingOrder'
import EmptyState from '../../components/EmptyState'
import StarRating from '../../components/StarRating'
import { FailedQuery } from '../../components/ui/QueryError'
import StatusBadge from '../../components/ui/StatusBadge'
import { dismissAssigned, dismissInvitation } from '../../utils/liveNotices'
import { orderStatus, soldAs } from '../../utils/status'
import { apiReason } from '../../utils/apiError'

/** How many of the completed ones are there at first, and how many more each time. */
const COMPLETED_AT_ONCE = 10
/** The API gives no more than these in one answer (get_my_completed). */
const MOST_COMPLETED = 1000

/** One of the orders of the page: it waits for their answer, it is theirs, or they completed it. */
interface Listed { order_number: string; waiting?: AssignedOrder; order?: Order; job?: CompletedJob }

const placeOf = ({ character_name, character_realm }: { character_name: string | null; character_realm: string | null }) => `${character_name}-${character_realm}`

/** The orders of a booster: the ones that wait for their answer, the ones that they do now and the ones that they completed. */
export default function MyOrdersPage() {
  const { user, isAuthenticated } = useAuth()
  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))

  const waiting = useQuery({
    queryKey: ['orders', 'assigned'],
    queryFn: () => ordersApi.getAssigned(),
    enabled,
    refetchInterval: 10000,
  })
  const confirmed = useQuery({
    queryKey: ['booster-orders', 'confirmed'],
    queryFn: () => ordersApi.list({ status: 'confirmed', booster_orders: true, page_size: 100 }),
    enabled,
    refetchInterval: 30000,
  })
  const inProgress = useQuery({
    queryKey: ['booster-orders', 'in_progress'],
    queryFn: () => ordersApi.list({ status: 'in_progress', booster_orders: true, page_size: 100 }),
    enabled,
    refetchInterval: 30000,
  })
  const [shown, setShown] = useState(COMPLETED_AT_ONCE)
  // The ones that are there are one request, and not one for each time that somebody asked for more: every live message reads them again
  const completed = useQuery({
    queryKey: ['booster-orders', 'completed', shown],
    queryFn: () => ordersApi.getMyCompleted({ page: 1, page_size: shown }),
    placeholderData: keepPreviousData,
    enabled,
    refetchInterval: 30000,
  })

  const waitingOrders: AssignedOrder[] = waiting.data?.data ?? []
  // Whoever wins a roll has the order already, and it is not theirs until they accept it. The order says it too: the other list can fail, or be older
  const confirmedOrders: Order[] = (confirmed.data?.data?.orders ?? []).filter(({ id, order_boosters }: Order) => (
    !waitingOrders.some((order) => order.id === id) && !order_boosters?.some((place) => place.booster_id === user?.id && place.status === 'invited')
  ))
  const playingOrders: Order[] = inProgress.data?.data?.orders ?? []
  const jobs = completed.data?.data.jobs ?? []
  const completedTotal = completed.data?.data.total ?? 0

  const lists = [waiting, confirmed, inProgress, completed]
  const { opened, open, close } = useOpenedOrder<Listed>([
    ...[...playingOrders, ...confirmedOrders].map((order) => ({ order_number: order.order_number, order })),
    ...waitingOrders.map((order) => ({ order_number: order.order_number, waiting: order })),
    ...jobs.filter(({ run_number }) => !run_number).map((job) => ({ order_number: job.order_number, job })),
  ], lists.some((list) => list.isFetching))
  const finished = useQuery({
    queryKey: ['order', opened?.job?.order_id],
    queryFn: () => ordersApi.get(opened!.job!.order_id),
    enabled: !!opened?.job,
  })

  // Whoever is here, or opens an order, has seen it: the pop-up would only be in the way.
  const number = opened?.order_number
  useEffect(() => {
    dismissAssigned()
    dismissInvitation()
  }, [number])

  const failed = lists.find((list) => list.isLoadingError)
  const isLoading = lists.some((list) => list.isLoading)
  const isEmpty = waitingOrders.length + confirmedOrders.length + playingOrders.length + jobs.length === 0
  const order = opened?.order ?? (opened?.job && finished.data?.data as Order | undefined)

  const rowOf = (one: Order, tone: Tone) => (
    <OrderRow
      key={one.id} number={one.order_number} name={soldAs(one)} about={`${placeOf(one)} (${one.region.toUpperCase()})`}
      gold={payoutEach(one.my_payout ?? 0, one.required_boosters)} tone={tone} isOpen={number === one.order_number} onOpen={() => open(one.order_number)}
      corner={one.status === 'confirmed' && (one.required_boosters > 1
        ? <StatusBadge kind="assembly" status={one.assembly_status ?? 'assembling'} />
        : <StatusBadge status={one.status} />)}
    />
  )

  return (
    <ListAndDetail
      opened={number}
      onBack={close}
      list={
        <div className="card p-4">
          <PageTitle className="mb-4" />
          {isLoading && isEmpty && (
            <div className="text-center py-8 text-gray-400">Loading...</div>
          )}
          {failed ? <FailedQuery query={failed} what="your orders" /> : !isLoading && isEmpty && (
            <EmptyState
              variant="orders"
              title="No Orders Yet"
              description="No order waits for you. Look in Available Orders for one."
            />
          )}

          <div className="space-y-6">
            {waitingOrders.length > 0 && (
              <OrderGroup name="Waiting for your answer" count={waitingOrders.length} tone="amber">
                {waitingOrders.map((one) => (
                  <WaitingRow key={one.id} order={one} isOpen={number === one.order_number} onOpen={() => open(one.order_number)} />
                ))}
              </OrderGroup>
            )}
            {confirmedOrders.length > 0 && (
              <OrderGroup name="Assigned" count={confirmedOrders.length} icon={'\uD83D\uDEE0\uFE0F'} tone="blue">
                {confirmedOrders.map((one) => rowOf(one, 'blue'))}
              </OrderGroup>
            )}
            {playingOrders.length > 0 && (
              <OrderGroup name={orderStatus('in_progress').label} count={playingOrders.length} icon={orderStatus('in_progress').icon} tone="orange">
                {playingOrders.map((one) => rowOf(one, 'orange'))}
              </OrderGroup>
            )}
            {jobs.length > 0 && (
              <OrderGroup name={orderStatus('completed').label} count={completedTotal} icon={orderStatus('completed').icon} tone="green">
                {jobs.map((job) => (
                  <OrderRow
                    key={job.order_number} number={job.order_number} name={job.service_name}
                    about={!job.run_number && placeOf(job)}
                    gold={`+${formatGold(job.gold_amount)}`} tone="green" isOpen={number === job.order_number}
                    {...(job.run_number ? { to: ROUTES.boosterRaidRun(job.run_number) } : { onOpen: () => open(job.order_number) })}
                    corner={<StatusBadge kind="earning" status={job.status} />}
                  >
                    <span className="flex items-center justify-between gap-2 text-xs text-gray-500 mt-2">
                      <span>{job.completed_at && formatDate(job.completed_at)}</span>
                      {job.rating !== null && <span role="img" aria-label={`${job.rating} of 5 stars`}><StarRating rating={job.rating} /></span>}
                    </span>
                  </OrderRow>
                ))}
                {(completed.isPlaceholderData || shown < Math.min(completedTotal, MOST_COMPLETED)) && (
                  <button
                    type="button"
                    onClick={() => setShown(shown + COMPLETED_AT_ONCE)}
                    disabled={completed.isPlaceholderData}
                    className="w-full min-h-[44px] text-sm text-gray-400 hover:text-white transition-colors disabled:opacity-50"
                  >
                    {completed.isPlaceholderData ? 'Loading...' : 'Show more'}
                  </button>
                )}
              </OrderGroup>
            )}
          </div>
        </div>
      }
    >
      {opened?.waiting ? <WaitingOrder key={opened.waiting.id} order={opened.waiting} />
        : order ? (
          <>
            {order.status === 'confirmed' && order.required_boosters === 1 && <StartOrder order={order} />}
            <OrderDetailPanel key={order.id} selectedOrder={order} userId={user!.id} />
          </>
        ) : finished.isLoadingError ? <FailedQuery query={finished} what="this order" />
          : <div className="card p-6 text-gray-400">Loading...</div>}
    </ListAndDetail>
  )
}

/** An admin named them for it, so there is nothing to accept. */
function StartOrder({ order }: { order: Order }) {
  const queryClient = useQueryClient()
  const startOrder = useMutation({
    mutationFn: () => ordersApi.acceptAssignment(order.id),
    onError: (error) => toast.error(apiReason(error, 'Could not start this order.')),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
      queryClient.invalidateQueries({ queryKey: ['orders', 'assigned'] })
    },
  })
  return (
    <div className="card mb-4 p-4 flex flex-wrap gap-3 justify-between items-center">
      <div>
        <h3 className="font-semibold text-wow-gold">Ready to start</h3>
        <p className="text-sm text-gray-400">Start this order to begin tracking your progress.</p>
      </div>
      <button
        className="btn-primary disabled:opacity-50"
        onClick={() => startOrder.mutate()}
        disabled={startOrder.isPending}
      >
        {startOrder.isPending ? 'Starting…' : 'Start Order'}
      </button>
    </div>
  )
}
