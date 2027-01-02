import PageTitle from '../../components/PageTitle'
import { dayBegins, dayEnds, formatGold, goldColor } from '../../utils/format'
import { useState, useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { useAskEvery } from '../../context/WebSocketContext'
import { hasRole } from '../../services/api/auth'
import { boosterPaymentsApi, ordersApi } from '../../services/api'
import EmptyState from '../../components/EmptyState'
import { Loading } from '../../components/InfinityLoader'
import { ActivePayouts, NoPayouts, PayoutRow } from '../../components/MyPayouts'
import BlockTitle from '../../components/ui/BlockTitle'
import Field from '../../components/ui/Field'
import PreviousNext from '../../components/ui/PreviousNext'
import { FailedQuery } from '../../components/ui/QueryError'
import StatCard, { StatCards, THREE } from '../../components/ui/StatCard'
import { WHERE_THE_CODE_IS } from '../../utils/payouts'
import { stateOf } from '../../utils/status'

const HISTORY_PAGE_SIZE = 20
/** What a payout that is confirmed changes, here and in My Orders. */
const KEYS = ['my-payments', 'booster-earnings', 'booster-orders', 'my-history']

/** A figure that is not known yet has a dash. */
const figure = (gold?: number) => (gold === undefined ? null : formatGold(gold))

export default function EarningsPage() {
  const { isAuthenticated, user } = useAuth()
  const [historyPage, setHistoryPage] = useState(1)
  const [historySearch, setHistorySearch] = useState('')
  const [historySearchInput, setHistorySearchInput] = useState('')
  const [historyFromDate, setHistoryFromDate] = useState('')
  const [historyToDate, setHistoryToDate] = useState('')

  const enabled = isAuthenticated && (hasRole(user, 'booster') || hasRole(user, 'admin'))
  const everySoOften = useAskEvery(10000)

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
    refetchInterval: everySoOften,
  })

  // The payouts that wait: for the gold, for its code or for another code
  const waitingQuery = useQuery({
    queryKey: ['my-payments'],
    queryFn: () => boosterPaymentsApi.getMyPayments(),
    enabled,
    refetchInterval: everySoOften,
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
    refetchInterval: everySoOften,
    placeholderData: (before) => before,
  })

  const history = historyQuery.data?.data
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
  const waiting = waitingQuery.data?.data?.pending ?? []

  return (
    <div className="space-y-6">
      <PageTitle />

      {waitingQuery.isLoadingError && <FailedQuery query={waitingQuery} what="the payouts that wait for you" />}
      {waiting.length > 0 && (
        <ActivePayouts
          payouts={waiting} takesCode={['awaiting_confirmation']} whereItIs={WHERE_THE_CODE_IS.booster} confirm={boosterPaymentsApi.confirm} keys={KEYS}
          tellWrong={boosterPaymentsApi.flagAmount}
        />
      )}

      {earningsQuery.isLoadingError ? <FailedQuery query={earningsQuery} what="what you earned" /> : (
        <StatCards className={THREE}>
          <StatCard
            label={stateOf('earning', 'pending').label} value={figure(earnings?.pending_earnings)} color={goldColor(earnings?.pending_earnings)}
            note={!!earnings?.on_its_way && `${formatGold(earnings.on_its_way)} of it is on its way`}
          />
          <StatCard label={stateOf('earning', 'confirmed').label} value={figure(earnings?.confirmed_earnings)} color={goldColor(earnings?.confirmed_earnings)} />
          <StatCard label="Total" value={figure(earnings?.lifetime_earnings)} color={goldColor(earnings?.lifetime_earnings)} />
        </StatCards>
      )}

      <section aria-labelledby="payout-history" className="card p-4 sm:p-6">
        <BlockTitle id="payout-history">Payout History</BlockTitle>

        {/* Search and date filters */}
        {!hasNone && (
          <div className="grid grid-cols-2 lg:grid-cols-[minmax(0,1fr)_auto_auto] gap-3 mb-4">
            <div className="max-lg:col-span-2">
              <Field label="Search by Code">
                {(control) => (
                  <input
                    {...control} type="search" value={historySearchInput} onChange={(e) => setHistorySearchInput(e.target.value.toUpperCase())}
                    placeholder="PAY-..." className="input text-sm font-mono"
                  />
                )}
              </Field>
            </div>
            <Field label="From">
              {(control) => (
                <input {...control} type="date" value={historyFromDate} onChange={(e) => { setHistoryFromDate(e.target.value); setHistoryPage(1) }} className="input text-sm px-3" />
              )}
            </Field>
            <Field label="To">
              {(control) => (
                <input {...control} type="date" value={historyToDate} onChange={(e) => { setHistoryToDate(e.target.value); setHistoryPage(1) }} className="input text-sm px-3" />
              )}
            </Field>
            {isFiltered && (history?.payments?.length ?? 0) > 0 && (
              <button type="button" onClick={clearFilters} className="col-span-full justify-self-start min-h-[44px] text-sm text-gray-400 hover:text-white">
                Clear Filters
              </button>
            )}
          </div>
        )}

        {historyQuery.isLoading || isAsking ? <Loading>Loading your payouts...</Loading>
          : historyQuery.isLoadingError ? <FailedQuery query={historyQuery} what="your payouts" />
            : (history?.payments?.length ?? 0) > 0 ? (
              <>
                <ul>{history!.payments.map((payout) => <PayoutRow key={payout.id} payout={payout} />)}</ul>
                <PreviousNext page={historyPage} size={HISTORY_PAGE_SIZE} total={history!.total} what="payout" onPage={setHistoryPage} />
              </>
            ) : isFiltered ? (
              <EmptyState variant="earnings" title="No Payouts Match Your Filters" action={{ label: 'Clear Filters', onClick: clearFilters }} />
            ) : <NoPayouts />}
      </section>
    </div>
  )
}
