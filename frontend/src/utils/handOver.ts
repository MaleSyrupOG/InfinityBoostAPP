import type { QueryClient } from '@tanstack/react-query'
import type { HandOver, HandOverSummary, Order, PayTo } from '../services/api'
import { formatGold, utcDate } from './format'

/** The pages of the advertisers, and the ones of the admins that say what they have, are owed and owe. */
export const ADVERTISER_KEYS = ([
  'advertiser-orders', 'advertiser-earnings', 'advertiser-payments',
  'admin-owed', 'admin-advertiser-earnings', 'admin-advertiser-payments', 'admin-hand-overs',
] as const).map(key => [key] as const)

/** Everything that changes when somebody says something of the gold of a collected order, or an admin writes it down. */
export function refreshHandOvers(client: QueryClient) {
  for (const queryKey of [
    ...ADVERTISER_KEYS, ['order'], ['admin-orders'], ['admin-stats'], ['order-history'], ['admin-transactions'], ['admin-transaction-stats'],
    ['admin-booster-earnings'],
  ]) client.invalidateQueries({ queryKey })
}

/** A character as it is found in the game, where its place is known. */
export const characterName = (to: PayTo) => `${to.character}-${to.realm}`

export const isOver = (time: string) => utcDate(time).getTime() < Date.now()

/** The order itself says all of it. The lists have the summary. */
export const isWhole = (handOver: HandOver | HandOverSummary | null | undefined): handOver is HandOver => !!handOver && 'price' in handOver

/** Does its advertiser collect it now? Then an admin writes the gold down with who gave it, and nobody confirms it with a button. */
export const isCollected = (order: Order) => !!order.collected_by && !order.collected_by.until

/** What an advertiser or an affiliate owes in all, and never worked out from one order. */
export const owedText = (owes: number) => `You owe ${formatGold(owes)} in all. It comes off your next commissions.`

/** The same for an advertiser, who can pay it back too. */
export const debtText = (owes: number, to?: PayTo | null) => `${owedText(owes)} To pay it back now, `
  + (to ? `trade or mail it to ${characterName(to)}, and tell an admin.` : 'ask an admin which character receives it.')
