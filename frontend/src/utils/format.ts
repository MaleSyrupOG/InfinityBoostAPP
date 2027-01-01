const LOCALE = 'en-US'
const percent = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 2 })
const change = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 2, signDisplay: 'exceptZero' })

/** "1,200", of what is counted. */
export const formatCount = (count: number): string => count.toLocaleString(LOCALE)

/** "1 order" and "2 orders". `many` is for a word that does not only take an s: entries. The backend and the bot have it too. */
export const counted = (count: number, one: string, many = `${one}s`) => `${formatCount(count)} ${count === 1 ? one : many}`

const nth = new Intl.PluralRules(LOCALE, { type: 'ordinal' })
const ENDINGS: Partial<Record<Intl.LDMLPluralRule, string>> = { one: 'st', two: 'nd', few: 'rd' }

/** The place of somebody: "1st", "2nd", "11th". */
export const ordinal = (place: number): string => `${formatCount(place)}${ENDINGS[nth.select(place)] ?? 'th'}`

/** "15%" and "87.5%". `signed` is for how much something went up or down: "+12.5%". */
export const formatPercent = (value: number, signed = false) => `${(signed ? change : percent).format(value)}%`

export function formatGold(amount: number): string {
  return `${amount.toLocaleString(LOCALE)}g`
}

/** A line of a sum. What comes off has its sign: "−3,600g". */
export const goldInASum = (gold: number): string => (gold < 0 ? `−${formatGold(-gold)}` : formatGold(gold))

/** The class of the colour of an amount of gold, the same on every page: gold, white if there is none, and red for what `isOwed`: a debt, what whoever
 *  reads it has to pay or to hand over, and what has to come to them and is late. What somebody waits for, and is not late, is gold as the rest: its name
 *  says that it is not there yet. */
export const goldColor = (amount?: number | null, isOwed = false) => (!amount ? 'text-white' : isOwed ? 'text-red-400' : 'text-wow-gold')

/** What a dispute gave back, and how much of it was balance, which is in the account of the customer again. */
export function refunded({ refund_amount, refund_balance }: { refund_amount: number | null; refund_balance?: number | null }): string {
  const all = formatGold(refund_amount ?? 0)
  if (!refund_balance) return all
  return refund_balance === refund_amount ? `${all} as balance` : `${all}, ${formatGold(refund_balance)} of it as balance`
}

type Priced = { total_gold: number; needs_price?: boolean; paid_with_balance?: boolean }

/** Nothing is left to send: gold the platform owed the customer covered the whole price. */
export const isPaidWithBalance = (order: Priced) => !!order.paid_with_balance

/** Of an order whose whole price a sale took off. The words of its ticket in Discord (COSTS_NOTHING in bot/cogs/orders.py). */
export const COSTS_NOTHING = 'The total is 0g: there is no gold to trade now. An admin will review your order.'

/** What the customer sends for an order. The API says why it is zero: a sale can also take the whole price off. */
export function orderPrice(order: Priced): string {
  if (order.needs_price) return 'Price TBD'
  return isPaidWithBalance(order) ? 'Paid with balance' : formatGold(order.total_gold)
}

/** The class of the colour of orderPrice. "Price TBD" is no gold yet, and "Paid with balance" is all of its price. */
export const priceColor = (order: Priced) => (order.needs_price ? 'text-purple-400' : isPaidWithBalance(order) ? 'text-wow-gold' : goldColor(order.total_gold))

/** Where something of the game is: "EU Horde". */
export const regionAndFaction = ({ region, faction }: { region: string; faction: string }) =>
  `${region.toUpperCase()} ${faction.charAt(0).toUpperCase()}${faction.slice(1)}`

/** "Localtest-Silvermoon". Null: nobody has written it. */
export const characterOf = ({ character_name, character_realm }: { character_name: string | null; character_realm: string | null }) =>
  character_name && `${character_name}-${character_realm}`

/** A character, as it is found in the game: "Localtest-Silvermoon (EU Alliance)". */
export const characterIn = ({ name, realm, ...where }: { name: string; realm: string; region: string; faction: string }) =>
  `${name}-${realm} (${regionAndFaction(where)})`

/** The one that receives the gold of an order. */
export const receiverName = ({ character, ...to }: { character: string; realm: string; region: string; faction: string }) =>
  characterIn({ name: character, ...to })

/** What a customer has paid. While their advertiser has it, or a part of it, it says with whom it is. */
export const goldPaid = (order: { gold_paid: number; collected_by?: { name: string; has: number } | null }) =>
  order.collected_by?.has ? `${formatGold(order.gold_paid + order.collected_by.has)}, to ${order.collected_by.name}` : formatGold(order.gold_paid)

/** Is a part of its price still to be paid? What was paid is only said meanwhile: an admin can confirm an order without writing its gold
 *  down, and after a refund "Paid: 0g" reads as if nobody had paid it. */
export const hasGoldToPay = (order: { status: string; total_gold: number; gold_paid: number }) => order.status === 'pending' && order.gold_paid < order.total_gold

/** A zero pay means that staff has not quoted the order yet. */
export function formatQuotedGold(amount: number): string {
  return amount === 0 ? 'TBD' : formatGold(amount)
}

/** What a booster gets for an order. In a team it is what each one gets, and not a total that they share: Discord says it like this too. */
export const payoutEach = (amount: number, boosters: number): string => `${formatQuotedGold(amount)}${amount && boosters > 1 ? ' each' : ''}`

/** A time of the API. Without a zone it is UTC, and the browser would read it as its own: every date of a page goes through here. */
export function utcDate(value: string): Date {
  return new Date(/(Z|[+-]\d\d:\d\d)$/i.test(value) ? value : value + 'Z')
}

/** A day as a date field and the API write it, on the calendar of whoever looks. toISOString gives the one of UTC: in Spain it is
 *  the day before until one or two in the morning, and the 1st of January at midnight is still December. */
export function dayOf(date: Date): string {
  // Four figures: a year that somebody is writing is 2, 20 and 202 before it is 2026
  const [year, month, day] = [[date.getFullYear(), 4], [date.getMonth() + 1, 2], [date.getDate(), 2]].map(
    ([number, figures]) => String(number).padStart(figures, '0'),
  )
  return `${year}-${month}-${day}`
}

const midnight = (day: string, later: number) => {
  const date = new Date(`${day}T00:00:00`)
  date.setDate(date.getDate() + later)
  date.setHours(0, 0, 0, 0)  // where the clock changes at midnight, a day can begin at one, and the next one does not
  return Number.isNaN(date.getTime()) ? day : date.toISOString()  // the API says what is wrong with it
}

/** When a day of a date field begins for whoever looks, which is what a filter sends to the API: a date alone is a day of UTC. */
export const dayBegins = (day: string): string => midnight(day, 0)

/** And when it ends, which is when the next one begins. */
export const dayEnds = (day: string): string => midnight(day, 1)

export function formatDate(value: string): string {
  return utcDate(value).toLocaleDateString(LOCALE, { month: 'short', day: 'numeric', year: 'numeric' })
}

/** The year is only said when it is not this one. */
const ifNotThisYear = (year: number) => (year === new Date().getFullYear() ? undefined : 'numeric')

/** A month of the API, "2026-10": "October", and "October 2025" if it is not of this year. */
export function monthName(month: string): string {
  const [year, number] = month.split('-').map(Number)
  return new Date(year, number - 1).toLocaleDateString(LOCALE, { month: 'long', year: ifNotThisYear(year) })
}

/** A day without an hour, "2026-12-19", which is the same one in every zone: "Dec 19, 2026". Read as a moment (utcDate) it would be the day before
 *  in America. `short` is for the axis of a chart: "Dec 19". */
export function formatDay(day: string, short = false): string {
  const [year, month, date] = day.slice(0, 10).split('-').map(Number)
  return new Date(year, month - 1, date).toLocaleDateString(LOCALE, { month: 'short', day: 'numeric', year: short ? undefined : 'numeric' })
}

/** An hour of the day alone, 20: "08:00 PM", as in every other time. `short` is for the head of a table: "8 PM". */
export const formatHour = (hour: number, short = false): string =>
  new Date(2026, 0, 1, hour).toLocaleTimeString(LOCALE, short ? { hour: 'numeric' } : { hour: '2-digit', minute: '2-digit' })

/** The time of something that people go to, on the clock of whoever reads it and with its zone: "Sat, Jan 2, 2027, 08:00 PM GMT+1". */
export function formatMoment(value: string): string {
  return utcDate(value).toLocaleString(LOCALE, {
    weekday: 'short', month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZoneName: 'short',
  })
}

/** A notice with a time says it like Discord, "<t:1798920000:f>": each one reads it on their clock, there and here. One that no calendar has was
 *  written by somebody, and it stays as they wrote it. */
export const showTimes = (text: string): string =>
  text.replace(/<t:(\d+):\w>/g, (mark: string, seconds: string) => {
    const at = new Date(Number(seconds) * 1000)
    return Number.isNaN(at.getTime()) ? mark : formatMoment(at.toISOString())
  })

/** About how long something lasts: "~2h 30m". */
export function formatDuration(minutes: number): string {
  if (minutes < 1) return 'under 1 min'
  const whole = Math.round(minutes), hours = Math.floor(whole / 60), rest = whole % 60
  if (!hours) return `~${whole} min`
  return rest ? `~${hours}h ${rest}m` : `~${hours}h`
}

/** How long ago something was: "5m ago". After a week it says the day. */
export function timeAgo(value: string): string {
  const minutes = Math.floor((Date.now() - utcDate(value).getTime()) / 60_000), hours = Math.floor(minutes / 60), days = Math.floor(hours / 24)
  if (minutes < 1) return 'just now'
  if (hours < 1) return `${minutes}m ago`
  if (days < 1) return `${hours}h ago`
  return days < 7 ? `${days}d ago` : formatDate(value)
}

/** A moment on the clock of whoever reads it: "Dec 30, 08:12 PM", and "Dec 30, 2025, 08:12 PM" if it is not of this year. `year` says it always. */
export function formatDateTime(value: string, year?: 'numeric'): string {
  const at = utcDate(value)
  return at.toLocaleDateString(LOCALE, { year: year ?? ifNotThisYear(at.getFullYear()), month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}
