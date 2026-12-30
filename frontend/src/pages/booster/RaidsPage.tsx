import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { crewApi, type RunForBooster } from '../../services/api'
import { QUERY_KEYS } from '../../constants/queryKeys'
import { ROUTES } from '../../constants/routes'
import { SEO } from '../../components/SEO'
import { FailedQuery } from '../../components/ui/QueryError'
import StatusBadge from '../../components/ui/StatusBadge'
import { about, paysThem, theirPay } from '../../components/raids/RunFacts'
import { REGION_LABELS } from '../../types/region'
import { formatDuration, formatMoment } from '../../utils/format'
import { rolesMissing } from '../../utils/team'
import { onlyFaction } from '../../utils/status'
import { nameOfKey } from '../../utils/wow-constants'

const MINE: Record<string, { says: string; className: string }> = {
  applied: { says: 'You wait for an answer', className: 'text-yellow-400' },
  accepted: { says: 'You have a spot', className: 'text-green-400' },
  declined: { says: 'Not chosen', className: 'text-gray-400' },
  withdrawn: { says: 'You withdrew', className: 'text-gray-400' },
  absent: { says: 'You did not come', className: 'text-red-400' },
  left: { says: 'You left it', className: 'text-red-400' },
  finished: { says: 'You finished it', className: 'text-green-400' },
}
/** Who still waited when its report was sent: nobody gets in any more. */
const NOT_NEEDED = { says: 'You were not in it', className: 'text-gray-400' }

function RunCard({ of }: { of: RunForBooster }) {
  const { run, me, is_leader, waiting } = of
  const mine = is_leader ? { says: `You lead it${waiting ? ` · ${waiting} waiting` : ''}`, className: 'text-wow-gold' }
    : (me && (me.status === 'applied' && run.status === 'reported' ? NOT_NEEDED : MINE[me.status])) ?? { says: 'Not signed up', className: 'text-gray-400' }
  const missing = rolesMissing(of.roles)
  return (
    <article aria-label={run.name} className="card p-4 sm:p-6 flex flex-col gap-3 min-w-0">
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs text-gray-400">
          {run.name} · {REGION_LABELS[run.region]}{run.armor && ` · ${nameOfKey(run.armor)}`}{onlyFaction(run) && ` · ${onlyFaction(run)}`} {run.status !== 'scheduled' && <StatusBadge kind="run" status={run.status} />}
        </p>
        <p className={`text-xs font-medium text-right ${mine.className}`}>{mine.says}</p>
      </div>
      <h2 className="text-lg font-bold break-words">
        <Link to={ROUTES.boosterRaidRun(run.number)} className="hover:text-wow-gold transition-colors">{run.service.name}</Link>
      </h2>
      <p className="font-semibold text-midnight-silver">
        {formatMoment(run.start_at)}{run.service.estimated_minutes != null && <span className="text-gray-400 font-normal"> · {formatDuration(run.service.estimated_minutes)}</span>}
      </p>
      <p className="text-sm text-gray-400">
        {of.spots_taken} of {run.boosters} boosters
        {missing && <span className="block text-yellow-400">Needs {missing}</span>}
      </p>
      <div className="flex items-end justify-between gap-3 mt-auto">
        {paysThem(of) ? (
          <p>
            <span className="block text-xs text-gray-400">{run.status === 'scheduled' ? 'your payout, at least' : 'your payout, about'}</span>
            <span className="text-wow-gold text-xl font-black">{theirPay(of) > 0 ? about(theirPay(of)) : 'Nothing yet'}</span>
          </p>
        ) : <p className="text-sm text-gray-400">You are not paid for it</p>}
        <Link to={ROUTES.boosterRaidRun(run.number)} aria-label={`See ${run.name}`} className="btn-primary px-4 min-h-[44px] inline-flex items-center shrink-0">See Run</Link>
      </div>
    </article>
  )
}

/** The raid runs that come, for who boosts in them. */
export default function BoosterRaidsPage() {
  const query = useQuery({ queryKey: QUERY_KEYS.boosterRaids, queryFn: () => crewApi.list(), refetchInterval: 30_000 })
  const runs = query.data?.data ?? []
  return (
    <div className="space-y-4 sm:space-y-6">
      <SEO title="Raid Runs" description="The raid runs that need boosters." keywords="" noIndex />
      <div>
        <h1 className="text-2xl font-bold">Raid Runs</h1>
        <p className="text-sm text-gray-400 mt-1">Sign up with what you play, and the leader of each run chooses who goes. The times are on your clock.</p>
      </div>
      {query.isLoading ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-hidden="true">
          {[...Array(3)].map((_, i) => <div key={i} className="h-56 bg-wow-accent/40 rounded animate-pulse" />)}
        </div>
      ) : query.isLoadingError ? <FailedQuery query={query} what="the raid runs" />
        : runs.length === 0 ? <p className="card p-6 text-center text-gray-400">No run is scheduled now. The next ones are shown here and in Discord.</p>
          : <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{runs.map((one) => <RunCard key={one.run.number} of={one} />)}</div>}
    </div>
  )
}
