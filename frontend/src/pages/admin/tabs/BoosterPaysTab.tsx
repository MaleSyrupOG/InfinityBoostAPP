import { useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, boosterPaymentsApi, api } from '../../../services/api'
import { DataTable, type Column, SlidePanel, DateRangePicker, type DateRange, useToast } from '../../../components/admin/shared'
import { formatDate, formatGold } from '../../../utils/admin'
import { Copy, Check, Send, Eye } from 'lucide-react'
import type { PayoutQueueItem, BulkInitiateResult } from '../../../services/api'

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

/** Earning row with guaranteed `id` for DataTable */
interface EarningRow extends EarningEntry {
  id: string
}

interface PaymentRow {
  id: string
  booster_name: string
  admin_name: string
  amount: number
  status: string
  created_at: string
  sent_at: string | null
  confirmed_at: string | null
  payment_code?: string
}

// ---------------------------------------------------------------------------
// Badge helpers (unified: green=paid/confirmed, yellow=pending/awaiting, red=unpaid/overdue)
// ---------------------------------------------------------------------------

function paymentStatusBadge(status: 'paid' | 'unpaid') {
  if (status === 'paid') {
    return <span className="px-2 py-1 rounded text-xs font-medium bg-green-500/20 text-green-400">Paid</span>
  }
  return <span className="px-2 py-1 rounded text-xs font-medium bg-red-500/20 text-red-400">Unpaid</span>
}

function historyStatusBadge(status: string) {
  const map: Record<string, { label: string; cls: string }> = {
    confirmed: { label: 'Confirmed', cls: 'bg-green-500/20 text-green-400' },
    awaiting_confirmation: { label: 'Awaiting Booster', cls: 'bg-yellow-500/20 text-yellow-400' },
    pending: { label: 'Pending', cls: 'bg-yellow-500/20 text-yellow-400' },
    expired: { label: 'Expired', cls: 'bg-red-500/20 text-red-400' },
    cancelled: { label: 'Cancelled', cls: 'bg-red-500/20 text-red-400' },
  }
  const cfg = map[status] ?? { label: status, cls: 'bg-gray-500/20 text-gray-400' }
  return <span className={`px-2 py-1 rounded text-xs font-medium ${cfg.cls}`}>{cfg.label}</span>
}

function orderStatusBadge(status: string) {
  const map: Record<string, string> = {
    completed: 'bg-wow-gold/20 text-wow-gold',
    in_progress: 'bg-blue-400/20 text-blue-400',
  }
  return (
    <span className={`px-2 py-1 rounded text-xs ${map[status] ?? 'bg-gray-600/20 text-gray-400'}`}>
      {status.replace('_', ' ')}
    </span>
  )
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
  const [payBooster, setPayBooster] = useState<BoosterTotal | null>(null)
  const [generatedPaymentCode, setGeneratedPaymentCode] = useState<string | null>(null)
  const [paymentCodeCopied, setPaymentCodeCopied] = useState(false)
  const [selectedPayment, setSelectedPayment] = useState<PaymentRow | null>(null)

  // Payout queue state
  const [selectedQueueIds, setSelectedQueueIds] = useState<Set<string>>(new Set())
  const [bulkResults, setBulkResults] = useState<BulkInitiateResult[] | null>(null)

  // Date range filters
  const [earningsDateRange, setEarningsDateRange] = useState<DateRange>({ from: null, to: null, preset: 'All time' })
  const [paymentsDateRange, setPaymentsDateRange] = useState<DateRange>({ from: null, to: null, preset: 'All time' })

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

  // Mark-sent from payment history panel (for pending payments)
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

  // View payment code (for pending/awaiting payments)
  const [viewedCode, setViewedCode] = useState<{ paymentId: string; code: string } | null>(null)
  const [codeCopied, setCodeCopied] = useState(false)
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

  /** Earnings rows with synthetic id, date-filtered, sorted unpaid-first */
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
        // Unpaid first
        if (a.payment_status !== b.payment_status) {
          return a.payment_status === 'unpaid' ? -1 : 1
        }
        return 0
      })
  }, [earningsData, earningsDateRange])

  /** Payment rows with date filter */
  const paymentRows: PaymentRow[] = useMemo(() => {
    const payments = (boosterPaymentsData?.data?.payments ?? []) as PaymentRow[]
    return payments
      .filter((p) => {
        const date = p.created_at ? new Date(p.created_at) : null
        if (paymentsDateRange.from && date && date < paymentsDateRange.from) return false
        if (paymentsDateRange.to && date && date > paymentsDateRange.to) return false
        return true
      })
  }, [boosterPaymentsData, paymentsDateRange])

  /** Order groups for Pay All check */
  const orderGroups = useMemo(() => {
    const groups = new Map<string, EarningRow[]>()
    for (const earning of earningRows) {
      const existing = groups.get(earning.order_id) ?? []
      existing.push(earning)
      groups.set(earning.order_id, existing)
    }
    return groups
  }, [earningRows])

  // Summary stats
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
      {
        key: 'service_name',
        header: 'Service',
        sortable: true,
      },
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
      {
        key: 'booster_name',
        header: 'Booster',
        sortable: true,
      },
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
  // Panel footer builders
  // -------------------------------------------------------------------------

  function earningPanelFooter(row: EarningRow) {
    const orderEntries = orderGroups.get(row.order_id) ?? []
    const hasUnpaidInOrder = orderEntries.some((e) => e.payment_status === 'unpaid')
    const isMultiBooster = row.required_boosters > 1

    return (
      <div className="flex flex-wrap gap-2">
        {row.order_booster_id && row.payment_status === 'unpaid' && (
          <button
            onClick={() => {
              markBoosterPaidMutation.mutate({ orderBoosterId: row.order_booster_id!, status: 'paid' })
              setSelectedEarning(null)
            }}
            disabled={markBoosterPaidMutation.isPending}
            className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            Mark Paid
          </button>
        )}
        {row.order_booster_id && row.payment_status === 'paid' && (
          <button
            onClick={() => {
              markBoosterPaidMutation.mutate({ orderBoosterId: row.order_booster_id!, status: 'unpaid' })
              setSelectedEarning(null)
            }}
            disabled={markBoosterPaidMutation.isPending}
            className="text-sm bg-yellow-600 hover:bg-yellow-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            Mark Unpaid
          </button>
        )}
        {isMultiBooster && hasUnpaidInOrder && row.order_booster_id && (
          <button
            onClick={() => {
              payAllBoostersMutation.mutate(row.order_id)
              setSelectedEarning(null)
            }}
            disabled={payAllBoostersMutation.isPending}
            className="text-sm bg-blue-600 hover:bg-blue-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            Pay All Boosters
          </button>
        )}
        <button
          onClick={() => setSelectedEarning(null)}
          className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors ml-auto"
        >
          Close
        </button>
      </div>
    )
  }

  function paymentPanelFooter(row: PaymentRow) {
    const canCancel = row.status === 'pending' || row.status === 'awaiting_confirmation'
    const canMarkSent = row.status === 'pending'
    const canViewCode = row.status === 'pending' || row.status === 'awaiting_confirmation'
    return (
      <div className="flex flex-wrap gap-2">
        {canMarkSent && (
          <button
            onClick={() => markSentFromHistoryMutation.mutate(row.id)}
            disabled={markSentFromHistoryMutation.isPending}
            className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            {markSentFromHistoryMutation.isPending ? 'Saving...' : 'Mark as Sent'}
          </button>
        )}
        {canViewCode && (
          <button
            onClick={() => viewCodeMutation.mutate(row.id)}
            disabled={viewCodeMutation.isPending}
            className="text-sm bg-blue-600 hover:bg-blue-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors flex items-center gap-1"
          >
            <Eye size={14} />
            {viewCodeMutation.isPending ? 'Loading...' : 'View Code'}
          </button>
        )}
        {canCancel && (
          <button
            onClick={() => cancelPaymentMutation.mutate(row.id)}
            disabled={cancelPaymentMutation.isPending}
            className="text-sm bg-red-600 hover:bg-red-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            {cancelPaymentMutation.isPending ? 'Cancelling...' : 'Cancel Payment'}
          </button>
        )}
        <button
          onClick={() => {
            setSelectedPayment(null)
            setViewedCode(null)
          }}
          className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors ml-auto"
        >
          Close
        </button>
      </div>
    )
  }

  // -------------------------------------------------------------------------
  // Pay booster panel footer (initiate / code / sent flow)
  // -------------------------------------------------------------------------

  function payBoosterPanelFooter() {
    if (generatedPaymentCode) {
      return (
        <div className="flex gap-2">
          <button
            onClick={() => {
              setPayBooster(null)
              setGeneratedPaymentCode(null)
            }}
            className="flex-1 text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
          >
            Close
          </button>
          <button
            onClick={() => {
              const paymentId = initiatePaymentMutation.data?.data?.id
              if (paymentId) {
                markPaymentSentMutation.mutate(paymentId)
              }
            }}
            disabled={markPaymentSentMutation.isPending}
            className="flex-1 text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            {markPaymentSentMutation.isPending ? 'Saving...' : 'Payment Sent'}
          </button>
        </div>
      )
    }
    return null // form has its own buttons
  }

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  return (
    <>
      <div className="space-y-4 sm:space-y-6">
        {/* Summary Bar */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="bg-wow-accent/40 border border-gray-700/50 rounded-lg px-4 py-3">
            <div className="text-xs text-gray-400 uppercase tracking-wider">Total Unpaid</div>
            <div className="text-xl font-bold text-red-400 mt-1">{formatGold(totalUnpaid)}g</div>
          </div>
          <div className="bg-wow-accent/40 border border-gray-700/50 rounded-lg px-4 py-3">
            <div className="text-xs text-gray-400 uppercase tracking-wider">Total Paid</div>
            <div className="text-xl font-bold text-green-400 mt-1">{formatGold(totalPaid)}g</div>
          </div>
          <div className="bg-wow-accent/40 border border-gray-700/50 rounded-lg px-4 py-3">
            <div className="text-xs text-gray-400 uppercase tracking-wider">Pending Payouts</div>
            <div className="text-xl font-bold text-yellow-400 mt-1">{pendingPayments}</div>
          </div>
        </div>

        {/* Payout Queue */}
        <div className="card p-4 sm:p-6">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-lg sm:text-xl font-bold">Payout Queue</h2>
            {selectedQueueIds.size > 0 && (
              <button
                onClick={() => {
                  const items = payoutQueue
                    .filter((q) => selectedQueueIds.has(q.booster_id))
                    .map((q) => ({
                      booster_id: q.booster_id,
                      amount: q.total_unpaid_gold,
                      order_ids: q.unpaid_orders.map((o) => o.order_id),
                    }))
                  bulkInitiateMutation.mutate(items)
                }}
                disabled={bulkInitiateMutation.isPending}
                className="flex items-center gap-2 bg-green-600 hover:bg-green-700 px-4 py-2 rounded text-sm font-medium disabled:opacity-50 transition-colors"
              >
                <Send size={14} />
                {bulkInitiateMutation.isPending ? 'Initiating...' : `Initiate Selected (${selectedQueueIds.size})`}
              </button>
            )}
          </div>

          {queueLoading ? (
            <div className="animate-pulse space-y-3">
              {Array.from({ length: 3 }).map((_, i) => (
                <div key={i} className="h-12 bg-wow-accent/50 rounded" />
              ))}
            </div>
          ) : payoutQueue.length === 0 ? (
            <p className="text-gray-400 text-center py-6">No unpaid completed orders in the queue</p>
          ) : (
            <>
              <div className="mb-2">
                <label className="flex items-center gap-2 text-sm text-gray-400 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={selectedQueueIds.size === payoutQueue.length && payoutQueue.length > 0}
                    onChange={(e) => {
                      if (e.target.checked) {
                        setSelectedQueueIds(new Set(payoutQueue.map((q) => q.booster_id)))
                      } else {
                        setSelectedQueueIds(new Set())
                      }
                    }}
                    className="rounded border-gray-600 bg-wow-accent"
                  />
                  Select All
                </label>
              </div>

              <div className="space-y-2">
                {payoutQueue.map((item) => (
                  <div
                    key={item.booster_id}
                    className={`flex items-center gap-3 p-3 rounded-lg border transition-colors ${
                      selectedQueueIds.has(item.booster_id)
                        ? 'border-green-500/50 bg-green-900/10'
                        : 'border-gray-700/50 bg-wow-accent/40'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={selectedQueueIds.has(item.booster_id)}
                      onChange={(e) => {
                        const next = new Set(selectedQueueIds)
                        if (e.target.checked) {
                          next.add(item.booster_id)
                        } else {
                          next.delete(item.booster_id)
                        }
                        setSelectedQueueIds(next)
                      }}
                      className="rounded border-gray-600 bg-wow-accent"
                    />
                    <div className="flex-1 min-w-0">
                      <div className="font-medium truncate">{item.booster_name}</div>
                      <div className="text-xs text-gray-400">{item.order_count} order{item.order_count !== 1 ? 's' : ''}</div>
                    </div>
                    <div className="text-right">
                      <div className="text-wow-gold font-bold">{formatGold(item.total_unpaid_gold)}g</div>
                    </div>
                    <button
                      onClick={() => {
                        setPayBooster({
                          booster_id: item.booster_id,
                          booster_name: item.booster_name,
                          booster_avatar: null,
                          total_earnings: 0,
                          total_paid: 0,
                          total_unpaid: item.total_unpaid_gold,
                          order_count: item.order_count,
                          unpaid_order_ids: item.unpaid_orders.map((o) => o.order_id),
                        })
                      }}
                      className="text-xs bg-wow-accent hover:bg-gray-600 px-3 py-1.5 rounded font-medium transition-colors whitespace-nowrap"
                    >
                      Pay Now
                    </button>
                  </div>
                ))}
              </div>
            </>
          )}

          {/* Bulk initiation results modal */}
          {bulkResults && (
            <div className="mt-4 p-4 bg-wow-accent rounded-lg border border-gray-700/50">
              <div className="flex items-center justify-between mb-3">
                <h3 className="font-bold">Initiation Results</h3>
                <button
                  onClick={() => setBulkResults(null)}
                  className="text-xs text-gray-400 hover:text-white"
                >
                  Dismiss
                </button>
              </div>
              <div className="space-y-2">
                {bulkResults.map((r, i) => (
                  <div key={i} className="flex items-center justify-between text-sm gap-2">
                    <span className={r.success ? 'text-green-400' : 'text-red-400'}>
                      {r.success ? 'OK' : 'Failed'}
                    </span>
                    <span className="text-gray-300 truncate flex-1">{r.booster_name ?? 'Unknown'}</span>
                    {r.payment_code && (
                      <span className="font-mono text-wow-gold">{r.payment_code}</span>
                    )}
                    {r.error && <span className="text-red-400">{r.error}</span>}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Booster Totals Summary (card grid layout preserved) */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Booster Earnings Summary</h2>
          {earningsLoading ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {Array.from({ length: 3 }).map((_, i) => (
                <div key={i} className="bg-wow-accent rounded-lg p-4 animate-pulse">
                  <div className="flex items-center space-x-3 mb-3">
                    <div className="w-10 h-10 rounded-full bg-wow-accent/50" />
                    <div className="space-y-2 flex-1">
                      <div className="h-4 bg-wow-accent/50 rounded w-2/3" />
                      <div className="h-3 bg-wow-accent/50 rounded w-1/3" />
                    </div>
                  </div>
                  <div className="space-y-2">
                    <div className="h-3 bg-wow-accent/50 rounded" />
                    <div className="h-3 bg-wow-accent/50 rounded" />
                    <div className="h-3 bg-wow-accent/50 rounded" />
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {earningsData?.booster_totals?.map((booster) => (
                <div key={booster.booster_id} className="bg-wow-accent rounded-lg p-4">
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center space-x-3">
                      {booster.booster_avatar && (
                        <img
                          src={booster.booster_avatar}
                          alt={booster.booster_name}
                          className="w-10 h-10 rounded-full"
                        />
                      )}
                      <div>
                        <div className="font-bold">{booster.booster_name}</div>
                        <div className="text-sm text-gray-400">{booster.order_count} orders</div>
                      </div>
                    </div>
                    {booster.total_unpaid > 0 && (
                      <button
                        onClick={() => setPayBooster(booster)}
                        className="text-xs bg-green-600 hover:bg-green-700 px-3 py-1.5 rounded font-medium transition-colors"
                      >
                        Pay Now
                      </button>
                    )}
                  </div>
                  <div className="space-y-1 text-sm">
                    <div className="flex justify-between">
                      <span className="text-gray-400">Total Earnings:</span>
                      <span className="text-wow-gold">{formatGold(booster.total_earnings)}g</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Paid Out:</span>
                      <span className="text-green-400">{formatGold(booster.total_paid)}g</span>
                    </div>
                    <div className="flex justify-between font-bold">
                      <span className="text-gray-400">Unpaid:</span>
                      <span className={booster.total_unpaid > 0 ? 'text-red-400' : 'text-green-400'}>
                        {formatGold(booster.total_unpaid)}g
                      </span>
                    </div>
                  </div>
                </div>
              ))}
              {earningsData?.booster_totals?.length === 0 && (
                <div className="col-span-full text-center py-4 text-gray-400">
                  No booster earnings yet
                </div>
              )}
            </div>
          )}
        </div>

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

      {/* Earning Detail SlidePanel */}
      <SlidePanel
        isOpen={selectedEarning !== null}
        onClose={() => setSelectedEarning(null)}
        title="Earning Detail"
        footer={selectedEarning ? earningPanelFooter(selectedEarning) : undefined}
      >
        {selectedEarning && (
          <div className="space-y-4">
            <div className="space-y-3">
              <DetailRow label="Order" value={selectedEarning.order_number} mono />
              <DetailRow label="Service" value={selectedEarning.service_name} />
              <DetailRow label="Booster" value={selectedEarning.booster_name} />
              <DetailRow label="Order Status">
                {orderStatusBadge(selectedEarning.status)}
              </DetailRow>
              <DetailRow label="Payment Status">
                {paymentStatusBadge(selectedEarning.payment_status)}
              </DetailRow>
            </div>
            <div className="border-t border-gray-700 pt-4 space-y-3">
              <DetailRow label="Gold Paid" value={`${formatGold(selectedEarning.gold_paid)}g`} gold />
              <DetailRow label="Booster Cut" value={`${formatGold(selectedEarning.booster_earnings)}g`} gold />
              <DetailRow label="Paid Out" value={`${formatGold(selectedEarning.paid_out)}g`} green />
              <DetailRow
                label="Unpaid"
                value={`${formatGold(selectedEarning.unpaid)}g`}
                className={selectedEarning.unpaid > 0 ? 'text-red-400 font-bold' : 'text-green-400 font-bold'}
              />
            </div>
            {selectedEarning.created_at && (
              <div className="border-t border-gray-700 pt-4">
                <DetailRow label="Created" value={formatDate(selectedEarning.created_at)} />
                {selectedEarning.completed_at && (
                  <DetailRow label="Completed" value={formatDate(selectedEarning.completed_at)} />
                )}
              </div>
            )}
          </div>
        )}
      </SlidePanel>

      {/* Payment Detail SlidePanel */}
      <SlidePanel
        isOpen={selectedPayment !== null}
        onClose={() => {
          setSelectedPayment(null)
          setViewedCode(null)
          setCodeCopied(false)
        }}
        title="Payment Detail"
        footer={selectedPayment ? paymentPanelFooter(selectedPayment) : undefined}
      >
        {selectedPayment && (
          <div className="space-y-4">
            {/* Lifecycle Timeline */}
            <div className="bg-wow-accent rounded-lg p-4">
              <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-3">Payment Lifecycle</h4>
              <div className="space-y-3">
                <LifecycleStep
                  label="Created"
                  actor={selectedPayment.admin_name}
                  timestamp={selectedPayment.created_at}
                  reached
                  active={selectedPayment.status === 'pending'}
                />
                <LifecycleStep
                  label="Sent"
                  actor={selectedPayment.admin_name}
                  timestamp={selectedPayment.sent_at}
                  reached={!!selectedPayment.sent_at}
                  active={selectedPayment.status === 'awaiting_confirmation'}
                />
                <LifecycleStep
                  label="Confirmed"
                  actor={selectedPayment.booster_name}
                  timestamp={selectedPayment.confirmed_at}
                  reached={selectedPayment.status === 'confirmed'}
                  active={selectedPayment.status === 'confirmed'}
                />
              </div>
              {selectedPayment.status === 'pending' && (
                <p className="text-xs text-yellow-400 mt-3">Mark as Sent to proceed</p>
              )}
              {selectedPayment.status === 'awaiting_confirmation' && (
                <p className="text-xs text-yellow-400 mt-3">Waiting for booster to confirm with code</p>
              )}
              {selectedPayment.status === 'confirmed' && (
                <p className="text-xs text-green-400 mt-3">Payment complete</p>
              )}
              {(selectedPayment.status === 'cancelled' || selectedPayment.status === 'expired') && (
                <p className="text-xs text-red-400 mt-3">Payment {selectedPayment.status}</p>
              )}
            </div>

            {/* Payment Code (shown after View Code click) */}
            {viewedCode && viewedCode.paymentId === selectedPayment.id && (
              <div className="p-4 bg-wow-accent rounded-lg text-center">
                <p className="text-sm text-gray-400 mb-2">Payment Code</p>
                <div className="flex items-center justify-center gap-2">
                  <span className="text-2xl font-mono font-bold text-wow-gold tracking-wider">
                    {viewedCode.code}
                  </span>
                  <button
                    onClick={() => {
                      navigator.clipboard.writeText(viewedCode.code)
                      setCodeCopied(true)
                      setTimeout(() => setCodeCopied(false), 2000)
                    }}
                    className="p-2 hover:bg-gray-600 rounded transition-colors"
                    title="Copy to clipboard"
                  >
                    {codeCopied ? (
                      <Check size={16} className="text-green-400" />
                    ) : (
                      <Copy size={16} className="text-gray-400" />
                    )}
                  </button>
                </div>
              </div>
            )}

            <div className="space-y-3">
              <DetailRow label="Booster" value={selectedPayment.booster_name} />
              <DetailRow label="Amount" value={`${formatGold(selectedPayment.amount)}g`} gold />
              <DetailRow label="Status">{historyStatusBadge(selectedPayment.status)}</DetailRow>
            </div>
          </div>
        )}
      </SlidePanel>

      {/* Pay Booster SlidePanel (replaces modal) */}
      <SlidePanel
        isOpen={payBooster !== null}
        onClose={() => {
          setPayBooster(null)
          setGeneratedPaymentCode(null)
        }}
        title={`Pay Booster: ${payBooster?.booster_name ?? ''}`}
        footer={payBoosterPanelFooter()}
      >
        {payBooster && !generatedPaymentCode && (
          <form
            onSubmit={(e) => {
              e.preventDefault()
              const formData = new FormData(e.target as HTMLFormElement)
              initiatePaymentMutation.mutate({
                booster_id: payBooster.booster_id,
                amount: parseInt(formData.get('amount') as string),
                notes: (formData.get('notes') as string) || undefined,
                order_ids: payBooster.unpaid_order_ids || [],
              })
            }}
            className="space-y-4"
          >
            <div className="space-y-2">
              <DetailRow label="Booster" value={payBooster.booster_name} />
              <DetailRow
                label="Unpaid Balance"
                value={`${formatGold(payBooster.total_unpaid)}g`}
                className="text-red-400 font-bold"
              />
            </div>

            <div>
              <label className="block text-sm text-gray-400 mb-1">Amount to Pay</label>
              <input
                type="number"
                name="amount"
                defaultValue={payBooster.total_unpaid}
                className="w-full bg-wow-accent border border-gray-600 rounded px-3 py-2"
                required
              />
            </div>

            <div>
              <label className="block text-sm text-gray-400 mb-1">Notes (optional)</label>
              <input
                type="text"
                name="notes"
                placeholder="e.g., Weekly payout"
                className="w-full bg-wow-accent border border-gray-600 rounded px-3 py-2"
              />
            </div>

            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => {
                  setPayBooster(null)
                  setGeneratedPaymentCode(null)
                }}
                className="flex-1 bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={initiatePaymentMutation.isPending}
                className="flex-1 bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
              >
                {initiatePaymentMutation.isPending ? 'Generating...' : 'Generate Code'}
              </button>
            </div>
          </form>
        )}

        {payBooster && generatedPaymentCode && (
          <div className="space-y-4">
            <div className="p-4 bg-wow-accent rounded-lg text-center">
              <p className="text-sm text-gray-400 mb-2">Payment Code</p>
              <div className="flex items-center justify-center gap-2">
                <span className="text-3xl font-mono font-bold text-wow-gold tracking-wider">
                  {generatedPaymentCode}
                </span>
                <button
                  onClick={() => {
                    navigator.clipboard.writeText(generatedPaymentCode)
                    setPaymentCodeCopied(true)
                    setTimeout(() => setPaymentCodeCopied(false), 2000)
                  }}
                  className="p-2 hover:bg-gray-600 rounded transition-colors"
                  title="Copy to clipboard"
                >
                  {paymentCodeCopied ? (
                    <Check size={18} className="text-green-400" />
                  ) : (
                    <Copy size={18} className="text-gray-400" />
                  )}
                </button>
              </div>
            </div>

            <div className="p-4 bg-blue-900/30 border border-blue-500/30 rounded-lg">
              <h3 className="font-bold text-blue-400 mb-2">Instructions:</h3>
              <ol className="text-sm text-gray-300 space-y-1 list-decimal list-inside">
                <li>Trade the gold to the booster in-game</li>
                <li>Share this code with them (whisper or trade note)</li>
                <li>Click &quot;Payment Sent&quot; below to enable booster confirmation</li>
                <li>Booster enters the code on their dashboard or Discord</li>
              </ol>
            </div>
          </div>
        )}
      </SlidePanel>
    </>
  )
}

// ---------------------------------------------------------------------------
// Detail row helper
// ---------------------------------------------------------------------------

function LifecycleStep({
  label,
  actor,
  timestamp,
  reached,
  active,
}: {
  label: string
  actor?: string
  timestamp?: string | null
  reached: boolean
  active: boolean
}) {
  return (
    <div className="flex items-start gap-3">
      <div className={`mt-0.5 h-3 w-3 rounded-full border-2 flex-shrink-0 ${
        active ? 'border-green-400 bg-green-400' : reached ? 'border-green-400 bg-green-400/30' : 'border-gray-600 bg-transparent'
      }`} />
      <div className="flex-1 min-w-0">
        <div className={`text-sm font-medium ${reached ? 'text-white' : 'text-gray-500'}`}>{label}</div>
        {reached && timestamp && (
          <div className="text-xs text-gray-400">
            {formatDate(timestamp)}{actor ? ` by ${actor}` : ''}
          </div>
        )}
        {!reached && <div className="text-xs text-gray-600">Pending</div>}
      </div>
    </div>
  )
}

function DetailRow({
  label,
  value,
  children,
  mono,
  gold,
  green,
  className,
}: {
  label: string
  value?: string
  children?: React.ReactNode
  mono?: boolean
  gold?: boolean
  green?: boolean
  className?: string
}) {
  const valueClass = className ?? (gold ? 'text-wow-gold' : green ? 'text-green-400' : 'text-white')
  return (
    <div className="flex justify-between items-center">
      <span className="text-gray-400 text-sm">{label}</span>
      {children ?? <span className={`text-sm ${mono ? 'font-mono' : ''} ${valueClass}`}>{value}</span>}
    </div>
  )
}
