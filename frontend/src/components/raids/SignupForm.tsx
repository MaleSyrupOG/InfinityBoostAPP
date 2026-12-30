import { useId, useState, type FormEvent, type Ref } from 'react'
import { crewApi, type RunCrew } from '../../services/api'
import type { useCrewChange } from '../../hooks/useRunCrew'
import { apiReason } from '../../utils/apiError'
import ClassAndSpec from './ClassAndSpec'

/** What a booster writes to sign up for a run (`isNew`), or to change it: first the character, which is what an admin who named them did not know.
 *  `change` saves it, and is of the card because it says what happened also when this is not there any more. */
export default function SignupForm({ crew, number, isNew, change, ref, onDone }: {
  crew: RunCrew; number: string; isNew: boolean; change: ReturnType<typeof useCrewChange>; ref: Ref<HTMLFormElement>; onDone: () => void
}) {
  const id = useId()
  const { me, my_character: linked } = crew
  const [plays, setPlays] = useState({ character_class: me?.character_class ?? '', spec: me?.spec ?? '' })
  const [character, setCharacter] = useState(me?.character_name ?? linked?.name ?? '')
  const [realm, setRealm] = useState(me?.character_realm ?? linked?.realm ?? '')
  const [hasKilled, setHasKilled] = useState(me?.killed_bosses ?? false)
  const [note, setNote] = useState(me?.note ?? '')
  const title = isNew ? 'Sign up' : 'Your character'

  const submit = (event: FormEvent) => {
    event.preventDefault()
    change.mutate(
      () => crewApi.signUp(number, { character_name: character, character_realm: realm, ...plays, killed_bosses: hasKilled, note }),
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
      </div>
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
