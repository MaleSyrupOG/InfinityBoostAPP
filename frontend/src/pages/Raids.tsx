import { Link, useSearchParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { raidsApi, API_URL, type RaidRun } from '../services/api'
import { QUERY_KEYS } from '../constants/queryKeys'
import { ROUTES } from '../constants/routes'
import { SEO } from '../components/SEO'
import InfinityLoader from '../components/InfinityLoader'
import BackLink from '../components/ui/BackLink'
import { FailedQuery } from '../components/ui/QueryError'
import { REGIONS, REGION_LABELS } from '../types/region'
import { formatGold, formatMoment } from '../utils/format'
import { onlyFaction, runSales } from '../utils/status'
import { nameOfKey } from '../utils/wow-constants'

function RunCard({ run }: { run: RaidRun }) {
  const seats = run.sells.filter((sold) => sold.kind === 'seat').map((sold) => sold.price)
  return (
    <article aria-label={run.name} className="card p-0 overflow-hidden flex flex-col">
      {run.service.image_url && (
        <img src={`${API_URL}${run.service.image_url}`} alt="" className="w-full h-32 object-cover" loading="lazy" />
      )}
      <div className="p-4 sm:p-6 flex flex-col flex-1 gap-3">
        <div>
          <p className="text-xs text-gray-400">{run.name} · {REGION_LABELS[run.region]}</p>
          <h2 className="text-lg font-bold break-words">
            <Link to={ROUTES.raidRun(run.number)} className="hover:text-wow-gold transition-colors">{run.service.name}</Link>
          </h2>
        </div>
        <p className="font-semibold text-midnight-silver">{formatMoment(run.start_at)}</p>
        <p className="text-sm text-gray-400">
          {run.sales === 'closed' && `${runSales(run.sales)} · `}
          {run.seats_left > 0 ? `${run.seats_left} of ${run.seats} seats left` : 'Full'}
          {run.armor && ` · ${nameOfKey(run.armor)}`}
          {onlyFaction(run) && ` · ${onlyFaction(run)}`}
        </p>
        <div className="flex items-end justify-between gap-3 mt-auto">
          <p>
            <span className="block text-xs text-gray-400">from</span>
            <span className="text-wow-gold text-xl font-black">{formatGold(Math.min(...seats))}</span>
          </p>
          <Link to={ROUTES.raidRun(run.number)} aria-label={`See ${run.name}`} className="btn-primary px-4 min-h-[44px] inline-flex items-center">
            See Run
          </Link>
        </div>
      </div>
    </article>
  )
}

/** The runs that come. `?raid=` shows the ones of one raid, which is where the catalogue leads. */
function Raids() {
  const [searchParams, setSearchParams] = useSearchParams()
  const raidId = searchParams.get('raid') ?? undefined
  const region = searchParams.get('region')
  const query = useQuery({
    queryKey: QUERY_KEYS.raidRuns(raidId),
    queryFn: () => raidsApi.list(raidId),
    refetchInterval: 30_000,
  })
  const all = query.data?.data ?? []
  const regions = REGIONS.filter((one) => all.some((run) => run.region === one))
  const runs = region ? all.filter((run) => run.region === region) : all

  const choose = (next: string | null) => setSearchParams((before) => {
    const params = new URLSearchParams(before)
    if (next) params.set('region', next)
    else params.delete('region')
    return params
  })

  return (
    <>
      <SEO
        title="WoW Raid Runs | Dates and Seats"
        description="The World of Warcraft raid runs that come: their dates, the seats that are left and what each one costs, all paid with in-game gold."
        keywords="WoW raid runs, raid boost, VIP raid, shared loot raid, heroic raid"
      />
      <div className="py-8 sm:py-12">
        <div className="container mx-auto px-4">
          <nav className="mb-4" aria-label="Breadcrumb"><BackLink to={ROUTES.raidsForSale}>Services</BackLink></nav>
          <div className="text-center mb-8">
            <h1 className="text-3xl sm:text-4xl font-bold mb-3">Raid Runs</h1>
            <p className="text-gray-400 max-w-2xl mx-auto text-balance">
              Buy a seat in a scheduled run and play with other customers. Times are in your time zone.
            </p>
          </div>

          {(regions.length > 1 || region) && (
            <div role="group" aria-label="Region" className="flex flex-wrap justify-center gap-1 mb-6">
              {[null, ...REGIONS].map((one) => (
                <button
                  key={one ?? 'all'}
                  type="button"
                  aria-pressed={region === one}
                  onClick={() => choose(one)}
                  className={`px-3 min-h-[44px] rounded-lg text-sm font-medium transition-colors ${
                    region === one ? 'bg-wow-gold text-black' : 'bg-wow-card text-gray-300 hover:bg-wow-accent'
                  }`}
                >
                  {one ? REGION_LABELS[one] : 'All'}
                </button>
              ))}
            </div>
          )}

          {query.isLoading ? (
            <div className="text-center py-12 flex flex-col items-center gap-4">
              <InfinityLoader size="lg" color="gold" />
              <p className="text-gray-400">Loading runs...</p>
            </div>
          ) : query.isLoadingError ? (
            <FailedQuery query={query} what="the raid runs" />
          ) : runs.length === 0 ? (
            <div className="text-center py-12">
              <h2 className="text-xl font-bold mb-2">No Runs Scheduled</h2>
              <p className="text-gray-400 mb-6">
                {raidId || region ? 'No runs match this right now.' : 'Check back soon: new runs appear here.'}
              </p>
              <Link to={ROUTES.services} className="btn-primary">Browse Services</Link>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-6">
              {runs.map((run) => <RunCard key={run.number} run={run} />)}
            </div>
          )}

          {(raidId || region) && (
            <p className="text-center mt-8">
              <Link to={ROUTES.raids} className="text-wow-gold hover:underline min-h-[44px] inline-flex items-center">See every run</Link>
            </p>
          )}
        </div>
      </div>
    </>
  )
}

export default Raids
