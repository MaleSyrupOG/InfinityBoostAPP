import { formatDay, monthName } from '../../../utils/format'

/** The points of a chart are weeks, or months: the API gives the first day of each one. */
export type Granularity = 'week' | 'month'

/** "Week of Dec 14, 2026" and "December". */
export const periodName = (day: string, granularity: Granularity) => (granularity === 'month' ? monthName(day.slice(0, 7)) : `Week of ${formatDay(day)}`)

/** The axis of the periods, the same in the four charts. */
export const periodAxis = (granularity: Granularity) => ({
  dataKey: 'period', tickFormatter: (day: string) => (granularity === 'month' ? monthName(day.slice(0, 7)) : formatDay(day, true)),
  minTickGap: 24, tick: { fill: '#9CA3AF', fontSize: 12 }, tickLine: false, axisLine: false,
})
