import PageTitle from '../../../components/PageTitle'
import { useId, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, type GoldReceiver } from '../../../services/api'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import { ConfirmAction, useToast } from '../../../components/admin/shared'
import QueryError from '../../../components/ui/QueryError'
import { apiReason } from '../../../utils/apiError'
import { counted, regionAndFaction } from '../../../utils/format'

const REGIONS = ['eu', 'us', 'kr', 'tw'] as const
const FACTIONS = ['alliance', 'horde'] as const
type Place = Pick<GoldReceiver, 'region' | 'faction'>
const isIn = (place: Place) => (one: Place) => one.region === place.region && one.faction === place.faction
const nameOf = (one: GoldReceiver) => `${one.character_name}-${one.character_realm}`

/** The ones of the platform come from the list of before, where nobody says whose they are. */
const isOfThePlatform = (one: GoldReceiver) => !one.advertiser

/** What happens to the new orders of a place if this character is not there any more. */
function afterWithout(one: GoldReceiver, all: GoldReceiver[]): string {
  const next = all.find((other) => isIn(one)(other) && other.is_active && other.id !== one.id && other.advertiser?.id === one.advertiser?.id)
  const place = regionAndFaction(one)
  if (one.advertiser) {
    const { name } = one.advertiser
    return !one.is_shown ? '' : next ? ` New orders that ${name} books for ${place} will be paid to ${nameOf(next)}.`
      : ` ${name} will not collect in ${place} any more: their orders there that nobody has paid will be paid to an admin.`
  }
  const news = !one.is_shown ? '' : next ? ` New orders of ${place} will be paid to ${nameOf(next)}.`
    : ` There will be none for ${place}: the customers of new orders will wait for an admin in their ticket.`
  return `${news} The orders that show it keep it.`
}

interface AddFormProps {
  /** Without one, the form asks for it. */
  place?: Place
  /** Whose the character can be. Without them, it is of the platform. */
  advertisers?: { id: string; name: string }[]
  onDone: () => void
}

function AddForm({ place, advertisers, onDone }: AddFormProps) {
  const [name, setName] = useState('')
  const [realm, setRealm] = useState('')
  const [refusal, setRefusal] = useState<string | null>(null)
  const [advertiser, setAdvertiser] = useState('')
  // Nothing is chosen for them: it would be EU Horde for whoever does not look
  const [where, setWhere] = useState<{ region: Place['region'] | ''; faction: Place['faction'] | '' }>(place ?? { region: '', faction: '' })
  const { changed } = useChanged()
  const id = useId()
  const add = useMutation({
    mutationFn: () => adminApi.addGoldReceiver({
      ...(where as Place), character_name: name.trim(), character_realm: realm.trim(), ...(advertisers ? { advertiser_id: advertiser } : {}),
    }),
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
      {advertisers && (
        <div>
          <label htmlFor={`${id}-advertiser`} className="block text-xs text-gray-400 mb-1">Advertiser</label>
          <select
            id={`${id}-advertiser`} className="input w-full" value={advertiser} onChange={(e) => setAdvertiser(e.target.value)} required autoFocus
          >
            <option value="">Choose one...</option>
            {advertisers.map((one) => <option key={one.id} value={one.id}>{one.name}</option>)}
          </select>
        </div>
      )}
      {!place && (
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor={`${id}-region`} className="block text-xs text-gray-400 mb-1">Region</label>
            <select
              id={`${id}-region`} className="input w-full" value={where.region} required
              onChange={(e) => setWhere({ ...where, region: e.target.value as Place['region'] })}
            >
              <option value="">Choose the region</option>
              {REGIONS.map((region) => <option key={region} value={region}>{region.toUpperCase()}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor={`${id}-faction`} className="block text-xs text-gray-400 mb-1">Faction</label>
            <select
              id={`${id}-faction`} className="input w-full" value={where.faction} required
              onChange={(e) => setWhere({ ...where, faction: e.target.value as Place['faction'] })}
            >
              <option value="">Choose the faction</option>
              <option value="horde">Horde</option>
              <option value="alliance">Alliance</option>
            </select>
          </div>
        </div>
      )}
      <div>
        <label htmlFor={`${id}-name`} className="block text-xs text-gray-400 mb-1">Character name</label>
        <input id={`${id}-name`} className="input w-full" value={name} onChange={(e) => setName(e.target.value)} maxLength={50} required autoFocus={!advertisers} />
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
  const { isAuthenticated } = useAuth()
  const [adding, setAdding] = useState<Place | 'advertiser' | null>(null)
  const [target, setTarget] = useState<{ one: GoldReceiver; what: 'off' | 'remove' } | null>(null)
  const { addToast, changed } = useChanged()
  const { data, isLoading, isLoadingError, error, refetch, isFetching } = useQuery({
    queryKey: QUERY_KEYS.goldReceivers,
    queryFn: () => adminApi.getGoldReceivers(),
    enabled: isAuthenticated,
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
  const advertisers = data?.data.advertisers
  const theirs = receivers.filter((one) => !isOfThePlatform(one))

  const oneOf = (one: GoldReceiver, says: string) => (
    <li key={one.id} className="flex flex-wrap items-center justify-between gap-2 bg-wow-accent/40 rounded px-3 py-2">
      <div className="min-w-0">
        <p className="text-white break-words">{nameOf(one)}</p>
        <p className={`text-xs ${one.is_shown ? 'text-green-400' : 'text-gray-500'}`}>{says}</p>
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
  )

  return (
    <div className="space-y-4">
      <div className="card p-4 sm:p-6">
        <PageTitle />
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
      ) : isLoadingError ? (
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
                      ? `${counted(none.waiting, 'unpaid order waits', 'unpaid orders wait')} for one.`
                      : 'Its customers wait for an admin in their ticket.'}
                  </p>
                )}
                <ul className="mt-2 space-y-2">
                  {receivers.filter((one) => isOfThePlatform(one) && isIn(place)(one)).map((one) => (
                    oneOf(one, one.is_shown ? 'Shown to customers' : one.is_active ? 'In reserve' : 'Off')
                  ))}
                </ul>
                {adding && adding !== 'advertiser' && isIn(place)(adding) ? (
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

      {advertisers && (
        <section aria-label="Advertisers Who Collect" className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold">Advertisers Who Collect</h2>
          <p className="text-sm text-gray-400 mt-1">
            An advertiser who is here can collect the gold of the orders that they book for that region and faction, with this character. They hand
            it over to an admin less their commission, and the order starts then. If you take them off, their unpaid orders are paid to an admin
            instead. To change a character, add the new one first.
          </p>
          {theirs.length === 0 && <p className="text-sm text-gray-500 mt-3">No advertiser collects gold.</p>}
          <ul className="mt-3 space-y-2">
            {theirs.map((one) => oneOf(one, `${one.advertiser!.name} · ${regionAndFaction(one)} · ${
              one.is_shown ? 'Shown to their customers' : one.is_active ? 'In reserve' : 'Off'}`))}
          </ul>
          {adding === 'advertiser' ? (
            <AddForm advertisers={advertisers} onDone={() => setAdding(null)} />
          ) : (
            <button
              type="button" onClick={() => setAdding('advertiser')} className="mt-3 text-sm text-gray-300 hover:text-white flex items-center gap-1.5"
            >
              <Plus size={14} aria-hidden="true" /> Let an advertiser collect
            </button>
          )}
        </section>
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
