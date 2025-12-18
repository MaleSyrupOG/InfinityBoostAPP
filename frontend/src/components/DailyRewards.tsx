import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { gamificationApi, DailyRewardDay } from '../services/api'

function RewardIcon({ type }: { type: string }) {
  switch (type) {
    case 'gold_discount':
      return <span className="text-2xl">🏷️</span>
    case 'bonus_gold':
      return <span className="text-2xl">💰</span>
    case 'spin_token':
      return <span className="text-2xl">🎰</span>
    default:
      return <span className="text-2xl">🎁</span>
  }
}

interface DayCardProps {
  day: DailyRewardDay
  currentDay: number
  isToday: boolean
  isClaimed: boolean
}

function DayCard({ day, currentDay, isToday, isClaimed }: DayCardProps) {
  const isPast = day.day < currentDay || (day.day === currentDay && isClaimed)
  const isFuture = day.day > currentDay || (day.day === currentDay && !isClaimed && !isToday)

  return (
    <div
      className={`
        relative p-3 rounded-lg border-2 text-center transition-all
        ${isToday && !isClaimed ? 'border-wow-gold bg-wow-gold/10 ring-2 ring-wow-gold/50 animate-pulse' : ''}
        ${isPast ? 'border-green-500 bg-green-500/10' : ''}
        ${isFuture ? 'border-gray-600 bg-gray-800/50 opacity-50' : ''}
        ${!isToday && !isPast && !isFuture ? 'border-gray-600 bg-gray-800' : ''}
      `}
    >
      <div className="text-xs text-gray-400 mb-1">Day {day.day}</div>
      <RewardIcon type={day.type} />
      <div className="text-xs mt-1 font-medium">
        {day.type === 'spin_token' ? 'Free Spin!' : `${day.value.toLocaleString()}g`}
      </div>
      {isPast && (
        <div className="absolute inset-0 flex items-center justify-center bg-black/40 rounded-lg">
          <span className="text-green-400 text-xl">✓</span>
        </div>
      )}
      {isToday && !isClaimed && (
        <div className="absolute -top-2 -right-2 bg-wow-gold text-black text-xs px-2 py-0.5 rounded-full font-bold">
          TODAY
        </div>
      )}
    </div>
  )
}

function DailyRewards() {
  const queryClient = useQueryClient()
  const [showCelebration, setShowCelebration] = useState(false)
  const [lastReward, setLastReward] = useState<DailyRewardDay | null>(null)

  const { data: statusData, isLoading } = useQuery({
    queryKey: ['dailyRewards'],
    queryFn: () => gamificationApi.getDailyStatus(),
  })

  const claimMutation = useMutation({
    mutationFn: () => gamificationApi.claimDailyReward(),
    onSuccess: (response) => {
      setLastReward(response.data.reward)
      setShowCelebration(true)
      queryClient.invalidateQueries({ queryKey: ['dailyRewards'] })
      queryClient.invalidateQueries({ queryKey: ['gamificationSummary'] })
      setTimeout(() => setShowCelebration(false), 3000)
    },
  })

  if (isLoading) {
    return (
      <div className="card">
        <h2 className="text-xl font-bold mb-4">Daily Rewards</h2>
        <div className="h-32 bg-gray-700 rounded-lg animate-pulse" />
      </div>
    )
  }

  const status = statusData?.data
  if (!status) return null

  const currentDay = status.current_streak > 0
    ? ((status.current_streak - 1) % 7) + 1
    : 0

  return (
    <div className="card relative overflow-hidden">
      {/* Celebration overlay */}
      {showCelebration && lastReward && (
        <div className="absolute inset-0 bg-black/80 z-10 flex items-center justify-center">
          <div className="text-center animate-bounce">
            <div className="text-6xl mb-4">🎉</div>
            <h3 className="text-2xl font-bold text-wow-gold mb-2">Reward Claimed!</h3>
            <p className="text-lg">{lastReward.description}</p>
          </div>
        </div>
      )}

      <div className="flex items-center justify-between mb-4">
        <h2 className="text-xl font-bold">Daily Rewards</h2>
        <div className="flex items-center gap-2">
          <span className="text-2xl">🔥</span>
          <span className="font-bold text-wow-gold">{status.current_streak} day streak</span>
        </div>
      </div>

      {/* Weekly rewards grid */}
      <div className="grid grid-cols-7 gap-2 mb-4">
        {status.weekly_rewards.map((reward) => (
          <DayCard
            key={reward.day}
            day={reward}
            currentDay={currentDay}
            isToday={reward.day === status.next_reward_day && status.can_claim}
            isClaimed={!status.can_claim && reward.day === currentDay}
          />
        ))}
      </div>

      {/* Claim button */}
      {status.can_claim ? (
        <button
          onClick={() => claimMutation.mutate()}
          disabled={claimMutation.isPending}
          className="w-full btn-primary py-3 text-lg font-bold"
        >
          {claimMutation.isPending ? (
            'Claiming...'
          ) : (
            <>
              Claim Today's Reward!
              <span className="ml-2">{status.next_reward.description}</span>
            </>
          )}
        </button>
      ) : (
        <div className="text-center py-3 bg-green-500/10 rounded-lg border border-green-500/50">
          <p className="text-green-400 font-medium">
            ✓ Today's reward claimed! Come back tomorrow.
          </p>
        </div>
      )}

      {/* Stats */}
      <div className="grid grid-cols-3 gap-4 mt-4 pt-4 border-t border-gray-700">
        <div className="text-center">
          <p className="text-2xl font-bold text-wow-gold">{status.gold_credit.toLocaleString()}</p>
          <p className="text-xs text-gray-400">Gold Credit</p>
        </div>
        <div className="text-center">
          <p className="text-2xl font-bold text-purple-400">{status.spin_tokens}</p>
          <p className="text-xs text-gray-400">Spin Tokens</p>
        </div>
        <div className="text-center">
          <p className="text-2xl font-bold text-orange-400">{status.longest_streak}</p>
          <p className="text-xs text-gray-400">Best Streak</p>
        </div>
      </div>
    </div>
  )
}

export default DailyRewards
