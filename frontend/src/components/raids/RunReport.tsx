import { useId, useState, type FormEvent, type Ref } from 'react'
import { crewApi, type RunCrew, type RunCustomer, type TableRow } from '../../services/api'
import { useInPlace } from '../../hooks/useInPlace'
import { useCrewChange } from '../../hooks/useRunCrew'
import { apiReason } from '../../utils/apiError'
import { ITEM_RESULTS } from '../../utils/status'
import { characterOf } from '../../utils/format'
import { plays, Section, WENT } from './RunFacts'

const isIn = (row: TableRow) => ['accepted', 'finished'].includes(row.status)
/** What was written of a booster is of no use once they leave, or are back. */
const keyOf = (row: TableRow) => `${row.booster_id} ${isIn(row)}`

/** What is written of a run. Whatever nobody has written here is as the run is now: what the report of before says, and who is in it. The run
 *  can change meanwhile, as when somebody takes the place of another one, and what was written stays. */
function Form({ crew, number, ref, onDone }: { crew: RunCrew; number: string; ref: Ref<HTMLFormElement>; onDone: () => void }) {
  const id = useId()
  const { report } = crew, went = (crew.table ?? []).filter((row) => WENT.includes(row.status)), customers = crew.customers ?? []
  const [written, setWritten] = useState<{ killed?: string; total?: string; note?: string }>({})
  const [finished, setFinished] = useState<Record<string, boolean>>({})
  const [came, setCame] = useState<Record<string, boolean>>({})
  const [items, setItems] = useState<Record<string, string>>({})
  const [opened] = useState(crew.version)
  const [sent, setSent] = useState<number | null>(null)
  const change = useCrewChange(number, true)
  const { killed = String(report?.bosses_killed ?? ''), total = String(report?.bosses_total ?? ''), note = report?.note ?? '' } = written
  const hasFinished = (row: TableRow) => finished[keyOf(row)] ?? isIn(row)
  const hasCome = (one: RunCustomer) => came[one.seat_id] ?? !one.is_absent
  const whatHappened = (one: RunCustomer) => items[one.seat_id] ?? one.item_result ?? ''

  const submit = (event: FormEvent) => {
    event.preventDefault()
    setSent(crew.version!)
    change.mutate(() => crewApi.report(number, {
      version: crew.version!, bosses_killed: Number(killed), bosses_total: Number(total), note: note.trim(),
      finished: went.filter(hasFinished).map((row) => row.booster_id),
      seats: customers.map((one) => ({ seat_id: one.seat_id, came: hasCome(one), item: one.item && hasCome(one) ? whatHappened(one) : null })),
    }), { onSuccess: onDone })
  }

  const boxes = 'flex items-center gap-3 min-h-[44px] text-sm'
  return (
    <form ref={ref} onSubmit={submit} aria-label="How it went" className="space-y-4">
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label htmlFor={`${id}-killed`} className="block text-sm mb-1">Bosses that died</label>
          <input id={`${id}-killed`} type="number" min={0} max={50} required className="input w-full" value={killed} onChange={(e) => setWritten({ ...written, killed: e.target.value })} />
        </div>
        <div>
          <label htmlFor={`${id}-total`} className="block text-sm mb-1">Bosses of the raid</label>
          <input id={`${id}-total`} type="number" min={1} max={50} required className="input w-full" value={total} onChange={(e) => setWritten({ ...written, total: e.target.value })} />
        </div>
      </div>
      <fieldset>
        <legend className="text-sm mb-1">Who finished it. Only they are paid</legend>
        {went.map((row) => (
          <label key={row.booster_id} className={boxes}>
            <input
              type="checkbox" aria-label={`${row.name} finished it`} checked={hasFinished(row)}
              onChange={(e) => setFinished({ ...finished, [keyOf(row)]: e.target.checked })}
            />
            <span className="min-w-0 break-words">{row.name} <span className="text-gray-400">· {plays(row)}</span></span>
          </label>
        ))}
      </fieldset>
      {customers.length > 0 && (
        <fieldset>
          <legend className="text-sm mb-1">Which customers came. Nothing is given back to who did not</legend>
          {customers.map((one) => (
            <div key={one.seat_id} className="py-1">
              <label className={boxes}>
                <input
                  type="checkbox" aria-label={`${characterOf(one)} came`} checked={hasCome(one)}
                  onChange={(e) => setCame({ ...came, [one.seat_id]: e.target.checked })}
                />
                <span className="min-w-0 break-words">{characterOf(one)} <span className="text-gray-400">· {one.seat}</span></span>
              </label>
              {one.item && hasCome(one) && (
                <div className="ml-7">
                  <label htmlFor={`${id}-${one.seat_id}`} className="block text-sm text-gray-400 mb-1 break-words">{one.item}, of {characterOf(one)}</label>
                  <select id={`${id}-${one.seat_id}`} className="select" required value={whatHappened(one)} onChange={(e) => setItems({ ...items, [one.seat_id]: e.target.value })}>
                    <option value="">Say what happened</option>
                    {Object.entries(ITEM_RESULTS).map(([key, says]) => <option key={key} value={key}>{says}</option>)}
                  </select>
                </div>
              )}
            </div>
          ))}
        </fieldset>
      )}
      <div>
        <label htmlFor={`${id}-note`} className="block text-sm mb-1">Note for the admin who closes it</label>
        <textarea id={`${id}-note`} className="input w-full" rows={3} maxLength={500} value={note} onChange={(e) => setWritten({ ...written, note: e.target.value })} />
      </div>
      {crew.version !== opened && (
        <p role="status" className="text-sm text-yellow-400">
          {crew.run.name} has changed since you opened this, and you read it here as it is now. What you wrote is still here: look at it again before you send it.
        </p>
      )}
      {/* Once the run is another one, what was refused was of the one of before */}
      {change.isError && crew.version === sent && <p role="alert" className="text-sm text-red-400">{apiReason(change.error, 'It could not be saved. Try again.')}</p>}
      <div className="flex gap-3">
        {report && <button type="button" onClick={onDone} className="btn-secondary flex-1 min-h-[44px]">Cancel</button>}
        <button type="submit" disabled={change.isPending} className="btn-primary flex-1 min-h-[44px] disabled:opacity-50">Send the report</button>
      </div>
    </form>
  )
}

function Report({ crew, number, writes }: { crew: RunCrew; number: string; writes: boolean }) {
  const { report } = crew, form = useInPlace({ isPossible: writes, isOpenAtFirst: !report })
  return (
    <Section
      name="How it went" place={form.place}
      note={crew.cannot_report ? `${crew.cannot_report}.` : writes && !report && 'Say it when the run ends. Everybody reads their own line, and can say that it is not right.'}
    >
      {report && !form.isOpen && (
        <>
          <p className="text-lg font-bold">{report.bosses_killed} of {report.bosses_total} bosses died</p>
          {report.note && <p className="mt-1 text-sm text-gray-300 whitespace-pre-line break-words">“{report.note}”</p>}
          {writes && <button ref={form.button} type="button" onClick={form.open} className="mt-1 text-sm text-wow-gold hover:underline min-h-[44px]">Correct the report</button>}
        </>
      )}
      {form.isOpen && <Form crew={crew} number={number} ref={form.form} onDone={form.close} />}
    </Section>
  )
}

/** How the run went, for who goes. Its leader and the admins write it, and correct it until it is closed. An admin who gets something of the run
 *  leaves it to them. */
export default function RunReport({ crew, number }: { crew: RunCrew; number: string }) {
  const writes = crew.can_manage && ['in_progress', 'reported'].includes(crew.run.status) && !crew.cannot_report
  return crew.report || writes || crew.cannot_report ? <Report crew={crew} number={number} writes={writes} /> : null
}
