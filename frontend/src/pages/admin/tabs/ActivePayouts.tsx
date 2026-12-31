import type { ReactNode } from 'react'
import { formatGold } from '../../../utils/format'
import { payoutBadges } from './BoosterPaysHelpers'

interface Payout {
  id: string
  amount: number
  status: string
  wrong_amount?: string | null
}

interface ActivePayoutsProps<T extends Payout> {
  payouts: T[]
  /** Who gets it, and what it pays. */
  who: (payout: T) => ReactNode
  what?: (payout: T) => ReactNode
  onManage: (payout: T) => void
}

/** The payouts that somebody has started and that are not over, for the boosters and for the advertisers. Nothing without any. */
export default function ActivePayouts<T extends Payout>({ payouts, who, what, onManage }: ActivePayoutsProps<T>) {
  if (!payouts.length) return null
  return (
    <section aria-labelledby="active-payouts" className="card p-4 sm:p-6">
      <h2 id="active-payouts" className="text-lg sm:text-xl font-bold">Active Payouts</h2>
      <p className="text-sm text-gray-400 mt-1 mb-4">
        These orders already have a payout code. Only send gold once.
      </p>
      <ul className="space-y-2">
        {payouts.map((payout) => (
          <li key={payout.id} className="flex flex-wrap items-center gap-3 p-3 rounded-lg border border-gray-700/50 bg-wow-accent/40">
            <div className="flex-1 min-w-36">
              <div className="font-medium break-words">{who(payout)}</div>
              {what && <div className="text-xs text-gray-400">{what(payout)}</div>}
            </div>
            {payoutBadges(payout)}
            <span className="text-wow-gold font-bold">{formatGold(payout.amount)}</span>
            <button
              className="text-xs bg-wow-accent hover:bg-gray-600 px-3 py-1.5 rounded font-medium"
              onClick={() => onManage(payout)}
            >
              Manage
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
