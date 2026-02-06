import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Package, Calendar, Clock, Coins, Minus, ArrowUp, ArrowDown } from 'lucide-react'
import { adminApi, analyticsApi } from '../../services/api'
import type { LucideIcon } from 'lucide-react'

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
}

function formatGold(amount: number): string {
  return amount.toLocaleString()
}

function StatCard({ label, value, icon: Icon, color, trend }: StatCardProps) {
  return (
    <div className="bg-wow-accent/30 rounded-lg px-4 py-3 flex items-center gap-3">
      <div className="text-gray-500 shrink-0">
        <Icon size={16} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="text-xs text-gray-400">{label}</div>
        <div className={`text-lg font-bold ${color}`}>{value}</div>
      </div>
      <div className="shrink-0">
        {trend ?? <Minus size={14} className="text-gray-500" />}
      </div>
    </div>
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

  const stats = statsData?.data || {
    total_orders: 0,
    orders_by_status: {} as Record<string, number>,
    total_gold_earned: 0,
    orders_today: 0,
  }

  const currentOrders = trendCurrent?.data?.total_orders ?? 0
  const currentRevenue = trendCurrent?.data?.total_revenue ?? 0
  const doubleOrders = trendDouble?.data?.total_orders ?? 0
  const doubleRevenue = trendDouble?.data?.total_revenue ?? 0
  const previousOrders = doubleOrders - currentOrders
  const previousRevenue = doubleRevenue - currentRevenue

  const dailyAverage = periodDays > 0 ? Math.round(currentOrders / periodDays) : 0

  return (
    <div className="px-6 py-3 border-b border-wow-accent/30">
      <div className="flex items-center justify-end mb-2">
        <select
          value={trendPeriod}
          onChange={(e) => setTrendPeriod(e.target.value as 'week' | 'month')}
          className="text-xs bg-wow-accent/30 border border-wow-accent/30 text-gray-400 rounded px-2 py-1 focus:outline-none focus:border-wow-gold/50"
        >
          <option value="week">vs Last Week</option>
          <option value="month">vs Last Month</option>
        </select>
      </div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard
          label="Total Orders"
          value={stats.total_orders}
          icon={Package}
          color="text-wow-gold"
          trend={
            <TrendIndicator
              currentValue={currentOrders}
              previousValue={previousOrders}
            />
          }
        />
        <StatCard
          label="Today"
          value={stats.orders_today}
          icon={Calendar}
          color="text-blue-400"
          trend={
            <TrendIndicator
              currentValue={stats.orders_today}
              previousValue={dailyAverage}
            />
          }
        />
        <StatCard
          label="Pending"
          value={stats.orders_by_status?.pending || 0}
          icon={Clock}
          color="text-yellow-400"
          trend={
            <TrendIndicator
              currentValue={currentOrders}
              previousValue={previousOrders}
              invertPolarity
            />
          }
        />
        <StatCard
          label="Revenue"
          value={`${formatGold(stats.total_gold_earned)}g`}
          icon={Coins}
          color="text-green-400"
          trend={
            <TrendIndicator
              currentValue={currentRevenue}
              previousValue={previousRevenue}
            />
          }
        />
      </div>
    </div>
  )
}

export default AdminStatsBar
