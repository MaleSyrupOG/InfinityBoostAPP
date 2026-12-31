import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, type Order, type RefundRow } from '../../../services/api'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import { ROUTES } from '../../../constants/routes'
import DisputeRefund from '../../../components/admin/DisputeRefund'
import OrderLink from '../../../components/admin/OrderLink'
import OrderRefund, { RefundBadge } from '../../../components/OrderRefund'
import { FailedQuery } from '../../../components/ui/QueryError'
import { formatDateTime, formatGold, receiverName } from '../../../utils/format'
import { ANOTHER_ADMIN_WRITES, leavesItsGold } from '../../../utils/permissions'

/** The part of an order that the refund and the gold of a dispute read: whoever only manages the payments cannot ask for the order. */
const asOrder = (row: RefundRow) => row as unknown as Order

/** Who gets it, where in the game, how much and since when, and how it is given: with the code of a receipt, or written down by hand. */
function Row({ row, isAsked, isAskedAlone }: { row: RefundRow; isAsked: boolean; isAskedAlone: boolean }) {
  const { user } = useAuth()
  const [isOpen, setIsOpen] = useState<boolean | null>(null)  // null: not yet. After that it is only hidden: its code is shown once
  const place = useRef<HTMLLIElement>(null), form = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (isAskedAlone) setIsOpen(true)
  }, [isAskedAlone])
  useEffect(() => {
    if (isAsked) place.current?.scrollIntoView({ block: 'center' })
  }, [isAsked])
  // It can be under the edge of the screen
  useEffect(() => {
    if (isOpen) form.current?.scrollIntoView({ block: 'nearest' })
  }, [isOpen])

  const isOwn = leavesItsGold(user, row)
  const canGive = !isOwn && (row.how === 'receipt' || row.how === 'by_hand')
  return (
    <li ref={place} aria-label={row.order_number} className={`p-3 rounded-lg border bg-wow-accent/40 space-y-2 break-words scroll-my-4 ${isAsked ? 'border-wow-gold/60' : 'border-gray-700/50'}`}>
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
        <div className="min-w-0">
          <p className="font-medium text-white">{row.customer}</p>
          <p className="text-xs text-gray-400"><OrderLink number={row.order_number} id={row.id} /> · {row.service_name}</p>
          <p className="text-sm text-gray-300">{receiverName({ character: row.character_name, realm: row.character_realm, region: row.region, faction: row.faction })}</p>
        </div>
        <div className="ml-auto text-right">
          <p className="font-bold text-wow-gold">{formatGold(row.gold)}</p>
          <p className="text-xs text-gray-400">since {formatDateTime(row.since)}</p>
          {row.refund && <RefundBadge refund={row.refund} />}
        </div>
      </div>
      {row.how === 'advertiser' && (
        <p className="text-sm text-gray-300">
          {row.advertiser} collected it, so it is given back in <Link to={ROUTES.adminHandOvers} className="text-wow-gold hover:underline">Gold With Advertisers</Link>.
        </p>
      )}
      {row.how === 'after_run' && <p className="text-sm text-gray-300">A dispute gave it back. It is given once {row.seat?.run_name} is closed.</p>}
      {isOwn && (row.how === 'receipt' || row.how === 'by_hand') && <p className="text-sm text-gray-400">{ANOTHER_ADMIN_WRITES}</p>}
      {canGive && (
        <button
          type="button" aria-expanded={!!isOpen} onClick={() => setIsOpen(!isOpen)}
          className="text-xs px-3 py-1.5 rounded font-medium transition-colors bg-wow-accent hover:bg-gray-600"
        >
          {isOpen ? 'Close' : row.refund && row.refund.status !== 'pending' ? 'Another Code' : 'Give It Back'}
        </button>
      )}
      {canGive && isOpen !== null && (
        <div ref={form} hidden={!isOpen} className="scroll-my-4">
          {row.how === 'receipt' ? <OrderRefund order={asOrder(row)} admin /> : <DisputeRefund order={asOrder(row)} canWrite isOwn={false} />}
        </div>
      )}
    </li>
  )
}

/** The gold that goes back to the customers, whoever has waited most first. The admins of the payments are the ones who give it, and the page of
 *  an order is not for whoever only does that. A notice opens the one of an order, or the ones of a raid run. */
export default function RefundsToSend({ isSettled }: { /** What is over it has come, so it does not move any more. */ isSettled: boolean }) {
  const { isAuthenticated } = useAuth()
  const asked = useSearchParams()[0].get('refund')
  const section = useRef<HTMLElement>(null)
  const query = useQuery({
    queryKey: QUERY_KEYS.adminRefunds, queryFn: () => adminApi.getRefunds(), enabled: isAuthenticated, refetchInterval: 60_000,
  })
  const rows = query.data?.data?.refunds ?? []
  // The notice can be of one that came after the list was read
  const { refetch } = query
  const [readFor, setReadFor] = useState<string | null>(null)
  useEffect(() => {
    if (asked) refetch({ cancelRefetch: false }).then(() => setReadFor(asked))
  }, [asked, refetch])
  const wanted = asked && readFor === asked ? rows.filter((row) => row.order_number === asked || row.seat?.run_name === asked) : []
  // One that was given while the page was open is still what they came for: only the first answer says that it was not there
  const [wasThere, setWasThere] = useState<string | null>(null)
  if (asked && wanted.length && wasThere !== asked) setWasThere(asked)
  const isGone = !!asked && readFor === asked && query.isSuccess && !wanted.length

  useEffect(() => {
    if (isGone && isSettled) section.current?.scrollIntoView({ block: 'start' })
  }, [isGone, isSettled])

  return (
    <section ref={section} aria-labelledby="refunds-to-send" className="card p-4 sm:p-6 scroll-mt-4">
      <h2 id="refunds-to-send" className="text-lg sm:text-xl font-bold">Refunds to Send</h2>
      <p className="text-sm text-gray-400 mt-1 mb-4">Give the gold in the game first, and then write it down here.</p>
      {isGone && wasThere !== asked && <p className="text-sm text-gray-300 mb-3">{asked} does not wait for a refund any more.</p>}
      {query.isLoading ? <div className="h-16 bg-wow-accent/50 rounded animate-pulse" />
        : query.isLoadingError ? <FailedQuery query={query} what="the refunds" />
          : rows.length === 0 ? <p className="text-gray-400 text-center py-2">No customer waits for their gold</p>
            : (
              <ul className="space-y-3">
                {rows.map((row) => <Row key={row.id} row={row} isAsked={isSettled && row === wanted[0]} isAskedAlone={wanted.length === 1 && row === wanted[0]} />)}
              </ul>
            )}
    </section>
  )
}
