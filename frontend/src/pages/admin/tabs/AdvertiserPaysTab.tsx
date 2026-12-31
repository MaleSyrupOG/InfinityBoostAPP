import PageTitle from '../../../components/PageTitle'
import { counted, formatDateTime, formatGold } from '../../../utils/format'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useLocation } from 'react-router'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { useAsked } from '../../../hooks/useAsked'
import { hasRole } from '../../../services/api/auth'
import { addonApi, adminApi, advertiserPaymentsApi } from '../../../services/api'
import type { AdvertiserBulkInitiateResult, HandOverRow } from '../../../services/api'
import type { AdvertiserPayout } from '../../../services/api/payments'
import OrderLink from '../../../components/admin/OrderLink'
import StatusBadge from '../../../components/ui/StatusBadge'
import GoldByMail from '../../../components/addon/GoldByMail'
import PayoutsToSend from '../../../components/addon/PayoutsToSend'
import { ANOTHER_ADMIN_PAYS, paysThemselves } from '../../../utils/permissions'
import { ConfirmAction, DataTable, type Column, DetailRow, OnlySome, SlidePanel, DateRangePicker, type DateRange, Tabs, tabPanel, useToast } from '../../../components/admin/shared'
import { Copy, Check, Eye, Send } from 'lucide-react'
import { deadline } from '../../booster/shared/RollCountdown'
import { FailedQuery } from '../../../components/ui/QueryError'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import { refreshHandOvers } from '../../../utils/handOver'
import ActivePayouts from './ActivePayouts'
import GoldWithAdvertisers from './GoldWithAdvertisers'
import { apiReason, cameNoAnswer, goldReason } from '../../../utils/apiError'
import { copy } from '../../../utils/copy'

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

// ---------------------------------------------------------------------------
// Badge helpers (unified: green=paid/confirmed, yellow=pending/awaiting, red=unpaid/overdue)
// ---------------------------------------------------------------------------

function earningStatusBadge({ unpaid, owes = 0 }: AdvertiserEarning) {
  if (owes > 0) {
    return <span className="px-2 py-1 rounded text-xs font-medium bg-orange-500/20 text-orange-400">Owes</span>
  }
  if (unpaid > 0) {
    return <span className="px-2 py-1 rounded text-xs font-medium bg-red-500/20 text-red-400">Unpaid</span>
  }
  return <span className="px-2 py-1 rounded text-xs font-medium bg-green-500/20 text-green-400">Paid</span>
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
  const [payAdvertiser, setPayAdvertiser] = useState<AdvertiserEarning | null>(null)
  const [generatedPaymentCode, setGeneratedPaymentCode] = useState<string | null>(null)
  const [paymentCodeCopied, setPaymentCodeCopied] = useState(false)
  const [selectedPaymentId, setSelectedPaymentId] = useState<string | null>(null)
  const [paysBack, setPaysBack] = useState<AdvertiserEarning | null>(null)
  const [cancelTarget, setCancelTarget] = useState<AdvertiserPayout | null>(null)
  /** Whose gold is about to be marked as sent, from the panel of a payout or right after it was started. */
  const [sendTarget, setSendTarget] = useState<{ amount: number; name: string; send: () => void } | null>(null)

  // Payout queue state
  const [selectedQueueIds, setSelectedQueueIds] = useState<Set<string>>(new Set())
  const [bulkResults, setBulkResults] = useState<AdvertiserBulkInitiateResult[] | null>(null)

  // Of the history alone
  const [paymentsDateRange, setPaymentsDateRange] = useState<DateRange>({ from: null, to: null, preset: 'All time' })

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

  const initiateAdvertiserPaymentMutation = useMutation({
    mutationFn: (data: { advertiser_id: string; amount: number; notes?: string; order_ids?: string[] }) =>
      advertiserPaymentsApi.initiate(data),
    onSuccess: (response) => {
      setGeneratedPaymentCode(response.data.payment_code)
      refresh()
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Payout initiation failed', message: apiReason(error, error.message || 'Failed to initiate payout') })
    },
  })

  const markAdvertiserPaymentSentMutation = useMutation({
    mutationFn: (paymentId: string) => advertiserPaymentsApi.markSent(paymentId),
    onSuccess: () => {
      addToast({ type: 'success', title: 'Payout marked as sent' })
      setPayAdvertiser(null)
      setGeneratedPaymentCode(null)
      refresh()
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Mark-sent failed', message: apiReason(error, error.message || 'Failed to mark as sent') })
    },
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
      addToast({ type: 'error', title: cameNoAnswer(error) ? 'It may be saved already' : 'The gold was not written down', message: goldReason(error, 'Try again.') })
    },
    onSettled: () => refreshHandOvers(queryClient),
  })

  const cancelAdvertiserPaymentMutation = useMutation({
    mutationFn: (payout: AdvertiserPayout) => advertiserPaymentsApi.cancel(payout.id, !!payout.sent_at),
    onSuccess: () => {
      addToast({ type: 'success', title: 'Payout cancelled' })
      setSelectedPaymentId(null)
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Cancel failed', message: apiReason(error, error.message) })
    },
    onSettled: () => {
      setCancelTarget(null)
      refresh()  // it can be marked as sent since they opened the list, and then the question is another one
    },
  })

  // Mark-sent from the panel of a payout (for pending payments)
  const markSentFromHistoryMutation = useMutation({
    mutationFn: (paymentId: string) => advertiserPaymentsApi.markSent(paymentId),
    onSuccess: () => {
      addToast({ type: 'success', title: 'Payout marked as sent — awaiting advertiser confirmation' })
      setSelectedPaymentId(null)
      refresh()
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Mark-sent failed', message: apiReason(error, error.message) })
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
      addToast({ type: 'error', title: 'Failed to retrieve code', message: apiReason(error, error.message) })
    },
  })

  const renewCodeMutation = useMutation({
    mutationFn: (paymentId: string) => advertiserPaymentsApi.renewCode(paymentId),
    onSuccess: ({ data }, paymentId) => {
      setViewedCode({ paymentId, code: data.payment_code })
      addToast({ type: 'success', title: 'Receipt code renewed. Do not send gold again.' })
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'The code was not renewed', message: apiReason(error, 'Look at the payout again.') })
    },
    onSettled: refresh,
  })

  const bulkInitiateMutation = useMutation({
    mutationFn: (items: { advertiser_id: string; amount: number; order_ids: string[] }[]) =>
      advertiserPaymentsApi.initiateBulk(items),
    onSuccess: (response) => {
      const results = response.data.results
      setBulkResults(results)
      const successCount = results.filter((r) => r.success).length
      addToast({ type: 'success', title: `${counted(successCount, 'payout')} initiated` })
      setSelectedQueueIds(new Set())
      refresh()
    },
    onError: (error: Error) => {
      addToast({ type: 'error', title: 'Bulk initiation failed', message: apiReason(error, error.message) })
    },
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

  // Counted by the API: the history only has the last payouts
  const { data: owedData } = useQuery({
    queryKey: QUERY_KEYS.owed, queryFn: () => adminApi.getOwed(), enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const started = owedData?.data?.advertisers?.started
  const payable = payoutQueue.filter((q) => !paysThemselves(user, q.id))
  const opened = (bulkResults ?? []).flatMap((r) => (r.success && r.payment_id ? [r.payment_id] : []))

  const selectedPayment = [...activePayments, ...paymentRows].find((row) => row.id === selectedPaymentId) ?? null
  const openPayment = (row: AdvertiserPayout) => {
    setViewedCode(null)
    setSelectedPaymentId(row.id)
  }
  const closePayment = () => {
    setSelectedPaymentId(null)
    setViewedCode(null)
    setCodeCopied(false)
  }

  // Summary stats
  const totalUnpaid = useMemo(() => earningRows.reduce((sum, e) => sum + e.unpaid, 0), [earningRows])
  const totalPaid = useMemo(() => earningRows.reduce((sum, e) => sum + e.total_paid, 0), [earningRows])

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
        header: 'Total Earned',
        sortable: true,
        render: (row) => <span className="text-wow-gold">{formatGold(row.total_earnings)}</span>,
        csvValue: (row) => String(row.total_earnings),
      },
      {
        key: 'total_paid',
        header: 'Already Paid',
        sortable: true,
        render: (row) => <span className="text-green-400">{formatGold(row.total_paid)}</span>,
        csvValue: (row) => String(row.total_paid),
      },
      {
        key: 'unpaid',
        header: 'Unpaid',
        sortable: true,
        render: (row) => (
          <span className={`font-bold ${row.owes ? 'text-orange-400' : row.unpaid > 0 ? 'text-red-400' : 'text-green-400'}`}>
            {row.owes ? `Owes ${formatGold(row.owes)}` : formatGold(row.unpaid)}
          </span>
        ),
        csvValue: (row) => String(row.owes ? -row.owes : row.unpaid),
      },
      {
        key: '__status__',
        header: 'Status',
        render: (row) => earningStatusBadge(row),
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
  // Panel footer builders
  // -------------------------------------------------------------------------

  function earningPanelFooter(row: AdvertiserEarning) {
    return (
      <div className="flex flex-wrap gap-2">
        {row.waiting > 0 && paysThemselves(user, row.id) && <p className="w-full text-sm text-gray-400">{ANOTHER_ADMIN_PAYS}</p>}
        {row.waiting > 0 && !paysThemselves(user, row.id) && (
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
        {row.had > 0 && paysThemselves(user, row.id) && (
          <p className="w-full text-sm text-gray-400">Another admin writes down the gold that you pay back.</p>
        )}
        {row.had > 0 && !paysThemselves(user, row.id) && (
          <button
            onClick={() => {
              setSelectedEarning(null)
              setPaysBack(row)
            }}
            className="text-sm bg-orange-600 hover:bg-orange-700 px-4 py-2 rounded font-medium transition-colors"
          >
            Write Down Gold Paid Back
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

  function paymentPanelFooter(row: AdvertiserPayout) {
    // Its code ran out after the gold was sent: until this one is cancelled, its orders get no other payout.
    const ranOutSent = row.status === 'expired' && !!row.sent_at
    const isOfTheirs = paysThemselves(user, row.advertiser_id)
    const canCancel = !isOfTheirs && (row.status === 'pending' || row.status === 'awaiting_confirmation' || ranOutSent)
    const canMarkSent = row.status === 'pending'
    // Who started it is who gives its code to the advertiser
    const isTheirs = row.admin_id === user?.id
    const canViewCode = isTheirs && (row.status === 'pending' || row.status === 'awaiting_confirmation')
    return (
      <div className="flex flex-wrap gap-2">
        {canMarkSent && isOfTheirs && <p className="w-full text-sm text-gray-400">{ANOTHER_ADMIN_PAYS}</p>}
        {canMarkSent && !isOfTheirs && (
          <button
            onClick={() => setSendTarget({ amount: row.amount, name: row.advertiser_name || 'them', send: () => markSentFromHistoryMutation.mutate(row.id) })}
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
        {isTheirs && ranOutSent && !isOfTheirs && (
          <button
            onClick={() => renewCodeMutation.mutate(row.id)}
            disabled={renewCodeMutation.isPending}
            className="text-sm bg-blue-600 hover:bg-blue-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            {renewCodeMutation.isPending ? 'Saving...' : 'Renew Code'}
          </button>
        )}
        {canCancel && (
          <button
            onClick={() => setCancelTarget(row)}
            disabled={cancelAdvertiserPaymentMutation.isPending}
            className="text-sm bg-red-600 hover:bg-red-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
          >
            Cancel Payout
          </button>
        )}
        <button
          onClick={closePayment}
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
              if (paymentId && payAdvertiser) {
                setSendTarget({
                  amount: initiateAdvertiserPaymentMutation.variables!.amount, name: payAdvertiser.discord_username,
                  send: () => markAdvertiserPaymentSentMutation.mutate(paymentId),
                })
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
        <PageTitle />

        {/* Summary Bar */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="bg-wow-accent/40 border border-gray-700/50 rounded-lg px-4 py-3">
            <div className="text-xs text-gray-400 uppercase tracking-wider">Total Unpaid</div>
            <div className="text-xl font-bold text-red-400 mt-1">{earningsQuery.isLoadingError ? '—' : formatGold(totalUnpaid)}</div>
          </div>
          <div className="bg-wow-accent/40 border border-gray-700/50 rounded-lg px-4 py-3">
            <div className="text-xs text-gray-400 uppercase tracking-wider">Total Paid</div>
            <div className="text-xl font-bold text-green-400 mt-1">{earningsQuery.isLoadingError ? '—' : formatGold(totalPaid)}</div>
          </div>
          <div className="bg-wow-accent/40 border border-gray-700/50 rounded-lg px-4 py-3">
            <div className="text-xs text-gray-400 uppercase tracking-wider">Active Payouts</div>
            <div className="text-xl font-bold text-yellow-400 mt-1">{started?.payouts ?? '—'}</div>
          </div>
        </div>

        {/* Payout Queue */}
        <div className="card p-4 sm:p-6">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-lg sm:text-xl font-bold">Payout Queue</h2>
            {selectedQueueIds.size > 0 && (
              <button
                onClick={() => {
                  const items = payable
                    .filter((q) => selectedQueueIds.has(q.id))
                    .map((q) => ({
                      advertiser_id: q.id,
                      amount: q.waiting,
                      order_ids: q.waiting_order_ids,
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

          {earningsLoading ? (
            <div className="animate-pulse space-y-3">
              {Array.from({ length: 3 }).map((_, i) => (
                <div key={i} className="h-12 bg-wow-accent/50 rounded" />
              ))}
            </div>
          ) : earningsQuery.isLoadingError ? (
            <FailedQuery query={earningsQuery} what="the advertiser earnings" />
          ) : payoutQueue.length === 0 ? (
            <p className="text-gray-400 text-center py-6">No unpaid advertisers in the queue</p>
          ) : (
            <>
              <div className="mb-2">
                <label className="flex items-center gap-2 text-sm text-gray-400 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={selectedQueueIds.size > 0 && payable.every((q) => selectedQueueIds.has(q.id) || lateOf(q.id))}
                    disabled={payable.length === 0}
                    onChange={(e) => {
                      if (e.target.checked) {
                        // Whoever is late with the gold of a customer is chosen one by one: the admin decides
                        setSelectedQueueIds(new Set(payable.filter((q) => !lateOf(q.id)).map((q) => q.id)))
                      } else {
                        setSelectedQueueIds(new Set())
                      }
                    }}
                    className="rounded border-gray-600 bg-wow-accent"
                  />
                  Select All
                </label>
              </div>

              <ul aria-label="Payout Queue" className="space-y-2">
                {payoutQueue.map((item) => (
                  <li
                    key={item.id}
                    className={`flex flex-wrap items-center gap-3 p-3 rounded-lg border transition-colors ${
                      selectedQueueIds.has(item.id)
                        ? 'border-green-500/50 bg-green-900/10'
                        : 'border-gray-700/50 bg-wow-accent/40'
                    }`}
                  >
                    <input
                      type="checkbox"
                      aria-label={`Select ${item.discord_username}`}
                      checked={selectedQueueIds.has(item.id)}
                      disabled={paysThemselves(user, item.id)}
                      onChange={(e) => {
                        const next = new Set(selectedQueueIds)
                        if (e.target.checked) {
                          next.add(item.id)
                        } else {
                          next.delete(item.id)
                        }
                        setSelectedQueueIds(next)
                      }}
                      className="rounded border-gray-600 bg-wow-accent"
                    />
                    <div className="flex-1 min-w-36">
                      <div className="font-medium truncate">{item.discord_username}</div>
                      <div className="text-xs text-gray-400">{counted(item.completed_orders, 'completed order')}</div>
                      <LateMark row={lateOf(item.id)} />
                      {activePayments.filter((one) => one.advertiser_id === item.id && one.status === 'pending').map((one) => (
                        <div key={one.id} className="text-xs text-yellow-400">A payout of {formatGold(one.amount)} is started and not sent: it is in Active Payouts.</div>
                      ))}
                    </div>
                    <div className="text-right">
                      <div className="text-wow-gold font-bold">{formatGold(item.waiting)}</div>
                    </div>
                    {paysThemselves(user, item.id) ? (
                      <span className="text-xs text-gray-400 max-w-32 text-right">{ANOTHER_ADMIN_PAYS}</span>
                    ) : (
                      <button
                        onClick={() => {
                          setPayAdvertiser(item)
                        }}
                        className="text-xs bg-wow-accent hover:bg-gray-600 px-3 py-1.5 rounded font-medium transition-colors whitespace-nowrap"
                      >
                        Pay Now
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}

          {/* Bulk initiation results modal */}
          {bulkResults && (
            <section aria-label="Initiation Results" className="mt-4 p-4 bg-wow-accent rounded-lg border border-gray-700/50">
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
                    <span className="text-gray-300 truncate flex-1">{r.advertiser_name ?? 'Unknown'}</span>
                    {r.payment_code && (
                      <span className="font-mono text-wow-gold">{r.payment_code}</span>
                    )}
                    {r.error && <span className="text-red-400">{r.error}</span>}
                  </div>
                ))}
              </div>
              {opened.length > 0 && (
                <div className="mt-3">
                  <GoldByMail key={opened.join()} load={() => addonApi.payouts('advertiser', opened)} onSaid={refresh} />
                </div>
              )}
            </section>
          )}
        </div>

        <PayoutsToSend kind="advertiser" open={started?.to_send ?? 0} onSaid={refresh} />

        {openQuery.isLoadingError && <FailedQuery query={openQuery} what="the payouts that are open" />}
        <ActivePayouts payouts={activePayments} who={(payment) => payment.advertiser_name} onManage={openPayment} />

        <div ref={handOvers} className="scroll-mt-4"><GoldWithAdvertisers /></div>

        <div className="card p-4 sm:p-6">
          <div className="flex mb-4">
            <Tabs label="What to look at" tabs={TABS} open={tab} onOpen={(id) => ask({ tab: id === 'advertisers' ? '' : id })} panel="payouts" />
          </div>
          <div {...tabPanel('payouts', tab)}>
            {tab === 'advertisers' && (
              <DataTable<AdvertiserEarning>
                columns={earningsColumns}
                data={earningRows}
                isLoading={earningsLoading}
                from={{ query: earningsQuery, what: 'the advertiser earnings' }}
                searchPlaceholder="Search by advertiser..."
                searchKeys={['discord_username']}
                onRowClick={setSelectedEarning}
                emptyMessage="No advertiser earnings yet"
                emptyDescription="Earnings will appear here once advertisers bring orders"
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
                  emptyDescription="Initiated payouts will appear here"
                  isFiltered={!!(paymentsDateRange.from || paymentsDateRange.to)}
                  exportFilename="advertiser-payouts"
                />
                <OnlySome shown={advertiserPaymentsData?.data?.payments?.length ?? 0} total={advertiserPaymentsData?.data?.total} />
              </>
            )}
          </div>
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
            <DetailRow label="Advertiser"><span className="text-sm text-white">{selectedEarning.discord_username}<FormerMark one={selectedEarning} /></span></DetailRow>
            <DetailRow label="Completed Orders" value={String(selectedEarning.completed_orders)} />
            <div className="border-t border-gray-700 pt-4 space-y-3">
              <DetailRow label="Total Earned" value={`${formatGold(selectedEarning.total_earnings)}`} gold />
              <DetailRow label="Already Paid" value={`${formatGold(selectedEarning.total_paid)}`} green />
              <DetailRow
                label="Unpaid"
                value={`${formatGold(selectedEarning.unpaid)}`}
                className={selectedEarning.unpaid > 0 ? 'text-red-400 font-bold' : 'text-green-400 font-bold'}
              />
              {!!selectedEarning.owes && <DetailRow label="Owes" value={formatGold(selectedEarning.owes)} className="text-orange-400 font-bold" />}
            </div>
            <div className="border-t border-gray-700 pt-4">
              <DetailRow label="Payout Status">
                {earningStatusBadge(selectedEarning)}
              </DetailRow>
            </div>
          </div>
        )}
      </SlidePanel>

      {/* Payout Detail SlidePanel */}
      <SlidePanel
        isOpen={selectedPayment !== null}
        onClose={closePayment}
        title="Payout Detail"
        footer={selectedPayment ? paymentPanelFooter(selectedPayment) : undefined}
      >
        {selectedPayment && (
          <div className="space-y-4">
            {/* Payout Code (shown after View Code click) */}
            {viewedCode && viewedCode.paymentId === selectedPayment.id && (
              <div className="p-4 bg-wow-accent rounded-lg text-center">
                <p className="text-sm text-gray-400 mb-2">Payout Code</p>
                <div className="flex items-center justify-center gap-2">
                  <span className="text-2xl font-mono font-bold text-wow-gold tracking-wider">
                    {viewedCode.code}
                  </span>
                  <button
                    onClick={async () => {
                      if (!await copy('Code', viewedCode.code)) return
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
            <DetailRow label="Amount" value={`${formatGold(selectedPayment.amount)}`} gold />
            {historyKind(selectedPayment) && <DetailRow label="What it is"><span className="text-sm text-white">{historyKind(selectedPayment)}</span></DetailRow>}
            <DetailRow label="Status"><StatusBadge kind="payout" status={selectedPayment.status} /></DetailRow>
            {selectedPayment.status === 'expired' && selectedPayment.sent_at && (
              <p className="text-sm text-amber-400">
                Its gold was marked as sent, and its code ran out. {selectedPayment.admin_id === user?.id ? 'Renew the code' : `${selectedPayment.admin_name} can make another one`}. Do not send gold again.
              </p>
            )}
            <DetailRow label="Initiated" value={formatDateTime(selectedPayment.created_at)} />
            <DetailRow
              label="Confirmed"
              value={selectedPayment.confirmed_at ? formatDateTime(selectedPayment.confirmed_at) : '-'}
              green={!!selectedPayment.confirmed_at}
            />
          </div>
        )}
      </SlidePanel>

      <ConfirmAction
        isOpen={sendTarget !== null}
        onConfirm={() => {
          sendTarget?.send()
          setSendTarget(null)
        }}
        onCancel={() => setSendTarget(null)}
        title="Mark as Sent?"
        message={`Have you given ${formatGold(sendTarget?.amount ?? 0)} to ${sendTarget?.name} in the game? They get no notice of it. They confirm it with the code, which the admin who started the payout gives them. Once it is marked as sent, this payout can only be cancelled if the gold never arrived.`}
        confirmLabel="Mark as Sent"
        variant="warning"
      />

      <ConfirmAction
        isOpen={cancelTarget !== null}
        onConfirm={() => cancelTarget && cancelAdvertiserPaymentMutation.mutate(cancelTarget)}
        onCancel={() => setCancelTarget(null)}
        title="Cancel Payout"
        message={cancelTarget ? [
          cancelTarget.sent_at ? 'This gold is marked as sent. Cancel it only if it never arrived, or it could be paid twice.' : 'Only cancel it if no gold was sent.',
          `The ${formatGold(cancelTarget.amount)} of ${cancelTarget.advertiser_name} waits in the queue again, and its code stops working.`,
          cancelTarget.status !== 'expired' && 'They hear it.',
        ].filter(Boolean).join(' ') : ''}
        confirmLabel="Cancel Payout"
        cancelLabel="Keep It"
        isPending={cancelAdvertiserPaymentMutation.isPending}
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
              {whoPaysBack.discord_username} {whoPaysBack.owes ? `owes ${formatGold(whoPaysBack.owes)}` : 'owes nothing now'}. What is above that is commission that
              you pay them later.
            </p>
            {withThem.filter((row) => row.advertiser.id === whoPaysBack.id).map((row) => (
              <p key={row.id} className="text-sm text-yellow-400 break-words">
                They have {formatGold(goldWith(row))} of {row.customer}. If this gold is of {row.order_number}, write it down there.
              </p>
            ))}
            <div>
              <label htmlFor="paid-back" className="block text-sm text-gray-400 mb-1">Gold that you have received</label>
              <input id="paid-back" name="amount" type="number" min={1} required className="w-full bg-wow-accent border border-gray-600 rounded px-3 py-2" />
            </div>
            <div className="flex gap-3">
              <button type="button" onClick={() => setPaysBack(null)} className="flex-1 bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors">
                Cancel
              </button>
              <button
                type="submit" disabled={paidBackMutation.isPending}
                className="flex-1 bg-green-600 hover:bg-green-700 px-4 py-2 rounded font-medium disabled:opacity-50 transition-colors"
              >
                {paidBackMutation.isPending ? 'Saving...' : 'Write It Down'}
              </button>
            </div>
          </form>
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
                notes: `Payout to ${payAdvertiser.discord_username}`,
                order_ids: payAdvertiser.waiting_order_ids,
              })
            }}
            className="space-y-4"
          >
            <div className="space-y-2">
              <DetailRow label="Advertiser" value={payAdvertiser.discord_username} />
              <DetailRow
                label="Unpaid Balance"
                value={`${formatGold(payAdvertiser.waiting)}`}
                className="text-red-400 font-bold"
              />
            </div>

            <div>
              <label className="block text-sm text-gray-400 mb-1">Amount to Pay</label>
              <input
                type="number"
                name="amount"
                defaultValue={payAdvertiser.waiting}
                max={payAdvertiser.waiting}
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
              <p className="text-sm text-gray-400 mb-2">Payout Code for Advertiser</p>
              <div className="flex items-center justify-center gap-2">
                <span className="text-3xl font-mono font-bold text-wow-gold tracking-wider">
                  {generatedPaymentCode}
                </span>
                <button
                  onClick={async () => {
                    if (!await copy('Code', generatedPaymentCode)) return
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
                <li>Ask them to confirm it in their Advertiser Dashboard, under Payouts, with code <code className="bg-wow-accent px-1 rounded">{generatedPaymentCode}</code></li>
              </ol>
            </div>
          </div>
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
