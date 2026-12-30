import { useState, type ReactNode } from 'react'
import { crewApi, type RunCrew, type TableRow } from '../../services/api'
import { useCrewChange } from '../../hooks/useRunCrew'
import { useClasses } from '../../hooks/useClasses'
import { GAME_ROLE_LABELS, nameOfKey } from '../../utils/wow-constants'
import { ConfirmAction } from '../admin/shared'
import StatusBadge from '../ui/StatusBadge'
import { characterOf, plays, Section } from './RunFacts'

const BUTTON = 'px-3 min-h-[44px] rounded-lg text-sm font-medium disabled:opacity-40 disabled:cursor-not-allowed'

/** Somebody of the table, with what is odd about them, and what can be done. */
function Person({ row, children }: { row: TableRow; children?: ReactNode }) {
  return (
    <li aria-label={row.name} className="bg-gray-800/50 rounded-lg p-3 text-sm space-y-2 min-w-0">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="font-semibold break-words min-w-0">{row.name}</span>
        {row.is_leader && <span className="text-wow-gold">Leader</span>}
        {row.status !== 'applied' && row.status !== 'accepted' && <StatusBadge kind="signup" status={row.status} />}
      </div>
      <p className="text-gray-400 break-words">{[plays(row), GAME_ROLE_LABELS[row.role], nameOfKey(row.armor), characterOf(row)].filter(Boolean).join(' · ')}</p>
      {row.problem && <p className="text-red-400">{row.problem}</p>}
      {row.warnings.map((warning) => <p key={warning} className="text-yellow-400">{warning}</p>)}
      {row.killed_bosses && <p className="text-yellow-400">Has killed bosses this week</p>}
      {row.note && <p className="text-gray-300 whitespace-pre-line break-words">“{row.note}”</p>}
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </li>
  )
}

/** Somebody gets the spot of somebody else, in one step. */
function Swap({ row, going, isPending, onSwap }: { row: TableRow; going: TableRow[]; isPending: boolean; onSwap: (leaves: string) => void }) {
  const [leaves, setLeaves] = useState('')
  if (going.length === 0) return null
  return (
    <span className="flex items-center gap-2 min-w-0 max-w-full">
      <select aria-label={`Accept ${row.name} instead of`} className="select !w-auto min-w-0 max-w-[12rem] min-h-[44px]" value={leaves} onChange={(e) => setLeaves(e.target.value)}>
        <option value="">Instead of...</option>
        {going.map((one) => <option key={one.booster_id} value={one.booster_id}>{one.name}</option>)}
      </select>
      <button type="button" disabled={!leaves || isPending} className={`${BUTTON} bg-gray-700 hover:bg-gray-600`} onClick={() => onSwap(leaves)}>Swap</button>
    </span>
  )
}

/** The other specializations that somebody can play with the character that they brought. */
function Spec({ row, isPending, onChange }: { row: TableRow; isPending: boolean; onChange: (spec: string) => void }) {
  const specs = useClasses().find(({ key }) => key === row.character_class)?.specs ?? []
  if (specs.length < 2) return null
  return (
    <select aria-label={`What ${row.name} plays`} className="select !w-auto min-w-0 max-w-full min-h-[44px]" value={row.spec} disabled={isPending} onChange={(e) => onChange(e.target.value)}>
      {specs.map(({ key, name, role }) => <option key={key} value={key}>{name} · {GAME_ROLE_LABELS[role]}</option>)}
    </select>
  )
}

/** Who waits, who goes and who is out, for the leader and for the admins: the same table for both. */
export default function RunTable({ crew, number }: { crew: RunCrew; number: string }) {
  const [out, setOut] = useState<TableRow | null>(null)
  const change = useCrewChange(number)
  const table = crew.table ?? []
  const going = table.filter((row) => row.status === 'accepted')
  const waiting = table.filter((row) => row.status === 'applied')
  const others = table.filter((row) => row.status !== 'accepted' && row.status !== 'applied')
  const canChange = crew.run.status === 'scheduled'
  const isFull = crew.spots_taken >= crew.run.boosters

  const accept = (row: TableRow) => (
    <>
      <button
        type="button" disabled={isFull || change.isPending} className={`${BUTTON} bg-green-600 hover:bg-green-500 text-white`}
        onClick={() => change.mutate(() => crewApi.accept(number, row.booster_id))}
      >
        Accept
      </button>
      <Swap
        row={row} going={going.filter((one) => !one.is_leader)} isPending={change.isPending}
        onSwap={(leaves) => change.mutate(() => crewApi.accept(number, row.booster_id, leaves))}
      />
    </>
  )

  return (
    <>
      <Section
        name="Waiting"
        note={canChange && isFull && waiting.length > 0 && 'Every spot is taken: swap somebody, or take them out first.'}
      >
        {waiting.length === 0 ? <p className="text-sm text-gray-400">Nobody waits for an answer.</p> : (
          <ul className="space-y-2">
            {waiting.map((row) => (
              <Person key={row.booster_id} row={row}>
                {canChange && (
                  <>
                    {accept(row)}
                    <button
                      type="button" disabled={change.isPending} className={`${BUTTON} text-red-400 hover:bg-red-500/10`}
                      onClick={() => change.mutate(() => crewApi.decline(number, row.booster_id))}
                    >
                      Decline
                    </button>
                  </>
                )}
              </Person>
            ))}
          </ul>
        )}
      </Section>
      <Section name="In the run">
        {going.length === 0 ? <p className="text-sm text-gray-400">Nobody yet.</p> : (
          <ul className="space-y-2">
            {going.map((row) => (
              <Person key={row.booster_id} row={row}>
                {canChange && (
                  <>
                    <Spec row={row} isPending={change.isPending} onChange={(spec) => change.mutate(() => crewApi.changeSpec(number, row.booster_id, spec))} />
                    {!row.is_leader && (
                      <button type="button" disabled={change.isPending} className={`${BUTTON} text-red-400 hover:bg-red-500/10`} onClick={() => setOut(row)}>Take out</button>
                    )}
                  </>
                )}
              </Person>
            ))}
          </ul>
        )}
      </Section>
      {others.length > 0 && (
        <Section name="Out of the run">
          <ul className="space-y-2">
            {others.map((row) => <Person key={row.booster_id} row={row}>{canChange && row.status === 'declined' && accept(row)}</Person>)}
          </ul>
        </Section>
      )}
      <ConfirmAction
        isOpen={out !== null}
        onCancel={() => setOut(null)}
        onConfirm={() => out && change.mutate(() => crewApi.decline(number, out.booster_id), { onSettled: () => setOut(null) })}
        title="Take out"
        message={`Take ${out?.name} out of ${crew.run.name}? They hear that they are out and are not paid. You can accept them again later.`}
        confirmLabel="Take out"
        variant="danger"
        isPending={change.isPending}
      />
    </>
  )
}
