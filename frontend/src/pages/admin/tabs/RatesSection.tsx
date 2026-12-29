import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { SlidePanel } from '../../../components/admin/shared'
import QueryError from '../../../components/ui/QueryError'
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

/** One kind of rates or rewards: its rows, and the form that changes one of them. */
export default function RatesSection<T extends Setting, D extends object>(props: RatesSectionProps<T, D>) {
  const { title, about, what, queryKey, load, summary } = props
  const [open, setOpen] = useState<T | null>(null)
  const { data, isLoading, isLoadingError, error, refetch, isFetching } = useQuery({ queryKey, queryFn: load })
  const heading = useId()

  return (
    <section aria-labelledby={heading} className="card p-4 sm:p-6">
      <h3 id={heading} className="text-lg font-bold text-white">{title}</h3>
      <p className="text-sm text-gray-400 mt-1 mb-4">{about}</p>

      {isLoading ? (
        <div className="space-y-3" aria-hidden="true">
          {[...Array(5)].map((_, i) => <div key={i} className="h-14 bg-wow-accent/40 rounded animate-pulse" />)}
        </div>
      ) : isLoadingError ? (
        <QueryError error={error} onRetry={() => refetch()} what={what} retrying={isFetching} />
      ) : (
        <ul className="divide-y divide-gray-800">
          {data?.data.map((row) => {
            const { name, color, rule, value, meaning, off } = summary(row)
            return (
              <li key={row.id} className="flex items-center gap-4 py-3">
                <div className="flex-1 min-w-0 md:grid md:grid-cols-[minmax(0,1fr)_7rem_minmax(0,1fr)] md:items-center md:gap-4">
                  <div>
                    <div className="font-semibold" style={{ color: color ?? '#fff' }}>
                      {name}
                      {off && <span className="ml-2 text-xs font-normal rounded bg-gray-700 text-gray-300 px-2 py-0.5">Off</span>}
                    </div>
                    <div className="text-sm text-gray-400">{rule}</div>
                  </div>
                  <div className="text-lg font-bold text-wow-gold">{value}</div>
                  {meaning && <div className="text-sm text-gray-400 break-words">{meaning}</div>}
                </div>
                <button
                  type="button"
                  onClick={() => setOpen(row)}
                  aria-label={`Edit ${name}`}
                  className="shrink-0 text-sm text-wow-gold hover:underline px-3 py-2"
                >
                  Edit
                </button>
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
              {loading.isPending ? 'Loading…' : 'Load what is saved'}
            </button>
          )}
        </div>
      )}

      <button
        type="submit"
        disabled={saving.isPending || changedByOther || !!reason || unchanged}
        className="btn-primary w-full disabled:opacity-50"
      >
        {saving.isPending ? 'Saving…' : 'Save'}
      </button>
    </form>
  )
}

interface FieldProps {
  label: string
  hint?: string
  /** The hint asks for something. */
  warn?: boolean
  /** The attributes that tie the control to its label and its hint. */
  children: (control: { id: string; 'aria-describedby'?: string }) => ReactNode
}

export function Field({ label, hint, warn = false, children }: FieldProps) {
  const id = useId()
  return (
    <div>
      <label htmlFor={id} className="block text-sm text-gray-400 mb-1">{label}</label>
      {children({ id, 'aria-describedby': hint ? `${id}-hint` : undefined })}
      {hint && <p id={`${id}-hint`} className={`text-xs mt-1 ${warn ? 'text-yellow-400' : 'text-gray-500'}`}>{hint}</p>}
    </div>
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
      <p id={id} className="text-xs text-gray-500 mt-1">{hint}</p>
    </div>
  )
}
