import type { QueryClient } from '@tanstack/react-query'

/** Everything a payout changes on screen. */
export const PAYOUT_KEYS = ([
  'admin-owed', 'admin-payout-queue', 'admin-booster-payments', 'admin-booster-earnings', 'admin-advertiser-payments',
  'admin-transaction-stats', 'admin-transactions', 'admin-orders', 'order',
  'booster-earnings', 'booster-orders', 'my-payments', 'my-history',
] as const).map(key => [key] as const)

export function refreshPayouts(client: QueryClient) {
  return Promise.all(PAYOUT_KEYS.map(queryKey => client.invalidateQueries({ queryKey })))
}

/** Where somebody writes the code of their payout. It has the length and the letters of a real one (code_generation.py). */
export const CODE_EXAMPLE = 'e.g., PAY-7K3MQW9X'

/** What whoever gets a payout says of it, on the web and in Discord (bot/views.py). */
export const WRONG_AMOUNT = {
  button: 'Amount Is Wrong', asks: 'What did you get?', example: 'I got 80,000g and the message says 86,000g',
  thanks: 'An admin will look at it. Confirm the payout when the gold is right.',
}
