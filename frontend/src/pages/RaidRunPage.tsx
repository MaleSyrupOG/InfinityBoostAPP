import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../context/AuthContext'
import { raidsApi, seatsApi, type RaidRun } from '../services/api'
import { QUERY_KEYS } from '../constants/queryKeys'
import { ROUTES } from '../constants/routes'
import { useInPlace } from '../hooks/useInPlace'
import { SEO } from '../components/SEO'
import BuySeat from '../components/raids/BuySeat'
import InfinityLoader from '../components/InfinityLoader'
import StatusBadge from '../components/ui/StatusBadge'
import { FailedQuery } from '../components/ui/QueryError'
import { REGION_LABELS } from '../types/region'
import { formatDuration, formatGold, formatMoment, utcDate } from '../utils/format'
import { runNumber } from '../utils/raids'
import { loginAndGoTo } from '../utils/discordLogin'
import { onlyFaction, runLoot, runSales, salesOf } from '../utils/status'
import { nameOfKey } from '../utils/wow-constants'

const Fact = ({ name, children }: { name: string; children: ReactNode }) => (
  <div className="flex flex-col sm:flex-row sm:justify-between gap-x-4 py-2 border-b border-midnight-void/40 last:border-0">
    <dt className="text-gray-400 shrink-0">{name}</dt>
    <dd className="sm:text-right break-words min-w-0">{children}</dd>
  </div>
)

function Sold({ title, note, sells }: { title: string; note?: string; sells: RaidRun['sells'] }) {
  if (sells.length === 0) return null
  return (
    <section aria-label={title} className="card p-6">
      <h2 className="font-bold text-lg">{title}</h2>
      {note && <p className="text-sm text-gray-400 mt-1">{note}</p>}
      <ul className="mt-4 space-y-3">
        {sells.map((sold) => (
          <li key={sold.id} className="p-3 bg-gray-800/50 rounded-lg">
            <div className="flex flex-wrap items-baseline justify-between gap-x-3">
              <h3 className="font-semibold min-w-0 break-words">{sold.name}</h3>
              <p className="whitespace-nowrap">
                {sold.full_price !== sold.price && <s className="text-gray-500 text-sm mr-2">{formatGold(sold.full_price)}</s>}
                <span className="text-wow-gold font-bold">{sold.kind === 'item' && '+ '}{formatGold(sold.price)}</span>
              </p>
            </div>
            {sold.description && <p className="text-sm text-gray-400 mt-1 whitespace-pre-line break-words">{sold.description}</p>}
            <p className="text-xs text-gray-400 mt-1">
              {sold.left > 0 ? `${sold.left} left` : 'Sold out'}
              {/* Before they pay, a customer reads who else can want the same */}
              {Object.keys(sold.armors ?? {}).length > 0 && ` · Bought by ${Object.entries(sold.armors!).map(([armor, count]) => `${count} ${armor}`).join(', ')}`}
            </p>
          </li>
        ))}
      </ul>
    </section>
  )
}

const isNotThere = (error: unknown) => (error as { response?: { status?: number } } | null)?.response?.status === 404

/** The seat of whoever reads the run, or the button that buys one. */
function MySeat({ run }: { run: RaidRun }) {
  const { isAuthenticated, isUnread } = useAuth()
  const form = useInPlace()
  const number = String(run.number)
  const query = useQuery({ queryKey: QUERY_KEYS.raidSeat(number), queryFn: () => seatsApi.get(number), enabled: isAuthenticated })
  const { data } = query
  const mine = data?.data.seat, sales = salesOf(run)
  const wide = 'w-full btn-primary py-4 text-lg min-h-[44px]'

  if (mine) {
    return (
      <section aria-label="Your seat" className="card p-6">
        <h2 className="font-bold text-lg">{mine.status === 'pending' ? 'You ordered a seat' : 'You have a seat'}</h2>
        <p className="text-gray-400 mt-1">{mine.seat}{mine.item && ` with ${mine.item}`}{mine.status === 'pending' && '. It is yours when its payment is confirmed'}</p>
        <Link to={`/lookup?order=${mine.order_number}`} className="btn-primary mt-4 inline-flex items-center min-h-[44px]">See your seat</Link>
      </section>
    )
  }
  if (sales !== 'open') return <button type="button" disabled className={`${wide} opacity-60 cursor-not-allowed`}>{runSales(sales)}</button>
  if (!isAuthenticated && !isUnread) return <button type="button" className={wide} onClick={() => loginAndGoTo(ROUTES.raidRun(run.number))}>Sign in to buy a seat</button>
  if (query.isLoadingError) return <FailedQuery query={query} what="the seats that you can buy" />
  return (
    <div ref={form.place} className="scroll-mt-20 scroll-mb-4">
      {form.isOpen ? <BuySeat run={run} ref={form.form} onCancel={form.close} /> : (
        <>
          <button
            ref={form.button} type="button" disabled={!data || !!data.data.cannot_buy} className={`${wide} disabled:opacity-60 disabled:cursor-not-allowed`}
            onClick={form.open}
          >
            {runSales(sales)}
          </button>
          {data?.data.cannot_buy && <p className="text-sm text-gray-400 mt-2">{data.data.cannot_buy}</p>}
        </>
      )}
    </div>
  )
}

/** One run, for anybody. It is read again every 30 seconds. */
function RaidRunPage() {
  const number = runNumber(useParams<{ number: string }>().number)
  const isNumber = /^[1-9]\d{0,8}$/.test(number)
  const query = useQuery({
    queryKey: QUERY_KEYS.raidRun(number),
    queryFn: () => raidsApi.get(number),
    refetchInterval: 30_000,
    enabled: isNumber,
    retry: (failures, error) => failures < 2 && !isNotThere(error),
  })
  const run = query.data?.data

  if (!isNumber || isNotThere(query.error)) {
    return (
      <div className="py-12 container mx-auto px-4 text-center">
        <SEO title="Run Not Found" description="This raid run does not exist." keywords="WoW raid runs" noIndex />
        <h1 className="text-xl font-bold mb-2">Run Not Found</h1>
        <p className="text-gray-400 mb-4">There is no run with this number.</p>
        <Link to={ROUTES.raids} className="btn-primary inline-block">See the Runs</Link>
      </div>
    )
  }
  if (!run) {
    return (
      <div className="py-12 container mx-auto px-4">
        {query.isLoadingError ? <FailedQuery query={query} what="this run" /> : (
          <div className="text-center flex flex-col items-center gap-4">
            <InfinityLoader size="lg" color="gold" />
            <p className="text-gray-400">Loading run...</p>
          </div>
        )}
      </div>
    )
  }

  const isScheduled = run.status === 'scheduled'
  const canCancel = utcDate(run.cancel_until) > new Date()

  return (
    <div className="py-8 sm:py-12">
      <SEO
        title={`${run.name}: ${run.service.name}`}
        description={`A raid run of ${run.service.name} in ${REGION_LABELS[run.region]}, by the seat and paid with in-game gold.`}
        keywords="WoW raid runs, raid boost, WoW gold raid"
        noIndex={!isScheduled}
      />
      <div className="container mx-auto px-4 max-w-5xl">
        <nav className="mb-4" aria-label="Breadcrumb">
          <Link to={ROUTES.raids} className="text-gray-400 hover:text-wow-gold transition-colors min-h-[44px] inline-flex items-center">← All Runs</Link>
        </nav>
        <header className="mb-6">
          <p className="text-gray-400 flex items-center gap-2">{run.name}{!isScheduled && <StatusBadge kind="run" status={run.status} />}</p>
          <h1 className="text-2xl sm:text-4xl font-bold break-words">{run.service.name}</h1>
          <p className="text-gray-400 mt-2 whitespace-pre-line break-words">{run.service.description}</p>
        </header>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
          <div className="space-y-6">
            <section aria-label="The run" className="card p-6">
              <dl>
                <Fact name="Starts">{formatMoment(run.start_at)}</Fact>
                {run.service.estimated_minutes != null && <Fact name="Lasts about">{formatDuration(run.service.estimated_minutes)}</Fact>}
                <Fact name="Region">{REGION_LABELS[run.region]}</Fact>
                {onlyFaction(run) ? <Fact name="Faction">{onlyFaction(run)}</Fact>
                  : isScheduled && run.leader_faction && <Fact name="Faction of the leader">{nameOfKey(run.leader_faction)}</Fact>}
                {isScheduled && <Fact name="Seats">{run.seats_left > 0 ? `${run.seats_left} of ${run.seats} left` : 'Full'}</Fact>}
                <Fact name="Boosters">{run.boosters}</Fact>
                {isScheduled && run.armor && <Fact name="Loot">{runLoot(run.armor)}</Fact>}
                {isScheduled && (
                  <Fact name="Cancel for your gold">
                    {canCancel ? `Until ${formatMoment(run.cancel_until)}` : 'A seat can no longer be cancelled for gold'}
                  </Fact>
                )}
              </dl>
            </section>
            {isScheduled && <MySeat run={run} />}
          </div>
          {isScheduled && (
            <div className="space-y-6">
              {run.sale && (
                <p className="card p-4 text-sm">
                  <strong className="text-red-400">{run.sale.name}</strong>: the seats are on sale until {formatMoment(run.sale.ends_at)}.
                </p>
              )}
              <Sold title="Seats" note="If your loyalty tier has a discount, it comes off when you order." sells={run.sells.filter((sold) => sold.kind === 'seat')} />
              <Sold title="On Top of a Seat" note="An item is for one customer of the run." sells={run.sells.filter((sold) => sold.kind === 'item')} />
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

export default RaidRunPage
