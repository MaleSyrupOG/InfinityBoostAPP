import { useId, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, type GoldReceiver } from '../../../services/api'
import { hasPermission } from '../../../services/api/auth'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import { ConfirmAction, useToast } from '../../../components/admin/shared'
import QueryError from '../../../components/ui/QueryError'
import { apiReason } from '../../../utils/apiError'
import { regionAndFaction } from '../../../utils/format'

const REGIONS = ['eu', 'us', 'kr', 'tw'] as const
const FACTIONS = ['alliance', 'horde'] as const
type Place = Pick<GoldReceiver, 'region' | 'faction'>
const isIn = (place: Place) => (one: Place) => one.region === place.region && one.faction === place.faction
const nameOf = (one: GoldReceiver) => `${one.character_name}-${one.character_realm}`

/** What happens to the new orders of a place if this character is not there any more. */
function afterWithout(one: GoldReceiver, all: GoldReceiver[]): string {
  const next = all.find((other) => isIn(one)(other) && other.is_active && other.id !== one.id)
  const place = regionAndFaction(one)
  const news = !one.is_shown ? '' : next ? ` New orders of ${place} will be paid to ${nameOf(next)}.`
    : ` There will be none for ${place}: the customers of new orders will wait for an admin in their ticket.`
  return `${news} The orders that show it keep it.`
}

function AddForm({ place, onDone }: { place: Place; onDone: () => void }) {
  const [name, setName] = useState('')
  const [realm, setRealm] = useState('')
  const [refusal, setRefusal] = useState<string | null>(null)
  const { changed } = useChanged()
  const id = useId()
  const add = useMutation({
    mutationFn: () => adminApi.addGoldReceiver({ ...place, character_name: name.trim(), character_realm: realm.trim() }),
    onSuccess: () => {
      changed('Character added')
      onDone()
    },
    onError: (error: unknown) => setRefusal(apiReason(error, 'The character could not be added. Try again.')),
  })

  return (
    <form
      className="mt-3 space-y-3"
      onSubmit={(event: FormEvent) => {
        event.preventDefault()
        setRefusal(null)
        add.mutate()
      }}
    >
      <div>
        <label htmlFor={`${id}-name`} className="block text-xs text-gray-400 mb-1">Character name</label>
        <input id={`${id}-name`} className="input w-full" value={name} onChange={(e) => setName(e.target.value)} maxLength={50} required autoFocus />
      </div>
      <div>
        <label htmlFor={`${id}-realm`} className="block text-xs text-gray-400 mb-1">Realm</label>
        <input id={`${id}-realm`} className="input w-full" value={realm} onChange={(e) => setRealm(e.target.value)} maxLength={50} required />
      </div>
      {refusal && <p role="alert" className="text-sm text-red-400">{refusal}</p>}
      <div className="flex gap-2">
        <button type="button" onClick={onDone} className="text-sm bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded font-medium transition-colors">
          Cancel
        </button>
        <button
          type="submit"
          disabled={add.isPending}
          className="text-sm bg-wow-gold text-black px-4 py-2 rounded font-medium hover:bg-wow-gold/80 transition-colors disabled:opacity-50"
        >
          {add.isPending ? 'Adding...' : 'Add character'}
        </button>
      </div>
    </form>
  )
}

/** The list is read again, with the orders that show something of it, and the admin knows that the others were told. */
function useChanged() {
  const queryClient = useQueryClient()
  const { addToast } = useToast()
  return {
    addToast,
    changed: (title: string) => {
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.goldReceivers })
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
      queryClient.invalidateQueries({ queryKey: ['order'] })
      addToast({ type: 'success', title, message: 'Every admin who manages payments has been told.' })
    },
  }
}

/** The characters that receive the gold of the customers, for each region and faction. */
export default function ReceiversTab() {
  const { user, isAuthenticated } = useAuth()
  const canManage = hasPermission(user, 'MANAGE_PAYMENTS')
  const [adding, setAdding] = useState<Place | null>(null)
  const [target, setTarget] = useState<{ one: GoldReceiver; what: 'off' | 'remove' } | null>(null)
  const { addToast, changed } = useChanged()
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: QUERY_KEYS.goldReceivers,
    queryFn: () => adminApi.getGoldReceivers(),
    enabled: isAuthenticated && canManage,
  })
  const change = useMutation({
    mutationFn: ({ one, what }: { one: GoldReceiver; what: 'on' | 'off' | 'remove' }) =>
      what === 'remove' ? adminApi.removeGoldReceiver(one.id) : adminApi.turnGoldReceiver(one.id, what === 'on'),
    onSuccess: (_data, { what }) => {
      setTarget(null)
      changed({ on: 'Character turned on', off: 'Character turned off', remove: 'Character removed' }[what])
    },
    onError: (failure: unknown) => {
      setTarget(null)
      refetch() // another admin can have changed it meanwhile
      addToast({ type: 'error', title: 'Nothing was changed', message: apiReason(failure, 'Try again.') })
    },
  })
  const receivers = data?.data.receivers ?? []
  const missing = data?.data.missing ?? []

  if (!canManage) {
    return (
      <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/5 p-6 text-center">
        <p className="text-red-400 mb-2">You don't have permission to manage the gold receivers.</p>
        <p className="text-sm text-gray-400">A superadmin can give you “Manage Payments” in Users.</p>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="card p-4 sm:p-6">
        <h2 className="text-lg sm:text-xl font-bold">Gold Receivers</h2>
        <p className="text-sm text-gray-400 mt-1">
          The characters that customers send their gold to. A new order shows the first one that is on for its region and faction,
          on its page and in its payment ticket, and keeps it: a change here is for the next orders. To correct a name, remove the
          character and add it again.
        </p>
      </div>

      {isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2" aria-hidden="true">
          {[...Array(4)].map((_, i) => <div key={i} className="h-32 bg-wow-accent/40 rounded animate-pulse" />)}
        </div>
      ) : isError ? (
        <QueryError error={error} onRetry={() => refetch()} what="the gold receivers" retrying={isFetching} />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {REGIONS.flatMap((region) => FACTIONS.map((faction) => ({ region, faction }))).map((place) => {
            const name = regionAndFaction(place)
            const none = missing.find(isIn(place))
            return (
              <section key={name} aria-label={name} className={`card p-4 ${none?.waiting ? 'border border-yellow-500/50' : ''}`}>
                <h3 className={`font-bold ${place.faction === 'alliance' ? 'text-blue-400' : 'text-red-400'}`}>{name}</h3>
                {none && (
                  <p className={`text-sm mt-1 ${none.waiting ? 'text-yellow-400' : 'text-gray-500'}`}>
                    No character. {none.waiting
                      ? `${none.waiting} unpaid order${none.waiting === 1 ? ' waits' : 's wait'} for one.`
                      : 'Its customers wait for an admin in their ticket.'}
                  </p>
                )}
                <ul className="mt-2 space-y-2">
                  {receivers.filter(isIn(place)).map((one) => (
                    <li key={one.id} className="flex flex-wrap items-center justify-between gap-2 bg-wow-accent/40 rounded px-3 py-2">
                      <div className="min-w-0">
                        <p className="text-white break-words">{nameOf(one)}</p>
                        <p className={`text-xs ${one.is_shown ? 'text-green-400' : 'text-gray-500'}`}>
                          {one.is_shown ? 'Shown to customers' : one.is_active ? 'In reserve' : 'Off'}
                        </p>
                      </div>
                      <div className="flex gap-3 text-sm">
                        <button
                          type="button"
                          aria-label={`Turn ${one.is_active ? 'off' : 'on'} ${nameOf(one)}`}
                          disabled={change.isPending}
                          onClick={() => one.is_active ? setTarget({ one, what: 'off' }) : change.mutate({ one, what: 'on' })}
                          className="text-wow-gold hover:underline disabled:opacity-50"
                        >
                          Turn {one.is_active ? 'off' : 'on'}
                        </button>
                        <button
                          type="button"
                          aria-label={`Remove ${nameOf(one)}`}
                          disabled={change.isPending}
                          onClick={() => setTarget({ one, what: 'remove' })}
                          className="text-red-400 hover:underline disabled:opacity-50"
                        >
                          Remove
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
                {adding && isIn(place)(adding) ? (
                  <AddForm place={place} onDone={() => setAdding(null)} />
                ) : (
                  <button
                    type="button"
                    aria-label={`Add a character for ${name}`}
                    onClick={() => setAdding(place)}
                    className="mt-3 text-sm text-gray-300 hover:text-white flex items-center gap-1.5"
                  >
                    <Plus size={14} aria-hidden="true" /> Add a character
                  </button>
                )}
              </section>
            )
          })}
        </div>
      )}

      <ConfirmAction
        isOpen={target !== null}
        onConfirm={() => target && change.mutate(target)}
        onCancel={() => setTarget(null)}
        title={target?.what === 'remove' ? 'Remove Character' : 'Turn Off Character'}
        message={target ? `${target.what === 'remove' ? 'Remove' : 'Turn off'} ${nameOf(target.one)}?${afterWithout(target.one, receivers)}` : ''}
        confirmLabel={target?.what === 'remove' ? 'Remove' : 'Turn off'}
        variant="warning"
        isPending={change.isPending}
      />
    </div>
  )
}
