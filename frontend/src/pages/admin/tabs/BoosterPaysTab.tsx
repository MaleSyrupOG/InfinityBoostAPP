import { useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, boosterPaymentsApi, api } from '../../../services/api'
import { DataTable, type Column, DateRangePicker, type DateRange, useToast } from '../../../components/admin/shared'
import { formatDate, formatGold } from '../../../utils/admin'
import type { PayoutQueueItem, BulkInitiateResult } from '../../../services/api'
import { paymentStatusBadge, orderStatusBadge, historyStatusBadge } from './BoosterPaysHelpers'
import BoosterPaysSummaryBar from './BoosterPaysSummaryBar'
import PayoutQueue from './PayoutQueue'
import type { BoosterTotalForPay } from './PayoutQueue'
import BoosterEarningsSummary from './BoosterEarningsSummary'
import EarningDetailPanel from './EarningDetailPanel'
import type { EarningRow } from './EarningDetailPanel'
import PaymentDetailPanel from './PaymentDetailPanel'
import type { PaymentRow } from './PaymentDetailPanel'
import PayBoosterPanel from './PayBoosterPanel'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface EarningEntry {
  order_id: string
  order_booster_id: string | null
  order_number: string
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
  const [selectedEarning, setSelectedEarning] = useState<EarningRow | null>(null)
  const [payBooster, setPayBooster] = useState<BoosterTotalForPay | null>(null)
  const [generatedPaymentCode, setGeneratedPaymentCode] = useState<string | null>(null)
  const [selectedPayment, setSelectedPayment] = useState<PaymentRow | null>(null)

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

  const { data: boosterEarningsData, isLoading: earningsLoading } = useQuery({
    queryKey: ['admin-booster-earnings'],
    queryFn: () => adminApi.getBoosterEarnings(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: boosterPaymentsData, isLoading: paymentsLoading } = useQuery({
    queryKey: ['admin-booster-payments'],
    queryFn: () => boosterPaymentsApi.list({ page_size: 50 }),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: payoutQueueData, isLoading: queueLoading } = useQuery({
    queryKey: ['admin-payout-queue'],
    queryFn: () => boosterPaymentsApi.getPayoutQueue(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const payoutQueue: PayoutQueueItem[] = payoutQueueData?.data?.queue ?? []
  const earningsData: EarningsResponse | undefined = boosterEarningsData?.data

  // -------------------------------------------------------------------------
  // Mutations
  // -------------------------------------------------------------------------

  const markBoosterPaidMutation = useMutation({
    mutationFn: ({ orderBoosterId, status }: { orderBoosterId: string; status: 'paid' | 'unpaid' }) =>
      api.patch(`/admin/order-boosters/${orderBoosterId}/payment-status`, {
        payment_status: status,
      }),
    onSuccess: (_data, variables) => {
      addToast({ type: 'success', title: `Marked as ${variables.status}` })
      queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Update failed', message: error.message || 'Failed to update payment status' })
    },
  })

  const payAllBoostersMutation = useMutation({
    mutationFn: (orderId: string) => api.post(`/admin/orders/${orderId}/pay-all`),
    onSuccess: () => {
      addToast({ type: 'success', title: 'All boosters marked as paid' })
      queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Pay-all failed', message: error.message || 'Failed to pay all boosters' })
    },
  })

  const initiatePaymentMutation = useMutation({
    mutationFn: (data: { booster_id: string; amount: number; notes?: string; order_ids?: string[] }) =>
      boosterPaymentsApi.initiate(data),
    onSuccess: (response) => {
      setGeneratedPaymentCode(response.data.payment_code)
      queryClient.invalidateQueries({ queryKey: ['admin-booster-payments'] })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Payment initiation failed', message: error.message })
    },
  })

  const markPaymentSentMutation = useMutation({
    mutationFn: (paymentId: string) => boosterPaymentsApi.markSent(paymentId),
    onSuccess: () => {
      addToast({ type: 'success', title: 'Payment marked as sent' })
      setPayBooster(null)
      setGeneratedPaymentCode(null)
      queryClient.invalidateQueries({ queryKey: ['admin-booster-payments'] })
      queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Mark-sent failed', message: error.message })
    },
  })

  const cancelPaymentMutation = useMutation({
    mutationFn: (paymentId: string) => boosterPaymentsApi.cancel(paymentId),
    onSuccess: () => {
      addToast({ type: 'success', title: 'Payment cancelled' })
      setSelectedPayment(null)
      queryClient.invalidateQueries({ queryKey: ['admin-booster-payments'] })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Cancel failed', message: error.message })
    },
  })

  const markSentFromHistoryMutation = useMutation({
    mutationFn: (paymentId: string) => boosterPaymentsApi.markSent(paymentId),
    onSuccess: () => {
      addToast({ type: 'success', title: 'Payment marked as sent — awaiting booster confirmation' })
      setSelectedPayment(null)
      queryClient.invalidateQueries({ queryKey: ['admin-booster-payments'] })
      queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Mark-sent failed', message: error.message })
    },
  })

  const viewCodeMutation = useMutation({
    mutationFn: (paymentId: string) => boosterPaymentsApi.getCode(paymentId),
    onSuccess: (response, paymentId) => {
      setViewedCode({ paymentId, code: response.data.payment_code })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Failed to retrieve code', message: error.message })
    },
  })

  const bulkInitiateMutation = useMutation({
    mutationFn: (items: { booster_id: string; amount: number; order_ids: string[] }[]) =>
      boosterPaymentsApi.initiateBulk(items),
    onSuccess: (response) => {
      const results = response.data.results
      setBulkResults(results)
      const successCount = results.filter((r) => r.success).length
      addToast({ type: 'success', title: `${successCount} payout(s) initiated` })
      setSelectedQueueIds(new Set())
      queryClient.invalidateQueries({ queryKey: ['admin-payout-queue'] })
      queryClient.invalidateQueries({ queryKey: ['admin-booster-payments'] })
      queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Bulk initiation failed', message: error.message })
    },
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
        const date = e.created_at ? new Date(e.created_at) : null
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
      const date = p.created_at ? new Date(p.created_at) : null
      if (paymentsDateRange.from && date && date < paymentsDateRange.from) return false
      if (paymentsDateRange.to && date && date > paymentsDateRange.to) return false
      return true
    })
  }, [boosterPaymentsData, paymentsDateRange])

  const orderGroups = useMemo(() => {
    const groups = new Map<string, EarningRow[]>()
    for (const earning of earningRows) {
      const existing = groups.get(earning.order_id) ?? []
      existing.push(earning)
      groups.set(earning.order_id, existing)
    }
    return groups
  }, [earningRows])

  const totalUnpaid = useMemo(() => earningRows.reduce((sum, e) => sum + e.unpaid, 0), [earningRows])
  const totalPaid = useMemo(() => earningRows.reduce((sum, e) => sum + e.paid_out, 0), [earningRows])
  const pendingPayments = useMemo(
    () => paymentRows.filter((p) => p.status === 'pending' || p.status === 'awaiting_confirmation').length,
    [paymentRows],
  )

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
            <span className="font-mono text-sm">{row.order_number}</span>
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
            {row.booster_avatar && (
              <img src={row.booster_avatar} alt={row.booster_name} className="w-6 h-6 rounded-full" />
            )}
            <span>{row.booster_name}</span>
          </div>
        ),
        csvValue: (row) => row.booster_name,
      },
      {
        key: 'status',
        header: 'Status',
        sortable: true,
        render: (row) => orderStatusBadge(row.status),
        csvValue: (row) => row.status,
      },
      {
        key: 'payment_status',
        header: 'Payment',
        sortable: true,
        render: (row) => paymentStatusBadge(row.payment_status),
        csvValue: (row) => row.payment_status,
      },
      {
        key: 'gold_paid',
        header: 'Gold Paid',
        sortable: true,
        render: (row) => <span className="text-right block">{formatGold(row.gold_paid)}g</span>,
        csvValue: (row) => String(row.gold_paid),
      },
      {
        key: 'booster_earnings',
        header: 'Booster Cut',
        sortable: true,
        render: (row) => <span className="text-wow-gold text-right block">{formatGold(row.booster_earnings)}g</span>,
        csvValue: (row) => String(row.booster_earnings),
      },
      {
        key: 'unpaid',
        header: 'Unpaid',
        sortable: true,
        render: (row) => (
          <span className={`font-bold text-right block ${row.unpaid > 0 ? 'text-red-400' : 'text-green-400'}`}>
            {formatGold(row.unpaid)}g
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
        key: 'amount',
        header: 'Amount',
        sortable: true,
        render: (row) => <span className="text-wow-gold font-bold">{formatGold(row.amount)}g</span>,
        csvValue: (row) => String(row.amount),
      },
      {
        key: 'status',
        header: 'Status',
        sortable: true,
        render: (row) => historyStatusBadge(row.status),
        csvValue: (row) => row.status,
      },
      {
        key: 'created_at',
        header: 'Initiated',
        sortable: true,
        render: (row) => <span className="text-sm text-gray-400">{formatDate(row.created_at)}</span>,
        csvValue: (row) => row.created_at,
      },
      {
        key: 'confirmed_at',
        header: 'Confirmed',
        sortable: true,
        render: (row) =>
          row.confirmed_at ? (
            <span className="text-green-400 text-sm">{formatDate(row.confirmed_at)}</span>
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

  return (
    <>
      <div className="space-y-4 sm:space-y-6">
        <BoosterPaysSummaryBar
          totalUnpaid={totalUnpaid}
          totalPaid={totalPaid}
          pendingPayments={pendingPayments}
        />

        <PayoutQueue
          payoutQueue={payoutQueue}
          queueLoading={queueLoading}
          selectedQueueIds={selectedQueueIds}
          onSelectedQueueIdsChange={setSelectedQueueIds}
          bulkResults={bulkResults}
          onBulkResultsDismiss={() => setBulkResults(null)}
          onBulkInitiate={(items) => bulkInitiateMutation.mutate(items)}
          bulkInitiating={bulkInitiateMutation.isPending}
          onPayBooster={setPayBooster}
        />

        <BoosterEarningsSummary
          boosterTotals={earningsData?.booster_totals}
          earningsLoading={earningsLoading}
          onPayBooster={setPayBooster}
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
            onRowClick={setSelectedEarning}
            emptyMessage="No booster earnings yet"
            emptyDescription="Earnings will appear here once boosters complete orders"
            exportFilename="booster-earnings"
          />
        </div>

        {/* Payment History */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Payment History</h2>
          <DateRangePicker value={paymentsDateRange} onChange={setPaymentsDateRange} className="mb-4" />
          <DataTable<PaymentRow>
            columns={paymentColumns}
            data={paymentRows}
            isLoading={paymentsLoading}
            searchPlaceholder="Search by booster..."
            searchKeys={['booster_name']}
            onRowClick={setSelectedPayment}
            emptyMessage="No payments yet"
            emptyDescription="Initiated payments will appear here"
            exportFilename="booster-payments"
          />
        </div>
      </div>

      <EarningDetailPanel
        selectedEarning={selectedEarning}
        onClose={() => setSelectedEarning(null)}
        orderGroups={orderGroups}
        onMarkPaid={(orderBoosterId, status) =>
          markBoosterPaidMutation.mutate({ orderBoosterId, status })
        }
        onPayAll={(orderId) => payAllBoostersMutation.mutate(orderId)}
        markPaidPending={markBoosterPaidMutation.isPending}
        payAllPending={payAllBoostersMutation.isPending}
      />

      <PaymentDetailPanel
        selectedPayment={selectedPayment}
        onClose={() => setSelectedPayment(null)}
        onMarkSent={(id) => markSentFromHistoryMutation.mutate(id)}
        markSentPending={markSentFromHistoryMutation.isPending}
        onCancel={(id) => cancelPaymentMutation.mutate(id)}
        cancelPending={cancelPaymentMutation.isPending}
        onViewCode={(id) => viewCodeMutation.mutate(id)}
        viewCodePending={viewCodeMutation.isPending}
        viewedCode={viewedCode}
        onViewedCodeClear={() => setViewedCode(null)}
      />

      <PayBoosterPanel
        payBooster={payBooster}
        onClose={() => {
          setPayBooster(null)
          setGeneratedPaymentCode(null)
        }}
        generatedPaymentCode={generatedPaymentCode}
        onInitiatePayment={(data) => initiatePaymentMutation.mutate(data)}
        initiatePending={initiatePaymentMutation.isPending}
        onMarkSent={() => {
          const paymentId = initiatePaymentMutation.data?.data?.id
          if (paymentId) {
            markPaymentSentMutation.mutate(paymentId)
          }
        }}
        markSentPending={markPaymentSentMutation.isPending}
      />
    </>
  )
}
