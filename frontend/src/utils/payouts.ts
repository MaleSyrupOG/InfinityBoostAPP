import type { QueryClient } from '@tanstack/react-query'

export function refreshPayouts(client: QueryClient) {
  return Promise.all([
    'admin-payout-queue', 'admin-booster-payments', 'admin-booster-earnings',
    'admin-transaction-stats', 'admin-transactions', 'admin-orders', 'order',
    'booster-earnings', 'my-payments', 'my-history',
  ].map(key => client.invalidateQueries({ queryKey: [key] })))
}
