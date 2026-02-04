const statusConfig: Record<string, { label: string; color: string }> = {
  pending: { label: 'Pending', color: 'text-yellow-400' },
  confirmed: { label: 'Confirmed', color: 'text-green-400' },
  rolling: { label: 'Rolling', color: 'text-purple-400' },
  in_progress: { label: 'In Progress', color: 'text-blue-400' },
  completed: { label: 'Completed', color: 'text-wow-gold' },
  cancelled: { label: 'Cancelled', color: 'text-red-400' },
}

const formatGold = (amount: number) => amount.toLocaleString()

export interface StatsTabProps {
  statsData: {
    total_orders: number
    orders_by_status: Record<string, number>
    total_gold_earned: number
    orders_today: number
  }
  isLoading: boolean
}

export default function StatsTab({ statsData, isLoading }: StatsTabProps) {
  if (isLoading) {
    return <div className="text-center py-8 text-gray-400">Loading stats...</div>
  }

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-6">
      <div className="card p-4 sm:p-6">
        <h2 className="text-lg sm:text-xl font-bold mb-4">Orders by Status</h2>
        {Object.entries(statsData.orders_by_status || {}).map(([status, count]) => (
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
          {formatGold(statsData.total_gold_earned)}g
        </div>
        <p className="text-sm sm:text-base text-gray-400">Total gold from completed orders</p>
      </div>
    </div>
  )
}
