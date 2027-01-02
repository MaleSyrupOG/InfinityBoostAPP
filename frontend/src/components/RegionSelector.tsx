import type { Region } from '../types/region'
import { REGIONS, REGION_LABELS } from '../types/region'

interface RegionSelectorProps {
  value: Region
  onChange: (region: Region) => void
  size?: 'sm' | 'md'
}

function RegionSelector({ value, onChange, size = 'md' }: RegionSelectorProps) {
  const btnBase = size === 'sm'
    ? 'px-3 py-1.5 min-h-[44px] rounded-lg text-sm font-medium transition-colors'
    // Inside a card, which has the same background
    : 'flex-1 py-2 px-4 rounded-lg border border-midnight-purple/30 font-semibold transition-colors min-h-[44px]'

  return (
    <div className="flex gap-1" role="group" aria-label="Region selector">
      {REGIONS.map((r) => (
        <button
          key={r}
          type="button"
          onClick={() => onChange(r)}
          aria-pressed={value === r}
          aria-label={`${REGION_LABELS[r]} region`}
          className={`${btnBase} ${
            value === r
              ? 'bg-wow-gold text-black'
              : 'bg-wow-card text-gray-300 hover:bg-wow-accent'
          }`}
        >
          {REGION_LABELS[r]}
        </button>
      ))}
    </div>
  )
}

export default RegionSelector
