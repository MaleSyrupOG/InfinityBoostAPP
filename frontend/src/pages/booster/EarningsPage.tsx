import { useState, useEffect } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import { boosterPaymentsApi, ordersApi } from '../../services/api'
import type { EarningsEntry } from '../../services/api'
import EmptyState from '../../components/EmptyState'
import { SEO } from '../../components/SEO'

const HISTORY_PAGE_SIZE = 20

function formatGold(amount: number): string {
  return amount.toLocaleString() + 'g'
}

export default function EarningsPage() {
  const { isAuthenticated, user } = useAuth()
  const queryClient = useQueryClient()
  const [paymentCode, setPaymentCode] = useState('')
  const [confirmedAmount, setConfirmedAmount] = useState<number | null>(null)
  const [flaggingPaymentId, setFlaggingPaymentId] = useState<string | null>(null)
  const [flagReason, setFlagReason] = useState('')
  const [historyPage, setHistoryPage] = useState(1)
  const [historySearch, setHistorySearch] = useState('')
  const [historySearchInput, setHistorySearchInput] = useState('')
  const [historyFromDate, setHistoryFromDate] = useState('')
  const [historyToDate, setHistoryToDate] = useState('')

  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))

  // Debounce search input (300ms)
  useEffect(() => {
    const timer = setTimeout(() => {
      setHistorySearch(historySearchInput)
      setHistoryPage(1)
    }, 300)
    return () => clearTimeout(timer)
  }, [historySearchInput])

  // Fetch per-order earnings aggregation (Story 3.6)
  const { data: earningsData, isLoading: earningsLoading, isError: earningsError } = useQuery({
    queryKey: ['booster-earnings'],
    queryFn: () => ordersApi.getMyEarnings(),
    enabled,
    refetchInterval: 10000,
  })

  // Fetch my payments (existing payment confirmation flow)
  const { data: myPaymentsData } = useQuery({
    queryKey: ['my-payments'],
    queryFn: () => boosterPaymentsApi.getMyPayments(),
    enabled,
    refetchInterval: 10000,
  })

  // Confirm payment mutation
  const confirmPaymentMutation = useMutation({
    mutationFn: (code: string) => boosterPaymentsApi.confirm(code),
    onSuccess: (response) => {
      setPaymentCode('')
      setConfirmedAmount(response?.data?.amount ?? null)
      queryClient.invalidateQueries({ queryKey: ['my-payments'] })
      queryClient.invalidateQueries({ queryKey: ['booster-earnings'] })
      queryClient.invalidateQueries({ queryKey: ['my-history'] })
    },
  })

  const flagAmountMutation = useMutation({
    mutationFn: ({ paymentId, reason }: { paymentId: string; reason: string }) =>
      boosterPaymentsApi.flagAmount(paymentId, reason),
    onSuccess: () => {
      setFlaggingPaymentId(null)
      setFlagReason('')
      queryClient.invalidateQueries({ queryKey: ['my-payments'] })
    },
  })

  // Fetch paginated payment history
  const { data: historyData, isLoading: historyLoading } = useQuery({
    queryKey: ['my-history', historyPage, historySearch, historyFromDate, historyToDate],
    queryFn: () => boosterPaymentsApi.getMyHistory({
      page: historyPage,
      page_size: HISTORY_PAGE_SIZE,
      search: historySearch || undefined,
      from_date: historyFromDate || undefined,
      to_date: historyToDate || undefined,
    }),
    enabled,
    refetchInterval: 10000,
    placeholderData: (prev: any) => prev,
  })

  const history = historyData?.data
  const totalPages = history ? Math.ceil(history.total / HISTORY_PAGE_SIZE) : 0

  const earnings = earningsData?.data

  return (
    <div className="space-y-6">
      <SEO title="Earnings" description="View your booster earnings and payments." keywords="earnings, payments" noIndex />

      {/* Earnings Dashboard (Story 3.6) */}
      <div className="card p-6">
        <h2 className="text-xl font-bold mb-4">Earnings Dashboard</h2>
        {earningsLoading ? (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {[...Array(3)].map((_, i) => (
                <div key={i} className="bg-wow-accent rounded-lg p-4 h-20 animate-pulse" />
              ))}
            </div>
            <div className="h-6 w-40 bg-wow-accent animate-pulse rounded" />
            <div className="space-y-2">
              {[...Array(3)].map((_, i) => (
                <div key={i} className="h-10 bg-wow-accent/50 animate-pulse rounded" />
              ))}
            </div>
          </div>
        ) : earningsError ? (
          <div className="text-center py-8">
            <div className="text-red-400 mb-2">Failed to load earnings data.</div>
            <button
              onClick={() => queryClient.invalidateQueries({ queryKey: ['booster-earnings'] })}
              className="text-sm text-wow-gold hover:underline"
            >
              Try again
            </button>
          </div>
        ) : (
          <>
            {/* Summary Cards */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">
              <div className="bg-wow-accent rounded-lg p-4 text-center">
                <div className="text-3xl font-bold text-yellow-400">
                  {formatGold(earnings?.pending_earnings ?? 0)}
                </div>
                <div className="text-gray-400 mt-1">Pending Earnings</div>
              </div>
              <div className="bg-wow-accent rounded-lg p-4 text-center">
                <div className="text-3xl font-bold text-green-400">
                  {formatGold(earnings?.confirmed_earnings ?? 0)}
                </div>
                <div className="text-gray-400 mt-1">Confirmed Earnings</div>
              </div>
              <div className="bg-wow-accent rounded-lg p-4 text-center">
                <div className="text-3xl font-bold text-wow-gold">
                  {formatGold(earnings?.lifetime_earnings ?? 0)}
                </div>
                <div className="text-gray-400 mt-1">Lifetime Earnings</div>
              </div>
            </div>

            {/* Recent Earnings List */}
            <h3 className="text-lg font-bold mb-3">Recent Earnings</h3>
            {(earnings?.recent_entries?.length ?? 0) > 0 ? (
              <div className="space-y-2">
                {earnings?.recent_entries?.map((entry: EarningsEntry) => (
                  <div key={entry.order_id} className="flex items-center justify-between py-2 border-b border-gray-700">
                    <div className="flex items-center gap-3">
                      <span className="text-sm font-mono text-gray-300">{entry.order_number}</span>
                      <span className="text-sm text-gray-400">{entry.service_name}</span>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="text-wow-gold font-bold">{formatGold(entry.gold_amount)}</span>
                      <span className={`px-2 py-0.5 rounded text-xs ${
                        entry.status === 'confirmed'
                          ? 'bg-green-500/20 text-green-400'
                          : 'bg-yellow-500/20 text-yellow-400'
                      }`}>
                        {entry.status}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState
                variant="earnings"
                title="No Earnings Yet"
                description="Complete orders to start earning gold. Your per-order earnings will appear here."
              />
            )}
          </>
        )}
      </div>

      {/* Confirm Payment Card (existing) */}
      <div className="card p-6">
        <h2 className="text-xl font-bold mb-4">Confirm Payment</h2>
        <p className="text-gray-400 mb-4">
          Enter the payment code you received from the admin to confirm your payment.
        </p>

        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (paymentCode.trim()) {
              confirmPaymentMutation.mutate(paymentCode.trim())
            }
          }}
          className="flex gap-3"
        >
          <input
            type="text"
            value={paymentCode}
            onChange={(e) => setPaymentCode(e.target.value.toUpperCase())}
            placeholder="Enter code (e.g., PAY-ABC123)"
            className="flex-1 bg-wow-accent border border-gray-600 rounded px-4 py-3 font-mono text-lg tracking-wider"
          />
          <button
            type="submit"
            disabled={!paymentCode.trim() || confirmPaymentMutation.isPending}
            className="bg-green-600 hover:bg-green-700 px-6 py-3 rounded font-bold disabled:opacity-50"
          >
            {confirmPaymentMutation.isPending ? 'Confirming...' : 'Confirm'}
          </button>
        </form>

        {confirmPaymentMutation.isError && (
          <div className="mt-3 text-red-400 text-sm">
            {(confirmPaymentMutation.error as any)?.response?.data?.detail || 'Failed to confirm payment'}
          </div>
        )}

        {confirmPaymentMutation.isSuccess && (
          <div className="mt-3 bg-green-500/10 border border-green-500/30 rounded-lg p-3 text-green-400 text-sm">
            {confirmedAmount
              ? `Payment of ${confirmedAmount.toLocaleString()}g confirmed! Your earnings have been updated.`
              : 'Payment confirmed successfully!'}
          </div>
        )}
      </div>

      {/* Payment Summary (from history endpoint) */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="card p-4 text-center">
          <div className="text-2xl font-bold text-green-400">
            {formatGold(history?.summary?.total_confirmed_gold ?? 0)}
          </div>
          <div className="text-gray-400 text-sm mt-1">Confirmed Gold</div>
        </div>
        <div className="card p-4 text-center">
          <div className="text-2xl font-bold text-yellow-400">
            {formatGold(history?.summary?.total_pending_gold ?? 0)}
          </div>
          <div className="text-gray-400 text-sm mt-1">Pending Gold</div>
        </div>
        <div className="card p-4 text-center">
          <div className="text-2xl font-bold text-blue-400">
            {history?.summary?.confirmed_count ?? 0}
          </div>
          <div className="text-gray-400 text-sm mt-1">Completed Payouts</div>
        </div>
        <div className="card p-4 text-center">
          <div className="text-2xl font-bold text-orange-400">
            {history?.summary?.pending_count ?? 0}
          </div>
          <div className="text-gray-400 text-sm mt-1">Pending Payouts</div>
        </div>
      </div>

      {/* Pending Payments (existing) */}
      {(myPaymentsData?.data?.pending?.length ?? 0) > 0 && (
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4 text-yellow-400">Pending Payments</h3>
          <div className="space-y-3">
            {myPaymentsData?.data?.pending?.map((payment: any) => (
              <div
                key={payment.id}
                className={`bg-wow-accent rounded-lg p-4 ${
                  payment.status === 'awaiting_confirmation' ? 'border border-yellow-500/40' : ''
                }`}
              >
                <div className="flex items-center justify-between mb-2">
                  <div className={`font-bold text-lg ${
                    payment.status === 'awaiting_confirmation' ? 'text-yellow-400' : 'text-wow-gold'
                  }`}>
                    {payment.amount?.toLocaleString()}g
                  </div>
                  <span className={`px-3 py-1 rounded text-sm font-medium ${
                    payment.status === 'awaiting_confirmation'
                      ? 'bg-yellow-500/20 text-yellow-400 animate-pulse'
                      : 'bg-blue-500/20 text-blue-400'
                  }`}>
                    {payment.status === 'expired' ? 'Sent · Ask the admin to renew the code'
                      : payment.status === 'awaiting_confirmation' ? 'Enter Code' : 'Code ready'}
                  </span>
                </div>
                <div className="text-sm text-gray-400 mb-2">
                  From {payment.admin_name} - {new Date(payment.created_at).toLocaleDateString()}
                </div>
                {/* Mini lifecycle indicator */}
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1 text-xs">
                    <span className="text-green-400">Initiated</span>
                    <span className="text-gray-600">›</span>
                    <span className={payment.sent_at ? 'text-green-400' : 'text-gray-600'}>
                      Sent{payment.sent_at ? '' : ' (pending)'}
                    </span>
                    <span className="text-gray-600">›</span>
                    <span className="text-gray-600">Confirmed</span>
                  </div>
                  {payment.status === 'awaiting_confirmation' && flaggingPaymentId !== payment.id && (
                    <button
                      onClick={() => setFlaggingPaymentId(payment.id)}
                      className="text-xs text-red-400 hover:text-red-300"
                    >
                      Flag Amount
                    </button>
                  )}
                </div>
                {/* Inline flag form */}
                {flaggingPaymentId === payment.id && (
                  <div className="mt-2 p-3 bg-red-500/10 border border-red-500/30 rounded-lg">
                    <textarea
                      value={flagReason}
                      onChange={(e) => setFlagReason(e.target.value)}
                      placeholder="Describe the issue with the amount..."
                      maxLength={500}
                      rows={2}
                      className="w-full bg-wow-accent border border-gray-600 rounded px-3 py-2 text-sm mb-2"
                    />
                    <div className="flex gap-2">
                      <button
                        onClick={() => {
                          setFlaggingPaymentId(null)
                          setFlagReason('')
                        }}
                        className="text-xs bg-gray-600 hover:bg-gray-700 px-3 py-1 rounded"
                      >
                        Cancel
                      </button>
                      <button
                        onClick={() => flagAmountMutation.mutate({ paymentId: payment.id, reason: flagReason })}
                        disabled={!flagReason.trim() || flagAmountMutation.isPending}
                        className="text-xs bg-red-600 hover:bg-red-700 px-3 py-1 rounded disabled:opacity-50"
                      >
                        {flagAmountMutation.isPending ? 'Sending...' : 'Submit Flag'}
                      </button>
                    </div>
                    {flagAmountMutation.isError && (
                      <div className="text-xs text-red-400 mt-1">
                        {(flagAmountMutation.error as any)?.response?.data?.detail || 'Failed to flag payment'}
                      </div>
                    )}
                    {flagAmountMutation.isSuccess && (
                      <div className="text-xs text-green-400 mt-1">Payment flagged for admin review</div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Full Payment History */}
      <div className="card p-6">
        <h3 className="text-lg font-bold mb-4 text-green-400">Payment History</h3>

        {/* Search and date filters */}
        <div className="flex flex-col sm:flex-row gap-3 mb-4">
          <input
            type="text"
            value={historySearchInput}
            onChange={(e) => setHistorySearchInput(e.target.value.toUpperCase())}
            placeholder="Search by code (PAY-...)"
            className="flex-1 bg-wow-accent border border-gray-600 rounded px-3 py-2 text-sm font-mono"
          />
          <input
            type="date"
            value={historyFromDate}
            onChange={(e) => { setHistoryFromDate(e.target.value); setHistoryPage(1) }}
            className="bg-wow-accent border border-gray-600 rounded px-3 py-2 text-sm"
          />
          <input
            type="date"
            value={historyToDate}
            onChange={(e) => { setHistoryToDate(e.target.value); setHistoryPage(1) }}
            className="bg-wow-accent border border-gray-600 rounded px-3 py-2 text-sm"
          />
          {(historySearchInput || historyFromDate || historyToDate) && (
            <button
              onClick={() => { setHistorySearchInput(''); setHistoryFromDate(''); setHistoryToDate(''); setHistoryPage(1) }}
              className="text-sm text-gray-400 hover:text-white px-3 py-2"
            >
              Clear
            </button>
          )}
        </div>

        {historyLoading && !history ? (
          <div className="text-center py-8 text-gray-400">Loading...</div>
        ) : (history?.payments?.length ?? 0) > 0 ? (
          <>
            <div className="text-xs text-gray-500 mb-3">{history?.total ?? 0} total payments</div>
            <div className="space-y-2">
              {history?.payments?.map((payment: any) => (
                <div key={payment.id} className="py-3 border-b border-gray-700">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <span className={payment.status === 'confirmed' ? 'text-green-400' : 'text-gray-400'}>
                        {payment.status === 'confirmed' ? '+' : ''}{payment.amount?.toLocaleString()}g
                      </span>
                      <span className="text-gray-500 text-sm">from {payment.admin_name}</span>
                      {payment.payment_code && (
                        <span className="text-xs font-mono text-gray-500">{payment.payment_code}</span>
                      )}
                    </div>
                    <span className={`px-2 py-0.5 rounded text-xs ${
                      payment.status === 'confirmed' ? 'bg-green-500/20 text-green-400'
                        : payment.status === 'awaiting_confirmation' ? 'bg-yellow-500/20 text-yellow-400'
                        : payment.status === 'expired' ? 'bg-red-500/20 text-red-400'
                        : payment.status === 'cancelled' ? 'bg-red-500/20 text-red-400'
                        : 'bg-blue-500/20 text-blue-400'
                    }`}>
                      {payment.status === 'cancelled' ? 'Cancelled attempt' : payment.status.replace('_', ' ')}
                    </span>
                  </div>
                  <div className="flex items-center gap-1 text-xs text-gray-500 mt-1">
                    <span>{new Date(payment.created_at).toLocaleDateString()}</span>
                    {payment.sent_at && (
                      <><span className="text-gray-600">›</span><span>{new Date(payment.sent_at).toLocaleDateString()}</span></>
                    )}
                    {payment.confirmed_at && (
                      <><span className="text-gray-600">›</span><span className="text-green-500">{new Date(payment.confirmed_at).toLocaleDateString()}</span></>
                    )}
                  </div>
                </div>
              ))}
            </div>

            {/* Pagination */}
            {totalPages > 1 && (
              <div className="flex items-center justify-between mt-4 pt-4 border-t border-gray-700">
                <button
                  onClick={() => setHistoryPage((p) => Math.max(1, p - 1))}
                  disabled={historyPage <= 1}
                  className="text-sm bg-wow-accent hover:bg-gray-600 px-4 py-2 rounded disabled:opacity-30"
                >
                  Previous
                </button>
                <span className="text-sm text-gray-400">
                  Page {historyPage} of {totalPages}
                </span>
                <button
                  onClick={() => setHistoryPage((p) => Math.min(totalPages, p + 1))}
                  disabled={historyPage >= totalPages}
                  className="text-sm bg-wow-accent hover:bg-gray-600 px-4 py-2 rounded disabled:opacity-30"
                >
                  Next
                </button>
              </div>
            )}
          </>
        ) : (
          <EmptyState
            variant="earnings"
            title="No Payments Yet"
            description="Complete orders and confirm payments to see your earnings history here."
          />
        )}
      </div>
    </div>
  )
}
