import { categoryName } from '../services/api/services'
import { formatCount, formatDateTime, formatDay, formatGold, formatPercent } from './format'
import { PARTNER_PERMISSIONS, PERMISSIONS } from './permissions'
import { orderStatus } from './status'
import { GAME_ROLE_LABELS, nameOfKey } from './wow-constants'

/** One of the details of a line of the Audit Log. */
export interface Detail {
  name: string
  value: string
  /** The id of something: it says nothing to who reads the list. */
  isId: boolean
  isGold: boolean
}

const inWords = (slug: string) => slug.charAt(0).toUpperCase() + slug.slice(1).toLowerCase().replace(/_/g, ' ')

const INITIALS = ['eu', 'us', 'kr', 'tw', 'id', 'ids', 'ip']
/** The ones that a page calls in another way, and the ones that are only of the program. */
const NAMES: Record<string, string> = {
  is_active: 'On', min_completed_orders: 'Completed Orders Needed', min_orders_30d: 'Orders Needed in 30 Days', min_completion_rate: 'Completion Rate Needed', order_threshold: 'Completed Orders',
  threshold: 'Completed Orders', max_sold: 'At Most', start_at: 'Starts', starts_at: 'Starts', ends_at: 'Ends', sales_close_at: 'Sales Close', boosters_rate_bp: "Boosters' Part", leader_extra_bp: "Leader's Extra",
  total_gold: 'Total', old_total_gold: 'Old Total', new_total_gold: 'New Total', rate_limit_per_minute: 'Requests per Minute', max_unpaid_orders: 'Unpaid Orders at Once', says_it: 'Said By', new_timeout_at: 'New Time Limit', ...GAME_ROLE_LABELS,
}
/** "refunded_gold" is "Refunded Gold", and "price_eu" is "Price EU". */
const nameOf = (key: string) => (
  NAMES[key] ?? nameOfKey(key.replace(/_bp$/, '')).split(' ').map((word) => (INITIALS.includes(word.toLowerCase()) ? word.toUpperCase().replace('IDS', 'IDs') : word)).join(' ')
)

const IS_ID = /(^|_)ids?$|^(target_user|reorder_from|given_to)$/
const IS_GOLD = /(^|_)(gold|amount|price|balance|debt|owed)(_|$)|^(limit|given_back|stays|with_advertisers|kept_by_advertiser|paid_too)$/
/** Whose keys are names of people or numbers of orders, with the gold of each one. */
const GOLD_OF_EACH = ['boosters', 'seats']
/** What the program calls with a word of its own. A name that somebody chose can look like one, so nothing else is changed. */
const IS_A_WORD = /(^|_)(source|trigger|tier|milestone|type|change|step|channel|faction|decision|armor)$|^(from|to|applies_to|says_it|kind)$/
/** And a reason can be one, or what somebody wrote. */
const IS_SLUG = /^[a-z]+(_[a-z]+)+$/
/** What only its type says how to read: a milestone gives gold, and a sale takes off gold or a percentage. */
const OF_A_TYPE: Record<string, [type: string, usual?: string]> = { reward_value: ['reward_type', 'bonus_gold'], discount_value: ['discount_type'] }
const UNITS: Record<string, (value: number) => string> = { bonus_gold: formatGold, flat: formatGold, percentage: formatPercent }

type Each = Record<string, unknown>
const isEach = (value: unknown): value is Each => !!value && typeof value === 'object' && !Array.isArray(value)

function text(key: string, value: string): string {
  if (/^\d{4}-\d\d-\d\d$/.test(value)) return formatDay(value)
  if (/^\d{4}-\d\d-\d\d[T ]\d\d:\d\d/.test(value)) return formatDateTime(value.replace(' ', 'T'), 'numeric')
  if (key === 'discount' && /^\d+g$/.test(value)) return formatGold(parseInt(value))
  if (key.endsWith('region')) return value.toUpperCase()
  if (key.endsWith('category')) return categoryName(value)
  if (key.endsWith('permissions')) return PERMISSIONS[value] ?? PARTNER_PERMISSIONS[value] ?? value
  if (key.endsWith('status')) return orderStatus(value).label
  return IS_A_WORD.test(key) || (key === 'reason' && IS_SLUG.test(value)) ? inWords(value) : value
}

/** `type`: what says how to read it, if it is of OF_A_TYPE. */
function read(key: string, value: unknown, type?: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (typeof value === 'number') {
    if (UNITS[type as string]) return UNITS[type as string](value)
    if (key.endsWith('_bp')) return formatPercent(value / 100)
    if (key.endsWith('percentage')) return formatPercent(value)
    if (key === 'min_completion_rate') return formatPercent(value * 100)
    return IS_GOLD.test(key) ? formatGold(value) : formatCount(value)
  }
  if (typeof value === 'string') return text(key, value)
  if (Array.isArray(value)) return value.length ? value.map((one) => read(key, one)).join(isEach(value[0]) ? '; ' : ', ') : '—'
  const each = value as Each
  for (const [before, after] of [['before', 'after'], ['old', 'new']]) {
    // The type can have changed with it
    if (before in each && after in each) return [before, after].map((when) => read(key, each[when], isEach(type) ? type[when] : type)).join(' → ')
  }
  return Object.entries(each).map(([name, one]) => [GOLD_OF_EACH.includes(key) ? name : nameOf(name), read(GOLD_OF_EACH.includes(key) ? 'gold' : name, one)])
    .filter(([, one]) => one !== '—').map((pair) => pair.join(': ')).join(' · ') || '—'
}

/** What a line of the Audit Log says besides who did what: the names in words, and the gold and the dates as every page has them. What is empty is
 *  left out. */
export function auditDetails(details: Each | null | undefined): Detail[] {
  // Each change of a form is a detail of its own. `bulk` says how the program started a payout, and nothing of it
  const { changes, bulk: _, ...rest } = details ?? {}
  const all = { ...rest, ...(isEach(changes) ? changes : {}) }
  return Object.entries(all).map(([key, value]) => {
    const [type, usual] = OF_A_TYPE[key] ?? []
    const says = read(key, value, type && (all[type] ?? usual))
    return { name: nameOf(key), value: says, isId: IS_ID.test(key), isGold: /^[\d,]+g$/.test(says) }
  }).filter(({ value }) => value !== '—')
}
