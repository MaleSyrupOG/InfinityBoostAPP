import { useQuery } from '@tanstack/react-query'
import { Package, Dice6, CheckCircle } from 'lucide-react'
import { ordersApi } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import type { LucideIcon } from 'lucide-react'

interface StatCardProps {
  label: string
  value: string | number
  icon: LucideIcon
  color: string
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
    </div>
  )
}

function BoosterStatsBar() {
  const { isAuthenticated, user } = useAuth()
  const enabled = isAuthenticated && (user?.role === 'booster' || user?.role === 'admin')

  const { data: inProgressData } = useQuery({
    queryKey: ['booster-orders', 'in_progress'],
    queryFn: () => ordersApi.list({ status: 'in_progress', my_orders: true }),
    enabled,
  })

  const { data: completedData } = useQuery({
    queryKey: ['booster-orders', 'completed'],
    queryFn: () => ordersApi.list({ status: 'completed', my_orders: true }),
    enabled,
  })

  const { data: rollingData } = useQuery({
    queryKey: ['rolling-orders'],
    queryFn: () => ordersApi.getActiveRolls(),
    enabled,
    refetchInterval: 5000,
  })

  const activeCount = inProgressData?.data?.orders?.length ?? 0
  const rollingCount = rollingData?.data?.length ?? 0
  const completedCount = completedData?.data?.orders?.length ?? 0

  return (
    <div className="px-6 py-3 border-b border-wow-accent/30">
      <div className="grid grid-cols-3 gap-3">
        <StatCard
          label="Active"
          value={activeCount}
          icon={Package}
          color="text-wow-gold"
        />
        <StatCard
          label="Rolling"
          value={rollingCount}
          icon={Dice6}
          color="text-purple-400"
        />
        <StatCard
          label="Completed"
          value={completedCount}
          icon={CheckCircle}
          color="text-green-400"
        />
      </div>
    </div>
  )
}

export default BoosterStatsBar
