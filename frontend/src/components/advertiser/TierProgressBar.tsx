import { motion } from 'framer-motion'

interface TierProgressBarProps {
  label: string
  current: number
  target: number
  percentage: number
  color: string
  unit?: string
}

function TierProgressBar({ label, current, target, percentage, color, unit = '' }: TierProgressBarProps) {
  const isMaxTier = target === 0
  const fmt = (v: number) => unit ? `${v}${unit}` : String(v)

  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-sm">
        <span className="text-gray-400">{label}</span>
        <span className="text-gray-300 font-medium">
          {isMaxTier ? 'Maximum tier reached' : `${fmt(current)} of ${fmt(target)} ${label.toLowerCase()}`}
        </span>
      </div>
      <div
        role="meter"
        aria-valuenow={current}
        aria-valuemin={0}
        aria-valuemax={target}
        aria-label={`${label} progress`}
        className="h-3 bg-midnight-deep/80 rounded-full overflow-hidden"
      >
        <motion.div
          className="h-full rounded-full"
          style={{ backgroundColor: color }}
          initial={{ width: 0 }}
          animate={{ width: `${isMaxTier ? 100 : Math.min(percentage, 100)}%` }}
          transition={{ duration: 0.8, ease: 'easeOut' }}
        />
      </div>
    </div>
  )
}

export default TierProgressBar
