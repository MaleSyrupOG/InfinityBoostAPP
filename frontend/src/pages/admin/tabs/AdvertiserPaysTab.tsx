import { useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, advertiserPaymentsApi } from '../../../services/api'
import { DataTable, type Column, SlidePanel, DateRangePicker, type DateRange, useToast } from '../../../components/admin/shared'
import { formatDate, formatGold } from '../../../utils/admin'
import { Copy, Check, Eye } from 'lucide-react'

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
  unpaid_order_ids?: string[]
}

interface AdvertiserPaymentRow {
  id: string
  advertiser_name: string
  amount: number
  status: string
  created_at: string
  confirmed_at: string | null
  payment_code?: string
}

// ---------------------------------------------------------------------------
// Badge helpers (unified: green=paid/confirmed, yellow=pending/awaiting, red=unpaid/overdue)
// ---------------------------------------------------------------------------

function earningStatusBadge(unpaid: number) {
  if (unpaid > 0) {
    return <span className="px-2 py-1 rounded text-xs font-medium bg-red-500/20 text-red-400">Unpaid</span>
  }
  return <span className="px-2 py-1 rounded text-xs font-medium bg-green-500/20 text-green-400">Paid</span>
}

function historyStatusBadge(status: string) {
  const map: Record<string, { label: string; cls: string }> = {
    confirmed: { label: 'Confirmed', cls: 'bg-green-500/20 text-green-400' },
    awaiting_confirmation: { label: 'Awaiting Advertiser', cls: 'bg-yellow-500/20 text-yellow-400' },
    pending: { label: 'Pending', cls: 'bg-yellow-500/20 text-yellow-400' },
    expired: { label: 'Expired', cls: 'bg-red-500/20 text-red-400' },
    cancelled: { label: 'Cancelled', cls: 'bg-red-500/20 text-red-400' },
  }
  const cfg = map[status] ?? { label: status, cls: 'bg-gray-500/20 text-gray-400' }
  return <span className={`px-2 py-1 rounded text-xs font-medium ${cfg.cls}`}>{cfg.label}</span>
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export default function AdvertiserPaysTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const { addToast } = useToast()

  // Panel state
  const [selectedEarning, setSelectedEarning] = useState<AdvertiserEarning | null>(null)
  const [payAdvertiser, setPayAdvertiser] = useState<AdvertiserEarning | null>(null)
  const [generatedPaymentCode, setGeneratedPaymentCode] = useState<string | null>(null)
  const [paymentCodeCopied, setPaymentCodeCopied] = useState(false)
  const [selectedPayment, setSelectedPayment] = useState<AdvertiserPaymentRow | null>(null)

  // Date range filters
  const [earningsDateRange, setEarningsDateRange] = useState<DateRange>({ from: null, to: null, preset: 'All time' })
  const [paymentsDateRange, setPaymentsDateRange] = useState<DateRange>({ from: null, to: null, preset: 'All time' })

  // -------------------------------------------------------------------------
  // Queries
  // -------------------------------------------------------------------------

  const { data: advertiserEarningsData, isLoading: earningsLoading } = useQuery({
    queryKey: ['admin-advertiser-earnings'],
    queryFn: () => adminApi.getAdvertiserEarnings(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: advertiserPaymentsData, isLoading: paymentsLoading } = useQuery({
    queryKey: ['admin-advertiser-payments'],
    queryFn: () => advertiserPaymentsApi.list({ page_size: 50 }),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  // -------------------------------------------------------------------------
  // Mutations
  // -------------------------------------------------------------------------

  const initiateAdvertiserPaymentMutation = useMutation({
    mutationFn: (data: { advertiser_id: string; amount: number; notes?: string; order_ids?: string[] }) =>
      advertiserPaymentsApi.initiate(data),
    onSuccess: (response) => {
      setGeneratedPaymentCode(response.data.payment_code)
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-payments'] })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Payment initiation failed', message: error.message || 'Failed to initiate payment' })
    },
  })

  const markAdvertiserPaymentSentMutation = useMutation({
    mutationFn: (paymentId: string) => advertiserPaymentsApi.markSent(paymentId),
    onSuccess: () => {
      addToast({ type: 'success', title: 'Payment marked as sent' })
      setPayAdvertiser(null)
      setGeneratedPaymentCode(null)
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-payments'] })
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-earnings'] })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Mark-sent failed', message: error.message || 'Failed to mark as sent' })
    },
  })

  const cancelAdvertiserPaymentMutation = useMutation({
    mutationFn: (paymentId: string) => advertiserPaymentsApi.cancel(paymentId),
    onSuccess: () => {
      addToast({ type: 'success', title: 'Payment cancelled' })
      setSelectedPayment(null)
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-payments'] })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Cancel failed', message: error.message })
    },
  })

  // Mark-sent from payment history panel (for pending payments)
  const markSentFromHistoryMutation = useMutation({
    mutationFn: (paymentId: string) => advertiserPaymentsApi.markSent(paymentId),
    onSuccess: () => {
      addToast({ type: 'success', title: 'Payment marked as sent — awaiting advertiser confirmation' })
      setSelectedPayment(null)
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-payments'] })
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-earnings'] })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Mark-sent failed', message: error.message })
    },
  })

  // View payment code (for pending/awaiting payments)
  const [viewedCode, setViewedCode] = useState<{ paymentId: string; code: string } | null>(null)
  const [codeCopied, setCodeCopied] = useState(false)
  const viewCodeMutation = useMutation({
    mutationFn: (paymentId: string) => advertiserPaymentsApi.getCode(paymentId),
    onSuccess: (response, paymentId) => {
      setViewedCode({ paymentId, code: response.data.payment_code })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Failed to retrieve code', message: error.message })
    },
  })

  // -------------------------------------------------------------------------
  // Derived data
  // -------------------------------------------------------------------------

  /** Earnings rows sorted unpaid-first */
  const earningRows: AdvertiserEarning[] = useMemo(() => {
    const advertisers = (advertiserEarningsData?.data?.advertisers ?? []) as AdvertiserEarning[]
    return [...advertisers].sort((a, b) => {
      // Unpaid first
      if (a.unpaid > 0 && b.unpaid <= 0) return -1
      if (a.unpaid <= 0 && b.unpaid > 0) return 1
      return 0
    })
  }, [advertiserEarningsData])

  /** Payment rows with date filter */
  const paymentRows: AdvertiserPaymentRow[] = useMemo(() => {
    const payments = (advertiserPaymentsData?.data?.payments ?? []) as AdvertiserPaymentRow[]
    return payments.filter((p) => {
      const date = p.created_at ? new Date(p.created_at) : null
      if (paymentsDateRange.from && date && date < paymentsDateRange.from) return false
      if (paymentsDateRange.to && date && date > paymentsDateRange.to) return false
      return true
    })
  }, [advertiserPaymentsData, paymentsDateRange])

  // Summary stats
  const totalUnpaid = useMemo(() => earningRows.reduce((sum, e) => sum + e.unpaid, 0), [earningRows])
  const totalPaid = useMemo(() => earningRows.reduce((sum, e) => sum + e.total_paid, 0), [earningRows])
  const pendingPayments = useMemo(
    () => paymentRows.filter((p) => p.status === 'pending' || p.status === 'awaiting_confirmation').length,
    [paymentRows],
  )

  // -------------------------------------------------------------------------
  // Column definitions
  // -------------------------------------------------------------------------

  const earningsColumns: Column<AdvertiserEarning>[] = useMemo(
    () => [
      {
        key: 'discord_username',
        header: 'Advertiser',
        sortable: true,
      },
      {
        key: 'completed_orders',
        header: 'Completed Orders',
        sortable: true,
      },
      {
        key: 'total_earnings',
        header: 'Total Earned',
        sortable: true,
        render: (row) => <span className="text-wow-gold">{formatGold(row.total_earnings)}g</span>,
        csvValue: (row) => String(row.total_earnings),
      },
      {
        key: 'total_paid',
        header: 'Already Paid',
        sortable: true,
        render: (row) => <span className="text-green-400">{formatGold(row.total_paid)}g</span>,
        csvValue: (row) => String(row.total_paid),
      },
      {
        key: 'unpaid',
        header: 'Unpaid',
        sortable: true,
        render: (row) => (
          <span className={`font-bold ${row.unpaid > 0 ? 'text-red-400' : 'text-green-400'}`}>
            {formatGold(row.unpaid)}g
          </span>
        ),
        csvValue: (row) => String(row.unpaid),
      },
      {
        key: '__status__',
        header: 'Status',
        render: (row) => earningStatusBadge(row.unpaid),
      },
    ],
    [],
  )

  const paymentColumns: Column<AdvertiserPaymentRow>[] = useMemo(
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

  function earningPanelFooter(row: AdvertiserEarning) {
    return (
      <div className="flex gap-2">
        {row.unpaid > 0 && (
          <button
            onClick={() => {
              setSelectedEarning(null)
              setPayAdvertiser(row)
            }}
            className="text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium transition-colors"
          >
            Pay Advertiser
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

  function paymentPanelFooter(row: AdvertiserPaymentRow) {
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
            onClick={() => cancelAdvertiserPaymentMutation.mutate(row.id)}
            disabled={cancelAdvertiserPaymentMutation.isPending}
            className="text-sm bg-red-600 hover:bg-red-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            {cancelAdvertiserPaymentMutation.isPending ? 'Cancelling...' : 'Cancel Payment'}
          </button>
        )}
        <button
          onClick={() => {
            setSelectedPayment(null)
            setViewedCode(null)
            setCodeCopied(false)
          }}
          className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors ml-auto"
        >
          Close
        </button>
      </div>
    )
  }

  function payAdvertiserPanelFooter() {
    if (generatedPaymentCode) {
      return (
        <div className="flex gap-2">
          <button
            onClick={() => {
              setPayAdvertiser(null)
              setGeneratedPaymentCode(null)
            }}
            className="flex-1 text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
          >
            Close
          </button>
          <button
            onClick={() => {
              const paymentId = initiateAdvertiserPaymentMutation.data?.data?.id
              if (paymentId) {
                markAdvertiserPaymentSentMutation.mutate(paymentId)
              }
            }}
            disabled={markAdvertiserPaymentSentMutation.isPending}
            className="flex-1 text-sm bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            {markAdvertiserPaymentSentMutation.isPending ? 'Saving...' : 'Mark as Sent'}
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
        <div className="grid grid-cols-3 gap-4">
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

        {/* Unpaid Advertiser Earnings */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Advertiser Earnings</h2>
          <DateRangePicker value={earningsDateRange} onChange={setEarningsDateRange} className="mb-4" />
          <DataTable<AdvertiserEarning>
            columns={earningsColumns}
            data={earningRows}
            isLoading={earningsLoading}
            searchPlaceholder="Search by advertiser..."
            searchKeys={['discord_username']}
            onRowClick={setSelectedEarning}
            emptyMessage="No advertiser earnings yet"
            emptyDescription="Earnings will appear here once advertisers bring orders"
            exportFilename="advertiser-earnings"
          />
        </div>

        {/* Payment History */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Advertiser Payment History</h2>
          <DateRangePicker value={paymentsDateRange} onChange={setPaymentsDateRange} className="mb-4" />
          <DataTable<AdvertiserPaymentRow>
            columns={paymentColumns}
            data={paymentRows}
            isLoading={paymentsLoading}
            searchPlaceholder="Search by advertiser..."
            searchKeys={['advertiser_name']}
            onRowClick={setSelectedPayment}
            emptyMessage="No advertiser payments yet"
            emptyDescription="Initiated payments will appear here"
            exportFilename="advertiser-payments"
          />
        </div>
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
            <DetailRow label="Advertiser" value={selectedEarning.discord_username} />
            <DetailRow label="Completed Orders" value={String(selectedEarning.completed_orders)} />
            <div className="border-t border-gray-700 pt-4 space-y-3">
              <DetailRow label="Total Earned" value={`${formatGold(selectedEarning.total_earnings)}g`} gold />
              <DetailRow label="Already Paid" value={`${formatGold(selectedEarning.total_paid)}g`} green />
              <DetailRow
                label="Unpaid"
                value={`${formatGold(selectedEarning.unpaid)}g`}
                className={selectedEarning.unpaid > 0 ? 'text-red-400 font-bold' : 'text-green-400 font-bold'}
              />
            </div>
            <div className="border-t border-gray-700 pt-4">
              <DetailRow label="Payment Status">
                {earningStatusBadge(selectedEarning.unpaid)}
              </DetailRow>
            </div>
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

            <DetailRow label="Advertiser" value={selectedPayment.advertiser_name || 'Unknown'} />
            <DetailRow label="Amount" value={`${formatGold(selectedPayment.amount)}g`} gold />
            <DetailRow label="Status">{historyStatusBadge(selectedPayment.status)}</DetailRow>
            <DetailRow label="Initiated" value={formatDate(selectedPayment.created_at)} />
            <DetailRow
              label="Confirmed"
              value={selectedPayment.confirmed_at ? formatDate(selectedPayment.confirmed_at) : '-'}
              green={!!selectedPayment.confirmed_at}
            />
          </div>
        )}
      </SlidePanel>

      {/* Pay Advertiser SlidePanel (replaces modal) */}
      <SlidePanel
        isOpen={payAdvertiser !== null}
        onClose={() => {
          setPayAdvertiser(null)
          setGeneratedPaymentCode(null)
        }}
        title={`Pay Advertiser: ${payAdvertiser?.discord_username ?? ''}`}
        footer={payAdvertiserPanelFooter()}
      >
        {payAdvertiser && !generatedPaymentCode && (
          <form
            onSubmit={(e) => {
              e.preventDefault()
              const form = e.target as HTMLFormElement
              const amount = parseInt((form.elements.namedItem('amount') as HTMLInputElement).value)
              initiateAdvertiserPaymentMutation.mutate({
                advertiser_id: payAdvertiser.id,
                amount,
                notes: `Payment to ${payAdvertiser.discord_username}`,
                order_ids: payAdvertiser.unpaid_order_ids ?? [],
              })
            }}
            className="space-y-4"
          >
            <div className="space-y-2">
              <DetailRow label="Advertiser" value={payAdvertiser.discord_username} />
              <DetailRow
                label="Unpaid Balance"
                value={`${formatGold(payAdvertiser.unpaid)}g`}
                className="text-red-400 font-bold"
              />
            </div>

            <div>
              <label className="block text-sm text-gray-400 mb-1">Amount to Pay</label>
              <input
                type="number"
                name="amount"
                defaultValue={payAdvertiser.unpaid}
                max={payAdvertiser.unpaid}
                min={1}
                className="w-full bg-wow-accent border border-gray-600 rounded px-3 py-2"
                required
              />
            </div>

            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => {
                  setPayAdvertiser(null)
                  setGeneratedPaymentCode(null)
                }}
                className="flex-1 bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={initiateAdvertiserPaymentMutation.isPending}
                className="flex-1 bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
              >
                {initiateAdvertiserPaymentMutation.isPending ? 'Generating...' : 'Generate Code'}
              </button>
            </div>
          </form>
        )}

        {payAdvertiser && generatedPaymentCode && (
          <div className="space-y-4">
            <div className="p-4 bg-wow-accent rounded-lg text-center">
              <p className="text-sm text-gray-400 mb-2">Payment Code for Advertiser</p>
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
                <li>Trade the gold to the advertiser in-game</li>
                <li>Tell them to confirm with: <code className="bg-wow-accent px-1 rounded">/confirm-payment {generatedPaymentCode}</code></li>
                <li>Or confirm on the Advertiser Dashboard</li>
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

function DetailRow({
  label,
  value,
  children,
  gold,
  green,
  className,
}: {
  label: string
  value?: string
  children?: React.ReactNode
  gold?: boolean
  green?: boolean
  className?: string
}) {
  const valueClass = className ?? (gold ? 'text-wow-gold' : green ? 'text-green-400' : 'text-white')
  return (
    <div className="flex justify-between items-center">
      <span className="text-gray-400 text-sm">{label}</span>
      {children ?? <span className={`text-sm ${valueClass}`}>{value}</span>}
    </div>
  )
}
