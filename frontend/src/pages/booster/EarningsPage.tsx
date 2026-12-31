import PageTitle from '../../components/PageTitle'
import { counted, dayBegins, dayEnds, formatDate, formatGold } from '../../utils/format'
import { useState, useEffect, type ReactNode } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { hasRole } from '../../services/api/auth'
import { boosterPaymentsApi, ordersApi } from '../../services/api'
import EmptyState from '../../components/EmptyState'
import { FailedQuery } from '../../components/ui/QueryError'
import StatusBadge from '../../components/ui/StatusBadge'
import { apiReason } from '../../utils/apiError'
import { CODE_EXAMPLE, WRONG_AMOUNT } from '../../utils/payouts'
import { stateOf } from '../../utils/status'

const HISTORY_PAGE_SIZE = 20

/** The date of a payout that ended, and what it is. The API filters by the same one (my-history). Nobody writes down when one was cancelled. */
function dateOf({ status, created_at, confirmed_at, expires_at }: { status: string; created_at: string; confirmed_at: string | null; expires_at: string }): string {
  if (status === 'cancelled') return `Opened ${formatDate(created_at)}`
  return `${stateOf('payout', status).label} ${formatDate(status === 'confirmed' ? confirmed_at ?? created_at : expires_at)}`
}

function Figure({ name, gold, color, children }: { name: string; gold: number; color: string; children?: ReactNode }) {
  return (
    <div className="bg-wow-accent rounded-lg p-4 text-center min-w-0 break-words">
      <div className={`text-2xl lg:text-3xl font-bold ${color}`}>{formatGold(gold)}</div>
      <div className="text-gray-400 mt-1">{name}</div>
      {children && <div className="text-xs text-gray-400 mt-1">{children}</div>}
    </div>
  )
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

  const earningsQuery = useQuery({
    queryKey: ['booster-earnings'],
    queryFn: () => ordersApi.getMyEarnings(),
    enabled,
    refetchInterval: 10000,
  })

  // The payouts that wait: for the gold, for its code or for another code
  const waitingQuery = useQuery({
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
      queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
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
  const historyQuery = useQuery({
    queryKey: ['my-history', historyPage, historySearch, historyFromDate, historyToDate],
    queryFn: () => boosterPaymentsApi.getMyHistory({
      page: historyPage,
      page_size: HISTORY_PAGE_SIZE,
      search: historySearch || undefined,
      from_date: historyFromDate ? dayBegins(historyFromDate) : undefined,
      to_date: historyToDate ? dayEnds(historyToDate) : undefined,
    }),
    enabled,
    refetchInterval: 10000,
    placeholderData: (prev: any) => prev,
  })

  const history = historyQuery.data?.data
  const totalPages = history ? Math.ceil(history.total / HISTORY_PAGE_SIZE) : 0
  // What they write, and what the list has been asked for: that one comes a moment later
  const isFiltered = !!(historySearchInput || historySearch || historyFromDate || historyToDate)
  // An empty list that is still the one of the filter of before says nothing of this one
  const isEmpty = history?.payments?.length === 0 && !isFiltered, isAsking = isEmpty && historyQuery.isPlaceholderData
  const hasNone = isEmpty && !isAsking
  const clearFilters = () => {
    setHistorySearchInput('')
    setHistoryFromDate('')
    setHistoryToDate('')
    setHistoryPage(1)
  }

  const earnings = earningsQuery.data?.data
  const waiting: any[] = waitingQuery.data?.data?.pending ?? []
  const asksForCode = waiting.some(({ status }) => status === 'awaiting_confirmation')

  return (
    <div className="space-y-6">
      <div className="card p-4 sm:p-6 space-y-6">
        <PageTitle />

        {waitingQuery.isLoadingError && <FailedQuery query={waitingQuery} what="the payouts that wait for you" />}
        {waiting.length > 0 && (
          <section aria-labelledby="active-payouts" className="space-y-3">
            <h2 id="active-payouts" className="text-lg font-body font-bold text-yellow-400">Active Payouts</h2>
            {waiting.map((payment) => (
              <div
                key={payment.id}
                className={`bg-wow-accent rounded-lg p-4 ${
                  payment.status === 'awaiting_confirmation' ? 'border border-yellow-500/40' : ''
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                  <div className={`font-bold text-lg ${
                    payment.status === 'awaiting_confirmation' ? 'text-yellow-400' : 'text-wow-gold'
                  }`}>
                    {formatGold(payment.amount)}
                  </div>
                  <StatusBadge kind="payout" status={payment.status} size="md" />
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-sm text-gray-400 min-w-0 break-words">
                    From {payment.admin_name} · {payment.sent_at ? `Sent ${formatDate(payment.sent_at)}` : `Opened ${formatDate(payment.created_at)}`}
                  </div>
                  {payment.status === 'awaiting_confirmation' && flaggingPaymentId !== payment.id && (
                    <button
                      onClick={() => setFlaggingPaymentId(payment.id)}
                      className="min-h-[44px] text-sm text-red-400 hover:text-red-300 hover:underline"
                    >
                      {WRONG_AMOUNT.button}
                    </button>
                  )}
                </div>
                {payment.status === 'expired' && <p className="text-sm text-amber-400 mt-2">Its gold was sent. Ask an admin for a new code.</p>}
                {/* Inline flag form */}
                {flaggingPaymentId === payment.id && (
                  <div className="mt-2 p-3 bg-red-500/10 border border-red-500/30 rounded-lg">
                    <textarea
                      aria-label={WRONG_AMOUNT.asks}
                      value={flagReason}
                      onChange={(e) => setFlagReason(e.target.value)}
                      placeholder={WRONG_AMOUNT.example}
                      maxLength={500}
                      rows={2}
                      className="input text-sm mb-2"
                    />
                    <div className="flex gap-2">
                      <button
                        onClick={() => {
                          setFlaggingPaymentId(null)
                          setFlagReason('')
                        }}
                        className="btn-secondary text-sm"
                      >
                        Cancel
                      </button>
                      <button
                        onClick={() => flagAmountMutation.mutate({ paymentId: payment.id, reason: flagReason })}
                        disabled={!flagReason.trim() || flagAmountMutation.isPending}
                        className="btn-danger text-sm"
                      >
                        {flagAmountMutation.isPending ? 'Sending...' : 'Send'}
                      </button>
                    </div>
                    {flagAmountMutation.isError && (
                      <div className="text-xs text-red-400 mt-1">
                        {apiReason(flagAmountMutation.error, 'The message was not sent')}
                      </div>
                    )}
                  </div>
                )}
                {flagAmountMutation.isSuccess && flagAmountMutation.variables.paymentId === payment.id && (
                  <p role="status" className="text-xs text-green-400 mt-2">{WRONG_AMOUNT.thanks}</p>
                )}
              </div>
            ))}

            {asksForCode && (
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  if (paymentCode.trim()) {
                    confirmPaymentMutation.mutate(paymentCode.trim())
                  }
                }}
              >
                <label htmlFor="payout-code" className="block text-sm text-gray-400 mb-2">
                  Enter the payout code you received from the admin to confirm your payout.
                </label>
                <div className="flex flex-col sm:flex-row gap-3">
                  <input
                    id="payout-code"
                    type="text"
                    value={paymentCode}
                    onChange={(e) => setPaymentCode(e.target.value.toUpperCase())}
                    placeholder={CODE_EXAMPLE}
                    className="flex-1 min-w-0 bg-wow-accent border border-gray-600 rounded px-4 py-3 font-mono text-lg tracking-wider"
                  />
                  <button
                    type="submit"
                    disabled={!paymentCode.trim() || confirmPaymentMutation.isPending}
                    className="bg-green-600 hover:bg-green-700 px-6 py-3 rounded font-bold disabled:opacity-50"
                  >
                    {confirmPaymentMutation.isPending ? 'Confirming...' : 'Confirm'}
                  </button>
                </div>
              </form>
            )}
          </section>
        )}

        {confirmPaymentMutation.isError && (
          <div role="alert" className="text-red-400 text-sm">
            {apiReason(confirmPaymentMutation.error, 'Failed to confirm payout')}
          </div>
        )}
        {/* It stays when the payout that it is about has left the ones that wait */}
        {confirmPaymentMutation.isSuccess && (
          <div role="status" className="bg-green-500/10 border border-green-500/30 rounded-lg p-3 text-green-400 text-sm">
            {confirmedAmount
              ? `Payout of ${formatGold(confirmedAmount)} confirmed! Your earnings have been updated.`
              : 'Payout confirmed!'}
          </div>
        )}

        {earningsQuery.isLoading ? (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            {[...Array(3)].map((_, i) => (
              <div key={i} className="bg-wow-accent rounded-lg p-4 h-20 animate-pulse" />
            ))}
          </div>
        ) : earningsQuery.isLoadingError ? <FailedQuery query={earningsQuery} what="what you earned" /> : (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <Figure name={stateOf('earning', 'pending').label} gold={earnings?.pending_earnings ?? 0} color="text-yellow-400">
              {!!earnings?.on_its_way && `${formatGold(earnings.on_its_way)} of it is on its way`}
            </Figure>
            <Figure name={stateOf('earning', 'confirmed').label} gold={earnings?.confirmed_earnings ?? 0} color="text-green-400" />
            <Figure name="Total" gold={earnings?.lifetime_earnings ?? 0} color="text-wow-gold" />
          </div>
        )}
      </div>

      {/* Payout History */}
      <div className="card p-4 sm:p-6">
        <h2 className="text-lg font-body font-bold mb-4 text-green-400">Payout History</h2>

        {/* Search and date filters */}
        {!hasNone && <div className="flex flex-col sm:flex-row sm:flex-wrap gap-3 mb-4">
          <input
            type="text"
            aria-label="Search by code"
            value={historySearchInput}
            onChange={(e) => setHistorySearchInput(e.target.value.toUpperCase())}
            placeholder="Search by code (PAY-...)"
            className="flex-1 bg-wow-accent border border-gray-600 rounded px-3 py-2 text-sm font-mono"
          />
          <input
            type="date"
            aria-label="From"
            value={historyFromDate}
            onChange={(e) => { setHistoryFromDate(e.target.value); setHistoryPage(1) }}
            className="bg-wow-accent border border-gray-600 rounded px-3 py-2 text-sm"
          />
          <input
            type="date"
            aria-label="To"
            value={historyToDate}
            onChange={(e) => { setHistoryToDate(e.target.value); setHistoryPage(1) }}
            className="bg-wow-accent border border-gray-600 rounded px-3 py-2 text-sm"
          />
          {isFiltered && (history?.payments?.length ?? 0) > 0 && (
            <button type="button" onClick={clearFilters} className="min-h-[44px] text-sm text-gray-400 hover:text-white px-3">
              Clear Filters
            </button>
          )}
        </div>}

        {historyQuery.isLoading || isAsking ? (
          <div className="text-center py-8 text-gray-400">Loading...</div>
        ) : historyQuery.isLoadingError ? <FailedQuery query={historyQuery} what="your payouts" /> : (history?.payments?.length ?? 0) > 0 ? (
          <>
            <div className="text-xs text-gray-500 mb-3">{counted(history?.total ?? 0, 'payout')} in all</div>
            <ul className="space-y-2">
              {history?.payments?.map((payment: any) => (
                <li key={payment.id} className="py-3 border-b border-gray-700">
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-x-3 min-w-0 [&>*]:min-w-0 [&>*]:break-words">
                      <span className={payment.status === 'confirmed' ? 'text-green-400' : 'text-gray-400'}>
                        {payment.status === 'confirmed' ? '+' : ''}{formatGold(payment.amount)}
                      </span>
                      <span className="text-gray-500 text-sm">from {payment.admin_name}</span>
                      {payment.payment_code && (
                        <span className="text-xs font-mono text-gray-500">{payment.payment_code}</span>
                      )}
                    </div>
                    <StatusBadge kind="payout" status={payment.status} />
                  </div>
                  <div className="text-xs text-gray-500 mt-1">{dateOf(payment)}</div>
                </li>
              ))}
            </ul>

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
        ) : isFiltered ? (
          <EmptyState variant="earnings" title="No Payouts Match Your Filters" action={{ label: 'Clear Filters', onClick: clearFilters }} />
        ) : (
          <EmptyState
            variant="earnings"
            title="No Payouts Yet"
            description="The payouts that you confirm are here."
          />
        )}
      </div>
    </div>
  )
}
