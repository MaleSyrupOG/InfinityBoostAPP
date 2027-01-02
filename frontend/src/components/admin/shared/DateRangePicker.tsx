import { X } from 'lucide-react'
import { dayOf, formatDay } from '../../../utils/format'

export interface DateRange {
  from: Date | null
  to: Date | null
  preset?: string
}

export const ALL_TIME: DateRange = { from: null, to: null, preset: 'All Time' }

interface DateRangePickerProps {
  value: DateRange
  onChange: (range: DateRange) => void
  className?: string
}

function startOfDay(date: Date): Date {
  const d = new Date(date)
  d.setHours(0, 0, 0, 0)
  return d
}

/** Its last moment: what comes after a click on "Today" is of today too. */
function endOfDay(date: Date): Date {
  const d = new Date(date)
  d.setHours(23, 59, 59, 999)
  return d
}

function daysAgo(n: number): Date {
  const d = new Date()
  d.setDate(d.getDate() - n)
  d.setHours(0, 0, 0, 0)
  return d
}

function startOfMonth(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), 1)
}

const PRESETS = [
  {
    label: 'Today',
    getValue: (): DateRange => ({
      from: startOfDay(new Date()),
      to: endOfDay(new Date()),
      preset: 'Today',
    }),
  },
  {
    label: 'Last 7 Days',
    getValue: (): DateRange => ({
      from: daysAgo(7),
      to: endOfDay(new Date()),
      preset: 'Last 7 Days',
    }),
  },
  {
    label: 'Last 30 Days',
    getValue: (): DateRange => ({
      from: daysAgo(30),
      to: endOfDay(new Date()),
      preset: 'Last 30 Days',
    }),
  },
  {
    label: 'This Month',
    getValue: (): DateRange => ({
      from: startOfMonth(new Date()),
      to: endOfDay(new Date()),
      preset: 'This Month',
    }),
  },
  {
    label: 'All Time',
    getValue: () => ALL_TIME,
  },
] as const

/** "Dec 19, 2026", on the calendar of whoever looks. */
const dayIn = (date: Date) => formatDay(dayOf(date))

export function DateRangePicker({ value, onChange, className }: DateRangePickerProps) {
  const isActive = value.from !== null || value.to !== null
  const chipLabel =
    value.preset ??
    (value.from && value.to
      ? `${dayIn(value.from)} - ${dayIn(value.to)}`
      : value.from
        ? `From ${dayIn(value.from)}`
        : value.to
          ? `Until ${dayIn(value.to)}`
          : null)

  function handleFromChange(e: React.ChangeEvent<HTMLInputElement>) {
    const dateStr = e.target.value
    const from = dateStr ? startOfDay(new Date(dateStr + 'T00:00:00')) : null
    onChange({ from, to: value.to, preset: undefined })
  }

  function handleToChange(e: React.ChangeEvent<HTMLInputElement>) {
    const dateStr = e.target.value
    const to = dateStr ? endOfDay(new Date(dateStr + 'T00:00:00')) : null
    onChange({ from: value.from, to, preset: undefined })
  }

  function handleClear() {
    onChange(ALL_TIME)
  }

  return (
    <div className={className}>
      {/* Preset buttons */}
      <div className="flex flex-wrap gap-2">
        {PRESETS.map((preset) => {
          const isSelected = value.preset === preset.label
          return (
            <button
              key={preset.label}
              type="button"
              onClick={() => onChange(preset.getValue())}
              className={`px-3 py-1.5 max-md:min-h-[44px] rounded text-xs transition-colors ${
                isSelected
                  ? 'bg-wow-gold/20 text-wow-gold border border-wow-gold/50'
                  : 'bg-wow-accent/30 text-gray-400 hover:text-white hover:bg-wow-accent/50 border border-transparent'
              }`}
            >
              {preset.label}
            </button>
          )
        })}
      </div>

      {/* Custom date inputs */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 mt-2">
        <label className="text-xs text-gray-400">
          <span className="inline-block max-sm:w-7">From</span>
          <input
            type="date"
            value={value.from ? dayOf(value.from) : ''}
            onChange={handleFromChange}
            className="input text-sm py-1.5 px-3 ml-1.5 w-auto max-md:min-h-[44px]"
          />
        </label>
        <label className="text-xs text-gray-400">
          <span className="inline-block max-sm:w-7">To</span>
          <input
            type="date"
            value={value.to ? dayOf(value.to) : ''}
            onChange={handleToChange}
            className="input text-sm py-1.5 px-3 ml-1.5 w-auto max-md:min-h-[44px]"
          />
        </label>
      </div>

      {/* Active filter chip */}
      {isActive && chipLabel && chipLabel !== ALL_TIME.preset && (
        <div className="mt-2">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs bg-wow-gold/20 text-wow-gold border border-wow-gold/30">
            {chipLabel}
            <button
              type="button"
              onClick={handleClear}
              className="ml-0.5 max-md:-my-3 max-md:-mr-2.5 max-md:w-11 max-md:h-11 inline-flex items-center justify-center hover:text-white transition-colors"
              aria-label="Clear date filter"
            >
              <X size={14} />
            </button>
          </span>
        </div>
      )}
    </div>
  )
}
