import { dayBegins, dayOf, formatGold, formatPercent } from '../../utils/format'
import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Package, Calendar, Clock, Coins, Minus, ArrowUp, ArrowDown } from 'lucide-react'
import { motion, Variants } from 'framer-motion'
import { adminApi } from '../../services/api'
import type { LucideIcon } from 'lucide-react'
import HelpTooltip from './shared/HelpTooltip'
import StatusBadge from '../ui/StatusBadge'
import { FailedQuery } from '../ui/QueryError'

/** When the day of whoever looks began. */
const midnight = () => dayBegins(dayOf(new Date()))

/** As an order goes through them. */
const STATUSES = ['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled']

/** How much something went up or down since the same thing before. Nothing before has no percentage. */
function Trend({ now, before }: { now: number; before: number }) {
  if (!before) return null
  const percent = ((now - before) / Math.abs(before)) * 100
  if (Math.abs(percent) < 1) return <Minus size={14} className="text-gray-500" />
  const Icon = percent > 0 ? ArrowUp : ArrowDown
  return (
    <div className={`flex items-center gap-0.5 ${percent > 0 ? 'text-green-400' : 'text-red-400'}`}>
      <Icon size={14} />
      <span className="text-xs font-medium">{formatPercent(Math.round(percent), true)}</span>
    </div>
  )
}

interface StatCardProps {
  label: string
  value: string | number
  icon: LucideIcon
  color: string
  trend?: React.ReactNode
  /** What the trend compares it with. */
  note?: string
  helpText?: string
}

function StatCard({ label, value, icon: Icon, color, trend, note, helpText }: StatCardProps) {
  return (
    <motion.div
      whileHover={{ y: -2, scale: 1.01 }}
      className="bg-wow-card border border-midnight-purple/20 hover:border-midnight-ethereal/40 shadow-lg rounded-xl px-3 py-2.5 sm:px-4 sm:py-4 flex items-start sm:items-center gap-2 sm:gap-4 transition-all duration-300 relative overflow-hidden group"
    >
      <div className="absolute inset-0 bg-gradient-to-br from-white/5 to-transparent opacity-0 group-hover:opacity-100 transition-opacity duration-300 pointer-events-none" />
      <div className={`hidden sm:block p-2 rounded-lg bg-midnight-deep/50 text-gray-400 group-hover:${color} transition-colors duration-300 shrink-0`}>
        <Icon className="w-5 h-5" />
      </div>
      <div className="min-w-0 flex-1 relative z-10">
        <div className="text-[10px] sm:text-xs text-midnight-silver/70 uppercase tracking-wider font-semibold mb-0.5 flex items-center gap-1 leading-tight">
          <span>{label}</span>
          {helpText && <span className="hidden sm:inline-flex"><HelpTooltip content={helpText} size={12} /></span>}
        </div>
        <div className="flex flex-wrap items-center gap-x-2">
          <div className={`text-sm sm:text-xl font-bold ${color}`}>{value}</div>
          {trend}
        </div>
        {note && <div className="text-xs text-gray-500">{note}</div>}
      </div>
    </motion.div>
  )
}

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

  const containerVariants: Variants = {
    hidden: { opacity: 0 },
    visible: {
      opacity: 1,
      transition: {
        staggerChildren: 0.1
      }
    }
  }

  const itemVariants: Variants = {
    hidden: { opacity: 0, y: 10 },
    visible: { opacity: 1, y: 0, transition: { duration: 0.4, ease: "easeOut" } }
  }

  return (
    <section aria-labelledby="key-metrics" data-walkthrough="stats-bar" className="grid grid-cols-1 lg:grid-cols-3 gap-4">
      <div className="lg:col-span-2">
        <h2 id="key-metrics" className="text-lg font-bold mb-3">Key Metrics</h2>
        <motion.div
          variants={containerVariants}
          initial="hidden"
          animate="visible"
          className="grid grid-cols-2 gap-2 sm:gap-4"
        >
          <motion.div variants={itemVariants}>
            <StatCard
              label="Total Orders"
              value={stats ? stats.total_orders : '—'}
              icon={Package}
              color="text-wow-gold"
              helpText="All-time order count across every status."
            />
          </motion.div>
          <motion.div variants={itemVariants}>
            <StatCard
              label="Today"
              value={stats ? stats.orders_today : '—'}
              icon={Calendar}
              color="text-blue-400"
              helpText="Orders created since midnight, on your clock."
            />
          </motion.div>
          <motion.div variants={itemVariants}>
            <StatCard
              label="Pending"
              value={stats ? stats.orders_by_status?.pending || 0 : '—'}
              icon={Clock}
              color="text-yellow-400"
              helpText="Orders awaiting payment confirmation."
            />
          </motion.div>
          <motion.div variants={itemVariants}>
            <StatCard
              label="Platform Earnings"
              value={stats && Number.isFinite(stats.total_gold_earned) ? formatGold(stats.total_gold_earned) : '—'}
              icon={Coins}
              color="text-green-400"
              helpText="Platform's net earnings (all-time) after what boosters, advertisers and affiliates earn, and the rewards of the customers."
            />
          </motion.div>
        </motion.div>
        {/* Apart from the totals: a figure of always does not go up or down in a week */}
        <div role="group" aria-labelledby="last-7-days" className="mt-4">
          <h3 id="last-7-days" className="text-sm font-semibold text-gray-400 mb-2">Last 7 days</h3>
          <div className="grid grid-cols-2 gap-2 sm:gap-4">
            <StatCard
              label="New Orders"
              value={week ? week.orders.now : '—'}
              icon={Package}
              color="text-wow-gold"
              helpText="Orders created in the last 7 days."
              trend={week && <Trend {...week.orders} />}
              note={week && `${week.orders.before} in the 7 days before`}
            />
            <StatCard
              label="Platform Earnings"
              value={week ? formatGold(week.earnings.now) : '—'}
              icon={Coins}
              color="text-green-400"
              helpText="The same as above, of the orders completed in the last 7 days and of what was given in them."
              trend={week && <Trend {...week.earnings} />}
              note={week && `${formatGold(week.earnings.before)} in the 7 days before`}
            />
          </div>
        </div>
      </div>
      <div className="card p-4">
        <h2 id="orders-by-status" className="text-lg font-bold mb-2">Orders by Status</h2>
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
            {stats.total_orders === 0 && <li className="text-sm text-gray-400">No orders yet.</li>}
          </ul>
        )}
      </div>
    </section>
  )
}

export default AdminStatsBar
