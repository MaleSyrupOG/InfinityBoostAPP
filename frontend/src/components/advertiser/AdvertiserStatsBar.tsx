import { useQuery } from '@tanstack/react-query'
import { Package, CheckCircle, Coins, Wallet } from 'lucide-react'
import { advertiserApi } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { formatGold } from '../../pages/advertiser/shared/advertiserHelpers'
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

function AdvertiserStatsBar() {
  const { isAuthenticated, user } = useAuth()

  const hasAccess = isAuthenticated && (
    user?.role === 'advertiser' || user?.role === 'admin' ||
    (user?.discord_roles && JSON.parse(user.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID))
  )

  const { data: earningsData } = useQuery({
    queryKey: ['advertiser-earnings'],
    queryFn: () => advertiserApi.getEarnings(),
    enabled: hasAccess,
  })

  const earnings = earningsData?.data

  return (
    <div className="px-6 py-3 border-b border-wow-accent/30">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard
          label="Total Orders"
          value={earnings?.total_orders ?? 0}
          icon={Package}
          color="text-wow-gold"
        />
        <StatCard
          label="Completed"
          value={earnings?.completed_orders ?? 0}
          icon={CheckCircle}
          color="text-green-400"
        />
        <StatCard
          label="Earnings (30%)"
          value={formatGold(earnings?.total_earnings ?? 0)}
          icon={Coins}
          color="text-wow-gold"
        />
        <StatCard
          label="Unpaid"
          value={formatGold(earnings?.unpaid ?? 0)}
          icon={Wallet}
          color="text-yellow-400"
        />
      </div>
    </div>
  )
}

export default AdvertiserStatsBar
