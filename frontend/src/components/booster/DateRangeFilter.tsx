import { Calendar } from 'lucide-react'
import { dayOf } from '../../utils/format'

interface DateRangeFilterProps {
  startDate: string
  endDate: string
  granularity: 'week' | 'month'
  onStartDateChange: (value: string) => void
  onEndDateChange: (value: string) => void
  onGranularityChange: (value: 'week' | 'month') => void
  onApplyPreset: (start: string, end: string) => void
}

function getPresets(): Array<{ label: string; start: string; end: string }> {
  const now = new Date()
  const today = dayOf(now)

  const weeks4 = new Date(now)
  weeks4.setDate(weeks4.getDate() - 28)

  const months3 = new Date(now)
  months3.setMonth(months3.getMonth() - 3)

  const months6 = new Date(now)
  months6.setMonth(months6.getMonth() - 6)

  const ytdStart = new Date(now.getFullYear(), 0, 1)

  return [
    { label: 'Last 4 Weeks', start: dayOf(weeks4), end: today },
    { label: 'Last 3 Months', start: dayOf(months3), end: today },
    { label: 'Last 6 Months', start: dayOf(months6), end: today },
    { label: 'Year to Date', start: dayOf(ytdStart), end: today },
  ]
}

function DateRangeFilter({
  startDate,
  endDate,
  granularity,
  onStartDateChange,
  onEndDateChange,
  onGranularityChange,
  onApplyPreset,
}: DateRangeFilterProps) {
  const presets = getPresets()

  return (
    <div className="bg-wow-accent rounded-lg p-4 space-y-3">
      <div className="flex flex-wrap gap-2">
        {presets.map((preset) => (
          <button
            key={preset.label}
            onClick={() => onApplyPreset(preset.start, preset.end)}
            className={`px-3 py-1.5 max-md:min-h-[44px] text-xs font-medium rounded transition-colors ${
              startDate === preset.start && endDate === preset.end
                ? 'bg-wow-gold text-black'
                : 'bg-gray-700/50 text-gray-300 hover:bg-gray-700'
            }`}
          >
            {preset.label}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <Calendar size={14} className="text-gray-500" />
          <input
            type="date"
            aria-label="From"
            value={startDate}
            onChange={(e) => onStartDateChange(e.target.value)}
            className="input w-auto px-2 py-1 max-md:min-h-[44px] text-xs"
          />
          <span className="text-gray-500 text-xs">to</span>
          <input
            type="date"
            aria-label="To"
            value={endDate}
            onChange={(e) => onEndDateChange(e.target.value)}
            className="input w-auto px-2 py-1 max-md:min-h-[44px] text-xs"
          />
        </div>
        <div className="flex items-center gap-1 bg-gray-800 rounded overflow-hidden">
          <button
            onClick={() => onGranularityChange('week')}
            className={`px-3 py-1 max-md:min-h-[44px] text-xs font-medium transition-colors ${
              granularity === 'week'
                ? 'bg-wow-gold text-black'
                : 'text-gray-400 hover:text-gray-200'
            }`}
          >
            Weekly
          </button>
          <button
            onClick={() => onGranularityChange('month')}
            className={`px-3 py-1 max-md:min-h-[44px] text-xs font-medium transition-colors ${
              granularity === 'month'
                ? 'bg-wow-gold text-black'
                : 'text-gray-400 hover:text-gray-200'
            }`}
          >
            Monthly
          </button>
        </div>
      </div>
    </div>
  )
}

export default DateRangeFilter
