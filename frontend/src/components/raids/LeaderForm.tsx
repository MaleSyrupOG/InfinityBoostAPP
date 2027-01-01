import { useId, useState, type FormEvent, type Ref } from 'react'
import { useQuery } from '@tanstack/react-query'
import { crewApi, raidsApi, type RunCrew } from '../../services/api'
import { QUERY_KEYS } from '../../constants/queryKeys'
import { useAuth } from '../../context/AuthContext'
import { useInPlace } from '../../hooks/useInPlace'
import { useCrewChange } from '../../hooks/useRunCrew'
import { apiReason } from '../../utils/apiError'
import { FailedQuery } from '../ui/QueryError'
import ClassAndSpec from './ClassAndSpec'
import { Section } from './RunFacts'

/** The menus have every booster. The API refuses these, with their name. */
export const NOT_WHO_CONFIRMED_A_SEAT = 'Whoever said that one of its seats was paid does not lead it.'

function Form({ crew, number, ref, onDone }: { crew: RunCrew; number: string; ref: Ref<HTMLFormElement>; onDone: () => void }) {
  const id = useId()
  const { user } = useAuth()
  // After the report it is one of the ones who finished, and the one of before stays as it says
  const isPlayed = crew.run.status === 'reported'
  const offers = useQuery({ queryKey: QUERY_KEYS.raidRunForm, queryFn: () => raidsApi.form(), gcTime: 0, staleTime: 0, enabled: !isPlayed })
  const [who, setWho] = useState('')
  const [plays, setPlays] = useState({ character_class: '', spec: '' })
  const [keeps, setKeeps] = useState(true)
  const change = useCrewChange(number, true)
  if (offers.isLoadingError) return <FailedQuery query={offers} what="the boosters" />
  if (!offers.data && !isPlayed) return <p className="text-gray-400">Loading...</p>
  const leads = crew.table?.find((row) => row.is_leader)?.booster_id
  const boosters = offers.data?.data.boosters ?? (crew.table ?? []).filter((row) => row.status === 'finished').map((row) => ({ id: row.booster_id, name: row.name }))
  const canLead = boosters.filter((one) => one.id !== leads && !(crew.cannot_lead && one.id === user?.id) && !crew.table?.some((row) => row.booster_id === one.id && (row.kept_out || row.cannot_lead)))

  /** Somebody who signed up plays what they wrote, unless the admin says something else. */
  const choose = (next: string) => {
    setWho(next)
    const row = crew.table?.find((one) => one.booster_id === next)
    setPlays({ character_class: row?.character_class ?? '', spec: row?.spec ?? '' })
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    change.mutate(() => crewApi.chooseLeader(number, isPlayed ? { user_id: who, keep: false } : { user_id: who, ...plays, keep: !!leads && keeps }), { onSuccess: onDone })
  }

  return (
    <form ref={ref} onSubmit={submit} className="space-y-3">
      <div>
        <label htmlFor={`${id}-who`} className="block text-sm mb-1">Who leads it</label>
        <select id={`${id}-who`} className="select" value={who} onChange={(e) => choose(e.target.value)} required>
          <option value="">Choose a booster</option>
          {canLead.map((one) => <option key={one.id} value={one.id}>{one.name}</option>)}
        </select>
        {!!crew.seats?.length && <p className="mt-1 text-xs text-gray-400">{NOT_WHO_CONFIRMED_A_SEAT}</p>}
        {crew.cannot_lead && <p className="mt-1 text-xs text-gray-400">{crew.cannot_lead}.</p>}
      </div>
      {!isPlayed && <ClassAndSpec value={plays} onChange={setPlays} />}
      {leads && !isPlayed && (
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
  const form = useInPlace()
  return (
    <Section name="Leader" place={form.place}>
      <p className="break-words">{crew.leader ?? <span className="text-yellow-400">Nobody yet: the run cannot start without one.</span>}</p>
      {['scheduled', 'in_progress', 'reported'].includes(crew.run.status) && !form.isOpen && (
        <button ref={form.button} type="button" onClick={form.open} className="text-sm text-wow-gold hover:underline min-h-[44px]">
          {crew.leader ? 'Choose another leader' : 'Choose a leader'}
        </button>
      )}
      {form.isOpen && <div className="mt-3"><Form crew={crew} number={number} ref={form.form} onDone={form.close} /></div>}
    </Section>
  )
}
