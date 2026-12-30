import type { QueryClient } from '@tanstack/react-query'

/** Everything a payout changes on screen. */
export const PAYOUT_KEYS = ([
  'admin-payout-queue', 'admin-booster-payments', 'admin-booster-earnings', 'admin-advertiser-payments',
  'admin-transaction-stats', 'admin-transactions', 'admin-orders', 'order',
  'booster-earnings', 'my-payments', 'my-history',
] as const).map(key => [key] as const)

export function refreshPayouts(client: QueryClient) {
  return Promise.all(PAYOUT_KEYS.map(queryKey => client.invalidateQueries({ queryKey })))
}
