import { useEffect, useRef } from 'react'
import { Shield } from 'lucide-react'
import { toast } from 'sonner'
import type { TierProgressResponse } from '../../services/api'

/** Tells an advertiser that their tier changed, in whatever page of their panel they are. The first one that is read is no change. */
export function useTierNotice(tier: TierProgressResponse | undefined) {
  const prevTierRef = useRef<string | null>(null)

  useEffect(() => {
    if (!tier) return

    const currentTier = tier.current_tier_display
    const prevTier = prevTierRef.current

    if (prevTier !== null && prevTier !== currentTier) {
      const tierOrder = ['Bronze', 'Silver', 'Gold', 'Platinum', 'Diamond']
      const prevIdx = tierOrder.indexOf(prevTier)
      const currIdx = tierOrder.indexOf(currentTier)

      if (currIdx > prevIdx) {
        // Promotion
        toast.success(
          `Congratulations! You've been promoted to ${currentTier}!`,
          {
            icon: <Shield size={20} style={{ color: tier.current_color }} />,
            style: { borderLeft: `4px solid ${tier.current_color}` },
            duration: 6000,
          }
        )
      } else if (currIdx < prevIdx) {
        // Demotion
        toast(
          `Your tier has been updated to ${currentTier}. Keep going — you can earn it back!`,
          {
            icon: <Shield size={20} style={{ color: tier.current_color }} />,
            style: { borderLeft: `4px solid ${tier.current_color}` },
            duration: 6000,
          }
        )
      }
    }

    prevTierRef.current = currentTier
  }, [tier])
}
