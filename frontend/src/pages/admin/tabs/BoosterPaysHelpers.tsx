import StatusBadge from '../../../components/ui/StatusBadge'
import { formatDateTime } from '../../../utils/format'
import { WRONG_AMOUNT } from '../../../utils/payouts'
import { stateOf, type StateOf } from '../../../utils/status'

/** What a booster is owed for an order, or the payout that it is in. */
const owedState = (status: 'paid' | 'unpaid', payoutStatus?: string | null): [StateOf, string] => (
  payoutStatus ? ['payout', payoutStatus] : ['earning', status === 'paid' ? 'confirmed' : 'pending']
)
export function paymentStatusBadge(status: 'paid' | 'unpaid', payoutStatus?: string | null) {
  const [kind, state] = owedState(status, payoutStatus)
  return <StatusBadge kind={kind} status={state} />
}
/** The same word, for a file. */
export const paymentStatusName = (status: 'paid' | 'unpaid', payoutStatus?: string | null) => stateOf(...owedState(status, payoutStatus)).label

/** A payout with its status, and whether the booster says that the amount is wrong. Once they confirm it, it was put right. */
export function payoutBadges({ status, wrong_amount }: { status: string; wrong_amount?: string | null }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <StatusBadge kind="payout" status={status} />
      {wrong_amount && status !== 'confirmed' && (
        <span title={wrong_amount} className="px-2 py-0.5 rounded text-xs font-medium bg-red-500/20 text-red-400 whitespace-nowrap">
          {WRONG_AMOUNT.button}
        </span>
      )}
    </span>
  )
}

/** What of a payout whoever gets it said themselves that was paid: whoever pays looks at it first. It stops nothing. Of many it names three, as
 *  Discord does: the owner can have all of theirs here. */
export function ConfirmedTheirs({ name, orders }: { name: string; orders: { order_number: string; confirmed_its_gold?: boolean }[] }) {
  const theirs = orders.filter((one) => one.confirmed_its_gold).map((one) => one.order_number)
  const which = theirs.length > 3 ? `${theirs.slice(0, 3).join(', ')} and ${theirs.length - 3} more` : theirs.join(', ')
  return theirs.length > 0 && <p className="mt-1 text-xs text-yellow-400 break-words">{name} confirmed the gold of {which}: look at it before you pay.</p>
}

/** A day of a payout in its table, or a dash if it has not come. */
export const payoutDay = (value: string | null) => <span className={`text-sm ${value ? 'text-gray-400' : 'text-gray-500'}`}>{value ? formatDateTime(value) : '—'}</span>

/** One step of a payout: when it was, and who did it. */
export function LifecycleStep({
  label,
  actor,
  timestamp,
  terminal = false,
  reached,
  active,
}: {
  label: string
  actor?: string
  timestamp?: string | null
  terminal?: boolean
  reached: boolean
  active: boolean
}) {
  return (
    <li className="flex items-start gap-3">
      <div className={`mt-0.5 h-3 w-3 rounded-full border-2 flex-shrink-0 ${
        active ? 'border-green-400 bg-green-400' : reached ? 'border-green-400 bg-green-400/30' : 'border-gray-600 bg-transparent'
      }`} />
      <div className="flex-1 min-w-0">
        <div className={`text-sm font-medium ${reached ? 'text-white' : 'text-gray-500'}`}>{label}</div>
        {reached && timestamp && (
          <div className="text-xs text-gray-400 break-words">
            {formatDateTime(timestamp)}{actor ? ` by ${actor}` : ''}
          </div>
        )}
        {!reached && <div className="text-xs text-gray-500">{terminal ? 'Not recorded' : 'Pending'}</div>}
      </div>
    </li>
  )
}
