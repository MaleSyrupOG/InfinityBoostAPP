import { useState, type ReactNode } from 'react'
import { Send } from 'lucide-react'
import GoldByMail from '../../../components/addon/GoldByMail'
import BlockTitle from '../../../components/ui/BlockTitle'
import { useAuth } from '../../../context/AuthContext'
import { addonApi } from '../../../services/api'
import { counted, formatGold, goldColor } from '../../../utils/format'
import { ANOTHER_ADMIN_PAYS, paysThemselves } from '../../../utils/permissions'

/** Somebody who waits for gold and has no payout for it yet. */
export interface WhoWaits {
  id: string
  name: string
  gold: number
  /** The orders of that gold, read with it: a payout names them, and the API refuses one that does not match. */
  orderIds: string[]
  /** What it is for. */
  what: ReactNode
  /** The gold of each thing that it is for. */
  orders?: [name: string, gold: number][]
  /** Why whoever pays them has to look at their account first. */
  problem?: string | null
  /** What to look at before they are paid. */
  warns?: ReactNode
  /** They are chosen one by one, and not with all the others. */
  isApart?: boolean
}

/** How it went with each one of the payouts that were started at once. */
export interface StartedPayout {
  name: string | null
  success: boolean
  payment_id: string | null
  payment_code: string | null
  error: string | null
}

const AT_MOST = 20  // the API takes no more at once

interface PayoutQueueProps {
  kind: 'booster' | 'advertiser'
  people: WhoWaits[]
  isLoading: boolean
  /** The payouts that nobody has sent. Somebody can have one, and wait for more gold. */
  toSend: { payee: string; amount: number }[]
  onStart: (one: WhoWaits) => void
  /** `done`: they were started, and the choice goes away. */
  onStartSome: (some: WhoWaits[], done: () => void) => void
  isStarting: boolean
  results: StartedPayout[] | null
  onDismiss: () => void
  /** Some of them were marked as sent with the code of the addon. */
  onSaid: () => void
}

/** Who waits for gold, to start the payout of one or of several at once, for the boosters and for the advertisers. What is started is in Active Payouts. */
export default function PayoutQueue({ kind, people, isLoading, toSend, onStart, onStartSome, isStarting, results, onDismiss, onSaid }: PayoutQueueProps) {
  const { user } = useAuth()
  const [ids, setIds] = useState<ReadonlySet<string>>(new Set())
  const payable = people.filter(({ id }) => !paysThemselves(user, id)), chosen = payable.filter(({ id }) => ids.has(id))
  const together = payable.filter(({ isApart }) => !isApart)
  const started = (results ?? []).flatMap(({ success, payment_id }) => (success && payment_id ? [payment_id] : []))

  const choose = (id: string, isChosen: boolean) => {
    const next = new Set(ids)
    if (isChosen) next.add(id)
    else next.delete(id)
    setIds(next)
  }

  return (
    <div className="card p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-x-3">
        <BlockTitle>Payout Queue</BlockTitle>
        {chosen.length > 0 && (
          <button
            type="button" onClick={() => onStartSome(chosen, () => setIds(new Set()))} disabled={isStarting || chosen.length > AT_MOST}
            className="btn-primary text-sm inline-flex items-center gap-2 mb-4"
          >
            <Send size={14} aria-hidden="true" /> {isStarting ? 'Starting...' : `Start Selected (${chosen.length})`}
          </button>
        )}
      </div>

      {chosen.length > AT_MOST && <p className="text-sm text-yellow-400 mb-2">Choose {AT_MOST} {kind}s at most each time.</p>}
      {isLoading ? (
        <div className="animate-pulse space-y-3">
          {Array.from({ length: 3 }).map((_, i) => <div key={i} className="h-12 bg-wow-accent/50 rounded" />)}
        </div>
      ) : people.length === 0 ? (
        <p className="text-sm text-gray-400 text-center py-4">No {kind}s to pay</p>
      ) : (
        <>
          <label className="w-fit flex items-center gap-2 text-sm text-gray-400 cursor-pointer mb-2 max-md:min-h-[44px]">
            <input
              type="checkbox" checked={chosen.length > 0 && together.every(({ id }) => ids.has(id))} disabled={payable.length === 0}
              onChange={(event) => setIds(new Set(event.target.checked ? together.map(({ id }) => id) : []))}
            />
            Select All
          </label>
          <ul aria-label="Payout Queue" className="space-y-2">
            {people.map((one) => {
              const paysSelf = paysThemselves(user, one.id), isChosen = ids.has(one.id) && !paysSelf
              return (
                <li
                  key={one.id}
                  className={`flex flex-wrap items-center gap-3 p-3 rounded-lg border transition-colors ${isChosen ? 'border-wow-gold/50 bg-wow-gold/5' : 'border-gray-700/50 bg-wow-accent/40'}`}
                >
                  <input type="checkbox" aria-label={`Select ${one.name}`} checked={isChosen} disabled={paysSelf} onChange={(event) => choose(one.id, event.target.checked)} />
                  <div className="flex-1 min-w-36">
                    <div className="font-medium break-words">{one.name}</div>
                    <div className="text-xs text-gray-400 break-words">{one.what}</div>
                    {one.problem && <div className="text-xs text-red-400">{one.problem}</div>}
                    {one.warns}
                    {toSend.filter(({ payee }) => payee === one.id).map(({ amount }, at) => (
                      <div key={at} className="text-xs text-yellow-400">A payout of {formatGold(amount)} is started and not sent: it is in Active Payouts.</div>
                    ))}
                  </div>
                  {/* Together, and at the right also where they do not fit next to the name */}
                  <div className="ml-auto flex items-center gap-3">
                    <div className={`font-bold ${goldColor(one.gold, true)}`}>{formatGold(one.gold)}</div>
                    {paysSelf ? <span className="text-xs text-gray-400 max-w-32 text-right">{ANOTHER_ADMIN_PAYS}</span> : (
                      <button type="button" disabled={isStarting} onClick={() => onStart(one)} className="btn-secondary text-sm px-3 py-1.5">Start Payout</button>
                    )}
                  </div>
                </li>
              )
            })}
          </ul>
        </>
      )}

      {results && (
        <section aria-labelledby="payouts-selected" className="mt-4 p-4 bg-wow-accent rounded-lg border border-gray-700/50">
          <div className="flex items-center justify-between gap-3 mb-3">
            <h3 id="payouts-selected" className="font-bold">Selected Payouts</h3>
            <button type="button" onClick={onDismiss} className="btn-secondary text-sm px-3 py-1.5">Close</button>
          </div>
          <ul className="space-y-2">
            {results.map((one, at) => (
              <li key={at} className="flex flex-wrap items-center justify-between text-sm gap-x-3">
                <span className="text-gray-300 min-w-0 break-words">{one.name ?? `One of the ${kind}s`}</span>
                {one.success ? <span className="font-mono text-wow-gold">{one.payment_code}</span> : <span className="text-red-400">Not started: {one.error}</span>}
              </li>
            ))}
          </ul>
          {started.length > 0 && (
            <div className="mt-3"><GoldByMail key={started.join()} load={() => addonApi.payouts(kind, started)} onSaid={onSaid} /></div>
          )}
        </section>
      )}
    </div>
  )
}

/** The notice after some were started at once. Who was not is in the list that opens. */
export function howManyStarted(results: { success: boolean }[]) {
  const started = results.filter(({ success }) => success).length
  if (!started) return { type: 'error', title: 'No payouts started', message: 'The list under the queue says why.' } as const
  const title = `${counted(started, 'payout')} started`, others = results.length - started
  return others ? { type: 'warning', title, message: `${counted(others, 'payout')} did not start: the list under the queue says why.` } as const : { type: 'success', title } as const
}
/** The API does not say who somebody was if their payout did not start. */
export const nameOf = (id: string, name: string | null, some: WhoWaits[]) => name ?? some.find((one) => one.id === id)?.name ?? null
