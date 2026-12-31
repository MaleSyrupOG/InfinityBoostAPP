interface MeterProps {
  /** What it measures, for who hears it. What is written next to it says how much. */
  label: string
  /** How full it is, from 0 to 100. */
  percent: number
  /** Of what is in it. The colour of a tier, or gold. */
  color?: string
  className?: string
}

/** How far something is: thin and round, with an empty part that is seen. */
export default function Meter({ label, percent, color = 'var(--color-wow-gold)', className = '' }: MeterProps) {
  const full = Math.min(100, Math.max(0, percent))
  return (
    <div
      role="meter" aria-label={label} aria-valuenow={Math.round(full)} aria-valuemin={0} aria-valuemax={100}
      className={`h-1.5 bg-gray-700 rounded-full overflow-hidden ${className}`}
    >
      <div className="h-full rounded-full transition-all duration-500" style={{ width: `${full}%`, backgroundColor: color }} />
    </div>
  )
}
