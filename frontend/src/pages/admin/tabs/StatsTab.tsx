import { useQuery } from '@tanstack/react-query'
import { adminApi } from '../../../services/api'

const statusConfig: Record<string, { label: string; color: string }> = {
  pending: { label: 'Pending', color: 'text-yellow-400' },
  confirmed: { label: 'Confirmed', color: 'text-green-400' },
  rolling: { label: 'Rolling', color: 'text-purple-400' },
  in_progress: { label: 'In Progress', color: 'text-blue-400' },
  completed: { label: 'Completed', color: 'text-wow-gold' },
  cancelled: { label: 'Cancelled', color: 'text-red-400' },
}

const formatGold = (amount: number) => amount.toLocaleString()

export default function StatsTab() {
  const { data: statsData, isLoading } = useQuery({
    queryKey: ['admin-stats'],
    queryFn: () => adminApi.getStats(),
    staleTime: 60_000,
  })

  const stats = statsData?.data || {
    total_orders: 0,
    orders_by_status: {} as Record<string, number>,
    total_gold_earned: 0,
    orders_today: 0,
  }

  if (isLoading) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-6">
        <div className="card p-4 sm:p-6">
          <div className="h-6 w-40 bg-wow-accent/50 animate-pulse rounded mb-4" />
          <div className="space-y-3">
            {[...Array(5)].map((_, i) => (
              <div key={i} className="h-8 bg-wow-accent/30 animate-pulse rounded" />
            ))}
          </div>
        </div>
        <div className="card p-4 sm:p-6">
          <div className="h-6 w-24 bg-wow-accent/50 animate-pulse rounded mb-4" />
          <div className="h-12 w-48 bg-wow-accent/40 animate-pulse rounded mb-2" />
          <div className="h-4 w-56 bg-wow-accent/30 animate-pulse rounded" />
        </div>
      </div>
    )
  }

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-6">
      <div className="card p-4 sm:p-6">
        <h2 className="text-lg sm:text-xl font-bold mb-4">Orders by Status</h2>
        {Object.entries(stats.orders_by_status || {}).map(([status, count]) => (
          <div key={status} className="flex items-center justify-between py-2 border-b border-gray-700 last:border-0">
            <span className={statusConfig[status as keyof typeof statusConfig]?.color}>
              {statusConfig[status as keyof typeof statusConfig]?.label || status}
            </span>
            <span className="font-bold">{count as number}</span>
          </div>
        ))}
      </div>
      <div className="card p-4 sm:p-6">
        <h2 className="text-lg sm:text-xl font-bold mb-4">Revenue</h2>
        <div className="text-2xl sm:text-4xl font-bold text-wow-gold mb-2">
          {formatGold(stats.total_gold_earned)}g
        </div>
        <p className="text-sm sm:text-base text-gray-400">Total gold from completed orders</p>
      </div>
    </div>
  )
}
