import Avatar from '../Avatar'
import type { Order, OrderBooster } from '../../services/api'
import { formatGold, goldColor } from '../../utils/format'
import { isCurrentBooster } from '../../utils/orderBoosters'
import { teamStatusToShow } from '../../utils/status'
import { GAME_ROLE_LABELS } from '../../utils/wow-constants'
import BlockTitle from '../ui/BlockTitle'
import StatusBadge from '../ui/StatusBadge'

/** What a booster earns with an order, once it is known, and if they have it. They are owed it once it is done, and nothing if it was cancelled. */
export function BoosterGold({ place, order }: { place: OrderBooster; order: Pick<Order, 'status'> }) {
  const state = place.payment_status === 'paid' ? 'confirmed' : order.status === 'completed' ? 'pending' : order.status !== 'cancelled' && 'not_done'
  return (
    <span className="flex items-center gap-3 shrink-0 ml-auto">
      {place.payout_amount != null && <span className={`text-sm font-medium ${goldColor(place.payout_amount)}`}>{formatGold(place.payout_amount)}</span>}
      {state && <StatusBadge kind="earning" status={state} />}
    </span>
  )
}

/** Who does an order, for the admins: one row for each booster, with their name, their role, their gold and if it is paid. Nothing
 *  if nobody does it. While a team can be changed, its panel says the same (TeamPanel). `title` is for a panel next to a list, whose parts have
 *  smaller names than the panel. */
export default function OrderBoosters({ order, title }: { order: Order; title?: string }) {
  const places = (order.order_boosters ?? []).filter(isCurrentBooster).sort((a, b) => Number(b.role === 'lead') - Number(a.role === 'lead'))
  const isTeam = order.required_boosters > 1
  if (!isTeam && !places.length && !order.booster_id) return null
  const state = teamStatusToShow(order)
  const joined = places.filter(({ status }) => status !== 'invited').length
  const name = isTeam ? 'Team' : 'Booster'

  return (
    <section>
      {title ? <h3 id="order-boosters" className={title}>{name}</h3> : <BlockTitle id="order-boosters">{name}</BlockTitle>}
      {isTeam && (
        <div className="flex items-center gap-3 mb-3 text-sm text-gray-400">
          {joined}/{order.required_boosters} boosters {state && <StatusBadge kind="assembly" status={state} />}
        </div>
      )}
      <ul aria-labelledby="order-boosters" className="space-y-2">
        {places.map((place) => {
          // The API calls whoever does an order alone its leader too, and they lead nobody
          const role = [isTeam && place.role === 'lead' && 'Leader', place.plays && GAME_ROLE_LABELS[place.plays]].filter(Boolean).join(' · ')
          return (
            <Row key={place.id} name={place.booster_discord_username} avatar={place.booster_discord_avatar} role={role}>
              {place.status === 'invited' ? <StatusBadge kind="place" status="invited" /> : <BoosterGold place={place} order={order} />}
            </Row>
          )
        })}
        {/* From before the boosters of an order had a place in it */}
        {!places.length && order.booster_id && <Row name={order.booster_discord_username} avatar={order.booster_discord_avatar} />}
      </ul>
    </section>
  )
}

function Row({ name, avatar, role, children }: { name?: string | null; avatar?: string | null; role?: string; children?: React.ReactNode }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 bg-wow-accent/40 rounded-lg px-3 py-2">
      <div className="flex flex-1 basis-40 items-center gap-2 min-w-0">
        <Avatar src={avatar} name={name} className="w-6 h-6 text-xs" />
        <div className="min-w-0">
          <div className="text-sm break-words">{name ?? 'Unknown'}</div>
          {role && <div className="text-xs text-gray-400">{role}</div>}
        </div>
      </div>
      {children}
    </li>
  )
}
