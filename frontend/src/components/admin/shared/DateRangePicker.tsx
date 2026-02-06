import { X } from 'lucide-react'

export interface DateRange {
  from: Date | null
  to: Date | null
  preset?: string
}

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

function daysAgo(n: number): Date {
  const d = new Date()
  d.setDate(d.getDate() - n)
  d.setHours(0, 0, 0, 0)
  return d
}

function startOfMonth(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), 1)
}

function toInputValue(date: Date | null): string {
  if (!date) return ''
  return date.toISOString().split('T')[0]
}

const PRESETS = [
  {
    label: 'Today',
    getValue: (): DateRange => ({
      from: startOfDay(new Date()),
      to: new Date(),
      preset: 'Today',
    }),
  },
  {
    label: 'Last 7 days',
    getValue: (): DateRange => ({
      from: daysAgo(7),
      to: new Date(),
      preset: 'Last 7 days',
    }),
  },
  {
    label: 'Last 30 days',
    getValue: (): DateRange => ({
      from: daysAgo(30),
      to: new Date(),
      preset: 'Last 30 days',
    }),
  },
  {
    label: 'This month',
    getValue: (): DateRange => ({
      from: startOfMonth(new Date()),
      to: new Date(),
      preset: 'This month',
    }),
  },
  {
    label: 'All time',
    getValue: (): DateRange => ({
      from: null,
      to: null,
      preset: 'All time',
    }),
  },
] as const

export function DateRangePicker({ value, onChange, className }: DateRangePickerProps) {
  const isActive = value.from !== null || value.to !== null
  const chipLabel =
    value.preset ??
    (value.from && value.to
      ? `${toInputValue(value.from)} - ${toInputValue(value.to)}`
      : value.from
        ? `From ${toInputValue(value.from)}`
        : value.to
          ? `Until ${toInputValue(value.to)}`
          : null)

  function handleFromChange(e: React.ChangeEvent<HTMLInputElement>) {
    const dateStr = e.target.value
    const from = dateStr ? startOfDay(new Date(dateStr + 'T00:00:00')) : null
    onChange({ from, to: value.to, preset: undefined })
  }

  function handleToChange(e: React.ChangeEvent<HTMLInputElement>) {
    const dateStr = e.target.value
    const to = dateStr ? new Date(dateStr + 'T23:59:59') : null
    onChange({ from: value.from, to, preset: undefined })
  }

  function handleClear() {
    onChange({ from: null, to: null, preset: 'All time' })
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
              className={`px-3 py-1.5 rounded text-xs transition-colors ${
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
      <div className="flex items-center gap-3 mt-2">
        <label className="text-xs text-gray-500">
          From
          <input
            type="date"
            value={toInputValue(value.from)}
            onChange={handleFromChange}
            className="input text-sm py-1.5 px-3 ml-1.5 w-auto"
          />
        </label>
        <label className="text-xs text-gray-500">
          To
          <input
            type="date"
            value={toInputValue(value.to)}
            onChange={handleToChange}
            className="input text-sm py-1.5 px-3 ml-1.5 w-auto"
          />
        </label>
      </div>

      {/* Active filter chip */}
      {isActive && chipLabel && chipLabel !== 'All time' && (
        <div className="mt-2">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs bg-wow-gold/20 text-wow-gold border border-wow-gold/30">
            {chipLabel}
            <button
              type="button"
              onClick={handleClear}
              className="ml-0.5 hover:text-white transition-colors"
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
