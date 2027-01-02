import { counted, formatGold, goldColor } from '../../utils/format'
import { useQuery } from '@tanstack/react-query'
import { Link, useLocation } from 'react-router'
import { advertiserApi } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import TierBadge from './TierBadge'
import { parseDiscordRoles } from '../../utils/discord'
import { hasRole } from '../../services/api/auth'
import { ROUTES } from '../../constants/routes'
import { stateOf } from '../../utils/status'

/** One line in every page of the panel: their tier with what it gives, what they wait for, and what they owe if they owe something. */
function AdvertiserStatsBar() {
  const { isAuthenticated, user } = useAuth()
  const { pathname } = useLocation()

  const hasAccess = isAuthenticated && (
    hasRole(user, 'advertiser') || hasRole(user, 'admin') ||
    parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID)
  )

  const { data: earningsData } = useQuery({
    queryKey: ['advertiser-earnings'],
    queryFn: () => advertiserApi.getEarnings(),
    enabled: hasAccess,
  })

  const { data: tierData, isLoading, isFetched } = useQuery({
    queryKey: ['advertiser-tier'],
    queryFn: () => advertiserApi.getTierProgress(),
    enabled: hasAccess,
    refetchInterval: 30000,
  })

  const earnings = earningsData?.data
  const tier = tierData?.data
  // Only the first time: one that failed is asked for again every half a minute, and the page would jump each time
  const isFirstLoad = isLoading && !isFetched

  const owes = earnings?.owes ?? 0
  // The gold of their customers that no admin has yet
  const { gold, orders } = earnings?.to_hand_over ?? { gold: 0, orders: 0 }
  // Each one opens the page that says what to do
  const debts = [
    ...(owes > 0 ? [{ name: 'You owe', what: formatGold(owes), to: ROUTES.advertiserEarnings }] : []),
    ...(orders > 0 ? [{ name: 'To hand over', what: `${formatGold(gold)}, ${counted(orders, 'order')}`, to: ROUTES.advertiserOrders }] : []),
  ]

  // My Orders has it with the other two totals
  const waits = !!earnings && !owes && pathname !== ROUTES.advertiserOrders
  // What cannot be read is not here: Tier Progress says it, with its button
  if (!tier && !isFirstLoad && !waits && debts.length === 0) return null

  return (
    <div className="px-6 py-2 border-b border-wow-accent/30 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
      <section aria-label="Your commission" className="flex flex-wrap items-center gap-3 text-gray-400">
        {tier ? (
          <>
            <TierBadge tier={tier.current_tier_display} color={tier.current_color} size="sm" />
            <span>{tier.current_rate_display} commission</span>
          </>
        ) : isFirstLoad && <span className="h-6 w-32 rounded bg-wow-accent animate-pulse" aria-hidden="true" />}
        {waits && (
          <span>{stateOf('commission', 'waiting').label} <span className={`font-medium ${goldColor(earnings.unpaid)}`}>{formatGold(earnings.unpaid ?? 0)}</span></span>
        )}
      </section>
      {debts.length > 0 && (
        <ul aria-label="What you owe" className="flex flex-wrap items-center gap-2">
          {debts.map(({ name, what, to }) => (
            <li key={name}>
              <Link to={to} className="inline-flex items-center gap-1 max-md:min-h-[44px] rounded border border-red-500/50 bg-red-500/10 px-2 py-0.5 text-red-400 hover:bg-red-500/20 transition-colors">
                <span>{name}</span> <span className="font-bold">{what}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default AdvertiserStatsBar
