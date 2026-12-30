import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, type HandOverRow, type Order } from '../../../services/api'
import { hasPermission } from '../../../services/api/auth'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import ArrivedMail from '../../../components/addon/ArrivedMail'
import HandOverDecision, { type Deciding } from '../../../components/admin/HandOverDecision'
import HandOverForm from '../../../components/admin/HandOverForm'
import { ConfirmAction } from '../../../components/admin/shared'
import OrderLink from '../../../components/admin/OrderLink'
import OrderRefund from '../../../components/OrderRefund'
import { FailedQuery } from '../../../components/ui/QueryError'
import { formatDateTime, formatGold } from '../../../utils/format'
import { characterName } from '../../../utils/handOver'
import { ANOTHER_ADMIN_WRITES, leavesItsGold, whoGives } from '../../../utils/permissions'

/** The part of an order that the form and the refund read: whoever only manages the payments cannot ask for the order. */
const asOrder = (row: HandOverRow) => ({
  ...row, verification_code: row.hand_over.code ?? '', customer_discord_username: row.customer,
  collected_by: { name: row.advertiser.name, has: 0, can_say_paid: row.hand_over.can_say_paid },
}) as unknown as Order

/** What is known of the gold, in the words of whoever says it. */
function howItIs({ hand_over: gold, refund }: HandOverRow): string {
  if (!gold.since) return refund?.status === 'pending' ? 'All of it is here: give it back' : 'Given back: it waits for its customer'
  const says = gold.state === 'handed_over' ? 'Says it was handed over' : gold.only_customer_says ? 'The customer says so' : 'Has the gold'
  return gold.is_cancelled ? `${says}. Cancelled: all of it goes back` : says
}

function Row({ row, onDecide }: { row: HandOverRow; onDecide: (what: Deciding['what'], gold?: number) => void }) {
  const { user } = useAuth()
  const [isWriting, setIsWriting] = useState(false)
  const gold = row.hand_over
  const isOwn = leavesItsGold(user, { customer_id: row.customer_id, advertiser_id: row.advertiser.id })
  const button = 'text-xs px-3 py-1.5 rounded font-medium transition-colors'
  const quiet = `${button} bg-wow-accent hover:bg-gray-600`
  return (
    <li aria-label={row.order_number} className={`p-3 rounded-lg border bg-wow-accent/40 space-y-2 break-words ${gold.is_late ? 'border-red-500/50' : 'border-gray-700/50'}`}>
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
        <div className="min-w-0">
          <p className="font-medium text-white">
            {row.advertiser.name}
            {row.advertiser.is_banned ? <span className="ml-2 text-xs text-red-400">Banned</span>
              : !row.advertiser.is_advertiser && <span className="ml-2 text-xs text-red-400">Not an advertiser now</span>}
          </p>
          <p className="text-xs text-gray-400"><OrderLink number={row.order_number} id={row.id} /> of {row.customer} · {row.service_name}</p>
        </div>
        <div className="text-right">
          {gold.since && <p className="font-bold text-wow-gold">{formatGold(gold.left)} has to come</p>}
          {gold.since && <p className={`text-xs ${gold.is_late ? 'text-red-400' : 'text-gray-400'}`}>since {formatDateTime(gold.since)}</p>}
        </div>
      </div>
      <p className="text-sm text-gray-300">
        {howItIs(row)}
        {gold.since && gold.arrived > 0 && ` · ${formatGold(gold.arrived)} arrived`}
        {gold.since && gold.to && ` · to ${characterName(gold.to)}`}
      </p>
      {gold.is_late && !gold.is_cancelled && (
        <p className="text-xs text-gray-400">
          Its customer can cancel it, and so can an admin of the orders. {hasPermission(user, 'MANAGE_ORDERS')
            ? <Link to={`/admin/orders/${row.id}`} className="text-wow-gold hover:underline">Open the order</Link> : whoGives('MANAGE_ORDERS')}
        </p>
      )}
      {isOwn && <p className="text-sm text-gray-400">{ANOTHER_ADMIN_WRITES}</p>}
      {gold.since && !isWriting && !isOwn && (
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => setIsWriting(true)} className={`${button} bg-green-600 hover:bg-green-700`}>Write It Down</button>
          {gold.state === 'handed_over' && <button type="button" onClick={() => onDecide('not_arrived')} className={quiet}>It Did Not Arrive</button>}
          {(gold.is_cancelled || !gold.arrived) && (
            <button type="button" onClick={() => onDecide('not_paid')} className={quiet}>{gold.is_cancelled ? 'No Gold to Give Back' : 'Nobody Paid'}</button>
          )}
          {gold.is_cancelled && (
            <button type="button" onClick={() => onDecide('covered', gold.left)} className={quiet}>Refund From the Platform</button>
          )}
        </div>
      )}
      {isWriting && (
        <HandOverForm order={asOrder(row)} title="Write It Down" onDone={() => setIsWriting(false)} onCancel={() => setIsWriting(false)} />
      )}
      {row.refund && !isOwn && <OrderRefund key={row.id} order={asOrder(row)} admin />}
    </li>
  )
}

/** The gold of the customers that is with their advertisers, the oldest first, and what has to go back of the orders that they
 *  collected. An admin who only manages the payments does all of it here. */
export default function GoldWithAdvertisers() {
  const { isAuthenticated } = useAuth()
  const [deciding, setDeciding] = useState<Deciding | null>(null)
  const [isAdding, setIsAdding] = useState(false)
  const [number, setNumber] = useState('')
  const query = useQuery({
    queryKey: QUERY_KEYS.adminHandOvers, queryFn: () => adminApi.getHandOvers(), enabled: isAuthenticated, refetchInterval: 60_000,
  })
  const rows = query.data?.data?.orders ?? []

  return (
    <section aria-labelledby="gold-with-advertisers" className="card p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
        <h2 id="gold-with-advertisers" className="text-lg sm:text-xl font-bold">Gold With Advertisers</h2>
        <button type="button" onClick={() => setIsAdding(true)} className="text-xs bg-wow-accent hover:bg-gray-600 px-3 py-1.5 rounded font-medium transition-colors">
          Add an Order
        </button>
      </div>
      <p className="text-sm text-gray-400 mb-4">
        The orders whose advertiser collects the gold. Each order starts when you have the gold and write it down here.
      </p>
      <div className="mb-4"><ArrivedMail /></div>
      {query.isLoading ? <div className="h-16 bg-wow-accent/50 rounded animate-pulse" />
        : query.isLoadingError ? <FailedQuery query={query} what="the gold with advertisers" />
          : rows.length === 0 ? <p className="text-gray-400 text-center py-6">No advertiser has gold of a customer</p>
            : (
              <ul className="space-y-3">
                {rows.map((row) => (
                  <Row
                    key={row.id} row={row}
                    onDecide={(what, gold) => setDeciding({
                      what, gold, orderNumber: row.order_number, customer: row.customer, advertiser: row.advertiser.name, isCancelled: row.hand_over.is_cancelled,
                    })}
                  />
                ))}
              </ul>
            )}
      <HandOverDecision deciding={deciding} onClose={() => setDeciding(null)} />
      <ConfirmAction
        isOpen={isAdding}
        onConfirm={() => {
          setIsAdding(false)
          setDeciding({ what: 'paid', orderNumber: number.trim().toUpperCase(), customer: 'The customer', advertiser: 'its advertiser' })
          setNumber('')
        }}
        onCancel={() => setIsAdding(false)}
        title="Add an Order"
        message="An order whose customer had paid its advertiser when an admin collected it or it was cancelled, and neither of the two can say it any more."
        confirmLabel="Next"
        variant="warning"
        isReady={number.trim() !== ''}
      >
        <form className="mt-4" onSubmit={(event: FormEvent) => event.preventDefault()}>
          <label htmlFor="add-hand-over" className="block text-xs text-gray-400 mb-1">Order number</label>
          <input
            id="add-hand-over" className="input w-full font-mono" value={number} onChange={(e) => setNumber(e.target.value)} maxLength={20} placeholder="WOW-…"
          />
        </form>
      </ConfirmAction>
    </section>
  )
}
