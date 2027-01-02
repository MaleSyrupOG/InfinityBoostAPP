import { useState, type FormEvent } from 'react'
import { flushSync } from 'react-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { customerApi, SavedCharacter, CreateCharacterData, UpdateCharacterData } from '../services/api'
import type { Region } from '../types/region'
import { apiReason } from '../utils/apiError'
import { goToFirstWrong, nameProblem } from '../utils/fields'
import { characterIn } from '../utils/format'
import { nameOfKey } from '../utils/wow-constants'
import { ConfirmAction } from './admin/shared/ConfirmAction'
import Choice, { FACTIONS, regionOptions, type Faction } from './Choice'
import ClassSelect from './ClassSelect'
import Field from './ui/Field'
import { FailedQuery } from './ui/QueryError'

interface Written {
  name: string
  realm: string
  region: Region | ''
  faction: Faction | ''
  character_class: string
  is_default: boolean
}

/** Nobody has said the region nor the faction yet, and an order that is made with it takes them. */
const NEW_CHARACTER: Written = { name: '', realm: '', region: '', faction: '', character_class: '', is_default: false }
const written = (one: SavedCharacter): Written => ({
  name: one.name, realm: one.realm, region: one.region as Region, faction: one.faction as Faction, character_class: one.character_class || '', is_default: one.is_default,
})

interface CharacterFormProps {
  id: string
  start: Written
  isPending: boolean
  /** Why it was not saved. */
  refusal: string | null
  onSave: (character: Written) => void
  onCancel: () => void
}

/** A character, new or not, with everything that an order takes from it. */
function CharacterForm({ id, start, isPending, refusal, onSave, onCancel }: CharacterFormProps) {
  const [character, setCharacter] = useState(start)
  const [wrong, setWrong] = useState<Partial<Record<keyof Written, string>>>({})
  const change = (what: Partial<Written>) => {
    setCharacter({ ...character, ...what })
    setWrong({ ...wrong, ...Object.fromEntries(Object.keys(what).map((name) => [name, undefined])) })
  }
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const problems = {
      name: nameProblem('Name', character.name), realm: nameProblem('Realm', character.realm),
      region: character.region ? undefined : 'Region is required', faction: character.faction ? undefined : 'Faction is required',
    }
    flushSync(() => setWrong(problems))
    if (Object.values(problems).some(Boolean)) return goToFirstWrong(event.currentTarget)
    onSave({ ...character, name: character.name.trim(), realm: character.realm.trim() })
  }
  const box = 'min-h-[44px] aria-invalid:border-red-500'

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <Field label="Name" required error={wrong.name}>
          {(control) => <input {...control} type="text" className={`input ${box}`} maxLength={50} value={character.name} onChange={(e) => change({ name: e.target.value })} />}
        </Field>
        <Field label="Realm" required error={wrong.realm}>
          {(control) => <input {...control} type="text" className={`input ${box}`} maxLength={50} value={character.realm} onChange={(e) => change({ realm: e.target.value })} />}
        </Field>
        <Choice id={`${id}-region`} name="Region" options={regionOptions()} value={character.region} error={wrong.region} onChange={(region) => change({ region })} />
        <Choice id={`${id}-faction`} name="Faction" options={FACTIONS} value={character.faction} error={wrong.faction} onChange={(faction) => change({ faction })} />
        <Field label="Class" optional>
          {(control) => <ClassSelect {...control} className={`select ${box}`} value={character.character_class} onChange={(key) => change({ character_class: key })} />}
        </Field>
        <label className="flex items-center gap-3 min-h-[44px] sm:self-end text-sm cursor-pointer">
          <input type="checkbox" className="w-5 h-5 shrink-0" checked={character.is_default} onChange={(e) => change({ is_default: e.target.checked })} />
          Set as default
        </label>
      </div>
      {refusal && <p className="text-sm text-red-400" role="alert">{refusal}</p>}
      <div className="flex gap-3 sm:justify-end">
        <button type="button" onClick={onCancel} className="btn-secondary max-sm:flex-1 max-sm:px-3 max-sm:text-sm">Cancel</button>
        <button type="submit" disabled={isPending} className="btn-primary max-sm:flex-1 max-sm:px-3 max-sm:text-sm">{isPending ? 'Saving...' : 'Save Character'}</button>
      </div>
    </form>
  )
}

/** Only what is different. A class that is taken off is said. */
function changesOf(one: SavedCharacter, now: Written): UpdateCharacterData {
  const before = written(one), changes: UpdateCharacterData = {}
  if (now.name !== before.name) changes.name = now.name
  if (now.realm !== before.realm) changes.realm = now.realm
  if (now.region !== before.region) changes.region = now.region
  if (now.faction !== before.faction) changes.faction = now.faction
  if (now.character_class !== before.character_class) changes.character_class = now.character_class || null
  if (now.is_default !== before.is_default) changes.is_default = now.is_default
  return changes
}

const ACTION = 'text-sm min-w-[44px] min-h-[44px] flex items-center justify-center hover:underline'

function SavedCharacters() {
  const queryClient = useQueryClient()
  // The one that is open: its id, or a new one
  const [opened, setOpened] = useState<string | 'new' | null>(null)
  const [asked, setAsked] = useState<SavedCharacter | null>(null)

  const query = useQuery({
    queryKey: ['saved-characters'],
    queryFn: async () => (await customerApi.getCharacters()).data as SavedCharacter[],
  })
  const characters = query.data

  const save = useMutation({
    mutationFn: async ({ one, now }: { one?: SavedCharacter; now: Written }) => {
      if (!one) return void await customerApi.createCharacter(now satisfies CreateCharacterData)
      const changes = changesOf(one, now)
      if (Object.keys(changes).length > 0) await customerApi.updateCharacter(one.id, changes)
    },
    onSuccess: () => {
      setOpened(null)
      toast.success('Character saved')
      queryClient.invalidateQueries({ queryKey: ['saved-characters'] })
    },
  })
  const remove = useMutation({
    mutationFn: (id: string) => customerApi.deleteCharacter(id),
    onSuccess: () => {
      toast.success('Character deleted')
      queryClient.invalidateQueries({ queryKey: ['saved-characters'] })
    },
    onError: (error) => toast.error(apiReason(error, 'Failed to delete the character')),
    onSettled: () => setAsked(null),
  })
  const show = (which: string | null) => {
    save.reset()
    setOpened(which)
  }
  const form = (id: string, one?: SavedCharacter) => (
    <CharacterForm
      id={id} start={one ? written(one) : NEW_CHARACTER} isPending={save.isPending}
      refusal={save.isError ? apiReason(save.error, 'Failed to save the character. Please try again.') : null}
      onSave={(now) => save.mutate({ one, now })} onCancel={() => show(null)}
    />
  )

  return (
    <section aria-labelledby="saved-characters-title" className="card p-4 sm:p-6">
      <div className="flex items-center justify-between gap-3 mb-4">
        <h2 id="saved-characters-title" className="text-lg sm:text-xl font-bold">Saved Characters</h2>
        {opened !== 'new' && <button type="button" onClick={() => show('new')} className={`${ACTION} text-wow-gold shrink-0`}>+ Add Character</button>}
      </div>

      {opened === 'new' && <div className="mb-4 p-4 bg-wow-accent/40 rounded-lg">{form('new-character')}</div>}

      {query.isLoading ? (
        <div role="status" aria-label="Loading" className="space-y-3">
          {[1, 2].map((n) => <div key={n} className="h-16 bg-wow-accent/40 rounded-lg animate-pulse" />)}
        </div>
      ) : query.isLoadingError ? (
        <FailedQuery query={query} what="your characters" />
      ) : !characters?.length ? (
        opened !== 'new' && <p className="text-gray-400 text-sm">No characters yet. The ones that you save here fill in your orders</p>
      ) : (
        <ul className="space-y-3">
          {characters.map((one) => (
            <li key={one.id} className="p-4 bg-wow-accent/40 rounded-lg">
              {opened === one.id ? form(one.id, one) : (
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0 break-words">
                    <span className="font-medium">{characterIn(one)}</span>
                    {one.is_default && <span className="ml-2 text-xs bg-wow-gold/20 text-wow-gold px-2 py-0.5 rounded">Default</span>}
                    {one.character_class && <span className="block text-sm text-gray-400">{nameOfKey(one.character_class)}</span>}
                  </div>
                  <div className="flex items-center gap-3 shrink-0">
                    <button type="button" onClick={() => show(one.id)} className={`${ACTION} text-wow-gold`} aria-label={`Edit ${one.name}`}>Edit</button>
                    <button type="button" onClick={() => setAsked(one)} className={`${ACTION} text-red-400`} aria-label={`Delete ${one.name}`}>Delete</button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      <ConfirmAction
        isOpen={!!asked}
        title="Delete Character?"
        message={asked ? `${characterIn(asked)} will not be in your characters any more. Your orders stay as they are.` : ''}
        confirmLabel="Delete"
        isPending={remove.isPending}
        onConfirm={() => asked && remove.mutate(asked.id)}
        onCancel={() => setAsked(null)}
      />
    </section>
  )
}

export default SavedCharacters
