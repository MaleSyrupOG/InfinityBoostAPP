import { useId, useState, type FormEvent, type Ref } from 'react'
import { crewApi, type LinkedCharacter, type RunCrew } from '../../services/api'
import type { useCrewChange } from '../../hooks/useRunCrew'
import { apiReason } from '../../utils/apiError'
import { onlyFaction } from '../../utils/status'
import { nameOfKey } from '../../utils/wow-constants'
import ClassAndSpec from './ClassAndSpec'

/** What a booster writes to sign up for a run (`isNew`), or to change it: first the character, which is what an admin who named them did not know.
 *  `change` saves it, and is of the card because it says what happened also when this is not there any more. */
export default function SignupForm({ crew, number, isNew, change, ref, onDone }: {
  crew: RunCrew; number: string; isNew: boolean; change: ReturnType<typeof useCrewChange>; ref: Ref<HTMLFormElement>; onDone: () => void
}) {
  const id = useId()
  const { me, run, my_character: linked } = crew, isOfOne = !!onlyFaction(run)
  // The character that it comes with: the one that they wrote, or the one that they linked. In a run of only one faction, not one of the other.
  // Discord does the same (_comes_with in bot/run_buttons.py)
  const canGo = (faction?: string | null) => !isOfOne || !faction || faction === run.faction
  const wrote: LinkedCharacter | null = me?.character_name ? { name: me.character_name, realm: me.character_realm ?? '', faction: me.faction } : null
  const comes = [wrote, linked].find((one) => one && canGo(one.faction))
  const isLinked = comes?.name === linked?.name && comes?.realm === linked?.realm
  const [plays, setPlays] = useState({ character_class: me?.character_class ?? '', spec: me?.spec ?? '' })
  const [character, setCharacter] = useState(comes?.name ?? '')
  const [realm, setRealm] = useState(comes?.realm ?? '')
  const [chosen, setFaction] = useState(comes?.faction ?? (isLinked ? linked?.faction : null) ?? '')
  // Of a character that is written there and whose faction nobody has said, they are asked in a run of only one too
  const asks = !isOfOne || !!comes && !comes.faction, faction = asks ? chosen : run.faction!
  const [hasKilled, setHasKilled] = useState(me?.killed_bosses ?? false)
  const [note, setNote] = useState(me?.note ?? '')
  if (!asks && !canGo(chosen)) { // the run changed while they wrote: that character does not go as if it played this one
    setCharacter('')
    setRealm('')
    setFaction('')
  }
  const title = isNew ? 'Sign up' : 'Your character'

  const submit = (event: FormEvent) => {
    event.preventDefault()
    change.mutate(
      () => crewApi.signUp(number, { character_name: character, character_realm: realm, faction, ...plays, killed_bosses: hasKilled, note }),
      { onSuccess: onDone },
    )
  }

  return (
    <form ref={ref} aria-label={title} onSubmit={submit} className="card p-4 sm:p-6 space-y-4">
      <h2 className="font-bold text-lg">{title}</h2>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="min-w-0">
          <label htmlFor={`${id}-character`} className="block text-sm mb-1">Character</label>
          <input id={`${id}-character`} className="input" value={character} onChange={(e) => setCharacter(e.target.value)} minLength={2} maxLength={50} required />
        </div>
        <div className="min-w-0">
          <label htmlFor={`${id}-realm`} className="block text-sm mb-1">Realm</label>
          <input id={`${id}-realm`} className="input" value={realm} onChange={(e) => setRealm(e.target.value)} minLength={2} maxLength={50} required />
        </div>
        {asks && (
          <div className="min-w-0">
            <label htmlFor={`${id}-faction`} className="block text-sm mb-1">Faction</label>
            <select id={`${id}-faction`} className="select" value={chosen} onChange={(e) => setFaction(e.target.value)} required>
              <option value="">Choose your faction</option>
              <option value="alliance">Alliance</option>
              <option value="horde">Horde</option>
            </select>
          </div>
        )}
      </div>
      {isOfOne && <p className="text-sm text-gray-400">This run is only for the {nameOfKey(run.faction!)}.</p>}
      <ClassAndSpec value={plays} onChange={setPlays} />
      <label className="flex items-center gap-3 min-h-[44px] text-sm">
        <input type="checkbox" checked={hasKilled} onChange={(e) => setHasKilled(e.target.checked)} />
        It has killed bosses of this raid this week, so it brings less loot
      </label>
      {!crew.is_leader && (
        <div>
          <label htmlFor={`${id}-note`} className="block text-sm mb-1">Note for the leader</label>
          <textarea
            id={`${id}-note`} className="input" rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="What else you can play, for example"
          />
        </div>
      )}
      {change.isError && <p role="alert" className="text-sm text-red-400">{apiReason(change.error, 'It could not be saved. Try again.')}</p>}
      <div className="flex gap-3">
        <button type="button" onClick={onDone} className="btn-secondary flex-1 min-h-[44px]">Cancel</button>
        <button type="submit" disabled={change.isPending} className="btn-primary flex-1 min-h-[44px] disabled:opacity-50">
          {change.isPending ? 'Saving...' : isNew ? 'Sign up' : 'Save changes'}
        </button>
      </div>
    </form>
  )
}
