import { ShieldCheck, Award, Trophy, Crown, Key, Swords, Target } from 'lucide-react'
import type { BoosterBadge as BadgeType } from '../services/api/customer'

const ICON_MAP: Record<string, typeof ShieldCheck> = {
  'shield-check': ShieldCheck,
  'award': Award,
  'trophy': Trophy,
  'crown': Crown,
  'key': Key,
  'swords': Swords,
  'target': Target,
}

const BADGE_COLORS: Record<string, string> = {
  ELITE: 'text-purple-400 bg-purple-500/20 border-purple-500/30',
  GOLD: 'text-yellow-400 bg-yellow-500/20 border-yellow-500/30',
  SILVER: 'text-gray-300 bg-gray-400/20 border-gray-400/30',
  BRONZE: 'text-amber-400 bg-amber-700/20 border-amber-700/30',
  VERIFIED: 'text-green-400 bg-green-500/20 border-green-500/30',
  MYTHIC_EXPERT: 'text-blue-400 bg-blue-500/20 border-blue-500/30',
  RAID_EXPERT: 'text-red-400 bg-red-500/20 border-red-500/30',
  PVP_EXPERT: 'text-orange-400 bg-orange-500/20 border-orange-500/30',
}

interface BoosterBadgeProps {
  badge: BadgeType
  size?: 'sm' | 'md'
}

export default function BoosterBadge({ badge, size = 'md' }: BoosterBadgeProps) {
  const Icon = ICON_MAP[badge.icon] || Award
  const colors = BADGE_COLORS[badge.key] || 'text-gray-400 bg-gray-500/20 border-gray-500/30'
  const iconSize = size === 'sm' ? 'w-3.5 h-3.5' : 'w-4 h-4'
  const padding = size === 'sm' ? 'px-2 py-0.5' : 'px-2.5 py-1'
  const text = size === 'sm' ? 'text-[10px]' : 'text-xs'

  return (
    <span
      className={`inline-flex items-center gap-1 ${padding} rounded-full border ${colors} ${text} font-medium`}
      title={badge.description}
    >
      <Icon className={iconSize} />
      {badge.name}
    </span>
  )
}
