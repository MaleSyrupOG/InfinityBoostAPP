import { useQuery } from '@tanstack/react-query'
import { Package, Calendar, Clock, Coins, Minus } from 'lucide-react'
import { adminApi } from '../../services/api'
import type { LucideIcon } from 'lucide-react'

interface StatCardProps {
  label: string
  value: string | number
  icon: LucideIcon
  color: string
}

function formatGold(amount: number): string {
  return amount.toLocaleString()
}

function StatCard({ label, value, icon: Icon, color }: StatCardProps) {
  return (
    <div className="bg-wow-accent/30 rounded-lg px-4 py-3 flex items-center gap-3">
      <div className="text-gray-500 shrink-0">
        <Icon size={16} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="text-xs text-gray-400">{label}</div>
        <div className={`text-lg font-bold ${color}`}>{value}</div>
      </div>
      <div className="text-gray-500 shrink-0">
        <Minus size={14} />
      </div>
    </div>
  )
}

function AdminStatsBar() {
  const { data: statsData } = useQuery({
    queryKey: ['admin-stats'],
    queryFn: () => adminApi.getStats(),
    refetchInterval: 10_000,
    refetchIntervalInBackground: false,
    staleTime: 5_000,
  })

  const stats = statsData?.data || {
    total_orders: 0,
    orders_by_status: {} as Record<string, number>,
    total_gold_earned: 0,
    orders_today: 0,
  }

  return (
    <div className="px-6 py-3 border-b border-wow-accent/30">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard
          label="Total Orders"
          value={stats.total_orders}
          icon={Package}
          color="text-wow-gold"
        />
        <StatCard
          label="Today"
          value={stats.orders_today}
          icon={Calendar}
          color="text-blue-400"
        />
        <StatCard
          label="Pending"
          value={stats.orders_by_status?.pending || 0}
          icon={Clock}
          color="text-yellow-400"
        />
        <StatCard
          label="Revenue"
          value={`${formatGold(stats.total_gold_earned)}g`}
          icon={Coins}
          color="text-green-400"
        />
      </div>
    </div>
  )
}

export default AdminStatsBar
