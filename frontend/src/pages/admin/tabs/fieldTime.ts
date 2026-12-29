import { deadline } from '../../booster/shared/RollCountdown'
import { utcDate } from '../../../utils/format'

/** A time of the API as a date field takes it, on the clock of whoever reads it. */
export function fieldTime(value: string): string {
  const time = deadline(value)
  return new Date(time.getTime() - time.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

/** What a date field says, for the API. A date that nobody touched goes back as it came: the field does not say it
 *  whole, because it has no seconds and one hour in October happens twice. */
export function readFieldTime(value: string, saved: string | null | undefined): string {
  return saved && value === fieldTime(saved) ? saved : new Date(value).toISOString()
}

const HOUR = 3_600_000

/** How many hours before a moment another one is, for a field of a form. */
export const hoursBefore = (moment: string, earlier: string): string =>
  String(Math.round((utcDate(moment).getTime() - utcDate(earlier).getTime()) / HOUR * 100) / 100)

/** The other way: so many hours before a moment, for the API. Null if there is no such moment. */
export function timeBefore(moment: string, hours: string): string | null {
  const time = new Date(utcDate(moment).getTime() - Number(hours) * HOUR)
  return Number.isNaN(time.getTime()) ? null : time.toISOString()
}
