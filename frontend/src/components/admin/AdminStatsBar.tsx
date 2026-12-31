import { dayBegins, dayOf, formatGold } from '../../utils/format'
import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Package, Calendar, Clock, Coins } from 'lucide-react'
import { adminApi } from '../../services/api'
import BlockTitle from '../ui/BlockTitle'
import StatusBadge from '../ui/StatusBadge'
import StatCard, { StatCards, changeSince } from '../ui/StatCard'
import { FailedQuery } from '../ui/QueryError'

/** When the day of whoever looks began. */
const midnight = () => dayBegins(dayOf(new Date()))

/** As an order goes through them. */
const STATUSES = ['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled']

/** How the platform goes: the four numbers of the admins, the last 7 days, and how many orders there are in each status. Only for Command
 *  Center. */
function AdminStatsBar() {
  const [today, setToday] = useState(midnight)
  // A page that stays open goes on to the next day
  useEffect(() => {
    const timer = setInterval(() => setToday(midnight()), 60_000)
    return () => clearInterval(timer)
  }, [])

  const statsQuery = useQuery({
    queryKey: ['admin-stats', today],
    queryFn: () => adminApi.getStats(today),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    staleTime: 5_000,
  })

  // Undefined until the first answer and after a failed one: the cards then show a dash, not a zero.
  const stats = statsQuery.data?.data
  const week = stats?.last_7_days

  return (
    <section aria-labelledby="key-metrics" data-walkthrough="stats-bar" className="grid grid-cols-1 lg:grid-cols-3 gap-4">
      <div className="lg:col-span-2">
        <BlockTitle id="key-metrics">Key Metrics</BlockTitle>
        <StatCards>
          <StatCard label="Total Orders" value={stats?.total_orders} icon={Package} color="text-wow-gold" help="All-time order count across every status." />
          <StatCard label="Today" value={stats?.orders_today} icon={Calendar} color="text-blue-400" help="Orders created since midnight, on your clock." />
          <StatCard
            label="Pending" value={stats && (stats.orders_by_status?.pending || 0)} icon={Clock} color="text-yellow-400" help="Orders awaiting payment confirmation."
          />
          <StatCard
            label="Platform Earnings" icon={Coins} color="text-green-400"
            value={stats && Number.isFinite(stats.total_gold_earned) ? formatGold(stats.total_gold_earned) : undefined}
            help="Platform's net earnings (all-time) after what boosters, advertisers and affiliates earn, and the rewards of the customers."
          />
        </StatCards>
        {/* Apart from the totals: a figure of always does not go up or down in a week */}
        <div role="group" aria-labelledby="last-7-days" className="mt-4">
          <h3 id="last-7-days" className="text-sm font-semibold text-gray-400 mb-2">Last 7 days</h3>
          <StatCards>
            <StatCard
              label="New Orders" value={week?.orders.now} icon={Package} color="text-wow-gold" help="Orders created in the last 7 days."
              change={week && changeSince(week.orders)} note={week && `${week.orders.before} in the 7 days before`}
            />
            <StatCard
              label="Platform Earnings" value={week && formatGold(week.earnings.now)} icon={Coins} color="text-green-400"
              help="The same as above, of the orders completed in the last 7 days and of what was given in them."
              change={week && changeSince(week.earnings)} note={week && `${formatGold(week.earnings.before)} in the 7 days before`}
            />
          </StatCards>
        </div>
      </div>
      <div className="card p-4">
        <BlockTitle id="orders-by-status">Orders by Status</BlockTitle>
        {statsQuery.isLoadingError ? (
          <FailedQuery query={statsQuery} what="the statistics" />
        ) : !stats ? (
          <div className="h-40 bg-wow-accent/30 animate-pulse rounded" />
        ) : (
          <ul aria-labelledby="orders-by-status">
            {STATUSES.filter((status) => stats.orders_by_status?.[status]).map((status) => (
              <li key={status} className="flex items-center justify-between py-2 border-b border-gray-700 last:border-0">
                <StatusBadge status={status} />
                <span className="font-bold">{stats.orders_by_status?.[status]}</span>
              </li>
            ))}
            {stats.total_orders === 0 && <li className="text-sm text-gray-400">No orders yet</li>}
          </ul>
        )}
      </div>
    </section>
  )
}

export default AdminStatsBar
