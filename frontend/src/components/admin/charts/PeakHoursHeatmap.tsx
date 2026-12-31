import { CHART_COLORS } from './chartTheme'
import { counted, formatHour } from '../../../utils/format'

interface HeatmapDataPoint {
  day: number
  day_name: string
  hour: number
  orders: number
}

interface PeakHoursHeatmapProps {
  data: HeatmapDataPoint[]
}

const HOURS = Array.from({ length: 24 }, (_, hour) => hour)
const EACH = 3  // the hours that are named: all of them do not fit
const DAY_ORDER = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const DAY_SHORT = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

function getGoldIntensity(orders: number, maxOrders: number): string {
  if (orders === 0) return 'rgba(30, 26, 58, 0.3)'

  const intensity = orders / maxOrders
  const r = Math.round(80 + intensity * 175)
  const g = Math.round(50 + intensity * 159)
  const b = 0
  const opacity = 0.3 + intensity * 0.7

  return `rgba(${r}, ${g}, ${b}, ${opacity})`
}

function buildGrid(data: HeatmapDataPoint[]): Map<string, HeatmapDataPoint> {
  const map = new Map<string, HeatmapDataPoint>()
  for (const point of data) {
    map.set(`${point.day_name}-${point.hour}`, point)
  }
  return map
}

export function PeakHoursHeatmap({ data }: PeakHoursHeatmapProps) {
  if (data.length === 0) {
    return (
      <div className="flex items-center justify-center h-[200px] text-gray-400">
        No orders in these days
      </div>
    )
  }

  const maxOrders = Math.max(1, ...data.map((d) => d.orders))
  const grid = buildGrid(data)

  return (
    <div className="overflow-x-auto">
      <div
        className="min-w-[780px]"
        style={{
          display: 'grid',
          gridTemplateColumns: '60px repeat(24, minmax(28px, 1fr))',
        }}
      >
        {/* Column headers: hours */}
        <div />
        {HOURS.filter((hour) => hour % EACH === 0).map((hour) => (
          <div key={hour} className="text-xs pb-1 pl-1" style={{ color: CHART_COLORS.axisText, gridColumn: `span ${EACH}` }}>{formatHour(hour, true)}</div>
        ))}

        {/* Rows: one per day */}
        {DAY_ORDER.map((dayName, dayIndex) => (
          <div key={dayName} style={{ display: 'contents' }}>
            {/* Row label */}
            <div
              className="flex items-center text-xs pr-2"
              style={{ color: CHART_COLORS.axisText }}
            >
              {DAY_SHORT[dayIndex]}
            </div>

            {/* 24 hour cells */}
            {HOURS.map((hour) => {
              const point = grid.get(`${dayName}-${hour}`)
              const orders = point?.orders ?? 0
              return (
                <div
                  key={`${dayName}-${hour}`}
                  className="aspect-square rounded-sm m-0.5 transition-opacity hover:opacity-80"
                  style={{ backgroundColor: getGoldIntensity(orders, maxOrders) }}
                  title={`${dayName}, ${formatHour(hour)}: ${counted(orders, 'order')}`}
                />
              )
            })}
          </div>
        ))}
      </div>

      {/* Legend */}
      <div className="flex items-center justify-end gap-2 mt-3 text-xs" style={{ color: CHART_COLORS.axisText }}>
        <span>Fewer</span>
        <div className="flex gap-0.5">
          {[0, 0.2, 0.4, 0.6, 0.8, 1].map((intensity) => (
            <div
              key={intensity}
              className="w-3 h-3 rounded-sm"
              style={{ backgroundColor: getGoldIntensity(intensity * maxOrders, maxOrders) }}
            />
          ))}
        </div>
        <span>More orders</span>
      </div>
    </div>
  )
}
