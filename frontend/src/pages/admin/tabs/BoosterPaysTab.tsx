import Avatar from '../../../components/Avatar'
import { formatGold, goldColor, utcDate } from '../../../utils/format'
import { useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { refreshPayouts } from '../../../utils/payouts'
import { useAuth } from '../../../context/AuthContext'
import { useAskEvery } from '../../../context/WebSocketContext'
import { useAsked } from '../../../hooks/useAsked'
import { hasRole } from '../../../services/api/auth'
import { adminApi, boosterPaymentsApi } from '../../../services/api'
import type { AdminPayout as PaymentRow } from '../../../services/api/payments'
import OrderLink, { PaidOrders } from '../../../components/admin/OrderLink'
import PageHead from '../../../components/admin/PageHead'
import { ALL_TIME, DataTable, type Column, OnlySome, DateRangePicker, Tabs, tabPanel, useToast } from '../../../components/admin/shared'
import QueryError, { FailedQuery } from '../../../components/ui/QueryError'
import StatusBadge from '../../../components/ui/StatusBadge'
import ActivePayouts from './ActivePayouts'
import { ConfirmedTheirs, paymentStatusBadge, paymentStatusName, payoutBadges, payoutDay } from './BoosterPaysHelpers'
import PayoutFigures from './PayoutFigures'
import PayoutPanel, { type PayoutCode } from './PayoutPanel'
import PayoutQueue, { howManyStarted, nameOf, type StartedPayout, type WhoWaits } from './PayoutQueue'
import StartPayoutPanel from './StartPayoutPanel'
import BoosterEarningsSummary from './BoosterEarningsSummary'
import EarningDetailPanel from './EarningDetailPanel'
import type { EarningRow } from './EarningDetailPanel'
import { apiReason } from '../../../utils/apiError'
import { orderStatus, stateOf } from '../../../utils/status'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface EarningEntry {
  order_id: string
  order_booster_id: string | null
  order_number: string
  run_number?: number | null
  status: string
  service_name: string
  booster_id: string
  booster_name: string
  booster_avatar: string | null
  gold_paid: number
  booster_earnings: number
  paid_out: number
  unpaid: number
  payment_status: 'unpaid' | 'paid'
  payout_status?: string | null
  required_boosters: number
  created_at: string
  completed_at: string | null
}

interface BoosterTotal {
  booster_id: string
  booster_name: string
  booster_avatar: string | null
  total_earnings: number
  total_paid: number
  total_unpaid: number
  pending_payout: number
  order_count: number
  unpaid_order_ids: string[]
}

/** What there is to look at, under what has to be paid. */
const TABS = [{ id: 'boosters', name: 'By Booster' }, { id: 'orders', name: 'By Order' }, { id: 'history', name: 'History' }] as const

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export default function BoosterPaysTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  const { filters, ask } = useAsked('tab')
  const tab = TABS.find(({ id }) => id === filters.tab)?.id ?? 'boosters'

  // Panel state
  const [selectedEarningId, setSelectedEarningId] = useState<string | null>(null)
  const [payee, setPayee] = useState<WhoWaits | null>(null)
  const [selectedPaymentId, setSelectedPaymentId] = useState<string | null>(null)
  /** The code of the payout that was started a moment ago. */
  const [started, setStarted] = useState<PayoutCode | null>(null)
  const [results, setResults] = useState<StartedPayout[] | null>(null)

  // Date range filters
  const [earningsDateRange, setEarningsDateRange] = useState(ALL_TIME)
  const [paymentsDateRange, setPaymentsDateRange] = useState(ALL_TIME)

  // -------------------------------------------------------------------------
  // Queries
  // -------------------------------------------------------------------------

  // A payout that another admin starts, sends or cancels is told to them and to its booster, and not here. Until this page asks again it says that
  // the gold waits, so it asks often, also with the live messages
  const earningsQuery = useQuery({
    queryKey: ['admin-booster-earnings'],
    queryFn: () => adminApi.getBoosterEarnings('totals'),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    refetchInterval: 10000,
    refetchOnWindowFocus: 'always',
  })
  // All the orders of the year: only while somebody looks at them, and not so often. Nobody is paid from there
  const ordersQuery = useQuery({
    queryKey: ['admin-booster-earnings', 'orders'],
    queryFn: () => adminApi.getBoosterEarnings(),
    enabled: isAuthenticated && hasRole(user, 'admin') && tab === 'orders',
    refetchInterval: useAskEvery(10000),
    refetchOnWindowFocus: 'always',
  })

  const paymentsQuery = useQuery({
    queryKey: ['admin-booster-payments'],
    queryFn: () => boosterPaymentsApi.list({ page_size: 50 }),
    enabled: isAuthenticated && hasRole(user, 'admin') && tab === 'history',
    refetchInterval: 10000,
    refetchOnWindowFocus: 'always',
  })
  const { data: boosterPaymentsData, isLoading: paymentsLoading } = paymentsQuery

  const queueQuery = useQuery({
    queryKey: ['admin-payout-queue'],
    queryFn: () => boosterPaymentsApi.getPayoutQueue(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    refetchInterval: 10000,
    refetchOnWindowFocus: 'always',
  })

  const queue = queueQuery.data?.data?.queue ?? []
  const activePayments: PaymentRow[] = queueQuery.data?.data?.active_payments ?? []
  const totals: BoosterTotal[] | undefined = earningsQuery.data?.data?.booster_totals
  // Also of one that was read before: what it says can have been paid since
  const failed = [queueQuery, earningsQuery].find(({ isError }) => isError)
  const earnings: EarningEntry[] | undefined = ordersQuery.isError ? undefined : ordersQuery.data?.data?.orders

  // -------------------------------------------------------------------------
  // Mutations
  // -------------------------------------------------------------------------

  const refresh = () => refreshPayouts(queryClient)
  const why = (error: unknown) => apiReason(error, 'Look at Active Payouts before you try again.')
  const toPay = ({ id, gold, orderIds }: WhoWaits) => ({ booster_id: id, amount: gold, order_ids: orderIds })

  const start = useMutation({
    mutationFn: ({ one, notes }: { one: WhoWaits; notes?: string }) => boosterPaymentsApi.initiate({ ...toPay(one), notes }),
    onSuccess: ({ data }) => {
      setPayee(null)
      setStarted({ id: data.id, code: data.payment_code })
      setSelectedPaymentId(data.id)
    },
    onSettled: refresh,
  })
  const startSome = useMutation({
    mutationFn: (some: WhoWaits[]) => boosterPaymentsApi.initiateBulk(some.map(toPay)),
    onSuccess: ({ data }, some) => {
      setResults(data.results.map((one) => ({ ...one, name: nameOf(one.booster_id, one.booster_name, some) })))
      addToast(howManyStarted(data.results))
    },
    onError: (error) => addToast({ type: 'error', title: 'Failed to start the payouts', message: why(error) }),
    onSettled: refresh,
  })

  // -------------------------------------------------------------------------
  // Derived data
  // -------------------------------------------------------------------------

  const earningRows: EarningRow[] = useMemo(() => {
    return (earnings ?? [])
      .map((e) => ({
        ...e,
        id: e.order_booster_id ?? `${e.order_id}-${e.booster_id}`,
      }))
      .filter((e) => {
        const date = e.created_at ? utcDate(e.created_at) : null
        if (earningsDateRange.from && date && date < earningsDateRange.from) return false
        if (earningsDateRange.to && date && date > earningsDateRange.to) return false
        return true
      })
      .sort((a, b) => {
        if (a.payment_status !== b.payment_status) {
          return a.payment_status === 'unpaid' ? -1 : 1
        }
        return 0
      })
  }, [earnings, earningsDateRange])

  const paymentRows: PaymentRow[] = useMemo(() => {
    const payments = (boosterPaymentsData?.data?.payments ?? []) as PaymentRow[]
    return payments.filter((p) => {
      const date = p.created_at ? utcDate(p.created_at) : null
      if (paymentsDateRange.from && date && date < paymentsDateRange.from) return false
      if (paymentsDateRange.to && date && date > paymentsDateRange.to) return false
      return true
    })
  }, [boosterPaymentsData, paymentsDateRange])

  // Summaries are global. The two tables have independent date filters.
  const totalUnpaid = totals?.reduce((sum, b) => sum + b.total_unpaid + (b.pending_payout ?? 0), 0)
  const totalPaid = totals?.reduce((sum, b) => sum + b.total_paid, 0)
  const selectedEarning = earningRows.find(row => row.id === selectedEarningId) ?? null
  const selectedPayment = activePayments.find(row => row.id === selectedPaymentId)
    ?? paymentRows.find(row => row.id === selectedPaymentId) ?? null
  const openPayment = (row: PaymentRow) => setSelectedPaymentId(row.id)
  // Once its gold is sent there is nothing to look at before
  const lookAt = ({ status, booster_name, orders }: PaymentRow) => status === 'pending' && <ConfirmedTheirs orders={orders} name={booster_name} />

  // -------------------------------------------------------------------------
  // Column definitions
  // -------------------------------------------------------------------------

  const earningsColumns: Column<EarningRow>[] = useMemo(
    () => [
      {
        key: 'order_number',
        header: 'Order',
        sortable: true,
        render: (row) => (
          <div>
            <OrderLink number={row.order_number} id={row.order_id} run={row.run_number} />
            {row.required_boosters > 1 && (
              <span className="block text-xs text-gray-500 mt-0.5">{row.required_boosters} boosters</span>
            )}
          </div>
        ),
        csvValue: (row) => row.order_number,
      },
      { key: 'service_name', header: 'Service', sortable: true },
      {
        key: 'booster_name',
        header: 'Booster',
        sortable: true,
        render: (row) => (
          <div className="flex items-center space-x-2">
            <Avatar src={row.booster_avatar} name={row.booster_name} className="w-6 h-6 text-xs" />
            <span>{row.booster_name}</span>
          </div>
        ),
        csvValue: (row) => row.booster_name,
      },
      {
        key: 'status',
        header: 'Status',
        sortable: true,
        render: (row) => <StatusBadge status={row.status} />,
        csvValue: (row) => orderStatus(row.status).label,
      },
      {
        key: 'payment_status',
        header: 'Payout',
        sortable: true,
        render: (row) => paymentStatusBadge(row.payment_status, row.payout_status),
        csvValue: (row) => paymentStatusName(row.payment_status, row.payout_status),
      },
      {
        key: 'gold_paid',
        header: 'Gold Paid',
        sortable: true,
        render: (row) => <span className={`text-right block ${goldColor(row.gold_paid)}`}>{formatGold(row.gold_paid)}</span>,
        csvValue: (row) => String(row.gold_paid),
      },
      {
        key: 'booster_earnings',
        header: 'Earned',
        sortable: true,
        render: (row) => <span className={`text-right block ${goldColor(row.booster_earnings)}`}>{formatGold(row.booster_earnings)}</span>,
        csvValue: (row) => String(row.booster_earnings),
      },
      {
        key: 'unpaid',
        header: 'Unpaid',
        sortable: true,
        render: (row) => (
          <span className={`font-bold text-right block ${goldColor(row.unpaid, true)}`}>
            {formatGold(row.unpaid)}
          </span>
        ),
        csvValue: (row) => String(row.unpaid),
      },
    ],
    [],
  )

  const paymentColumns: Column<PaymentRow>[] = useMemo(
    () => [
      { key: 'booster_name', header: 'Booster', sortable: true },
      {
        key: 'order_numbers',
        header: 'Orders',
        render: row => <PaidOrders orders={row.orders} />,
        csvValue: row => row.order_numbers.join(', ') || 'Manual payout',
      },
      {
        key: 'amount',
        header: 'Amount',
        sortable: true,
        render: (row) => <span className={`font-bold ${goldColor(row.amount)}`}>{formatGold(row.amount)}</span>,
        csvValue: (row) => String(row.amount),
      },
      {
        key: 'status',
        header: 'Status',
        sortable: true,
        render: payoutBadges,
        csvValue: (row) => stateOf('payout', row.status).label,
      },
      { key: 'created_at', header: 'Started', sortable: true, render: (row) => payoutDay(row.created_at) },
      { key: 'sent_at', header: 'Sent', sortable: true, render: (row) => payoutDay(row.sent_at) },
      { key: 'confirmed_at', header: 'Confirmed', sortable: true, render: (row) => payoutDay(row.confirmed_at) },
    ],
    [],
  )

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  if (failed) {
    return (
      <div className="space-y-4 sm:space-y-6">
        <PageHead />
        <QueryError error={failed.error} onRetry={() => void refresh()} what="what the boosters are owed" retrying={failed.isFetching}>
          <p className="text-gray-300 mb-2">Do not send gold before it loads.</p>
        </QueryError>
      </div>
    )
  }

  return (
    <>
      <div className="space-y-4 sm:space-y-6">
        <PageHead />
        <PayoutFigures unpaid={totalUnpaid} paid={totalPaid} active={queueQuery.data && activePayments.length} />

        <PayoutQueue
          kind="booster"
          people={queue.map((item) => ({
            id: item.booster_id, name: item.booster_name, gold: item.total_unpaid_gold, problem: item.problem,
            orderIds: item.unpaid_orders.flatMap(({ order_ids }) => order_ids), orders: item.unpaid_orders.map(({ order_number, payout_amount }) => [order_number, payout_amount]),
            what: <PaidOrders orders={item.unpaid_orders.map(({ order_ids, order_number, run_number }) => ({ order_number, order_id: order_ids[0], run_number }))} />,
            warns: <ConfirmedTheirs orders={item.unpaid_orders} name={item.booster_name} />,
          }))}
          isLoading={queueQuery.isLoading}
          toSend={activePayments.filter(({ status }) => status === 'pending').map(({ booster_id, amount }) => ({ payee: booster_id, amount }))}
          onStart={setPayee}
          onStartSome={(some, done) => startSome.mutate(some, { onSuccess: done })}
          isStarting={start.isPending || startSome.isPending}
          results={results}
          onDismiss={() => setResults(null)}
          onSaid={() => void refresh()}
        />

        <ActivePayouts
          kind="booster" payouts={activePayments} isLoading={queueQuery.isLoading} who={(payment) => payment.booster_name}
          what={(payment) => <><PaidOrders orders={payment.orders} />{lookAt(payment)}</>}
          onManage={openPayment} onSaid={() => void refresh()}
        />

        <div className="card p-4 sm:p-6">
          <div className="flex mb-4">
            <Tabs label="What to look at" tabs={TABS} open={tab} onOpen={(id) => ask({ tab: id === 'boosters' ? '' : id })} panel="payouts" />
          </div>
          <div {...tabPanel('payouts', tab)}>
            {tab === 'boosters' && <BoosterEarningsSummary boosterTotals={totals} earningsLoading={earningsQuery.isLoading} />}
            {tab === 'orders' && (ordersQuery.isError ? <FailedQuery query={ordersQuery} what="the booster earnings" /> : (
              <>
                <DateRangePicker value={earningsDateRange} onChange={setEarningsDateRange} className="mb-4" />
                <DataTable<EarningRow>
                  columns={earningsColumns}
                  data={earningRows}
                  isLoading={ordersQuery.isLoading}
                  searchPlaceholder="Search by order, service, or booster..."
                  searchKeys={['order_number', 'service_name', 'booster_name']}
                  onRowClick={row => setSelectedEarningId(row.id)}
                  emptyMessage="No booster earnings yet"
                  isFiltered={!!(earningsDateRange.from || earningsDateRange.to)}
                  onClear={() => setEarningsDateRange(ALL_TIME)}
                  exportFilename="booster-earnings"
                />
              </>
            ))}
            {tab === 'history' && (
              <>
                <p className="text-sm text-gray-400 mb-4">
                  Only confirmed payouts count toward Total Paid. If a cancelled payout was marked as sent, verify the in-game trade before sending gold again.
                </p>
                <DateRangePicker value={paymentsDateRange} onChange={setPaymentsDateRange} className="mb-4" />
                <DataTable<PaymentRow>
                  columns={paymentColumns}
                  data={paymentRows}
                  isLoading={paymentsLoading}
                  from={{ query: paymentsQuery, what: 'the booster payouts' }}
                  searchPlaceholder="Search by booster or order..."
                  searchKeys={['booster_name', 'order_numbers']}
                  onRowClick={openPayment}
                  emptyMessage="No payouts yet"
                  isFiltered={!!(paymentsDateRange.from || paymentsDateRange.to)}
                  onClear={() => setPaymentsDateRange(ALL_TIME)}
                  exportFilename="booster-payouts"
                />
                <OnlySome shown={boosterPaymentsData?.data?.payments?.length ?? 0} total={boosterPaymentsData?.data?.total} />
              </>
            )}
          </div>
        </div>
      </div>

      <EarningDetailPanel
        selectedEarning={selectedEarning}
        onClose={() => setSelectedEarningId(null)}
      />

      <PayoutPanel
        kind="booster"
        payout={selectedPayment && {
          ...selectedPayment, payee: { id: selectedPayment.booster_id, name: selectedPayment.booster_name }, what: ['Orders', <PaidOrders orders={selectedPayment.orders} />],
          warns: lookAt(selectedPayment),
        }}
        started={started}
        onClose={() => {
          setSelectedPaymentId(null)
          setStarted(null)
        }}
        onChanged={() => void refresh()}
      />

      <StartPayoutPanel
        kind="booster"
        payee={payee}
        onStart={({ notes }) => payee && start.mutate({ one: payee, notes })}
        isStarting={start.isPending}
        error={start.isError ? why(start.error) : undefined}
        onClose={() => {
          setPayee(null)
          if (start.isError) start.reset()  // it is not of the next one
        }}
      />
    </>
  )
}
