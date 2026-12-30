import { counted, formatGold, formatPercent } from '../../utils/format'
import { useQuery } from '@tanstack/react-query'
import { customerApi } from '../../services/api'
import type { MilestoneProgress } from '../../services/api'

function MilestoneCardSkeleton() {
  return (
    <div className="card p-6 animate-pulse space-y-4">
      <div className="h-6 w-40 bg-wow-accent rounded" />
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        {Array.from({ length: 6 }).map((_, i) => (
          <div key={i} className="h-24 bg-wow-accent rounded-lg" />
        ))}
      </div>
    </div>
  )
}

function MilestoneItem({ milestone, completedOrders }: { milestone: MilestoneProgress; completedOrders: number }) {
  const progress = milestone.is_achieved
    ? 100
    : Math.min(100, Math.max(0, (completedOrders / milestone.order_threshold) * 100))

  const rewardLabel = milestone.reward_type === 'bonus_gold'
    ? `${formatGold(milestone.reward_value)} bonus`
    : milestone.reward_type === 'discount_code'
    ? `${formatPercent(milestone.reward_value)} code`
    : 'Recognition'

  return (
    <div
      className={`rounded-lg p-3 border text-center transition-all ${
        milestone.is_achieved
          ? 'border-wow-gold/50 bg-wow-gold/5'
          : 'border-gray-700 bg-wow-card/50'
      }`}
    >
      <div className="text-2xl mb-1">{milestone.icon}</div>
      <div className={`text-sm font-bold ${milestone.is_achieved ? 'text-wow-gold' : 'text-gray-300'}`}>
        {milestone.label}
      </div>
      <div className="text-xs text-gray-500 mt-0.5">
        {counted(milestone.order_threshold, 'order')}
      </div>

      {/* Progress bar */}
      <div
        className="h-1.5 bg-gray-700 rounded-full mt-2 overflow-hidden"
        role="meter"
        aria-label={`Progress to ${milestone.label}`}
        aria-valuenow={progress}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div
          className={`h-full rounded-full transition-all duration-500 ${
            milestone.is_achieved ? 'bg-wow-gold' : 'bg-gray-500'
          }`}
          style={{ width: `${progress}%` }}
        />
      </div>

      <div className="text-xs mt-1.5">
        {milestone.is_achieved ? (
          <span className="text-wow-gold">Achieved!</span>
        ) : (
          <span className="text-gray-500">{milestone.orders_remaining} to go</span>
        )}
      </div>

      <div className={`text-xs mt-0.5 ${milestone.reward_type === 'bonus_gold' ? 'text-wow-gold/70' : 'text-gray-500'}`}>
        {rewardLabel}
      </div>
    </div>
  )
}

function CustomerMilestoneCard() {
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['customer-milestones'],
    queryFn: () => customerApi.getMilestones(),
    staleTime: 60 * 1000,
  })

  if (isLoading) return <MilestoneCardSkeleton />

  if (isError) {
    return (
      <div className="card p-6 text-center">
        <div className="text-red-400 mb-2">Failed to load milestone data.</div>
        <button type="button" onClick={() => refetch()} className="text-sm text-wow-gold hover:underline">
          Try again
        </button>
      </div>
    )
  }

  const milestones = data?.data
  if (!milestones) return null

  const achievedCount = milestones.available_milestones.filter(m => m.is_achieved).length
  const totalCount = milestones.available_milestones.length

  return (
    <div role="region" aria-label="Your milestone progress" className="card p-6 space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="text-lg font-bold text-white">Milestones</h3>
        <span className="text-sm text-gray-400">
          {achievedCount}/{totalCount} achieved
        </span>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
        {milestones.available_milestones.map((m) => (
          <MilestoneItem
            key={m.milestone}
            milestone={m}
            completedOrders={milestones.completed_orders}
          />
        ))}
      </div>
    </div>
  )
}

export default CustomerMilestoneCard
