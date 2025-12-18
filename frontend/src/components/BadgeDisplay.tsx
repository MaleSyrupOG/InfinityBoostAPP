import { useQuery } from '@tanstack/react-query'
import { gamificationApi, Badge } from '../services/api'

const rarityColors = {
  common: 'border-gray-500 bg-gray-500/10',
  uncommon: 'border-green-500 bg-green-500/10',
  rare: 'border-blue-500 bg-blue-500/10',
  epic: 'border-purple-500 bg-purple-500/10',
  legendary: 'border-wow-gold bg-wow-gold/10',
}

const rarityGlows = {
  common: '',
  uncommon: 'hover:shadow-green-500/30',
  rare: 'hover:shadow-blue-500/30',
  epic: 'hover:shadow-purple-500/30',
  legendary: 'hover:shadow-wow-gold/30 animate-pulse',
}

interface BadgeCardProps {
  badge: Badge
  showEarned?: boolean
}

function BadgeCard({ badge, showEarned = true }: BadgeCardProps) {
  const isEarned = badge.earned ?? true

  return (
    <div
      className={`
        relative p-4 rounded-lg border-2 transition-all duration-300
        ${rarityColors[badge.rarity]}
        ${isEarned ? rarityGlows[badge.rarity] : 'opacity-40 grayscale'}
        ${isEarned ? 'hover:shadow-lg hover:scale-105' : ''}
      `}
    >
      <div className="flex flex-col items-center text-center">
        <span className="text-4xl mb-2">{badge.icon}</span>
        <h3 className="font-bold text-sm">{badge.name}</h3>
        <p className="text-xs text-gray-400 mt-1">{badge.description}</p>
        {badge.gold_reward > 0 && (
          <p className="text-xs text-wow-gold mt-2">+{badge.gold_reward.toLocaleString()}g reward</p>
        )}
        {showEarned && badge.earned_at && (
          <p className="text-xs text-gray-500 mt-1">
            Earned {new Date(badge.earned_at).toLocaleDateString()}
          </p>
        )}
        {!isEarned && (
          <div className="absolute inset-0 flex items-center justify-center bg-black/50 rounded-lg">
            <span className="text-2xl">🔒</span>
          </div>
        )}
      </div>
      <div className={`absolute top-2 right-2 text-xs px-2 py-0.5 rounded capitalize
        ${badge.rarity === 'common' ? 'bg-gray-600' : ''}
        ${badge.rarity === 'uncommon' ? 'bg-green-600' : ''}
        ${badge.rarity === 'rare' ? 'bg-blue-600' : ''}
        ${badge.rarity === 'epic' ? 'bg-purple-600' : ''}
        ${badge.rarity === 'legendary' ? 'bg-wow-gold text-black' : ''}
      `}>
        {badge.rarity}
      </div>
    </div>
  )
}

interface BadgeDisplayProps {
  showAll?: boolean
  limit?: number
}

function BadgeDisplay({ showAll = false, limit }: BadgeDisplayProps) {
  const { data: badgesData, isLoading } = useQuery({
    queryKey: ['badges', showAll],
    queryFn: () => showAll ? gamificationApi.getAllBadges() : gamificationApi.getMyBadges(),
  })

  if (isLoading) {
    return (
      <div className="card">
        <h2 className="text-xl font-bold mb-4">Achievements</h2>
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-32 bg-gray-700 rounded-lg animate-pulse" />
          ))}
        </div>
      </div>
    )
  }

  const badges = badgesData?.data?.badges || []
  const displayBadges = limit ? badges.slice(0, limit) : badges
  const earnedCount = badges.filter(b => b.earned !== false).length
  const totalCount = badges.length

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-xl font-bold">Achievements</h2>
        {showAll && (
          <span className="text-sm text-gray-400">
            {earnedCount} / {totalCount} unlocked
          </span>
        )}
      </div>

      {displayBadges.length === 0 ? (
        <p className="text-gray-400 text-center py-8">
          Complete orders to earn badges!
        </p>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-4">
          {displayBadges.map((badge) => (
            <BadgeCard key={badge.badge_type} badge={badge} showEarned={!showAll} />
          ))}
        </div>
      )}

      {limit && badges.length > limit && (
        <p className="text-center text-sm text-gray-400 mt-4">
          +{badges.length - limit} more badges
        </p>
      )}
    </div>
  )
}

export default BadgeDisplay
