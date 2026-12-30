import type { ReactNode } from 'react'
import type { CollectedBy } from '../services/api'
import { formatGold } from '../utils/format'
import { isOver } from '../utils/handOver'
import { formatLocalTime } from '../utils/orderTime'

const When = ({ at }: { at?: string | null }) => (at ? <time dateTime={at + 'Z'}>{formatLocalTime(at)}</time> : null)

/** The customer paid their advertiser, and the order waits until an admin has the gold. */
export function PaidToAdvertiser({ who }: { who: CollectedBy }) {
  const isLate = !!who.before && isOver(who.before)
  return (
    <div className="bg-blue-500/10 border border-blue-500/50 rounded p-4 break-words" role="status">
      <p className="text-blue-400">
        <strong>Paid to {who.name}</strong> — {isLate
          ? <>{who.name} had until <When at={who.before} /> to hand your gold to an admin. Tell us with /ticket in Discord.</>
          : <>{who.name} hands your gold to an admin, and has until <When at={who.before} />.</>}
      </p>
      <p className="text-gray-400 text-sm mt-2">
        {isLate ? 'Your order starts when an admin has it, and you\'ll be notified.'
          : 'Your order starts then, and you\'ll be notified. If it has not started by then, tell us with /ticket in Discord.'}{' '}
        You can also cancel it: an admin gives your gold back to you when {who.name} hands it over.
      </p>
    </div>
  )
}

/** What the customer of a cancelled order reads while their advertiser has the gold. */
export function GoldWithAdvertiser({ who }: { who: CollectedBy }) {
  return (
    <section aria-label="Gold with your advertiser" className="bg-wow-gold/5 border border-wow-gold/30 rounded p-4 text-sm break-words">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <span className="text-amber-300 font-semibold">Gold with your advertiser</span>
        <strong className="text-base text-wow-gold tabular-nums">{formatGold(who.has)}</strong>
      </div>
      <p className="text-gray-300 mt-2">
        {who.name} hands it to an admin, and an admin gives it back to you in the game, with a code to confirm that you have it. If it takes more
        than a day, tell us with /ticket in Discord.
      </p>
    </section>
  )
}

interface AlreadyPaidProps {
  who: CollectedBy
  isCancelled: boolean
  isPending: boolean
  error: string | null
  onSay: () => void
}

/** They traded the gold and said nothing, and since then an admin collects the order, or it was cancelled. */
export function AlreadyPaid({ who, isCancelled, isPending, error, onSay }: AlreadyPaidProps): ReactNode {
  return (
    <div className="bg-yellow-500/10 border border-yellow-500/50 rounded p-4 mb-4 text-sm text-yellow-300 space-y-3 break-words">
      <p>
        {who.until && !isCancelled ? (
          <>
            Until <When at={who.until} /> this order was paid to {who.name}. If you had paid them already, do not pay again: say it here.
          </>
        ) : `Had you already paid ${who.name}?`}
      </p>
      {error && <p role="alert" className="text-red-400">{error}</p>}
      <button
        type="button"
        onClick={onSay}
        disabled={isPending}
        className="w-full border border-yellow-500 text-yellow-300 hover:bg-yellow-500/20 font-bold py-2 px-4 rounded transition-colors disabled:opacity-50 min-h-[44px]"
      >
        {isPending ? 'Saving...' : 'I Had Already Paid'}
      </button>
    </div>
  )
}
