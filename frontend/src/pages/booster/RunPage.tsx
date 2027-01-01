import { useState, type Ref } from 'react'
import { crewApi, type RunCrew } from '../../services/api'
import { ROUTES } from '../../constants/routes'
import { SEO } from '../../components/SEO'
import { ConfirmAction } from '../../components/admin/shared'
import NotRight from '../../components/raids/NotRight'
import RunHeading from '../../components/raids/RunHeading'
import RunNight from '../../components/raids/RunNight'
import RunTable from '../../components/raids/RunTable'
import SignupForm from '../../components/raids/SignupForm'
import { paysThem, plays, RunCustomers, RunFacts, RunNeeds, RunPay, RunRoster, Section, WENT } from '../../components/raids/RunFacts'
import { useInPlace } from '../../hooks/useInPlace'
import { useCrewChange } from '../../hooks/useRunCrew'
import { apiReason } from '../../utils/apiError'
import { characterOf } from '../../utils/format'
import { stateOf } from '../../utils/status'

const SAYS: Record<string, string> = {
  applied: 'You wait for an answer.',
  accepted: 'You have a spot.',
  declined: 'You were not chosen. You can still be accepted.',
  withdrawn: 'You withdrew.',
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
function howTheyAre({ run, me, is_leader, cannot_sign_up, kept_out }: RunCrew): string {
  const { status } = me!
  if (run.status === 'cancelled') return `This run is cancelled, ${WENT.includes(status) ? 'so nobody is paid for it.' : 'and your sign-up is over.'}`
  if (kept_out) return 'You are not in it.'  // why is said under it, and their leader cannot take them
  if (is_leader && run.status === 'in_progress') return 'You lead it, and it has started. When it ends, say how it went.'
  const how = IN_THE_NIGHT[`${status} ${run.status}`]
  if (how) return is_leader ? `You lead it. ${how}` : how
  if (is_leader) return 'You lead it.'
  // An admin named them the leader, and it is somebody else now
  if (status === 'declined' && !cannot_sign_up) return 'You are out of the run. You can sign up for it.'
  return SAYS[status] ?? stateOf('signup', status).label
}

const isGoing = ({ run }: RunCrew) => ['scheduled', 'in_progress'].includes(run.status)
/** They wait for a spot or have one, in a run that is not over. */
const isInLine = (crew: RunCrew) => isGoing(crew) && ['applied', 'accepted'].includes(crew.me?.status ?? '')
/** They never signed up, or they can do it again. */
const isOut = ({ me, cannot_sign_up }: RunCrew) => !me || me.status === 'withdrawn' || me.status === 'declined' && !cannot_sign_up
const canWrite = (crew: RunCrew) => !crew.cannot_sign_up && (isInLine(crew) || isOut(crew))

/** How somebody is in the run, and what they can do about it. `isLost`: the run took the form away with what they had written. */
function Me({ crew, number, isLost, button, onWrite }: {
  crew: RunCrew; number: string; isLost: boolean; button: Ref<HTMLButtonElement>; onWrite: () => void
}) {
  const [isAsked, setIsAsked] = useState(false)
  const change = useCrewChange(number), objects = useCrewChange(number, true)
  const { me, cannot_sign_up: whyNot } = crew
  const isWaiting = me?.status === 'applied', isNew = isOut(crew), writes = canWrite(crew), character = me && characterOf(me)
  const leaves = isWaiting ? 'Withdraw' : "I can't come"
  // Who signed up before anybody asked for their faction has none
  const missing = !writes || isNew ? null : !character ? 'character' : me?.faction === null ? 'faction' : null
  return (
    <Section name="You">
      {me ? <p>{howTheyAre(crew)}</p> : !whyNot && <p>You are not in it.</p>}
      {me && <p className="text-sm text-gray-400 mt-1 break-words">{plays(me)}{missing !== 'character' && ` · ${character ?? 'no character yet'}`}</p>}
      {me?.note && <p className="text-sm text-gray-400 mt-1 whitespace-pre-line break-words">“{me.note}”</p>}
      {missing === 'character' && <p className="text-yellow-400 mt-2">Write your character, so that the others know whom to look for.</p>}
      {missing === 'faction' && <p className="text-yellow-400 mt-2">Say the faction of your character: the game may not let Alliance and Horde invite each other.</p>}
      {isLost ? <p role="alert" className="text-yellow-400 mt-2">What you wrote was not saved. {whyNot}</p>
        : (isNew || crew.kept_out) && whyNot && (!me || isGoing(crew)) && <p className={me ? 'text-yellow-400 mt-2' : 'text-yellow-400'}>{whyNot}</p>}
      {(writes || isInLine(crew)) && (
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 mt-2">
          {/* The same button also once it says something else, so that whoever wrote is still on it */}
          {writes && (
            <button
              ref={button} type="button" onClick={onWrite}
              className={isNew || missing ? 'btn-primary min-h-[44px]' : 'text-sm text-wow-gold hover:underline min-h-[44px]'}
            >
              {isNew ? 'Sign up' : missing ? `Add your ${missing}` : 'Edit'}
            </button>
          )}
          {isInLine(crew) && (
            <button type="button" onClick={() => setIsAsked(true)} className="text-sm text-red-400 hover:underline min-h-[44px]">{leaves}</button>
          )}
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
          : crew.is_leader ? 'The run will have no leader, and the admins are told.'
            : `Your spot goes to somebody else, and ${crew.leader ? 'the leader is' : 'the admins are'} told.`}
        confirmLabel={leaves}
        cancelLabel="Stay"
        variant="danger"
        isPending={change.isPending}
      />
    </Section>
  )
}

/** The card of whoever reads the run. It turns into their form and back, so what the run is and what it pays are still there to read. */
function You({ crew, number }: { crew: RunCrew; number: string }) {
  const form = useInPlace({ isPossible: canWrite(crew) }), change = useCrewChange(number, true)
  const write = () => {
    change.reset()
    form.open()
  }
  return (
    <div ref={form.place} tabIndex={-1} className="scroll-my-4 outline-none">
      {form.isOpen ? <SignupForm crew={crew} number={number} isNew={isOut(crew)} change={change} ref={form.form} onDone={form.close} />
        : <Me crew={crew} number={number} isLost={form.isCut && !change.isPending && !change.isSuccess} button={form.button} onWrite={write} />}
    </div>
  )
}

function Run({ crew, number }: { crew: RunCrew; number: string }) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6 items-start">
      <div className="space-y-4 sm:space-y-6 min-w-0">
        <You crew={crew} number={number} />
        <RunNight crew={crew} number={number} />
        <RunFacts crew={crew} />
        {paysThem(crew) && <RunPay crew={crew} />}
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
