import PageTitle from '../../../components/PageTitle'
import Avatar from '../../../components/Avatar'
import { formatDateTime, formatGold } from '../../../utils/format'
import { useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { refreshPayouts } from '../../../utils/payouts'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { adminApi, boosterPaymentsApi } from '../../../services/api'
import PayoutsToSend from '../../../components/addon/PayoutsToSend'
import OrderLink, { PaidOrders } from '../../../components/admin/OrderLink'
import { DataTable, type Column, OnlySome, DateRangePicker, type DateRange, useToast } from '../../../components/admin/shared'
import type { PayoutQueueItem, BulkInitiateResult } from '../../../services/api'
import StatusBadge from '../../../components/ui/StatusBadge'
import { paymentStatusBadge, payoutBadges } from './BoosterPaysHelpers'
import BoosterPaysSummaryBar from './BoosterPaysSummaryBar'
import PayoutQueue from './PayoutQueue'
import BoosterEarningsSummary from './BoosterEarningsSummary'
import EarningDetailPanel from './EarningDetailPanel'
import type { EarningRow } from './EarningDetailPanel'
import PaymentDetailPanel from './PaymentDetailPanel'
import type { PaymentRow } from './PaymentDetailPanel'
import PayBoosterPanel from './PayBoosterPanel'
import { deadline } from '../../booster/shared/RollCountdown'
import { apiReason } from '../../../utils/apiError'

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

interface EarningsResponse {
  orders: EarningEntry[]
  booster_totals: BoosterTotal[]
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export default function BoosterPaysTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()

  // Panel state
  const [selectedEarningId, setSelectedEarningId] = useState<string | null>(null)
  const [payBooster, setPayBooster] = useState<PayoutQueueItem | null>(null)
  const [selectedPaymentId, setSelectedPaymentId] = useState<string | null>(null)

  // Payout queue state
  const [selectedQueueIds, setSelectedQueueIds] = useState<Set<string>>(new Set())
  const [bulkResults, setBulkResults] = useState<BulkInitiateResult[] | null>(null)

  // Date range filters
  const [earningsDateRange, setEarningsDateRange] = useState<DateRange>({ from: null, to: null, preset: 'All time' })
  const [paymentsDateRange, setPaymentsDateRange] = useState<DateRange>({ from: null, to: null, preset: 'All time' })

  // Viewed code state for payment detail panel
  const [viewedCode, setViewedCode] = useState<{ paymentId: string; code: string } | null>(null)

  // -------------------------------------------------------------------------
  // Queries
  // -------------------------------------------------------------------------

  const { data: boosterEarningsData, isLoading: earningsLoading, isError: earningsFailed } = useQuery({
    queryKey: ['admin-booster-earnings'],
    queryFn: () => adminApi.getBoosterEarnings(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    refetchInterval: 10000,
    refetchOnWindowFocus: 'always',
  })

  const { data: boosterPaymentsData, isLoading: paymentsLoading, isError: paymentsFailed } = useQuery({
    queryKey: ['admin-booster-payments'],
    queryFn: () => boosterPaymentsApi.list({ page_size: 50 }),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    refetchInterval: 10000,
    refetchOnWindowFocus: 'always',
  })

  const { data: payoutQueueData, isLoading: queueLoading, isError: queueFailed } = useQuery({
    queryKey: ['admin-payout-queue'],
    queryFn: () => boosterPaymentsApi.getPayoutQueue(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
    refetchInterval: 10000,
    refetchOnWindowFocus: 'always',
  })

  const payoutQueue: PayoutQueueItem[] = payoutQueueData?.data?.queue ?? []
  const activePayments: PaymentRow[] = payoutQueueData?.data?.active_payments ?? []
  const earningsData: EarningsResponse | undefined = boosterEarningsData?.data

  // -------------------------------------------------------------------------
  // Mutations
  // -------------------------------------------------------------------------

  const refresh = () => refreshPayouts(queryClient)

  function failed(error: unknown) {
    addToast({
      type: 'error', title: 'Payout not updated', message: apiReason(error, 'Review Active Payouts before trying again.'),
    })
    setPayBooster(null)
    setViewedCode(null)
  }

  const initiatePaymentMutation = useMutation({
    mutationFn: (data: { booster_id: string; amount: number; notes?: string; order_ids: string[] }) =>
      boosterPaymentsApi.initiate(data),
    onSuccess: ({ data }) => {
      setPayBooster(null)
      setSelectedQueueIds(new Set())
      setViewedCode({ paymentId: data.id, code: data.payment_code })
      setSelectedPaymentId(data.id)
    },
    onError: failed,
    onSettled: refresh,
  })

  const updatePayment = useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'send' | 'cancel' | 'renew' }) => {
      if (action === 'renew') return boosterPaymentsApi.renewCode(id)
      return action === 'send' ? boosterPaymentsApi.markSent(id) : boosterPaymentsApi.cancel(id)
    },
    onSuccess: ({ data }, { id, action }) => {
      setViewedCode(action === 'renew' ? { paymentId: id, code: data.payment_code } : null)
      if (action !== 'renew') setSelectedPaymentId(null)
      const title = {
        send: 'Gold marked as sent. Awaiting booster confirmation.',
        cancel: 'Payout cancelled. The orders are back in the queue.',
        renew: 'Receipt code renewed. Do not send gold again.',
      }[action]
      addToast({ type: 'success', title })
    },
    onError: failed,
    onSettled: refresh,
  })

  const viewCodeMutation = useMutation({
    mutationFn: (paymentId: string) => boosterPaymentsApi.getCode(paymentId),
    onSuccess: (response, paymentId) => {
      setViewedCode({ paymentId, code: response.data.payment_code })
    },
    onError: error => {
      failed(error)
      void refresh()
    },
  })

  const bulkInitiateMutation = useMutation({
    mutationFn: (items: { booster_id: string; amount: number; order_ids: string[] }[]) =>
      boosterPaymentsApi.initiateBulk(items),
    onSuccess: (response) => {
      setBulkResults(response.data.results)
      setSelectedQueueIds(new Set())
    },
    onError: failed,
    onSettled: refresh,
  })

  // -------------------------------------------------------------------------
  // Derived data
  // -------------------------------------------------------------------------

  const earningRows: EarningRow[] = useMemo(() => {
    const orders = earningsData?.orders ?? []
    return orders
      .map((e) => ({
        ...e,
        id: e.order_booster_id ?? `${e.order_id}-${e.booster_id}`,
      }))
      .filter((e) => {
        const date = e.created_at ? deadline(e.created_at) : null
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
  }, [earningsData, earningsDateRange])

  const paymentRows: PaymentRow[] = useMemo(() => {
    const payments = (boosterPaymentsData?.data?.payments ?? []) as PaymentRow[]
    return payments.filter((p) => {
      const date = p.created_at ? deadline(p.created_at) : null
      if (paymentsDateRange.from && date && date < paymentsDateRange.from) return false
      if (paymentsDateRange.to && date && date > paymentsDateRange.to) return false
      return true
    })
  }, [boosterPaymentsData, paymentsDateRange])

  // Summaries are global. The two tables have independent date filters.
  const totals = earningsData?.booster_totals ?? []
  const totalUnpaid = totals.reduce((sum, b) => sum + b.total_unpaid + (b.pending_payout ?? 0), 0)
  const totalPaid = totals.reduce((sum, b) => sum + b.total_paid, 0)
  const selectedEarning = earningRows.find(row => row.id === selectedEarningId) ?? null
  const selectedPayment = activePayments.find(row => row.id === selectedPaymentId)
    ?? paymentRows.find(row => row.id === selectedPaymentId) ?? null
  function openPayment(row: PaymentRow) {
    setViewedCode(null)
    setSelectedPaymentId(row.id)
  }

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
        csvValue: (row) => row.status,
      },
      {
        key: 'payment_status',
        header: 'Payout',
        sortable: true,
        render: (row) => paymentStatusBadge(row.payment_status, row.payout_status),
        csvValue: (row) => row.payout_status ?? row.payment_status,
      },
      {
        key: 'gold_paid',
        header: 'Gold Paid',
        sortable: true,
        render: (row) => <span className="text-right block">{formatGold(row.gold_paid)}</span>,
        csvValue: (row) => String(row.gold_paid),
      },
      {
        key: 'booster_earnings',
        header: 'Booster Cut',
        sortable: true,
        render: (row) => <span className="text-wow-gold text-right block">{formatGold(row.booster_earnings)}</span>,
        csvValue: (row) => String(row.booster_earnings),
      },
      {
        key: 'unpaid',
        header: 'Unpaid',
        sortable: true,
        render: (row) => (
          <span className={`font-bold text-right block ${row.unpaid > 0 ? 'text-red-400' : 'text-green-400'}`}>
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
        render: (row) => <span className="text-wow-gold font-bold">{formatGold(row.amount)}</span>,
        csvValue: (row) => String(row.amount),
      },
      {
        key: 'status',
        header: 'Status',
        sortable: true,
        render: payoutBadges,
        csvValue: (row) => row.status,
      },
      {
        key: 'created_at',
        header: 'Initiated',
        sortable: true,
        render: (row) => <span className="text-sm text-gray-400">{formatDateTime(row.created_at)}</span>,
        csvValue: (row) => row.created_at,
      },
      {
        key: 'sent_at',
        header: 'Marked sent',
        sortable: true,
        render: row => <span className="text-sm text-gray-400">{row.sent_at ? formatDateTime(row.sent_at) : '-'}</span>,
        csvValue: row => row.sent_at ?? '',
      },
      {
        key: 'confirmed_at',
        header: 'Confirmed',
        sortable: true,
        render: (row) =>
          row.confirmed_at ? (
            <span className="text-green-400 text-sm">{formatDateTime(row.confirmed_at)}</span>
          ) : (
            <span className="text-gray-500">-</span>
          ),
        csvValue: (row) => row.confirmed_at ?? '',
      },
    ],
    [],
  )

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  if (earningsFailed || paymentsFailed || queueFailed) {
    return (
      <div className="space-y-4 sm:space-y-6">
        <PageTitle />
        <div role="alert" className="card p-6 text-amber-400">
          Unable to verify the latest payouts. Refresh before sending gold.
          <button className="btn-secondary ml-3" onClick={() => void refresh()}>Refresh</button>
        </div>
      </div>
    )
  }

  return (
    <>
      <div className="space-y-4 sm:space-y-6">
        <PageTitle />
        {earningsLoading || queueLoading ? (
          <div className="card p-4 text-gray-400">Loading payout totals…</div>
        ) : (
          <BoosterPaysSummaryBar
            totalUnpaid={totalUnpaid}
            totalPaid={totalPaid}
            pendingPayments={activePayments.length}
          />
        )}

        <PayoutQueue
          payoutQueue={payoutQueue}
          toSend={activePayments.filter(row => !row.sent_at)}
          onManage={openPayment}
          queueLoading={queueLoading}
          selectedQueueIds={selectedQueueIds}
          onSelectedQueueIdsChange={setSelectedQueueIds}
          bulkResults={bulkResults}
          onBulkResultsDismiss={() => setBulkResults(null)}
          onBulkInitiate={(items) => bulkInitiateMutation.mutate(items)}
          bulkInitiating={bulkInitiateMutation.isPending || initiatePaymentMutation.isPending}
          onPayBooster={setPayBooster}
          onSent={() => void refresh()}
        />

        <PayoutsToSend kind="booster" open={activePayments.filter(row => row.status === 'pending').length} onSaid={() => void refresh()} />

        {activePayments.length > 0 && (
          <section aria-label="Active Payouts" className="card p-4 sm:p-6">
            <h2 className="text-lg sm:text-xl font-bold">Active Payouts</h2>
            <p className="text-sm text-gray-400 mt-1 mb-4">
              These orders already have a payout code. Only send gold once.
            </p>
            <div className="space-y-2">
              {activePayments.map(payment => (
                <div key={payment.id} className="flex flex-wrap items-center gap-3 p-3 rounded-lg border border-gray-700/50 bg-wow-accent/40">
                  <div className="flex-1 min-w-36">
                    <div className="font-medium">{payment.booster_name}</div>
                    <div className="text-xs text-gray-400"><PaidOrders orders={payment.orders} /></div>
                  </div>
                  {payoutBadges(payment)}
                  <span className="text-wow-gold font-bold">{formatGold(payment.amount)}</span>
                  <button
                    className="text-xs bg-wow-accent hover:bg-gray-600 px-3 py-1.5 rounded font-medium"
                    onClick={() => openPayment(payment)}
                  >
                    Manage
                  </button>
                </div>
              ))}
            </div>
          </section>
        )}

        <BoosterEarningsSummary
          boosterTotals={earningsData?.booster_totals}
          earningsLoading={earningsLoading}
        />

        {/* Order Earnings Detail */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Order Earnings Detail</h2>
          <DateRangePicker value={earningsDateRange} onChange={setEarningsDateRange} className="mb-4" />
          <DataTable<EarningRow>
            columns={earningsColumns}
            data={earningRows}
            isLoading={earningsLoading}
            searchPlaceholder="Search by order, service, or booster..."
            searchKeys={['order_number', 'service_name', 'booster_name']}
            onRowClick={row => setSelectedEarningId(row.id)}
            emptyMessage="No booster earnings yet"
            emptyDescription="Earnings will appear here once boosters complete orders"
            exportFilename="booster-earnings"
          />
        </div>

        {/* Payout History */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold">Payout History</h2>
          <p className="text-sm text-gray-400 mt-1 mb-4">
            Only confirmed payouts count toward Total Paid. If a cancelled payout was marked as sent, verify the in-game trade before sending gold again.
          </p>
          <DateRangePicker value={paymentsDateRange} onChange={setPaymentsDateRange} className="mb-4" />
          <DataTable<PaymentRow>
            columns={paymentColumns}
            data={paymentRows}
            isLoading={paymentsLoading}
            searchPlaceholder="Search by booster or order..."
            searchKeys={['booster_name', 'order_numbers']}
            onRowClick={openPayment}
            emptyMessage="No payouts yet"
            emptyDescription="Initiated payouts will appear here"
            exportFilename="booster-payouts"
          />
          <OnlySome shown={boosterPaymentsData?.data?.payments?.length ?? 0} total={boosterPaymentsData?.data?.total} />
        </div>
      </div>

      <EarningDetailPanel
        selectedEarning={selectedEarning}
        onClose={() => setSelectedEarningId(null)}
      />

      <PaymentDetailPanel
        selectedPayment={selectedPayment}
        currentAdmin={user}
        onClose={() => setSelectedPaymentId(null)}
        onAction={(id, action) => updatePayment.mutate({ id, action })}
        updating={updatePayment.isPending}
        onViewCode={(id) => viewCodeMutation.mutate(id)}
        viewCodePending={viewCodeMutation.isPending}
        viewedCode={viewedCode}
        onViewedCodeClear={() => setViewedCode(null)}
      />

      <PayBoosterPanel
        payBooster={payBooster}
        onClose={() => setPayBooster(null)}
        onInitiatePayment={(data) => initiatePaymentMutation.mutate(data)}
        initiatePending={initiatePaymentMutation.isPending}
      />
    </>
  )
}
