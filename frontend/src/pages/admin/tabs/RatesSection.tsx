import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { SlidePanel } from '../../../components/admin/shared'
import BlockTitle from '../../../components/ui/BlockTitle'
import { FailedQuery } from '../../../components/ui/QueryError'
import StatusBadge from '../../../components/ui/StatusBadge'
import { useAuth } from '../../../context/AuthContext'
import { apiReason } from '../../../utils/apiError'

/** What every row of settings has. `updated_at` goes back with a change: the API refuses it if somebody else came first. */
export interface Setting {
  id: string
  updated_at: string
}

interface Summary {
  name: string
  color?: string
  rule: string
  value: string
  /** What it means, in gold or in words. */
  meaning?: string
  off?: boolean
}

interface RatesSectionProps<T extends Setting, D> {
  title: string
  about: string
  /** What `meaning` is about, over its column. */
  example?: string
  /** What a change does, and to whom. It is read before saving. */
  effect: string
  /** What failed to load, as QueryError says it. */
  what: string
  queryKey: readonly string[]
  load: () => Promise<{ data: T[] }>
  summary: (row: T) => Summary
  /** What the form shows of a row: numbers are texts while they are written. */
  draftOf: (row: T) => D
  /** Why this cannot be saved, when it does not take the API to know it. */
  problem: (draft: D, row: T) => string | null
  save: (row: T, draft: D) => Promise<unknown>
  children: (draft: D, change: (part: Partial<D>) => void, row: T) => ReactNode
}

/** Of a row, from a tablet on: what it is, what it is worth and what that means. */
const COLUMNS = 'md:grid md:grid-cols-[minmax(0,1fr)_7rem_minmax(0,1fr)] md:gap-4'

/** One kind of rates or rewards: its rows, and the form that changes one of them, for the owner. */
export default function RatesSection<T extends Setting, D extends object>(props: RatesSectionProps<T, D>) {
  const { title, about, example, what, queryKey, load, summary } = props
  const [open, setOpen] = useState<T | null>(null)
  const isOwner = useAuth().user?.is_owner === true
  const query = useQuery({ queryKey, queryFn: load })
  const heading = useId()

  return (
    <section aria-labelledby={heading} className="card p-4 sm:p-6">
      <BlockTitle id={heading}>{title}</BlockTitle>
      <p className="text-sm text-gray-400 mb-4">{about}</p>

      {/* Over the column of the examples, with the room of a row */}
      {example && !!query.data && (
        <div className="flex gap-4 text-xs text-gray-400">
          <div className={`flex-1 min-w-0 ${COLUMNS}`}><p className="md:col-start-3">{example}</p></div>
          {isOwner && <span aria-hidden="true" className="invisible text-sm px-3 max-md:hidden">Edit</span>}
        </div>
      )}
      {query.isLoading ? (
        <div className="space-y-3" aria-hidden="true">
          {[...Array(5)].map((_, i) => <div key={i} className="h-14 bg-wow-accent/40 rounded animate-pulse" />)}
        </div>
      ) : query.isLoadingError ? (
        <FailedQuery query={query} what={what} />
      ) : (
        <ul className="divide-y divide-gray-800">
          {query.data?.data.map((row) => {
            const { name, color, rule, value, meaning, off } = summary(row)
            return (
              <li key={row.id} className="flex items-center gap-4 py-3">
                <div className={`flex-1 min-w-0 md:items-center ${COLUMNS}`}>
                  <div>
                    <div className="font-semibold" style={{ color: color ?? '#fff' }}>
                      {name}
                      {off && <span className="ml-2"><StatusBadge kind="on_off" status="off" /></span>}
                    </div>
                    <div className="text-sm text-gray-400">{rule}</div>
                  </div>
                  <div className="text-lg font-bold text-wow-gold">{value}</div>
                  {meaning && <div className="text-sm text-gray-400 break-words">{meaning}</div>}
                </div>
                {isOwner && <button
                  type="button"
                  onClick={() => setOpen(row)}
                  aria-label={`Edit ${name}`}
                  className="shrink-0 text-sm text-wow-gold hover:underline px-3 py-2 max-md:min-h-[44px]"
                >
                  Edit
                </button>}
              </li>
            )
          })}
        </ul>
      )}

      <SlidePanel isOpen={open !== null} onClose={() => setOpen(null)} title={open ? `${title}: ${summary(open).name}` : title}>
        {open && <RatesForm {...props} opened={open} onClose={() => setOpen(null)} />}
      </SlidePanel>
    </section>
  )
}

function RatesForm<T extends Setting, D extends object>({
  opened, onClose, effect, queryKey, load, summary, draftOf, problem, save, children,
}: RatesSectionProps<T, D> & { opened: T; onClose: () => void }) {
  const queryClient = useQueryClient()
  // The row as it was read. The list behind can load again on its own, and that must not pass for having read it.
  const [read, setRead] = useState(opened)
  const [draft, setDraft] = useState(() => draftOf(opened))

  // Whoever closes the form while it is being saved is still told how it ended.
  const isOpen = useRef(true)
  useEffect(() => {
    isOpen.current = true
    return () => { isOpen.current = false }
  }, [])

  const saving = useMutation({
    mutationFn: () => save(read, draft),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey })
      queryClient.invalidateQueries({ queryKey: ['config'] })
      toast.success(`${summary(read).name} saved`)
    },
    onError: (error) => {
      if (!isOpen.current) toast.error(`${summary(read).name} was not saved: ${apiReason(error, 'please try again')}`)
    },
  })
  const changedByOther = (saving.error as { response?: { status?: number } } | null)?.response?.status === 409

  const loading = useMutation({
    mutationFn: () => queryClient.fetchQuery({ queryKey, queryFn: load, staleTime: 0 }),
    onSuccess: ({ data }) => {
      const saved = data.find((row) => row.id === read.id)
      if (!saved) return onClose()
      setRead(saved)
      setDraft(draftOf(saved))
      saving.reset()
    },
    onError: (error) => toast.error(apiReason(error, 'Failed to load what is saved')),
  })

  const reason = problem(draft, read)
  const unchanged = JSON.stringify(draft) === JSON.stringify(draftOf(read))

  return (
    <form
      className="space-y-4"
      noValidate
      onSubmit={(event) => {
        event.preventDefault()
        saving.mutate(undefined, { onSuccess: onClose }) // not run for a form that is gone: another one can be open now
      }}
    >
      <fieldset disabled={saving.isPending || loading.isPending} className="space-y-4 min-w-0 disabled:opacity-60">
        {children(draft, (part) => {
          setDraft((now) => ({ ...now, ...part }))
          if (!changedByOther) saving.reset() // the refusal was about what they are correcting
        }, read)}
      </fieldset>

      <p className="text-sm text-gray-300 bg-wow-accent/40 border border-gray-700/50 rounded-lg px-4 py-3">{effect}</p>

      {(reason || saving.isError) && (
        <div role="alert" className="text-sm text-red-400 border border-red-500/30 bg-red-500/5 rounded-lg px-4 py-3">
          {reason ?? apiReason(saving.error, 'Failed to save. Please try again.')}
          {!reason && changedByOther && (
            <button
              type="button"
              onClick={() => loading.mutate()}
              disabled={loading.isPending}
              className="block mt-2 text-wow-gold hover:underline disabled:opacity-60"
            >
              {loading.isPending ? 'Loading...' : 'Load what is saved'}
            </button>
          )}
        </div>
      )}

      <button
        type="submit"
        disabled={saving.isPending || changedByOther || !!reason || unchanged}
        className="btn-primary w-full"
      >
        {saving.isPending ? 'Saving...' : 'Save'}
      </button>
    </form>
  )
}

export function Check({ label, hint, checked, onChange }: { label: string; hint: string; checked: boolean; onChange: (on: boolean) => void }) {
  const id = useId()
  return (
    <div>
      <label className="flex items-center gap-2 text-sm text-gray-300">
        <input type="checkbox" checked={checked} aria-describedby={id} onChange={(event) => onChange(event.target.checked)} />
        {label}
      </label>
      <p id={id} className="text-xs text-gray-400 mt-1">{hint}</p>
    </div>
  )
}
