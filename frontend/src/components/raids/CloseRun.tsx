import { useId, useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { crewApi, type ClosingSeat, type RunClosing, type RunCrew, type SeatReturns } from '../../services/api'
import { useCrewChange } from '../../hooks/useRunCrew'
import { apiReason } from '../../utils/apiError'
import { characterOf, formatGold, goldColor } from '../../utils/format'
import { ITEM_RESULTS } from '../../utils/status'
import { ConfirmAction } from '../admin/shared'
import { objects, Section } from './RunFacts'

/** A seat, with what goes back of it. Another amount is worked out by the API as soon as it is written. Null: the one of the report again.
 *  `wrote`: what the admin wrote, also if the API refuses it. */
function Seat({ seat, wrote, onChange }: { seat: ClosingSeat; wrote?: number; onChange: (gold: number | null) => void }) {
  const id = useId()
  const [typed, setTyped] = useState<string | null>(null)
  const write = () => {
    if (typed !== null) onChange(typed.trim() ? Number(typed) : null)
    setTyped(null)
  }
  const how = seat.is_absent ? 'Did not come' : seat.item_result && seat.item && `${seat.item}: ${ITEM_RESULTS[seat.item_result].toLowerCase()}`
  return (
    <li aria-label={characterOf(seat) ?? seat.order_number} className="bg-gray-800/50 rounded-lg p-3 text-sm space-y-1 min-w-0">
      <p className="font-semibold break-words">{characterOf(seat)}</p>
      <p className="text-gray-400 break-words">{[seat.order_number, seat.customer, seat.seat, how].filter(Boolean).join(' · ')}</p>
      {seat.objection && <p className="text-yellow-400 break-words">{objects(seat)}</p>}
      {seat.dispute && <p className="text-yellow-400 break-words">Has an open dispute: “{seat.dispute}”</p>}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <label htmlFor={id} className="text-gray-400">Goes back</label>
        <input
          id={id} type="number" min={0} max={seat.price} className="input !w-40 max-w-full min-w-0"
          value={typed ?? String(wrote ?? seat.gives_back)} onChange={(e) => setTyped(e.target.value)} onBlur={write}
        />
        <span className="text-gray-400">of {formatGold(seat.price)}</span>
      </div>
      {seat.why && <p className="text-gray-300 break-words">{seat.why}</p>}
      {seat.by_report != null && seat.by_report !== seat.gives_back && <p className="text-gray-300">By the report it is {formatGold(seat.by_report)}</p>}
    </li>
  )
}

/** What closing the run does, for the admin who does it: what goes back, what each one earns, and whoever does not agree. `closing` is of the
 *  run as it is now, which can change while they read it: the amounts that they wrote stay, and are worked out again. */
function Closing({ crew, closing, number }: { crew: RunCrew; closing: RunClosing; number: string }) {
  const [written, setWritten] = useState<SeatReturns>([])
  const [isAsked, setIsAsked] = useState(false)
  const [opened] = useState(crew.version)
  const change = useCrewChange(number)
  const work = useQuery({
    queryKey: ['raid-closing', number, written, closing], queryFn: () => crewApi.closing(number, written), enabled: written.length > 0,
    placeholderData: keepPreviousData, gcTime: 0, retry: false,
  })
  const now = written.length > 0 ? work.data?.data ?? closing : closing
  const write = (seat: ClosingSeat, gold: number | null) => {
    const isAsBefore = gold === null || gold === closing.seats.find((one) => one.seat_id === seat.seat_id)?.gives_back
    setWritten([...written.filter((one) => one.seat_id !== seat.seat_id), ...(isAsBefore ? [] : [{ seat_id: seat.seat_id, gold }])])
  }
  return (
    <Section name="Close the run" note="Read what goes back to each customer and what each booster earns. It is final.">
      {crew.report?.note && <p className="mb-3 text-sm text-gray-300 whitespace-pre-line break-words">Its leader says: “{crew.report.note}”</p>}
      <ul className="space-y-2">
        {now.seats.map((one) => (
          <Seat key={one.seat_id} seat={one} wrote={written.find((seat) => seat.seat_id === one.seat_id)?.gold} onChange={(gold) => write(one, gold)} />
        ))}
      </ul>
      {work.isError && <p role="alert" className="mt-2 text-sm text-red-400">{apiReason(work.error, 'It could not be worked out. Try again.')}</p>}
      <h3 className="mt-4 font-bold">Each one earns</h3>
      <ul className="mt-2 space-y-1">
        {now.boosters.map((one) => (
          <li key={one.booster_id} aria-label={one.name} className="bg-gray-800/50 rounded-lg px-3 py-2 text-sm min-w-0">
            <div className="flex flex-wrap justify-between gap-x-3">
              <span className="min-w-0 break-words">{one.name}{one.is_leader && <span className="text-wow-gold"> · Leader</span>}</span>
              <span className={`font-medium ${goldColor(one.earns)}`}>{formatGold(one.earns)}</span>
            </div>
            {one.problem && <p className="text-red-400">{one.problem}</p>}
            {one.objection && <p className="text-yellow-400 break-words">{objects(one)}</p>}
          </li>
        ))}
      </ul>
      <p className="mt-3 text-sm text-gray-300">
        {formatGold(now.given_back)} goes back and {formatGold(now.stays)} stays. The part of the boosters is {formatGold(now.boosters_part)} of it.
      </p>
      {crew.version !== opened && (
        <p role="status" className="mt-3 text-yellow-400">
          {crew.run.name} has changed since you opened this, and you read it here as it is now.{written.length > 0 && ' The amounts that you wrote stay: look at them again.'}
        </p>
      )}
      {now.cannot_close && <p className="mt-3 text-yellow-400">{now.cannot_close}</p>}
      <button type="button" onClick={() => setIsAsked(true)} disabled={!!now.cannot_close || work.isFetching || work.isError || change.isPending} className="btn-primary w-full mt-3 min-h-[44px] disabled:opacity-50">
        Close the run
      </button>
      <ConfirmAction
        isOpen={isAsked}
        onCancel={() => setIsAsked(false)}
        onConfirm={() => change.mutate(() => crewApi.close(number, {
          version: crew.version!, returns: now.seats.map((one) => ({ seat_id: one.seat_id, gold: one.gives_back })),
        }), { onSettled: () => setIsAsked(false) })}
        title={`Close ${crew.run.name}`}
        message={`${formatGold(now.given_back)} goes back to its customers, and what each booster earns is saved. It is final. They are paid in Booster Payouts after that.`}
        confirmLabel="Close the run"
        variant="warning"
        isPending={change.isPending}
      />
    </Section>
  )
}

/** For the admins, once a run has its report. If no boss died it can be cancelled instead. */
export default function CloseRun({ crew, number }: { crew: RunCrew; number: string }) {
  const [isAsked, setIsAsked] = useState(false)
  const change = useCrewChange(number)
  if (!crew.closing) return null
  return (
    <>
      <Closing crew={crew} closing={crew.closing} number={number} />
      {crew.report?.bosses_killed === 0 && (
        <Section name="It did not get anywhere" note="No boss died, so the run can be cancelled instead of closed.">
          {crew.cannot_cancel ? <p className="text-sm text-gray-400">{crew.cannot_cancel}</p>
            : <button type="button" onClick={() => setIsAsked(true)} className="text-sm text-red-400 hover:underline min-h-[44px]">Cancel the run</button>}
          <ConfirmAction
            isOpen={isAsked}
            onCancel={() => setIsAsked(false)}
            onConfirm={() => change.mutate(() => crewApi.cancel(number, crew.version!), { onSettled: () => setIsAsked(false) })}
            title={`Cancel ${crew.run.name}`}
            message="Everybody who has a seat gets everything back, and nobody is paid. It is final."
            confirmLabel="Cancel the run"
            cancelLabel="Keep It"
            variant="danger"
            isPending={change.isPending}
          />
        </Section>
      )}
    </>
  )
}
