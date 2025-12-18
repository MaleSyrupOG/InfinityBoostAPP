import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../context/AuthContext'
import { gamificationApi } from '../services/api'
import BadgeDisplay from '../components/BadgeDisplay'
import DailyRewards from '../components/DailyRewards'
import SpinWheel from '../components/SpinWheel'
import BoosterLeaderboard from '../components/BoosterLeaderboard'

type Tab = 'overview' | 'badges' | 'daily' | 'wheel' | 'leaderboard'

function Rewards() {
  const { isAuthenticated, user } = useAuth()
  const [activeTab, setActiveTab] = useState<Tab>('overview')

  const { data: summaryData, isLoading } = useQuery({
    queryKey: ['gamificationSummary'],
    queryFn: () => gamificationApi.getSummary(),
    enabled: isAuthenticated,
  })

  const { data: discountsData } = useQuery({
    queryKey: ['userDiscounts'],
    queryFn: () => gamificationApi.getDiscounts(),
    enabled: isAuthenticated,
  })

  if (!isAuthenticated) {
    return (
      <div className="py-8 sm:py-12">
        <div className="container mx-auto px-4 max-w-4xl">
          <div className="text-center mb-8">
            <h1 className="text-3xl sm:text-4xl font-bold mb-4">Rewards Center</h1>
            <p className="text-gray-400">
              Log in with Discord to access your rewards, badges, and daily bonuses!
            </p>
          </div>

          {/* Public leaderboard */}
          <BoosterLeaderboard />
        </div>
      </div>
    )
  }

  const summary = summaryData?.data
  const discounts = discountsData?.data?.discounts || []

  const tabs: { id: Tab; label: string; icon: string }[] = [
    { id: 'overview', label: 'Overview', icon: '🏠' },
    { id: 'badges', label: 'Badges', icon: '🏆' },
    { id: 'daily', label: 'Daily', icon: '📅' },
    { id: 'wheel', label: 'Spin', icon: '🎰' },
    { id: 'leaderboard', label: 'Leaderboard', icon: '🏅' },
  ]

  return (
    <div className="py-8 sm:py-12">
      <div className="container mx-auto px-4 max-w-6xl">
        {/* Header */}
        <div className="text-center mb-8">
          <h1 className="text-3xl sm:text-4xl font-bold mb-4">Rewards Center</h1>
          <p className="text-gray-400">
            Earn badges, claim daily rewards, spin the wheel, and more!
          </p>
        </div>

        {/* Quick stats bar */}
        {summary && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 mb-8">
            <div className="card text-center">
              <span className="text-3xl">🏆</span>
              <p className="text-2xl font-bold mt-2">{summary.badges.count}</p>
              <p className="text-xs text-gray-400">Badges Earned</p>
            </div>
            <div className="card text-center">
              <span className="text-3xl">🔥</span>
              <p className="text-2xl font-bold mt-2">{summary.daily.streak}</p>
              <p className="text-xs text-gray-400">Day Streak</p>
            </div>
            <div className="card text-center">
              <span className="text-3xl">💰</span>
              <p className="text-2xl font-bold mt-2 text-wow-gold">
                {summary.rewards.gold_credit.toLocaleString()}
              </p>
              <p className="text-xs text-gray-400">Gold Credit</p>
            </div>
            <div className="card text-center">
              <span className="text-3xl">🎰</span>
              <p className="text-2xl font-bold mt-2 text-purple-400">{summary.daily.spin_tokens}</p>
              <p className="text-xs text-gray-400">Spin Tokens</p>
            </div>
          </div>
        )}

        {/* Tabs */}
        <div className="flex flex-wrap justify-center gap-2 mb-8">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`
                px-4 py-2 rounded-lg font-medium transition-all flex items-center gap-2
                ${activeTab === tab.id
                  ? 'bg-wow-gold text-black'
                  : 'bg-gray-800 hover:bg-gray-700'}
              `}
            >
              <span>{tab.icon}</span>
              <span className="hidden sm:inline">{tab.label}</span>
            </button>
          ))}
        </div>

        {/* Tab content */}
        {activeTab === 'overview' && (
          <div className="space-y-8">
            {/* Daily claim prompt */}
            {summary?.daily.can_claim && (
              <div className="card bg-gradient-to-r from-wow-gold/20 to-purple-600/20 border border-wow-gold/50">
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="text-xl font-bold">Daily Reward Ready!</h3>
                    <p className="text-gray-400">Claim your daily reward to keep your streak going!</p>
                  </div>
                  <button
                    onClick={() => setActiveTab('daily')}
                    className="btn-primary px-6"
                  >
                    Claim Now
                  </button>
                </div>
              </div>
            )}

            {/* Available discounts */}
            {discounts.length > 0 && (
              <div className="card">
                <h3 className="text-xl font-bold mb-4">Your Active Discounts</h3>
                <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
                  {discounts.map((discount) => (
                    <div
                      key={discount.id}
                      className="p-4 rounded-lg bg-green-500/10 border border-green-500/50"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-2xl">
                          {discount.discount_type === 'percentage' ? '🎫' : '💰'}
                        </span>
                        <span className="text-xl font-bold text-green-400">
                          {discount.discount_type === 'percentage'
                            ? `${discount.discount_value}% OFF`
                            : `${discount.discount_value.toLocaleString()}g OFF`}
                        </span>
                      </div>
                      <p className="text-xs text-gray-400 mt-2">
                        From: {discount.source}
                      </p>
                      {discount.expires_at && (
                        <p className="text-xs text-yellow-400 mt-1">
                          Expires: {new Date(discount.expires_at).toLocaleDateString()}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Recent badges */}
            {summary && summary.badges.recent.length > 0 && (
              <div className="card">
                <div className="flex items-center justify-between mb-4">
                  <h3 className="text-xl font-bold">Recent Badges</h3>
                  <button
                    onClick={() => setActiveTab('badges')}
                    className="text-sm text-wow-gold hover:underline"
                  >
                    View All
                  </button>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-5 gap-4">
                  {summary.badges.recent.map((badge) => (
                    <div
                      key={badge.badge_type}
                      className="p-3 rounded-lg bg-gray-800 text-center"
                    >
                      <span className="text-3xl">{badge.icon}</span>
                      <p className="text-sm font-medium mt-1">{badge.name}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Booster rank card (if booster) */}
            {summary?.booster && (
              <div
                className="card"
                style={{
                  borderColor: summary.booster.rank_info.color,
                  borderWidth: '2px',
                }}
              >
                <div className="flex items-center gap-4">
                  <span className="text-5xl">{summary.booster.rank_info.icon}</span>
                  <div>
                    <p className="text-sm text-gray-400">Your Booster Rank</p>
                    <h3
                      className="text-2xl font-bold"
                      style={{ color: summary.booster.rank_info.color }}
                    >
                      {summary.booster.rank_info.name}
                    </h3>
                    <p className="text-sm text-gray-400 mt-1">
                      {summary.booster.total_orders} orders completed
                    </p>
                    <p className="text-sm mt-2">
                      <span className="text-wow-gold">Perk:</span> {summary.booster.rank_info.perk}
                    </p>
                  </div>
                </div>
              </div>
            )}

            {/* Leaderboard preview */}
            <BoosterLeaderboard />
          </div>
        )}

        {activeTab === 'badges' && (
          <BadgeDisplay showAll={true} />
        )}

        {activeTab === 'daily' && (
          <DailyRewards />
        )}

        {activeTab === 'wheel' && (
          <SpinWheel />
        )}

        {activeTab === 'leaderboard' && (
          <BoosterLeaderboard />
        )}
      </div>
    </div>
  )
}

export default Rewards
