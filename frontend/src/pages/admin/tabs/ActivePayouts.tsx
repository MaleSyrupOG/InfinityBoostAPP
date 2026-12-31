import type { ReactNode } from 'react'
import GoldByMail from '../../../components/addon/GoldByMail'
import BlockTitle from '../../../components/ui/BlockTitle'
import { addonApi } from '../../../services/api'
import { counted, formatGold } from '../../../utils/format'
import { payoutBadges } from './BoosterPaysHelpers'

interface Payout {
  id: string
  amount: number
  status: string
  wrong_amount?: string | null
}

interface ActivePayoutsProps<T extends Payout> {
  kind: 'booster' | 'advertiser'
  payouts: T[]
  /** They have not been read yet. */
  isLoading: boolean
  /** Who gets it, and what it pays. */
  who: (payout: T) => ReactNode
  what?: (payout: T) => ReactNode
  onManage: (payout: T) => void
  /** Some of them were marked as sent with the code of the addon. */
  onSaid: () => void
}

/** The payouts that somebody has started and that are not over, for the boosters and for the advertisers, and the addon for the ones that nobody has
 *  sent. It is there without any too: the one whose gold was sent can have run out meanwhile, and its code still says it. */
export default function ActivePayouts<T extends Payout>({ kind, payouts, isLoading, who, what, onManage, onSaid }: ActivePayoutsProps<T>) {
  const toSend = payouts.filter(({ status }) => status === 'pending').length
  return (
    <section aria-labelledby="active-payouts" className="card p-4 sm:p-6">
      <BlockTitle id="active-payouts">Active Payouts</BlockTitle>
      {isLoading ? <div className="h-16 bg-wow-accent/50 rounded animate-pulse" /> : (
        <>
          <p className="text-sm text-gray-400 mb-3">
            {toSend ? `${counted(toSend, 'payout')} waiting to be sent.` : 'No payouts waiting to be sent.'} The in-game addon mails the gold of each open
            payout.{payouts.length > 0 && ' These orders have a payout code already: send their gold only once.'}
          </p>
          <GoldByMail load={() => addonApi.payouts(kind)} canCopy={toSend > 0} onSaid={onSaid} />
          {payouts.length > 0 && (
            <ul className="mt-4 space-y-2">
              {payouts.map((payout) => (
                <li key={payout.id} className="flex flex-wrap items-center gap-3 p-3 rounded-lg border border-gray-700/50 bg-wow-accent/40">
                  <div className="flex-1 min-w-36">
                    <div className="font-medium break-words">{who(payout)}</div>
                    {what && <div className="text-xs text-gray-400">{what(payout)}</div>}
                  </div>
                  <div className="ml-auto flex flex-wrap items-center justify-end gap-3">
                    {payoutBadges(payout)}
                    <span className="text-wow-gold font-bold">{formatGold(payout.amount)}</span>
                    <button type="button" className="btn-secondary text-sm px-3 py-1.5" onClick={() => onManage(payout)}>Manage</button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  )
}
