import type { ReactNode } from 'react'
import Fact from '../../../components/ui/Fact'
import { categoryName, type AssignedOrder, type Order, type QueueOrder, type TeamNeeded } from '../../../services/api'
import { characterIn, formatDuration, orderPrice, payoutEach } from '../../../utils/format'
import { whatTheyWrote } from '../../../utils/notes'
import { formatLocalTime } from '../../../utils/orderTime'
import { soldAs } from '../../../utils/status'
import { rolesText } from '../../../utils/team'
import { GAME_ROLE_LABELS, nameOfKey } from '../../../utils/wow-constants'

type OfABooster = Order | QueueOrder | AssignedOrder

/** The number of an order over what was bought, with its state at the other side. */
export function OrderHeading({ order, children }: { order: OfABooster; children?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 mb-4">
      <div className="min-w-0 break-words">
        <h2 className="text-xl font-bold">{order.order_number}</h2>
        <p className="text-gray-400">{soldAs(order)}</p>
      </div>
      {children}
    </div>
  )
}

/** A long value goes on in the next line between two things, and not in the middle of one: "2 Melee DPS", "(EU Horde)". */
const NO_BREAK = '\u00a0'
const inWholeRoles = (roles: string) => roles.replace(/(\w) /g, `$1${NO_BREAK}`)

interface OrderFactsProps {
  order: OfABooster & Partial<TeamNeeded> & Pick<Order, 'my_role' | 'service'>
  /** What this booster gets for it. Each list of the API calls it in its own way. */
  payout: number
  /** The panel of its team is under it, and says who has each place. */
  hasTeamPanel?: boolean
}

/** What a booster reads of an order, the same and in the same order before its roll, while it is open and once it is theirs. */
export default function OrderFacts({ order, payout, hasTeamPanel = false }: OrderFactsProps) {
  const isTeam = order.required_boosters > 1, roles = isTeam ? order.required_roles ?? ('role_template_override' in order ? order.role_template_override : null) : null
  const category = order.service_category ?? order.service?.category, minutes = order.estimated_minutes ?? order.service?.estimated_minutes
  const notes = whatTheyWrote(order.notes)
  const facts: [string, ReactNode][] = [
    ['Your Payout', <span className="font-medium text-wow-gold">{payoutEach(payout, order.required_boosters)}</span>],
    ['Total', <span className={order.needs_price ? 'text-purple-400' : 'text-wow-gold'}>{orderPrice(order)}</span>],
    ['Category', category && categoryName(category)],
    ['Lasts', minutes != null && formatDuration(minutes)],
    ['Team', isTeam && !hasTeamPanel && `${order.places_taken ?? 0} of ${order.required_boosters} places taken`],
    ['Roles', inWholeRoles(rolesText(roles))],
    ['Still Free', isTeam && !hasTeamPanel && !!order.places_taken && inWholeRoles(rolesText(order.free_roles))],
    ['Your Role', !hasTeamPanel && order.my_role && GAME_ROLE_LABELS[order.my_role]],
    ['Character', characterIn({ name: order.character_name, realm: order.character_realm, region: order.region, faction: order.faction }).replace(/ (\w+\))$/, `${NO_BREAK}$1`)],
    ['Class', order.character_class && nameOfKey(order.character_class)],
    ['Requested Time', order.scheduled_for && formatLocalTime(order.scheduled_for)],
    ['Created', formatLocalTime(order.created_at)],
  ]
  return (
    <dl className="grid grid-cols-1 xl:grid-cols-2 gap-x-10 gap-y-2 text-sm">
      {facts.map(([name, says]) => says && <Fact key={name} name={name}>{says}</Fact>)}
      {notes && (
        <div className="xl:col-span-2 mt-1">
          <dt className="text-gray-400">Notes</dt>
          <dd className="mt-1 p-3 bg-midnight-void/50 rounded text-gray-300 break-words">{notes}</dd>
        </div>
      )}
    </dl>
  )
}
