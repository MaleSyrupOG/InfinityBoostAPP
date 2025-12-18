import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { gamificationApi } from '../services/api'

function BoosterLeaderboard() {
  const [period, setPeriod] = useState<'weekly' | 'monthly'>('weekly')

  const { data: leaderboardData, isLoading } = useQuery({
    queryKey: ['boosterLeaderboard', period],
    queryFn: () => gamificationApi.getLeaderboard(period),
  })

  if (isLoading) {
    return (
      <div className="card">
        <h2 className="text-xl font-bold mb-4">Booster Leaderboard</h2>
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-16 bg-gray-700 rounded-lg animate-pulse" />
          ))}
        </div>
      </div>
    )
  }

  const leaderboard = leaderboardData?.data?.leaderboard || []

  const getRankEmoji = (position: number) => {
    switch (position) {
      case 0: return '🥇'
      case 1: return '🥈'
      case 2: return '🥉'
      default: return `#${position + 1}`
    }
  }

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-xl font-bold">Booster Leaderboard</h2>
        <div className="flex gap-2">
          <button
            onClick={() => setPeriod('weekly')}
            className={`px-3 py-1 rounded text-sm font-medium transition-colors ${
              period === 'weekly'
                ? 'bg-wow-gold text-black'
                : 'bg-gray-700 hover:bg-gray-600'
            }`}
          >
            Weekly
          </button>
          <button
            onClick={() => setPeriod('monthly')}
            className={`px-3 py-1 rounded text-sm font-medium transition-colors ${
              period === 'monthly'
                ? 'bg-wow-gold text-black'
                : 'bg-gray-700 hover:bg-gray-600'
            }`}
          >
            Monthly
          </button>
        </div>
      </div>

      {leaderboard.length === 0 ? (
        <p className="text-gray-400 text-center py-8">
          No boosters yet this {period === 'weekly' ? 'week' : 'month'}
        </p>
      ) : (
        <div className="space-y-3">
          {leaderboard.map((entry, index) => (
            <div
              key={entry.user_id}
              className={`
                flex items-center gap-4 p-3 rounded-lg transition-all
                ${index === 0 ? 'bg-yellow-500/10 border border-yellow-500/50' : ''}
                ${index === 1 ? 'bg-gray-400/10 border border-gray-400/50' : ''}
                ${index === 2 ? 'bg-orange-700/10 border border-orange-700/50' : ''}
                ${index > 2 ? 'bg-gray-800' : ''}
              `}
            >
              {/* Position */}
              <div className="text-2xl w-10 text-center">
                {getRankEmoji(index)}
              </div>

              {/* Avatar */}
              <div className="w-12 h-12 rounded-full bg-gray-700 overflow-hidden">
                {entry.avatar ? (
                  <img
                    src={`https://cdn.discordapp.com/avatars/${entry.user_id.split('-')[0]}/${entry.avatar}.png`}
                    alt={entry.username}
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <div className="w-full h-full flex items-center justify-center text-lg">
                    {entry.username.charAt(0).toUpperCase()}
                  </div>
                )}
              </div>

              {/* Info */}
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span className="font-bold truncate">{entry.username}</span>
                  <span
                    className="text-xs px-2 py-0.5 rounded"
                    style={{ backgroundColor: entry.rank_info.color + '40', color: entry.rank_info.color }}
                  >
                    {entry.rank_info.icon} {entry.rank_info.name}
                  </span>
                </div>
                <div className="text-sm text-gray-400">
                  {entry.total_orders} total orders
                  {entry.average_rating && (
                    <span className="ml-2">
                      <span className="text-yellow-400">★</span> {entry.average_rating.toFixed(1)}
                    </span>
                  )}
                </div>
              </div>

              {/* Stats */}
              <div className="text-right">
                <div className="font-bold text-wow-gold">{entry.orders} orders</div>
                <div className="text-sm text-gray-400">{entry.gold_earned.toLocaleString()}g earned</div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export default BoosterLeaderboard
