import { useQuery } from '@tanstack/react-query'
import { customerApi, customerExperienceApi } from '../services/api'
import type { Order, OrderProgress, OrderTransitionHistory } from '../services/api'
import { formatDateTime, formatDuration, formatPercent } from '../utils/format'
import OrderProgressTracker from './OrderProgressTracker'

/** How an order goes, for whoever follows it: the line of its steps, the time that is left and what its booster wrote. `isTheirs`: they bought
 *  it, so they hear when it is done. */
export default function FollowOrder({ order, history, isTheirs }: { order: Order; history: OrderTransitionHistory[]; isTheirs: boolean }) {
  const isPlaying = order.status === 'in_progress'
  const { data: eta } = useQuery({
    queryKey: ['eta', order.id],
    queryFn: () => customerExperienceApi.getETA(order.id),
    enabled: isPlaying,
    refetchInterval: 60_000,  // it is less each minute
  })
  const { data: written } = useQuery({
    queryKey: ['order-progress', order.id],
    queryFn: async () => (await customerApi.getOrderProgress(order.id)).data as OrderProgress[],
    enabled: isPlaying || order.status === 'completed',
  })
  const left = isPlaying ? eta?.data.remaining_minutes : null
  const updates = order.status === 'cancelled' ? [] : [...(written ?? [])].reverse()  // the last one first

  return (
    <>
      <OrderProgressTracker order={order} history={history} />
      <div className="mt-4 space-y-1 text-sm md:text-center empty:hidden">
        {!!left && <p className="text-gray-300">Time left: <span className="font-medium text-wow-gold">{formatDuration(left)}</span></p>}
        {isPlaying && isTheirs && <p className="text-gray-400">You'll be notified when it's completed.</p>}
      </div>
      {updates.length > 0 && (
        <section aria-labelledby="progress-updates" className="mt-6">
          <h3 id="progress-updates" className="text-base sm:text-lg font-bold mb-3">Progress Updates</h3>
          <ul className="space-y-3">
            {updates.map((update) => (
              <li key={update.id} className="bg-midnight-void/50 rounded-lg p-3 text-sm">
                <div className="flex justify-between gap-3 text-gray-400">
                  <span className="min-w-0 break-words">{update.booster_name} · {formatDateTime(update.created_at)}</span>
                  {update.progress_percent !== null && <span className="font-bold text-wow-gold">{formatPercent(update.progress_percent)}</span>}
                </div>
                <p className="mt-1 text-white break-words">{update.message}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}
