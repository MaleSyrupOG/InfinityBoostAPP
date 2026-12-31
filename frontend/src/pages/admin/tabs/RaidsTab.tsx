import PageTitle from '../../../components/PageTitle'
import { useState } from 'react'
import { Link } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { raidsApi, type AdminRun } from '../../../services/api'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import { ROUTES } from '../../../constants/routes'
import { ConfirmAction, SlidePanel, useToast } from '../../../components/admin/shared'
import { FailedQuery } from '../../../components/ui/QueryError'
import StatusBadge from '../../../components/ui/StatusBadge'
import { REGION_LABELS } from '../../../types/region'
import { formatGold, formatMoment, utcDate } from '../../../utils/format'
import { rolesText } from '../../../utils/team'
import { onlyFaction } from '../../../utils/status'
import { nameOfKey } from '../../../utils/wow-constants'
import { apiReason } from '../../../utils/apiError'
import { fieldTime, readFieldTime } from './fieldTime'
import RunForm from './RunForm'

type Open = { run?: AdminRun; isCopy?: boolean }

const SHORT_DELAY = 3 * 3_600_000

/** An admin with a seat in the run that is late to be cancelled only delays it a little: with another date it could be cancelled again. The API
 *  counts several delays together. */
const canMoveTo = (run: AdminRun, date: string): boolean => {
  if (!run.cannot_cancel) return true
  const later = Date.parse(date) - utcDate(run.start_at).getTime()  // the field is on their clock
  return later >= 0 && later <= SHORT_DELAY
}

function RunCard({ run, onOpen, onMove, onCancel }: {
  run: AdminRun; onOpen: (open: Open) => void; onMove: () => void; onCancel: () => void
}) {
  const isScheduled = run.status === 'scheduled'
  const action = 'text-sm min-h-[44px] hover:underline'
  return (
    <article aria-label={run.name} className="card p-4 space-y-3 min-w-0">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm text-gray-400">
            <Link to={ROUTES.raidRun(run.number)} className="hover:text-wow-gold">{run.name}</Link> · {REGION_LABELS[run.region]}
          </p>
          <h3 className="font-bold break-words">{run.service.name}</h3>
        </div>
        <StatusBadge kind="run" status={run.status} />
      </div>
      <p className="font-semibold">{formatMoment(run.start_at)}</p>
      {isScheduled && utcDate(run.start_at) <= new Date() && <p className="text-sm text-yellow-400">Its time has come. Start it on its page{run.cannot_cancel ? '.' : ', move it or cancel it.'}</p>}
      <dl className="text-sm grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        <dt className="text-gray-400">Seats</dt><dd>{run.seats_taken} of {run.seats}</dd>
        <dt className="text-gray-400">Boosters</dt><dd>{run.spots_taken} of {run.boosters}{run.roles && ` · ${rolesText(run.roles)}`}</dd>
        {run.armor && <><dt className="text-gray-400">Armor</dt><dd>{nameOfKey(run.armor)}</dd></>}
        {onlyFaction(run) && <><dt className="text-gray-400">Faction</dt><dd>{onlyFaction(run)}</dd></>}
        <dt className="text-gray-400">Leader</dt>
        <dd className="break-words min-w-0">
          {run.leader ? `${run.leader.name} · ${nameOfKey(run.leader.spec)} ${nameOfKey(run.leader.character_class)}` : <span className="text-yellow-400">Nobody yet</span>}
          {run.leader?.problem && <span className="block text-red-400">{run.leader.problem}</span>}
        </dd>
        <dt className="text-gray-400">Sells</dt>
        <dd className="min-w-0">
          <ul>
            {run.sells.map((line) => (
              <li key={line.id} className="break-words">
                {line.kind === 'item' && '+ '}{line.name}: {formatGold(line.price)}
                {line.kind === 'seat' && line.max_sold && <span className="text-gray-400"> · {line.max_sold} at most</span>}
              </li>
            ))}
          </ul>
        </dd>
      </dl>
      <div className="flex flex-wrap gap-x-5 border-t border-gray-700 pt-1">
        <Link to={ROUTES.adminRaidRun(run.number)} aria-label={`Boosters and seats of ${run.name}`} className={`${action} text-wow-gold inline-flex items-center`}>Boosters and seats</Link>
        {isScheduled && <button type="button" aria-label={`Edit ${run.name}`} className={`${action} text-wow-gold`} onClick={() => onOpen({ run })}>Edit</button>}
        <button type="button" aria-label={`Copy ${run.name}`} className={`${action} text-wow-gold`} onClick={() => onOpen({ run, isCopy: true })}>Copy run</button>
        {isScheduled && <button type="button" aria-label={`Move ${run.name}`} className={`${action} text-wow-gold`} onClick={onMove}>Move run</button>}
        {isScheduled && !run.cannot_cancel && <button type="button" aria-label={`Cancel ${run.name}`} className={`${action} text-red-400`} onClick={onCancel}>Cancel run</button>}
      </div>
      {run.cannot_cancel && <p className="text-sm text-gray-400">{run.cannot_cancel}</p>}
    </article>
  )
}

/** The form, with what it offers read each time that it opens: a price list or a booster can have changed. */
function OpenForm({ open, onSaved, onCancel }: { open: Open; onSaved: (run: AdminRun, isNew: boolean) => void; onCancel: () => void }) {
  const query = useQuery({ queryKey: QUERY_KEYS.raidRunForm, queryFn: () => raidsApi.form(), gcTime: 0, staleTime: 0 })
  if (query.isLoadingError) return <FailedQuery query={query} what="the raids" />
  if (!query.data) return <p className="text-gray-400">Loading...</p>
  return <RunForm offers={query.data.data} run={open.run} isCopy={open.isCopy} onSaved={onSaved} onCancel={onCancel} />
}

/** The runs of the raids: schedule one, copy it, change it, give it another date or cancel it. */
export default function RaidsTab() {
  const { isAuthenticated } = useAuth()
  const { addToast } = useToast()
  const queryClient = useQueryClient()
  const [ended, setEnded] = useState(false)
  const [open, setOpen] = useState<Open | null>(null)
  const [target, setTarget] = useState<{ run: AdminRun; what: 'move' | 'cancel' } | null>(null)
  const [date, setDate] = useState('')

  const runsQuery = useQuery({ queryKey: QUERY_KEYS.adminRaidRuns(ended), queryFn: () => raidsApi.adminList(ended), enabled: isAuthenticated })
  const runs = runsQuery.data?.data.runs ?? []

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: QUERY_KEYS.adminRaidRuns() })
    queryClient.invalidateQueries({ queryKey: QUERY_KEYS.raidRuns() })
    queryClient.invalidateQueries({ queryKey: ['raid-run'] })
  }
  const change = useMutation({
    mutationFn: ({ run, what }: { run: AdminRun; what: 'move' | 'cancel' }) =>
      what === 'cancel' ? raidsApi.cancel(run) : raidsApi.move(run, readFieldTime(date, run.start_at)),
    onSuccess: ({ data }, { what }) => {
      setTarget(null)
      refresh()
      addToast({ type: 'success', title: what === 'cancel' ? `${data.name} is cancelled` : `${data.name} was moved`, message: what === 'move' ? formatMoment(data.start_at) : undefined })
    },
    onError: (error: unknown) => {
      setTarget(null)
      refresh() // another admin can have changed it meanwhile
      addToast({ type: 'error', title: 'Nothing was changed', message: apiReason(error, 'Try again.') })
    },
  })
  const title = !open?.run ? 'Schedule a Run' : open.isCopy ? `Copy ${open.run.name}` : `Edit ${open.run.name}`

  return (
    <div className="space-y-4">
      <div className="card p-4 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <PageTitle />
          <p className="text-sm text-gray-400 mt-1">
            A run has a date, a leader and seats that customers buy. Its page starts it, says how it went and closes it. The raids and their price
            lists are in Services, and the payments of the seats in each run.
          </p>
        </div>
        <button type="button" onClick={() => setOpen({})} className="btn-primary shrink-0">+ Schedule Run</button>
      </div>

      <div role="group" aria-label="Which runs" className="flex gap-1">
        {[false, true].map((one) => (
          <button
            key={String(one)} type="button" aria-pressed={ended === one} onClick={() => setEnded(one)}
            className={`px-4 min-h-[44px] rounded-lg text-sm font-medium ${ended === one ? 'bg-wow-gold text-black' : 'bg-gray-700 text-gray-300 hover:bg-gray-600'}`}
          >
            {one ? 'Ended' : 'Upcoming'}
          </button>
        ))}
      </div>

      {runsQuery.isLoading ? (
        <div className="grid gap-4 lg:grid-cols-2" aria-hidden="true">
          {[...Array(4)].map((_, i) => <div key={i} className="h-56 bg-wow-accent/40 rounded animate-pulse" />)}
        </div>
      ) : runsQuery.isLoadingError ? (
        <FailedQuery query={runsQuery} what="the raid runs" />
      ) : runs.length === 0 ? (
        <p className="card p-6 text-center text-gray-400">{ended ? 'No run has ended yet.' : 'No run is scheduled.'}</p>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2 xl:grid-cols-3">
          {runs.map((run) => (
            <RunCard
              key={run.number} run={run} onOpen={setOpen} onCancel={() => setTarget({ run, what: 'cancel' })}
              onMove={() => { setDate(fieldTime(run.start_at)); setTarget({ run, what: 'move' }) }}
            />
          ))}
        </div>
      )}
      {ended && runs.length === 100 && <p className="text-sm text-gray-400 text-center">These are the last 100.</p>}

      <SlidePanel isOpen={open !== null} onClose={() => setOpen(null)} title={title} width="xl">
        {open && (
          <OpenForm
            open={open} onCancel={() => setOpen(null)}
            onSaved={(run, isNew) => {
              setOpen(null)
              setEnded(false)
              refresh()
              addToast({ type: 'success', title: isNew ? `${run.name} is scheduled` : `${run.name} was saved`, message: formatMoment(run.start_at) })
            }}
          />
        )}
      </SlidePanel>

      <ConfirmAction
        isOpen={target !== null}
        onConfirm={() => target && change.mutate(target)}
        onCancel={() => setTarget(null)}
        title={target?.what === 'cancel' ? `Cancel ${target.run.name}` : `Move ${target?.run.name}`}
        message={target?.what === 'cancel'
          ? `Cancel the run of ${target.run.service.name}, ${formatMoment(target.run.start_at)}? It is final. Everybody in it hears it, and its page and its message in Discord will say it.${target.run.seats_taken ? ` ${target.run.seats_taken === 1 ? 'The customer gets' : `The ${target.run.seats_taken} customers get`} everything back: the balance at once, and the gold when an admin returns it.` : ''}`
          : target?.run.cannot_cancel ? 'You have a seat in it, so you can only delay it, 3 hours at most: with another date it could be cancelled again. Everybody in it hears it.'
          : `The limit to cancel and the close of the sales keep their distance from the new date. Everybody in it hears it.${target?.run.seats_taken ? ' Its customers get 48 hours at least to cancel for their gold, until the sales close. A delay of up to 3 hours does not give them that again.' : ''}`}
        confirmLabel={target?.what === 'cancel' ? 'Cancel run' : 'Move run'}
        cancelLabel={target?.what === 'cancel' ? 'Keep it' : 'Cancel'}
        variant={target?.what === 'cancel' ? 'danger' : 'warning'}
        isReady={!target || target.what === 'cancel' || !!date && date !== fieldTime(target.run.start_at) && canMoveTo(target.run, date)}
        isPending={change.isPending}
      >
        {target?.what === 'move' && (
          <div className="mt-4">
            <label htmlFor="move-run-date" className="block text-sm mb-1">New date, on your clock ({Intl.DateTimeFormat().resolvedOptions().timeZone})</label>
            <input id="move-run-date" type="datetime-local" className="input" value={date} onChange={(e) => setDate(e.target.value)} />
          </div>
        )}
      </ConfirmAction>
    </div>
  )
}
