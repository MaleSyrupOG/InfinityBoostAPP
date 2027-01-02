import { useState, type FormEvent } from 'react'
import { crewApi, type RunCrew } from '../../services/api'
import { useCrewChange } from '../../hooks/useRunCrew'
import { ConfirmAction } from '../admin/shared'
import { plays, Section } from './RunFacts'

/** The run starts with who came, for its leader and for the admins. Discord asks the same (bot/night_buttons.py). */
export default function StartRun({ crew, number, onStarted }: { crew: RunCrew; number: string; onStarted: () => void }) {
  const going = (crew.table ?? []).filter((row) => row.status === 'accepted' && !row.is_leader)
  // Whoever cannot play any more has not come: the run does not start with them
  const [absent, setAbsent] = useState<string[] | null>(null)
  const [isAsked, setIsAsked] = useState(false)
  const change = useCrewChange(number)
  const out = absent ?? going.filter((row) => row.problem).map((row) => row.booster_id)
  const payments = crew.unchecked_payments ?? 0
  // Once it has started this is not in the page any more, so nothing that waits for `mutate` would hear it
  const start = () => void change.mutateAsync(() => crewApi.start(number, {
    absent: going.filter((row) => out.includes(row.booster_id)).map((row) => row.booster_id), payments_seen: payments,
  })).then(onStarted, () => setIsAsked(false))
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (payments) setIsAsked(true)
    else start()
  }
  if (crew.cannot_start) return <Section name="Start"><p className="text-yellow-400">{crew.cannot_start}</p></Section>
  return (
    <Section name="Start" note="Whoever has not come is not paid, and you can take somebody else in their place. After this nobody buys a seat nor cancels it.">
      <form onSubmit={submit} className="space-y-3">
        <fieldset>
          <legend className="text-sm mb-1">Who has come, besides its leader</legend>
          {going.map((row) => (
            <label key={row.booster_id} className="flex items-center gap-3 min-h-[44px] text-sm">
              <input
                type="checkbox" checked={!out.includes(row.booster_id)}
                onChange={(e) => setAbsent(e.target.checked ? out.filter((one) => one !== row.booster_id) : [...out, row.booster_id])}
              />
              <span className="min-w-0 break-words">
                {row.name} <span className="text-gray-400">· {plays(row)}</span>
                {row.problem && <span className="block text-red-400">{row.problem}</span>}
              </span>
            </label>
          ))}
        </fieldset>
        <button type="submit" disabled={change.isPending} className="btn-primary w-full min-h-[44px] disabled:opacity-50">Start the run</button>
      </form>
      <ConfirmAction
        isOpen={isAsked}
        onCancel={() => setIsAsked(false)}
        onConfirm={start}
        title={`Start ${crew.run.name}`}
        message={payments === 1
          ? '1 payment waits for an admin to check it. If the run starts now, whoever sent it gets no seat and their gold goes back.'
          : `${payments} payments wait for an admin to check them. If the run starts now, whoever sent them gets no seat and their gold goes back.`}
        confirmLabel="Start it"
        variant="warning"
        isPending={change.isPending}
      />
    </Section>
  )
}
