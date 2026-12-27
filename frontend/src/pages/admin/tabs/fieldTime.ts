import { deadline } from '../../booster/shared/RollCountdown'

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
