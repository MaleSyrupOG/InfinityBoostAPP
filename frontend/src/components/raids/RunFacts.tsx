import type { ReactNode, RefObject } from 'react'
import { Link } from 'react-router'
import type { CrewMember, RunCrew, RunForBooster, SeatForAdmins } from '../../services/api'
import { REGION_LABELS } from '../../types/region'
import { characterOf, formatDuration, formatGold, formatMoment, formatPercent } from '../../utils/format'
import { ITEM_RESULTS, onlyFaction } from '../../utils/status'
import { GAME_ROLE_LABELS, nameOfKey } from '../../utils/wow-constants'

/** "Fire Mage". */
export const plays = ({ character_class, spec }: { character_class: string; spec: string }) => `${nameOfKey(spec)} ${nameOfKey(character_class)}`

/** Who had a spot when it started, or since then: the report has a line for each of them. */
export const WENT = ['accepted', 'finished', 'absent', 'left']

/** What somebody said that is not right. It can be of a report that was corrected since then. Discord says the same (objects in bot/night_buttons.py). */
export const objects = ({ objection, objected_before }: { objection?: string | null; objected_before?: boolean }, isOver = false) =>
  `${objected_before ? 'Did not agree with the report of before' : isOver ? 'Did not agree' : 'Does not agree'}: “${objection}”`

/** Does it pay them, as far as anybody knows? Since its report only who finished it, and nobody if it is cancelled. */
export const paysThem = ({ run, me }: RunForBooster) => (
  ['scheduled', 'in_progress'].includes(run.status) ? !['absent', 'left'].includes(me?.status ?? '') : run.status !== 'cancelled' && me?.status === 'finished'
)

/** What whoever reads it gets. That the leader gets another amount is between them and the admins: the API does not say it to the others. */
export const theirPay = ({ pay, is_leader }: RunForBooster) => (is_leader ? pay.leader : null) ?? pay.share

/** An estimate, until the run is closed. */
export const about = (gold: number) => `~${formatGold(gold)}`

const Fact = ({ name, children }: { name: string; children: ReactNode }) => (
  <div className="flex flex-col sm:flex-row sm:justify-between gap-x-4 py-2 border-b border-midnight-void/40 last:border-0">
    <dt className="text-gray-400 shrink-0">{name}</dt>
    <dd className="sm:text-right break-words min-w-0">{children}</dd>
  </div>
)

/** `place`: a form opens in it (hooks/useInPlace.ts). */
export function Section({ name, note, place, children }: { name: string; note?: ReactNode; place?: RefObject<HTMLDivElement | null>; children: ReactNode }) {
  return (
    <section aria-label={name} ref={place} tabIndex={place && -1} className="card p-4 sm:p-6 min-w-0 scroll-my-4 outline-none">
      <h2 className="font-bold text-lg">{name}</h2>
      {note && <p className="text-sm text-gray-400 mt-1">{note}</p>}
      <div className="mt-3">{children}</div>
    </section>
  )
}

/** When it is and who leads it. */
export function RunFacts({ crew: { run, leader } }: { crew: RunForBooster }) {
  return (
    <Section name="The run">
      <dl>
        <Fact name="Starts">{formatMoment(run.start_at)}</Fact>
        {run.service.estimated_minutes != null && <Fact name="Lasts">{formatDuration(run.service.estimated_minutes)}</Fact>}
        <Fact name="Region">{REGION_LABELS[run.region]}</Fact>
        {onlyFaction(run) && <Fact name="Faction">{onlyFaction(run)}</Fact>}
        <Fact name="Leader">{leader ?? 'Nobody yet'}{leader && run.leader_faction && ` · ${nameOfKey(run.leader_faction)}`}</Fact>
      </dl>
    </Section>
  )
}

/** What it pays at least, before anybody signs up for it. Each one reads what they get. `isForAdmin`: what a booster gets, and the leader. */
export function RunPay({ crew, isForAdmin = false }: { crew: RunForBooster; isForAdmin?: boolean }) {
  const { pay } = crew, gold = isForAdmin ? pay.share : theirPay(crew), left = pay.seats - pay.sold
  if (pay.is_final) {
    return (
      <Section name={isForAdmin ? 'What it pays' : 'Your payout'}>
        <p className="text-wow-gold text-2xl font-black">
          {formatGold(gold)}{isForAdmin && <span className="text-sm font-normal text-gray-400"> for each booster</span>}
        </p>
        <p className="text-sm text-gray-400 mt-1">
          {isForAdmin ? `Its leader gets ${formatGold(pay.leader ?? 0)}. They are paid in Booster Payouts.` : 'An admin sends it to you, and you confirm it in Earnings or in Discord.'}
        </p>
      </Section>
    )
  }
  const isPlayed = ['in_progress', 'reported', 'completed'].includes(crew.run.status)
  return (
    <Section name={isForAdmin ? 'What it pays' : 'Your payout'}>
      {gold > 0 ? (
        <>
          <p className="text-wow-gold text-2xl font-black">
            {about(gold)}{isForAdmin && <span className="text-sm font-normal text-gray-400"> for each booster</span>}
          </p>
          <p className="text-sm text-gray-400 mt-1">
            {crew.run.status === 'completed' ? 'The run is being closed now, and it is final after that.' : isPlayed ? 'With who is in it now. An admin says it when they close the run.' : (
              <>At least. {pay.sold} of {pay.seats} seats {pay.sold === 1 ? 'is' : 'are'} sold.{left > 0 && ' The others count at the cheapest price.'}</>
            )}
          </p>
        </>
      ) : <p>Nothing yet: no seat is sold, and the sales are closed.</p>}
      {isForAdmin && (
        <p className="text-sm text-gray-400 mt-2">
          The leader gets {formatPercent((crew.leader_extra_bp ?? 0) / 100)} of the part of the boosters for organizing it{pay.leader ? `: ${about(pay.leader)} in all` : ''}.
        </p>
      )}
      <p className="text-sm text-gray-400 mt-2">
        It is an estimate until the run is closed: a discount or something that is given back lowers it. Who does not come, or leaves, is not paid.
      </p>
    </Section>
  )
}

/** How many are in, and what is missing. */
export function RunNeeds({ crew: { run, spots_taken, roles, armor_filled } }: { crew: RunForBooster }) {
  return (
    <Section name="Boosters">
      <p className="text-2xl font-black">{spots_taken} of {run.boosters}</p>
      <ul className="mt-3 grid grid-cols-2 gap-2 text-sm">
        {roles.map(({ role, filled, needed }) => (
          <li key={role} className="flex justify-between gap-2 bg-gray-800/50 rounded-lg px-3 py-2">
            <span className="min-w-0">{GAME_ROLE_LABELS[role]}</span>
            <span className={`whitespace-nowrap font-medium ${needed === null ? '' : filled < needed ? 'text-yellow-400' : filled > needed ? 'text-orange-400' : 'text-green-400'}`}>
              {needed === null ? filled : `${filled} of ${needed}`}
            </span>
          </li>
        ))}
      </ul>
      {run.armor && <p className="text-sm text-gray-400 mt-3">{armor_filled} of {run.boosters} wear {run.armor}</p>}
    </Section>
  )
}

/** Who goes, for who goes too. */
export function RunRoster({ crew }: { crew: CrewMember[] }) {
  return (
    <Section name="Who goes">
      <ul className="space-y-2">
        {crew.map((one) => (
          <li key={one.booster_id} className="bg-gray-800/50 rounded-lg px-3 py-2 text-sm break-words">
            <span className="font-semibold">{one.name}</span>{one.is_leader && <span className="text-wow-gold"> · Leader</span>}
            <span className="block text-gray-400">{[plays(one), GAME_ROLE_LABELS[one.role], characterOf(one)].filter(Boolean).join(' · ')}</span>
          </li>
        ))}
      </ul>
    </Section>
  )
}

/** The customers, with what they get and never what they paid. */
export function RunCustomers({ customers, isReported = false }: { customers: NonNullable<RunCrew['customers']>; isReported?: boolean }) {
  return (
    <Section name="Customers">
      {customers.length === 0 ? <p className="text-sm text-gray-400">No seat is taken yet.</p> : (
        <ul className="space-y-2">
          {customers.map((one, n) => (
            <li key={n} className="bg-gray-800/50 rounded-lg px-3 py-2 text-sm break-words">
              <span className="font-semibold">{characterOf(one)}</span>
              <span className="block text-gray-400">
                {[one.character_class && nameOfKey(one.character_class), one.armor && nameOfKey(one.armor), [one.seat, one.item].filter(Boolean).join(' · ')].filter(Boolean).join(' · ')}
              </span>
              {one.other_faction && <span className="block text-yellow-400">{one.other_faction}</span>}
              {one.is_absent && <span className="block text-yellow-400">{isReported ? 'Did not come' : 'Cannot come'}</span>}
              {one.item_result && <span className="block text-gray-300">{ITEM_RESULTS[one.item_result]}</span>}
            </li>
          ))}
        </ul>
      )}
    </Section>
  )
}

/** The seats with their orders, for the admins: which payments wait for one of them, and whose gold has to go back. Of the ones that another admin
 *  writes down it does not say to do it. */
export function RunSeats({ seats }: { seats: SeatForAdmins[] }) {
  // Whoever boosts in the run leaves all of them to somebody else, and a customer only theirs
  const ofAll = seats.every((one) => one.another_writes) ? seats[0]?.another_writes : null
  const how = (one: SeatForAdmins): [string, string] => {
    if (one.to_give_back) return [`${one.is_reserved ? 'Closed' : 'Cancelled'}: ${formatGold(one.to_give_back)} to give back`, 'text-yellow-400']
    if (one.returned) return [`${formatGold(one.returned)} went back`, 'text-gray-300']
    if (one.is_reserved) return ['Reserved', 'text-green-400']
    if (one.no_seat_left) return [`${one.no_seat_left}. ${one.another_writes ? 'Make room for it, or another admin gives its gold back' : 'Give its gold back, or make room for it'}`, 'text-red-400']
    if (one.is_sent) return [`They say that they paid${one.another_writes ? '' : ': check it'}`, 'text-yellow-400']
    return one.gold_paid ? [`Only ${formatGold(one.gold_paid)} of it arrived`, 'text-yellow-400'] : ['Not paid', 'text-gray-400']
  }
  return (
    <Section name="Seats and payments" note="Only the admins read this.">
      {ofAll && <p className="text-sm text-gray-400 mb-3">{ofAll}</p>}
      {seats.length === 0 ? <p className="text-sm text-gray-400">Nobody has ordered a seat.</p> : (
        <ul className="space-y-2">
          {seats.map((one) => {
            const [says, color] = how(one)
            return (
              <li key={one.order_id} aria-label={one.order_number} className="bg-gray-800/50 rounded-lg px-3 py-2 text-sm break-words">
                <div className="flex flex-wrap justify-between gap-x-3">
                  <Link to={`/admin/orders/${one.order_id}`} className="font-semibold text-wow-gold hover:underline">{one.order_number}</Link>
                  <span>{formatGold(one.total_gold)}{one.balance_used > 0 && ` + ${formatGold(one.balance_used)} of balance`}</span>
                </div>
                <span className="block text-gray-400">{[one.customer, characterOf(one), one.seat, one.item].filter(Boolean).join(' · ')}</span>
                <span className={`block ${color}`}>{says}</span>
                {!ofAll && one.another_writes && <span className="block text-gray-400">{one.another_writes}</span>}
              </li>
            )
          })}
        </ul>
      )}
    </Section>
  )
}
