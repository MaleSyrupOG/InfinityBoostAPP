import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, type GoldReceiver } from '../../../services/api'
import { QUERY_KEYS } from '../../../constants/queryKeys'
import { FACTIONS } from '../../../components/Choice'
import PageHead from '../../../components/admin/PageHead'
import { ConfirmAction, useToast } from '../../../components/admin/shared'
import BlockTitle from '../../../components/ui/BlockTitle'
import Field from '../../../components/ui/Field'
import { FailedQuery } from '../../../components/ui/QueryError'
import { REGIONS, REGION_LABELS } from '../../../types/region'
import { apiReason } from '../../../utils/apiError'
import { counted, regionAndFaction } from '../../../utils/format'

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
        <Field label="Advertiser" required>
          {(control) => (
            <select {...control} className="select" value={advertiser} onChange={(e) => setAdvertiser(e.target.value)} required autoFocus>
              <option value="">Choose the advertiser</option>
              {advertisers.map((one) => <option key={one.id} value={one.id}>{one.name}</option>)}
            </select>
          )}
        </Field>
      )}
      {!place && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="Region" required>
            {(control) => (
              <select {...control} className="select" value={where.region} required onChange={(e) => setWhere({ ...where, region: e.target.value as Place['region'] })}>
                <option value="">Choose the region</option>
                {REGIONS.map((region) => <option key={region} value={region}>{REGION_LABELS[region]}</option>)}
              </select>
            )}
          </Field>
          <Field label="Faction" required>
            {(control) => (
              <select {...control} className="select" value={where.faction} required onChange={(e) => setWhere({ ...where, faction: e.target.value as Place['faction'] })}>
                <option value="">Choose the faction</option>
                {FACTIONS.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
              </select>
            )}
          </Field>
        </div>
      )}
      <Field label="Character Name" required>
        {(control) => <input {...control} className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={50} required autoFocus={!advertisers} />}
      </Field>
      <Field label="Realm" required>
        {(control) => <input {...control} className="input" value={realm} onChange={(e) => setRealm(e.target.value)} maxLength={50} required />}
      </Field>
      {refusal && <p role="alert" className="text-sm text-red-400">{refusal}</p>}
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onDone} className="btn-secondary text-sm">Cancel</button>
        <button type="submit" disabled={add.isPending} className="btn-primary text-sm">{add.isPending ? 'Adding...' : 'Add Character'}</button>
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
  const receiversQuery = useQuery({
    queryKey: QUERY_KEYS.goldReceivers,
    queryFn: () => adminApi.getGoldReceivers(),
    enabled: isAuthenticated,
  })
  const { data, isLoading, refetch } = receiversQuery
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
      addToast({ type: 'error', title: 'Failed to change the character', message: apiReason(failure, 'Try again.') })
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
      <div className="flex gap-2">
        <button
          type="button"
          aria-label={`Turn ${one.is_active ? 'Off' : 'On'} ${nameOf(one)}`}
          disabled={change.isPending}
          onClick={() => one.is_active ? setTarget({ one, what: 'off' }) : change.mutate({ one, what: 'on' })}
          className="btn-secondary text-sm px-3 py-1.5"
        >
          Turn {one.is_active ? 'Off' : 'On'}
        </button>
        <button
          type="button"
          aria-label={`Remove ${nameOf(one)}`}
          disabled={change.isPending}
          onClick={() => setTarget({ one, what: 'remove' })}
          className="btn-danger text-sm px-3 py-1"
        >
          Remove
        </button>
      </div>
    </li>
  )

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageHead
        about={(
          <>
            The characters that customers send their gold to. A new order shows the first one that is on for its region and faction, on its page and in its
            payment ticket, and keeps it: a change here is for the next orders. <span>Where there is none, the customer waits for an admin in their ticket.</span>{' '}
            To correct a name, remove the character and add it again.
          </>
        )}
      />

      {isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 md:grid-cols-1 lg:grid-cols-2" aria-hidden="true">
          {[...Array(4)].map((_, i) => <div key={i} className="h-32 bg-wow-accent/40 rounded animate-pulse" />)}
        </div>
      ) : receiversQuery.isLoadingError ? (
        <FailedQuery query={receiversQuery} what="the gold receivers" />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 md:grid-cols-1 lg:grid-cols-2">
          {REGIONS.flatMap((region) => FACTIONS.map(({ value: faction }) => ({ region, faction }))).map((place) => {
            const name = regionAndFaction(place)
            const none = missing.find(isIn(place))
            return (
              <section key={name} aria-label={name} className={`card p-4 sm:p-6 ${none?.waiting ? 'border border-yellow-500/50' : ''}`}>
                <h3 className={`font-bold ${place.faction === 'alliance' ? 'text-blue-400' : 'text-red-400'}`}>{name}</h3>
                {none && (
                  <p className={`text-sm mt-1 ${none.waiting ? 'text-yellow-400' : 'text-gray-400'}`}>
                    No character{none.waiting > 0 && `. ${counted(none.waiting, 'unpaid order waits', 'unpaid orders wait')} for one.`}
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
                    aria-label={`Add a Character for ${name}`}
                    onClick={() => setAdding(place)}
                    className="mt-3 text-sm text-gray-300 hover:text-white flex items-center gap-1.5 max-md:min-h-[44px]"
                  >
                    <Plus size={14} aria-hidden="true" /> Add a Character
                  </button>
                )}
              </section>
            )
          })}
        </div>
      )}

      {advertisers && (
        <section aria-labelledby="advertisers-who-collect" className="card p-4 sm:p-6">
          <BlockTitle id="advertisers-who-collect">Advertisers Who Collect</BlockTitle>
          <p className="text-sm text-gray-400">
            An advertiser who is here can collect the gold of the orders that they book for that region and faction, with this character. They hand
            it over to an admin less their commission, and the order starts then. If you take them off, their unpaid orders are paid to an admin
            instead. To change a character, add the new one first.
          </p>
          {theirs.length === 0 && <p className="text-sm text-gray-400 text-center py-4">No advertiser collects gold</p>}
          <ul className="mt-3 space-y-2">
            {theirs.map((one) => oneOf(one, `${one.advertiser!.name} · ${regionAndFaction(one)} · ${
              one.is_shown ? 'Shown to their customers' : one.is_active ? 'In reserve' : 'Off'}`))}
          </ul>
          {adding === 'advertiser' ? (
            <AddForm advertisers={advertisers} onDone={() => setAdding(null)} />
          ) : (
            <button
              type="button" onClick={() => setAdding('advertiser')} className="mt-3 text-sm text-gray-300 hover:text-white flex items-center gap-1.5 max-md:min-h-[44px]"
            >
              <Plus size={14} aria-hidden="true" /> Let an Advertiser Collect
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
        confirmLabel={target?.what === 'remove' ? 'Remove' : 'Turn Off'}
        variant="warning"
        isPending={change.isPending}
      />
    </div>
  )
}
