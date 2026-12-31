import { counted, formatDateTime, formatGold } from '../../../utils/format'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useLocation } from 'react-router'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { useAsked } from '../../../hooks/useAsked'
import { hasRole } from '../../../services/api/auth'
import { adminApi, advertiserPaymentsApi } from '../../../services/api'
import type { HandOverRow } from '../../../services/api'
import type { AdvertiserPayout } from '../../../services/api/payments'
import OrderLink from '../../../components/admin/OrderLink'
import PageHead from '../../../components/admin/PageHead'
import StatusBadge from '../../../components/ui/StatusBadge'
import { ANOTHER_ADMIN_PAYS, paysThemselves } from '../../../utils/permissions'
import { ALL_TIME, DataTable, type Column, DetailRow, OnlySome, SlidePanel, DateRangePicker, Tabs, tabPanel, useToast } from '../../../components/admin/shared'
import { deadline } from '../../booster/shared/RollCountdown'
import Field from '../../../components/ui/Field'
import QueryError from '../../../components/ui/QueryError'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import { refreshHandOvers } from '../../../utils/handOver'
import { stateOf, type StateOf } from '../../../utils/status'
import ActivePayouts from './ActivePayouts'
import { payoutDay } from './BoosterPaysHelpers'
import GoldWithAdvertisers from './GoldWithAdvertisers'
import PayoutFigures from './PayoutFigures'
import PayoutPanel, { type PayoutCode } from './PayoutPanel'
import PayoutQueue, { howManyStarted, nameOf, type StartedPayout, type WhoWaits } from './PayoutQueue'
import StartPayoutPanel from './StartPayoutPanel'
import { apiReason, cameNoAnswer, goldReason } from '../../../utils/apiError'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface AdvertiserEarning {
  id: string
  discord_username: string
  completed_orders: number
  total_earnings: number
  total_paid: number
  unpaid: number
  /** All that they have had, also what they kept of orders that go on: it is the most that they can pay back. */
  had: number
  /** What nobody has sent of `unpaid`, and the orders that a payout of it can name. */
  waiting: number
  waiting_order_ids: string[]
  /** More gold than they earned: then nothing is unpaid. */
  owes?: number
  is_advertiser?: boolean
  is_banned?: boolean
  unpaid_order_ids?: string[]
}

/** How an advertiser is with the platform, with the states of the commission of one order. */
const earningState = ({ unpaid, owes = 0 }: AdvertiserEarning): [StateOf, string] => (owes > 0 ? ['debt', 'owes'] : ['commission', unpaid > 0 ? 'waiting' : 'paid'])
function EarningStatus({ one }: { one: AdvertiserEarning }) {
  const [kind, status] = earningState(one)
  return <StatusBadge kind={kind} status={status} />
}

/** What a payout was, if it was not one that an admin sent. */
function historyKind({ kind, kept_order_number, kept_order_id }: AdvertiserPayout): ReactNode {
  const order = kept_order_number && <OrderLink number={kept_order_number} id={kept_order_id} />
  if (kind === 'paid_back') return <>Paid back{order && <>, kept from {order}</>}</>
  return kind === 'kept' ? <>Kept from {order}</> : null
}

/** Whoever cannot collect any more, with gold in their hands or a debt. */
function FormerMark({ one }: { one: AdvertiserEarning }) {
  const mark = one.is_banned ? 'Banned' : one.is_advertiser === false ? 'Not an advertiser now' : null
  return mark && <span className="ml-2 text-xs text-red-400">{mark}</span>
}

/** What there is to look at, under what has to be paid. */
const TABS = [{ id: 'advertisers', name: 'By Advertiser' }, { id: 'history', name: 'History' }] as const

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export default function AdvertiserPaysTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const { filters, ask } = useAsked('tab')
  const tab = TABS.find(({ id }) => id === filters.tab)?.id ?? 'advertisers'

  // Panel state
  const [selectedEarning, setSelectedEarning] = useState<AdvertiserEarning | null>(null)
  const [payee, setPayee] = useState<WhoWaits | null>(null)
  const [selectedPaymentId, setSelectedPaymentId] = useState<string | null>(null)
  /** The code of the payout that was started a moment ago. */
  const [started, setStarted] = useState<PayoutCode | null>(null)
  const [results, setResults] = useState<StartedPayout[] | null>(null)
  const [paysBack, setPaysBack] = useState<AdvertiserEarning | null>(null)

  // Of the history alone
  const [paymentsDateRange, setPaymentsDateRange] = useState(ALL_TIME)

  // -------------------------------------------------------------------------
  // Queries
  // -------------------------------------------------------------------------

  const earningsQuery = useQuery({
    queryKey: ['admin-advertiser-earnings'],
    queryFn: () => adminApi.getAdvertiserEarnings(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })

  const paymentsQuery = useQuery({
    queryKey: ['admin-advertiser-payments'],
    queryFn: () => advertiserPaymentsApi.list({ page_size: 50 }),
    enabled: isAuthenticated && hasRole(user, 'admin') && tab === 'history',
  })
  // All of them, however old they are: the history has the last ones
  const openQuery = useQuery({
    queryKey: QUERY_KEYS.adminAdvertiserPaymentsOpen,
    queryFn: () => advertiserPaymentsApi.listOpen(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const activePayments = openQuery.data?.data?.payments ?? []
  // Also of one that was read before: what it says can have been paid since
  const failed = [earningsQuery, openQuery].find(({ isError }) => isError)
  // The same as the section of that gold: who is late with the gold of a customer, before they are paid
  const { data: handOversData, isLoading: handOversLoading } = useQuery({
    queryKey: QUERY_KEYS.adminHandOvers, queryFn: () => adminApi.getHandOvers(), enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const withThem = useMemo(() => (handOversData?.data?.orders ?? []).filter((row) => row.hand_over.since), [handOversData])
  const lateOf = (id: string) => withThem.find((row) => row.advertiser.id === id && row.hand_over.is_late)
  const { data: advertiserEarningsData, isLoading: earningsLoading } = earningsQuery
  // As they are now, and not as when it was opened: another admin can write gold of theirs meanwhile
  const whoPaysBack = paysBack && (((advertiserEarningsData?.data?.advertisers ?? []) as AdvertiserEarning[]).find(({ id }) => id === paysBack.id) ?? paysBack)
  const { data: advertiserPaymentsData, isLoading: paymentsLoading } = paymentsQuery

  // A notice about that gold opens its place, and what is over it can take the whole screen
  const handOvers = useRef<HTMLDivElement>(null)
  const isAskedFor = useLocation().hash === '#gold-with-advertisers' && !earningsLoading && !handOversLoading && !openQuery.isLoading
  useEffect(() => {
    if (isAskedFor) handOvers.current?.scrollIntoView({ block: 'start' })
  }, [isAskedFor])

  // -------------------------------------------------------------------------
  // Mutations
  // -------------------------------------------------------------------------

  /** Each step of a payout changes who waits, what is open and the history. */
  const refresh = () => {
    for (const queryKey of [['admin-advertiser-payments'], ['admin-advertiser-earnings'], QUERY_KEYS.owed]) queryClient.invalidateQueries({ queryKey })
  }

  const why = (error: unknown) => apiReason(error, 'Look at Active Payouts before you try again.')

  const start = useMutation({
    mutationFn: ({ one, amount }: { one: WhoWaits; amount: number }) =>
      advertiserPaymentsApi.initiate({ advertiser_id: one.id, amount, notes: `Payout to ${one.name}`, order_ids: one.orderIds }),
    onSuccess: ({ data }) => {
      setPayee(null)
      setStarted({ id: data.id, code: data.payment_code })
      setSelectedPaymentId(data.id)
    },
    onSettled: refresh,
  })
  const startSome = useMutation({
    mutationFn: (some: WhoWaits[]) => advertiserPaymentsApi.initiateBulk(some.map(({ id, gold, orderIds }) => ({ advertiser_id: id, amount: gold, order_ids: orderIds }))),
    onSuccess: ({ data }, some) => {
      setResults(data.results.map((one) => ({ ...one, name: nameOf(one.advertiser_id, one.advertiser_name, some) })))
      addToast(howManyStarted(data.results))
    },
    onError: (error) => addToast({ type: 'error', title: 'Failed to start the payouts', message: why(error) }),
    onSettled: refresh,
  })

  const paidBackMutation = useMutation({
    mutationFn: (data: { advertiser_id: string; amount: number; had: number }) => advertiserPaymentsApi.writeDownPaidBack(data),
    onSuccess: ({ data }) => {
      addToast({
        type: 'success', title: `${formatGold(data.amount)} written down`,
        message: data.owes ? `They still owe ${formatGold(data.owes)}.` : data.unpaid ? `They owe nothing now, and ${formatGold(data.unpaid)} is left to pay them.` : 'They owe nothing now.',
      })
      setPaysBack(null)
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: cameNoAnswer(error) ? 'It may be saved already' : 'Failed to write down the gold', message: goldReason(error, 'Try again.') })
    },
    onSettled: () => refreshHandOvers(queryClient),
  })

  // -------------------------------------------------------------------------
  // Derived data
  // -------------------------------------------------------------------------

  /** Who waits for gold that nobody has sent, as Command Center counts them. What is on its way only needs its receipt: it is not paid again. */
  const payoutQueue: AdvertiserEarning[] = useMemo(() => {
    const advertisers = (advertiserEarningsData?.data?.advertisers ?? []) as AdvertiserEarning[]
    return advertisers.filter((a) => a.waiting > 0)
  }, [advertiserEarningsData])

  /** Earnings rows sorted unpaid-first */
  const earningRows: AdvertiserEarning[] = useMemo(() => {
    const advertisers = (advertiserEarningsData?.data?.advertisers ?? []) as AdvertiserEarning[]
    return [...advertisers].sort((a, b) => {
      // Whoever owes gold first, and then the unpaid
      if (!!a.owes !== !!b.owes) return a.owes ? -1 : 1
      if (a.unpaid > 0 && b.unpaid <= 0) return -1
      if (a.unpaid <= 0 && b.unpaid > 0) return 1
      return 0
    })
  }, [advertiserEarningsData])

  /** Payment rows with date filter */
  const paymentRows: AdvertiserPayout[] = useMemo(() => {
    const payments = advertiserPaymentsData?.data?.payments ?? []
    return payments.filter((p) => {
      const date = p.created_at ? deadline(p.created_at) : null
      if (paymentsDateRange.from && date && date < paymentsDateRange.from) return false
      if (paymentsDateRange.to && date && date > paymentsDateRange.to) return false
      return true
    })
  }, [advertiserPaymentsData, paymentsDateRange])

  const selectedPayment = [...activePayments, ...paymentRows].find((row) => row.id === selectedPaymentId) ?? null
  const openPayment = (row: AdvertiserPayout) => setSelectedPaymentId(row.id)

  // Summary stats
  const isKnown = !!advertiserEarningsData
  const totalUnpaid = useMemo(() => (isKnown ? earningRows.reduce((sum, e) => sum + e.unpaid, 0) : undefined), [isKnown, earningRows])
  const totalPaid = useMemo(() => (isKnown ? earningRows.reduce((sum, e) => sum + e.total_paid, 0) : undefined), [isKnown, earningRows])

  // -------------------------------------------------------------------------
  // Column definitions
  // -------------------------------------------------------------------------

  const earningsColumns: Column<AdvertiserEarning>[] = useMemo(
    () => [
      {
        key: 'discord_username',
        header: 'Advertiser',
        sortable: true,
        render: (row) => <span>{row.discord_username}<FormerMark one={row} /></span>,
        csvValue: (row) => row.discord_username,
      },
      {
        key: 'completed_orders',
        header: 'Completed Orders',
        sortable: true,
      },
      {
        key: 'total_earnings',
        header: 'Earned',
        sortable: true,
        render: (row) => <span className="text-wow-gold">{formatGold(row.total_earnings)}</span>,
        csvValue: (row) => String(row.total_earnings),
      },
      {
        key: 'total_paid',
        header: 'Paid',
        sortable: true,
        render: (row) => <span className="text-wow-gold">{formatGold(row.total_paid)}</span>,
        csvValue: (row) => String(row.total_paid),
      },
      {
        key: 'unpaid',
        header: 'Unpaid',
        sortable: true,
        render: (row) => (
          <span className={`font-bold ${row.owes ? 'text-orange-400' : row.unpaid > 0 ? 'text-red-400' : 'text-white'}`}>
            {row.owes ? `Owes ${formatGold(row.owes)}` : formatGold(row.unpaid)}
          </span>
        ),
        csvValue: (row) => String(row.owes ? -row.owes : row.unpaid),
      },
      {
        key: '__status__',
        header: 'Status',
        render: (row) => <EarningStatus one={row} />,
        csvValue: (row) => stateOf(...earningState(row)).label,
      },
    ],
    [],
  )

  const paymentColumns: Column<AdvertiserPayout>[] = useMemo(
    () => [
      {
        key: 'advertiser_name',
        header: 'Advertiser',
        sortable: true,
        render: (row) => <span>{row.advertiser_name || 'Unknown'}</span>,
        csvValue: (row) => row.advertiser_name || 'Unknown',
      },
      {
        key: 'amount',
        header: 'Amount',
        sortable: true,
        render: (row) => (
          <span>
            <span className={`font-bold ${row.amount < 0 ? 'text-red-400' : 'text-wow-gold'}`}>{formatGold(row.amount)}</span>
            {historyKind(row) && <span className="block text-xs text-gray-400">{historyKind(row)}</span>}
          </span>
        ),
        csvValue: (row) => String(row.amount),
      },
      {
        key: 'status',
        header: 'Status',
        sortable: true,
        render: (row) => <StatusBadge kind="payout" status={row.status} />,
        csvValue: (row) => stateOf('payout', row.status).label,
      },
      { key: 'created_at', header: 'Started', sortable: true, render: (row) => payoutDay(row.created_at) },
      { key: 'sent_at', header: 'Sent', sortable: true, render: (row) => payoutDay(row.sent_at) },
      { key: 'confirmed_at', header: 'Confirmed', sortable: true, render: (row) => payoutDay(row.confirmed_at) },
    ],
    [],
  )

  /** How the queue sees them. */
  const asWaiting = (one: AdvertiserEarning): WhoWaits => ({
    id: one.id, name: one.discord_username, gold: one.waiting, orderIds: one.waiting_order_ids, what: counted(one.completed_orders, 'completed order'),
    warns: <LateMark row={lateOf(one.id)} />,
    isApart: !!lateOf(one.id),  // whoever is late with the gold of a customer: the admin decides
  })

  function earningPanelFooter(row: AdvertiserEarning) {
    const paysSelf = paysThemselves(user, row.id)
    return (
      <div className="flex flex-wrap justify-end gap-2">
        {row.waiting > 0 && paysSelf && <p className="w-full text-sm text-gray-400">{ANOTHER_ADMIN_PAYS}</p>}
        {row.had > 0 && paysSelf && <p className="w-full text-sm text-gray-400">Another admin writes down the gold that you pay back.</p>}
        <button type="button" onClick={() => setSelectedEarning(null)} className="btn-secondary text-sm mr-auto">Close</button>
        {row.had > 0 && !paysSelf && (
          <button
            type="button" className="btn-secondary text-sm"
            onClick={() => {
              setSelectedEarning(null)
              setPaysBack(row)
            }}
          >
            Write Down Gold Paid Back
          </button>
        )}
        {row.waiting > 0 && !paysSelf && !failed && (
          <button
            type="button" className="btn-primary text-sm"
            onClick={() => {
              setSelectedEarning(null)
              setPayee(asWaiting(row))
            }}
          >
            Start Payout
          </button>
        )}
      </div>
    )
  }

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  return (
    <>
      <div className="space-y-4 sm:space-y-6">
        <PageHead />

        {failed ? (
          <QueryError error={failed.error} onRetry={refresh} what="what the advertisers are owed" retrying={failed.isFetching}>
            <p className="text-gray-300 mb-2">Do not send gold before it loads.</p>
          </QueryError>
        ) : (
          <>
            <PayoutFigures unpaid={totalUnpaid} paid={totalPaid} active={openQuery.data && activePayments.length} />

            <PayoutQueue
              kind="advertiser"
              people={payoutQueue.map(asWaiting)}
              isLoading={earningsLoading}
              toSend={activePayments.filter(({ status }) => status === 'pending').map(({ advertiser_id, amount }) => ({ payee: advertiser_id, amount }))}
              onStart={setPayee}
              onStartSome={(some, done) => startSome.mutate(some, { onSuccess: done })}
              isStarting={start.isPending || startSome.isPending}
              results={results}
              onDismiss={() => setResults(null)}
              onSaid={refresh}
            />

            <ActivePayouts
              kind="advertiser" payouts={activePayments} isLoading={openQuery.isLoading} who={(payment) => payment.advertiser_name} onManage={openPayment} onSaid={refresh}
            />
          </>
        )}

        <div ref={handOvers} className="scroll-mt-4"><GoldWithAdvertisers /></div>

        {/* What failed is said once, over it */}
        {(tab === 'history' || !earningsQuery.isError) && <div className="card p-4 sm:p-6">
          <div className="flex mb-4">
            <Tabs label="What to look at" tabs={TABS} open={tab} onOpen={(id) => ask({ tab: id === 'advertisers' ? '' : id })} panel="payouts" />
          </div>
          <div {...tabPanel('payouts', tab)}>
            {tab === 'advertisers' && (
              <DataTable<AdvertiserEarning>
                columns={earningsColumns}
                data={earningRows}
                isLoading={earningsLoading}
                searchPlaceholder="Search by advertiser..."
                searchKeys={['discord_username']}
                onRowClick={setSelectedEarning}
                emptyMessage="No advertiser earnings yet"
                exportFilename="advertiser-earnings"
              />
            )}
            {tab === 'history' && (
              <>
                <DateRangePicker value={paymentsDateRange} onChange={setPaymentsDateRange} className="mb-4" />
                <DataTable<AdvertiserPayout>
                  columns={paymentColumns}
                  data={paymentRows}
                  isLoading={paymentsLoading}
                  from={{ query: paymentsQuery, what: 'the advertiser payouts' }}
                  searchPlaceholder="Search by advertiser..."
                  searchKeys={['advertiser_name']}
                  onRowClick={openPayment}
                  emptyMessage="No advertiser payouts yet"
                  isFiltered={!!(paymentsDateRange.from || paymentsDateRange.to)}
                  onClear={() => setPaymentsDateRange(ALL_TIME)}
                  exportFilename="advertiser-payouts"
                />
                <OnlySome shown={advertiserPaymentsData?.data?.payments?.length ?? 0} total={advertiserPaymentsData?.data?.total} />
              </>
            )}
          </div>
        </div>}
      </div>

      {/* Earning Detail SlidePanel */}
      <SlidePanel
        isOpen={selectedEarning !== null}
        onClose={() => setSelectedEarning(null)}
        title="Advertiser Earning Detail"
        footer={selectedEarning ? earningPanelFooter(selectedEarning) : undefined}
      >
        {selectedEarning && (
          <div className="space-y-4">
            <DetailRow label="Advertiser"><span className="text-sm text-white">{selectedEarning.discord_username}<FormerMark one={selectedEarning} /></span></DetailRow>
            <DetailRow label="Completed Orders" value={String(selectedEarning.completed_orders)} />
            <div className="border-t border-gray-700 pt-4 space-y-3">
              <DetailRow label="Earned" value={`${formatGold(selectedEarning.total_earnings)}`} gold />
              <DetailRow label="Paid" value={`${formatGold(selectedEarning.total_paid)}`} gold />
              <DetailRow
                label="Unpaid"
                value={`${formatGold(selectedEarning.unpaid)}`}
                className={selectedEarning.unpaid > 0 ? 'text-red-400 font-bold' : 'text-white font-bold'}
              />
              {!!selectedEarning.owes && <DetailRow label="Owes" value={formatGold(selectedEarning.owes)} className="text-orange-400 font-bold" />}
            </div>
            <div className="border-t border-gray-700 pt-4">
              <DetailRow label="Payout Status">
                <EarningStatus one={selectedEarning} />
              </DetailRow>
            </div>
          </div>
        )}
      </SlidePanel>

      <PayoutPanel
        kind="advertiser"
        payout={selectedPayment && {
          ...selectedPayment, payee: { id: selectedPayment.advertiser_id, name: selectedPayment.advertiser_name || 'Unknown' },
          what: historyKind(selectedPayment) ? ['What It Is', historyKind(selectedPayment)] : undefined, isWrittenDown: !!historyKind(selectedPayment),
        }}
        started={started}
        onClose={() => {
          setSelectedPaymentId(null)
          setStarted(null)
        }}
        onChanged={refresh}
      />

      <StartPayoutPanel
        kind="advertiser"
        payee={payee}
        onStart={({ amount }) => payee && start.mutate({ one: payee, amount })}
        isStarting={start.isPending}
        error={start.isError ? why(start.error) : undefined}
        onClose={() => {
          setPayee(null)
          if (start.isError) start.reset()  // it is not of the next one
        }}
      />

      {/* Gold that an advertiser gives back */}
      <SlidePanel isOpen={paysBack !== null} onClose={() => setPaysBack(null)} title={`Gold Paid Back: ${paysBack?.discord_username ?? ''}`}>
        {whoPaysBack && (
          <form
            key={whoPaysBack.had}  // what somebody else wrote down can be this gold: they look at it again
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              paidBackMutation.mutate({
                advertiser_id: whoPaysBack.id, amount: parseInt(new FormData(e.currentTarget).get('amount') as string), had: whoPaysBack.had,
              })
            }}
          >
            <p className="text-sm text-gray-300 break-words">
              {whoPaysBack.discord_username} {whoPaysBack.owes ? `owes ${formatGold(whoPaysBack.owes)}` : 'owes nothing now'}. Anything above that is commission you
              pay them later.
            </p>
            {withThem.filter((row) => row.advertiser.id === whoPaysBack.id).map((row) => (
              <p key={row.id} className="text-sm text-yellow-400 break-words">
                They have {formatGold(goldWith(row))} of {row.customer}. If this gold is of {row.order_number}, write it down there.
              </p>
            ))}
            <Field label="Gold that you received" required>
              {(control) => <input {...control} name="amount" type="number" min={1} required className="input" />}
            </Field>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setPaysBack(null)} className="btn-secondary text-sm">Cancel</button>
              <button type="submit" disabled={paidBackMutation.isPending} className="btn-primary text-sm">{paidBackMutation.isPending ? 'Saving...' : 'Write It Down'}</button>
            </div>
          </form>
        )}
      </SlidePanel>
    </>
  )
}

/** What they have of the gold of a customer, with their commission. */
const goldWith = ({ hand_over: gold }: HandOverRow) => gold.price - gold.arrived

/** In the queue of the payouts: whoever has not handed over the gold of a customer in time. */
function LateMark({ row }: { row?: HandOverRow }) {
  if (!row) return null
  return (
    <div className="text-xs text-red-400 break-words">
      Has {formatGold(goldWith(row))} of <OrderLink number={row.order_number} id={row.id} /> since {formatDateTime(row.hand_over.since!)}
    </div>
  )
}
