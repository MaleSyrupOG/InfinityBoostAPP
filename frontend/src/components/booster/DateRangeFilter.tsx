import { dayOf } from '../../utils/format'
import Field from '../ui/Field'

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
    <div className="card p-4 sm:p-6 space-y-4">
      <div className="flex flex-wrap gap-2">
        {presets.map((preset) => {
          const isChosen = startDate === preset.start && endDate === preset.end
          return (
            <button
              key={preset.label} type="button" aria-pressed={isChosen} onClick={() => onApplyPreset(preset.start, preset.end)}
              className={`px-3 py-1.5 max-md:min-h-[44px] text-xs font-medium rounded transition-colors ${
                isChosen ? 'bg-wow-gold text-black' : 'bg-gray-700/50 text-gray-300 hover:bg-gray-700'
              }`}
            >
              {preset.label}
            </button>
          )
        })}
      </div>
      <div className="grid grid-cols-2 sm:flex sm:flex-wrap items-end gap-3">
        <Field label="From">
          {(control) => <input {...control} type="date" value={startDate} onChange={(e) => onStartDateChange(e.target.value)} className="input text-sm px-3" />}
        </Field>
        <Field label="To">
          {(control) => <input {...control} type="date" value={endDate} onChange={(e) => onEndDateChange(e.target.value)} className="input text-sm px-3" />}
        </Field>
        <div className="flex w-fit bg-gray-800 rounded-lg overflow-hidden">
          {([['week', 'Weekly'], ['month', 'Monthly']] as const).map(([value, name]) => (
            <button
              key={value} type="button" aria-pressed={granularity === value} onClick={() => onGranularityChange(value)}
              className={`px-3 py-2.5 max-md:min-h-[44px] text-sm font-medium transition-colors ${
                granularity === value ? 'bg-wow-gold text-black' : 'text-gray-400 hover:text-gray-200'
              }`}
            >
              {name}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}

export default DateRangeFilter
