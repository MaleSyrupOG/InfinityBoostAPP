import { formatGold } from '../../utils/format'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Package, Calendar, Clock, Coins, Minus, ArrowUp, ArrowDown } from 'lucide-react'
import { motion, Variants } from 'framer-motion'
import { adminApi, analyticsApi } from '../../services/api'
import type { LucideIcon } from 'lucide-react'
import HelpTooltip from './shared/HelpTooltip'

interface TrendIndicatorProps {
  currentValue: number
  previousValue: number
  invertPolarity?: boolean
}

function TrendIndicator({ currentValue, previousValue, invertPolarity = false }: TrendIndicatorProps) {
  if (previousValue === 0) {
    return <Minus size={14} className="text-gray-500" />
  }

  const changePercent = ((currentValue - previousValue) / previousValue) * 100

  if (Math.abs(changePercent) < 1) {
    return <Minus size={14} className="text-gray-500" />
  }

  const isUp = changePercent > 0
  const isPositive = invertPolarity ? !isUp : isUp
  const Icon = isUp ? ArrowUp : ArrowDown
  const colorClass = isPositive ? 'text-green-400' : 'text-red-400'
  const formatted = `${isUp ? '+' : ''}${changePercent.toFixed(1)}%`

  return (
    <div className={`flex items-center gap-0.5 ${colorClass}`}>
      <Icon size={14} />
      <span className="text-xs font-medium">{formatted}</span>
    </div>
  )
}

interface StatCardProps {
  label: string
  value: string | number
  icon: LucideIcon
  color: string
  trend?: React.ReactNode
  helpText?: string
}

function StatCard({ label, value, icon: Icon, color, trend, helpText }: StatCardProps) {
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
        <div className="flex items-center gap-2">
          <div className={`text-sm sm:text-xl font-bold ${color}`}>{value}</div>
          <div className="shrink-0">
            {trend ?? <Minus size={14} className="text-gray-500" />}
          </div>
        </div>
      </div>
    </motion.div>
  )
}

function AdminStatsBar() {
  const [trendPeriod, setTrendPeriod] = useState<'week' | 'month'>('week')

  const periodDays = trendPeriod === 'week' ? 7 : 30

  const { data: statsData } = useQuery({
    queryKey: ['admin-stats'],
    queryFn: () => adminApi.getStats(),
    refetchInterval: 10_000,
    refetchIntervalInBackground: false,
    staleTime: 5_000,
  })

  const { data: trendCurrent } = useQuery({
    queryKey: ['admin-trend-current', periodDays],
    queryFn: () => analyticsApi.getRevenue(periodDays),
    staleTime: 60_000,
  })

  const { data: trendDouble } = useQuery({
    queryKey: ['admin-trend-double', periodDays * 2],
    queryFn: () => analyticsApi.getRevenue(periodDays * 2),
    staleTime: 60_000,
  })

  // Undefined until the first answer and after a failed one: the cards then show a dash, not a zero.
  const stats: {
    total_orders: number
    orders_by_status?: Record<string, number>
    total_gold_earned: number
    orders_today: number
  } | undefined = statsData?.data

  const currentOrders = trendCurrent?.data?.total_orders ?? 0
  const currentRevenue = trendCurrent?.data?.total_revenue ?? 0
  const doubleOrders = trendDouble?.data?.total_orders ?? 0
  const doubleRevenue = trendDouble?.data?.total_revenue ?? 0
  const previousOrders = doubleOrders - currentOrders
  const previousRevenue = doubleRevenue - currentRevenue

  const dailyAverage = periodDays > 0 ? Math.round(currentOrders / periodDays) : 0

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
    <div data-walkthrough="stats-bar" className="px-3 py-2 sm:px-6 sm:py-4 border-b border-midnight-purple/20 bg-midnight-deep/30 backdrop-blur-md relative z-10">
      <div className="flex items-center justify-end mb-2 sm:mb-3">
        <select
          value={trendPeriod}
          onChange={(e) => setTrendPeriod(e.target.value as 'week' | 'month')}
          className="text-xs bg-wow-card border border-midnight-purple/30 text-midnight-silver rounded-lg px-3 py-1.5 focus:outline-none focus:border-wow-gold/50 focus:ring-1 focus:ring-wow-gold/30 transition-all cursor-pointer hover:border-midnight-purple/50"
        >
          <option value="week">vs Last Week</option>
          <option value="month">vs Last Month</option>
        </select>
      </div>
      <motion.div
        variants={containerVariants}
        initial="hidden"
        animate="visible"
        className="grid grid-cols-2 md:grid-cols-4 gap-2 sm:gap-4"
      >
        <motion.div variants={itemVariants}>
          <StatCard
            label="Total Orders"
            value={stats ? stats.total_orders : '—'}
            icon={Package}
            color="text-wow-gold"
            helpText="All-time order count across every status."
            trend={
              <TrendIndicator
                currentValue={currentOrders}
                previousValue={previousOrders}
              />
            }
          />
        </motion.div>
        <motion.div variants={itemVariants}>
          <StatCard
            label="Today"
            value={stats ? stats.orders_today : '—'}
            icon={Calendar}
            color="text-blue-400"
            helpText="Orders created today. Compared to daily average."
            trend={stats && (
              <TrendIndicator
                currentValue={stats.orders_today}
                previousValue={dailyAverage}
              />
            )}
          />
        </motion.div>
        <motion.div variants={itemVariants}>
          <StatCard
            label="Pending"
            value={stats ? stats.orders_by_status?.pending || 0 : '—'}
            icon={Clock}
            color="text-yellow-400"
            helpText="Orders awaiting payment confirmation. Lower is better."
            trend={
              <TrendIndicator
                currentValue={currentOrders}
                previousValue={previousOrders}
                invertPolarity
              />
            }
          />
        </motion.div>
        <motion.div variants={itemVariants}>
          <StatCard
            label="Platform Earnings"
            value={stats && Number.isFinite(stats.total_gold_earned) ? formatGold(stats.total_gold_earned) : '—'}
            icon={Coins}
            color="text-green-400"
            helpText="Platform's net earnings (all-time) after booster and advertiser payouts."
            trend={
              <TrendIndicator
                currentValue={currentRevenue}
                previousValue={previousRevenue}
              />
            }
          />
        </motion.div>
      </motion.div>
    </div>
  )
}

export default AdminStatsBar
