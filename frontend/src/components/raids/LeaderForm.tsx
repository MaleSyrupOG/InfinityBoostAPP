import { useId, useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { crewApi, raidsApi, type RunCrew } from '../../services/api'
import { QUERY_KEYS } from '../../constants/queryKeys'
import { useCrewChange } from '../../hooks/useRunCrew'
import { apiReason } from '../../utils/apiError'
import { FailedQuery } from '../ui/QueryError'
import ClassAndSpec from './ClassAndSpec'
import { Section } from './RunFacts'

function Form({ crew, number, onDone }: { crew: RunCrew; number: string; onDone: () => void }) {
  const id = useId()
  const offers = useQuery({ queryKey: QUERY_KEYS.raidRunForm, queryFn: () => raidsApi.form(), gcTime: 0, staleTime: 0 })
  const [who, setWho] = useState('')
  const [plays, setPlays] = useState({ character_class: '', spec: '' })
  const [keeps, setKeeps] = useState(true)
  const change = useCrewChange(number, true)
  if (offers.isLoadingError) return <FailedQuery query={offers} what="the boosters" />
  if (!offers.data) return <p className="text-gray-400">Loading...</p>
  const leads = crew.table?.find((row) => row.is_leader)?.booster_id

  /** Somebody who signed up plays what they wrote, unless the admin says something else. */
  const choose = (next: string) => {
    setWho(next)
    const row = crew.table?.find((one) => one.booster_id === next)
    setPlays({ character_class: row?.character_class ?? '', spec: row?.spec ?? '' })
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    change.mutate(() => crewApi.chooseLeader(number, { user_id: who, ...plays, keep: !!leads && keeps }), { onSuccess: onDone })
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      <div>
        <label htmlFor={`${id}-who`} className="block text-sm mb-1">Who leads it</label>
        <select id={`${id}-who`} className="select" value={who} onChange={(e) => choose(e.target.value)} required>
          <option value="">Choose a booster</option>
          {offers.data.data.boosters.filter((one) => one.id !== leads).map((one) => <option key={one.id} value={one.id}>{one.name}</option>)}
        </select>
      </div>
      <ClassAndSpec value={plays} onChange={setPlays} />
      {leads && (
        <label className="flex items-center gap-3 min-h-[44px] text-sm">
          <input type="checkbox" checked={keeps} onChange={(e) => setKeeps(e.target.checked)} />
          <span className="min-w-0 break-words">{crew.leader} stays as a booster, if a spot is free</span>
        </label>
      )}
      {change.isError && <p role="alert" className="text-sm text-red-400">{apiReason(change.error, 'It could not be saved. Try again.')}</p>}
      <div className="flex gap-3">
        <button type="button" onClick={onDone} className="btn-secondary flex-1 min-h-[44px]">Cancel</button>
        <button type="submit" disabled={change.isPending} className="btn-primary flex-1 min-h-[44px] disabled:opacity-50">Save the leader</button>
      </div>
    </form>
  )
}

/** Who leads the run, for the admins, who choose it. */
export default function LeaderForm({ crew, number }: { crew: RunCrew; number: string }) {
  const [isOpen, setIsOpen] = useState(false)
  return (
    <Section name="Leader">
      <p className="break-words">{crew.leader ?? <span className="text-yellow-400">Nobody yet: the run cannot start without one.</span>}</p>
      {crew.run.status === 'scheduled' && !isOpen && (
        <button type="button" onClick={() => setIsOpen(true)} className="text-sm text-wow-gold hover:underline min-h-[44px]">
          {crew.leader ? 'Choose another leader' : 'Choose a leader'}
        </button>
      )}
      {isOpen && <div className="mt-3"><Form crew={crew} number={number} onDone={() => setIsOpen(false)} /></div>}
    </Section>
  )
}
