import { Shield } from 'lucide-react'
import { motion } from 'framer-motion'

interface TierBadgeProps {
  tier: string
  color: string
  size?: 'sm' | 'md' | 'lg'
  animate?: boolean
}

const SIZE_CLASSES = {
  sm: 'px-2 py-0.5 text-xs gap-1',
  md: 'px-3 py-1 text-sm gap-1.5',
  lg: 'px-4 py-2 text-base gap-2',
} as const

const ICON_SIZES = { sm: 12, md: 16, lg: 20 } as const

function TierBadge({ tier, color, size = 'md', animate = false }: TierBadgeProps) {
  const content = (
    <>
      <Shield size={ICON_SIZES[size]} />
      {tier}
    </>
  )

  // Somebody has just gone up to it, so it is news: it is read aloud
  if (animate) {
    return (
      <motion.span
        role="status"
        className={`inline-flex items-center font-bold rounded-lg border ${SIZE_CLASSES[size]}`}
        style={{
          borderColor: color,
          backgroundColor: `${color}20`,
          color: color,
        }}
        initial={{ scale: 0.8 }}
        animate={{ scale: 1 }}
        transition={{ type: 'spring', stiffness: 300, damping: 15 }}
      >
        {content}
      </motion.span>
    )
  }

  return (
    <span
      className={`inline-flex items-center font-bold rounded-lg border ${SIZE_CLASSES[size]}`}
      style={{
        borderColor: color,
        backgroundColor: `${color}20`,
        color: color,
      }}
    >
      {content}
    </span>
  )
}

export default TierBadge
