import { useState } from 'react'
import { crewApi, type RunCrew } from '../../services/api'
import { ROUTES } from '../../constants/routes'
import { SEO } from '../../components/SEO'
import { ConfirmAction } from '../../components/admin/shared'
import NotRight from '../../components/raids/NotRight'
import RunHeading from '../../components/raids/RunHeading'
import RunReport from '../../components/raids/RunReport'
import RunTable from '../../components/raids/RunTable'
import SignupForm from '../../components/raids/SignupForm'
import StartRun from '../../components/raids/StartRun'
import { characterOf, paysThem, plays, RunCustomers, RunFacts, RunNeeds, RunPay, RunRoster, Section, WENT } from '../../components/raids/RunFacts'
import { useCrewChange } from '../../hooks/useRunCrew'
import { apiReason } from '../../utils/apiError'
import { stateOf } from '../../utils/status'

const SAYS: Record<string, string> = {
  applied: 'You wait for an answer.',
  accepted: 'You have a spot.',
  declined: 'You were not chosen. You can still be accepted.',
  withdrawn: 'You withdrew. You can sign up again.',
}

const NOT_PAID = 'You did not finish it, by the report of its leader, so you are not paid for it.'
/** Nobody gets in any more. */
const WITHOUT_THEM = { applied: 'You were not in it: nobody else was needed.', declined: 'You were not in it.', withdrawn: 'You withdrew from it.' }
/** Since it started: how they are, and how the run is. */
const IN_THE_NIGHT: Record<string, string> = {
  'accepted in_progress': 'It has started, and you are in it.',
  'left in_progress': 'You left it. If you can play, tell its leader: they can take you back.',
  'absent in_progress': 'You had a spot and you did not come. If you are there, tell its leader: they can take you back.',
  'finished reported': 'You finished it, by the report of its leader.',
  'left reported': NOT_PAID,
  'absent reported': NOT_PAID,
  'finished completed': 'You finished it.',
  'left completed': 'You did not finish it, so you are not paid for it.',
  'absent completed': 'You did not finish it, so you are not paid for it.',
  ...Object.fromEntries(['reported', 'completed'].flatMap((run) => Object.entries(WITHOUT_THEM).map(([mine, says]) => [`${mine} ${run}`, says]))),
}

/** How they are in the run, in a sentence. Discord says the same (_how_they_are in bot/run_buttons.py). */
function howTheyAre({ run, me, is_leader, cannot_sign_up }: RunCrew): string {
  const { status } = me!
  if (run.status === 'cancelled') return `This run is cancelled, ${WENT.includes(status) ? 'so nobody is paid for it.' : 'and your sign-up is over.'}`
  if (is_leader && run.status === 'in_progress') return 'You lead it, and it has started. When it ends, say how it went.'
  const how = IN_THE_NIGHT[`${status} ${run.status}`]
  if (how) return is_leader ? `You lead it. ${how}` : how
  if (is_leader) return 'You lead it.'
  // An admin named them the leader, and it is somebody else now
  if (status === 'declined' && !cannot_sign_up) return 'You are out of the run. You can sign up for it.'
  return SAYS[status] ?? stateOf('signup', status).label
}

/** How somebody is in the run, and what they can do about it. */
function Me({ crew, number, onCorrect }: { crew: RunCrew; number: string; onCorrect: () => void }) {
  const [isAsked, setIsAsked] = useState(false)
  const change = useCrewChange(number), objects = useCrewChange(number, true)
  const me = crew.me!
  const isWaiting = me.status === 'applied', isOpen = ['scheduled', 'in_progress'].includes(crew.run.status)
  const leaves = isWaiting ? 'Withdraw' : "I can't come"
  return (
    <Section name="You">
      <p>{howTheyAre(crew)}</p>
      <p className="text-sm text-gray-400 mt-1 break-words">{plays(me)} · {characterOf(me) ?? 'no character yet'}</p>
      {me.note && <p className="text-sm text-gray-400 mt-1 whitespace-pre-line break-words">“{me.note}”</p>}
      {isOpen && (isWaiting || me.status === 'accepted') && (
        <div className="flex flex-wrap gap-x-5 mt-2">
          {!crew.cannot_sign_up && (
            <button type="button" onClick={onCorrect} className="text-sm text-wow-gold hover:underline min-h-[44px]">Correct it</button>
          )}
          <button type="button" onClick={() => setIsAsked(true)} className="text-sm text-red-400 hover:underline min-h-[44px]">{leaves}</button>
        </div>
      )}
      <NotRight
        runStatus={crew.run.status} canObject={!!crew.can_object} objection={crew.objection ?? null} isPending={objects.isPending}
        error={objects.isError ? apiReason(objects.error, 'It could not be sent. Try again.') : null}
        onSend={(text) => objects.mutate(() => crewApi.isWrong(number, text))}
      />
      <ConfirmAction
        isOpen={isAsked}
        onCancel={() => setIsAsked(false)}
        onConfirm={() => change.mutate(() => crewApi.withdraw(number), { onSettled: () => setIsAsked(false) })}
        title={leaves}
        message={isWaiting ? 'You will not wait for a spot any more.'
          : crew.is_leader ? 'The run will have no leader, and the admins hear it.'
            : `Your spot goes to somebody else, and ${crew.leader ? 'the leader hears' : 'the admins hear'} it.`}
        confirmLabel={leaves}
        cancelLabel="Stay"
        variant="danger"
        isPending={change.isPending}
      />
    </Section>
  )
}

function Run({ crew, number }: { crew: RunCrew; number: string }) {
  const [isCorrecting, setIsCorrecting] = useState(false)
  const isOut = !crew.me || crew.me.status === 'withdrawn' || crew.me.status === 'declined' && !crew.cannot_sign_up
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6 items-start">
      <div className="space-y-4 sm:space-y-6 min-w-0">
        {crew.me && <Me crew={crew} number={number} onCorrect={() => setIsCorrecting(true)} />}
        {crew.can_manage && crew.run.status === 'scheduled' && <StartRun crew={crew} number={number} />}
        <RunReport crew={crew} number={number} />
        <RunFacts crew={crew} />
        {paysThem(crew) && <RunPay crew={crew} />}
        {isCorrecting ? <SignupForm crew={crew} number={number} onDone={() => setIsCorrecting(false)} onCancel={() => setIsCorrecting(false)} />
          : isOut && (crew.cannot_sign_up ? <p className="card p-4 text-yellow-400">{crew.cannot_sign_up}</p> : <SignupForm crew={crew} number={number} />)}
      </div>
      <div className="space-y-4 sm:space-y-6 min-w-0">
        <RunNeeds crew={crew} />
        {crew.table ? <RunTable crew={crew} number={number} /> : crew.crew && <RunRoster crew={crew.crew} />}
        {crew.customers && <RunCustomers customers={crew.customers} isReported={!!crew.report} />}
      </div>
    </div>
  )
}

/** A run for a booster: what it needs and what it pays, how they are in it, and for its leader who waits for an answer. */
export default function BoosterRunPage() {
  return (
    <>
      <SEO title="Raid Run" description="A raid run for its boosters." keywords="" noIndex />
      <RunHeading back={{ to: ROUTES.boosterRaids, label: 'All Runs' }}>{(crew, number) => <Run key={number} crew={crew} number={number} />}</RunHeading>
    </>
  )
}
