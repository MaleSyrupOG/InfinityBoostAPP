import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useLocation } from 'react-router'
import { ChevronDown, ChevronUp, Shield } from 'lucide-react'
import { toast } from 'sonner'
import { customerApi } from '../../services/api'
import type { CustomerTierProgress, MilestoneProgress } from '../../services/api'
import { QUERY_KEYS } from '../../constants/queryKeys'
import { useWhatCounts } from '../../hooks/useConfig'
import { counted, formatGold, formatPercent } from '../../utils/format'
import TierBadge from '../advertiser/TierBadge'
import { FailedQuery } from '../ui/QueryError'
import TierChanges from './TierChanges'

/** What an address of My Orders opens: the notices of a milestone use the first one, and the old address of the history sends to the other. */
export type RewardsSection = 'milestones' | 'tier-history'

function MilestoneItem({ milestone, completedOrders }: { milestone: MilestoneProgress; completedOrders: number }) {
  const progress = milestone.is_achieved
    ? 100
    : Math.min(100, Math.max(0, (completedOrders / milestone.order_threshold) * 100))

  const rewardLabel = milestone.reward_type === 'bonus_gold'
    ? `${formatGold(milestone.reward_value)} bonus`
    : milestone.reward_type === 'discount_code'
    ? `${formatPercent(milestone.reward_value)} code`
    : 'Recognition'

  return (
    <div
      className={`rounded-lg p-3 border text-center transition-all ${
        milestone.is_achieved
          ? 'border-wow-gold/50 bg-wow-gold/5'
          : 'border-gray-700 bg-wow-card/50'
      }`}
    >
      <div className="text-2xl mb-1">{milestone.icon}</div>
      <div className={`text-sm font-bold ${milestone.is_achieved ? 'text-wow-gold' : 'text-gray-300'}`}>
        {milestone.label}
      </div>
      <div className="text-xs text-gray-500 mt-0.5">
        {counted(milestone.order_threshold, 'order')}
      </div>

      {/* Progress bar */}
      <div
        className="h-1.5 bg-gray-700 rounded-full mt-2 overflow-hidden"
        role="meter"
        aria-label={`Progress to ${milestone.label}`}
        aria-valuenow={progress}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div
          className={`h-full rounded-full transition-all duration-500 ${
            milestone.is_achieved ? 'bg-wow-gold' : 'bg-gray-500'
          }`}
          style={{ width: `${progress}%` }}
        />
      </div>

      <div className="text-xs mt-1.5">
        {milestone.is_achieved ? (
          <span className="text-wow-gold">Achieved!</span>
        ) : (
          <span className="text-gray-500">{milestone.orders_remaining} to go</span>
        )}
      </div>

      <div className={`text-xs mt-0.5 ${milestone.reward_type === 'bonus_gold' ? 'text-wow-gold/70' : 'text-gray-500'}`}>
        {rewardLabel}
      </div>
    </div>
  )
}

/** They go up while the page is open: it says so. */
function usePromotion(tier: CustomerTierProgress | undefined): boolean {
  const [isNew, setIsNew] = useState(false)
  const before = useRef<string>(undefined)

  useEffect(() => {
    if (!tier) return
    const order = tier.tier_benefits.map((one) => one.tier)
    const wentUp = before.current !== undefined && order.indexOf(tier.current_tier) > order.indexOf(before.current)
    before.current = tier.current_tier
    if (!wentUp) return
    setIsNew(true)
    toast.success(
      `Congratulations! You've reached ${tier.current_tier_display} tier! You now get ${formatPercent(tier.current_discount)} off all orders.`,
      {
        icon: <Shield size={20} style={{ color: tier.current_color }} />,
        style: { borderLeft: `4px solid ${tier.current_color}` },
        duration: 6000,
      }
    )
  }, [tier])
  useEffect(() => {
    if (!isNew) return
    const timer = setTimeout(() => setIsNew(false), 3000)
    return () => clearTimeout(timer)
  }, [isNew])

  return isNew
}

function AllTiers({ tier }: { tier: CustomerTierProgress }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3">
      {tier.tier_benefits.map((b) => (
        <div
          key={b.tier}
          className={`rounded-lg p-3 border text-center ${
            b.is_current
              ? 'border-2'
              : b.is_next
              ? 'border-dashed'
              : 'border-gray-700'
          }`}
          style={{
            borderColor: b.is_current || b.is_next ? b.color : undefined,
            backgroundColor: b.is_current ? `${b.color}10` : undefined,
          }}
        >
          <div className="font-bold text-sm" style={{ color: b.color }}>
            {b.display_name}
          </div>
          <div className="text-gray-300 text-sm mt-1">
            {b.discount_percentage > 0 ? `${formatPercent(b.discount_percentage)} off` : 'No discount'}
          </div>
          <div className="text-gray-500 text-xs mt-1">
            {b.min_completed_orders}+ orders
          </div>
          {b.is_current && <div className="text-xs text-gray-400 mt-1">Current</div>}
          {b.is_next && <div className="text-xs text-gray-400 mt-1">Next</div>}
        </div>
      ))}
    </div>
  )
}

const OPENS = 'inline-flex items-center gap-1 min-h-[44px] text-sm text-wow-gold hover:text-wow-gold/80 transition-colors'

/** What the completed orders of a customer give them: their tier, with what is left for the next one, and the milestones with their balance.
 *  `section`: what the address asks for. It is shown once what is over the card is there (`isSettled`), which would push it away. */
export default function RewardsCard({ section, isSettled }: { section?: RewardsSection; isSettled: boolean }) {
  const [opened, setOpened] = useState<'tiers' | 'changes' | null>(null)
  const { key: visit } = useLocation()
  const milestonesPart = useRef<HTMLDivElement>(null), tierPart = useRef<HTMLDivElement>(null)

  const tierQuery = useQuery({
    queryKey: QUERY_KEYS.customerTier,
    queryFn: () => customerApi.getTierProgress(),
    refetchInterval: 30000,
  })
  const milestonesQuery = useQuery({
    queryKey: ['customer-milestones'],
    queryFn: () => customerApi.getMilestones(),
    staleTime: 60 * 1000,
  })
  const { data: balance } = useQuery({
    queryKey: ['loyalty-balance'],
    queryFn: () => customerApi.getLoyaltyBalance(),
  })
  const tier = tierQuery.data?.data, milestones = milestonesQuery.data?.data
  const isNew = usePromotion(tier), whatCounts = useWhatCounts()

  useEffect(() => {
    if (section === 'tier-history') setOpened('changes')
  }, [section, visit])
  // Once for each visit: whoever looks for something in their orders after that stays with them
  const isThere = isSettled && !tierQuery.isLoading && !milestonesQuery.isLoading, shownFor = useRef<string>(undefined)
  useEffect(() => {
    if (!section || !isThere || shownFor.current === visit) return
    shownFor.current = visit
    const part = section === 'milestones' ? milestonesPart.current : tierPart.current
    part?.scrollIntoView({ block: 'start', behavior: 'instant' })
    part?.focus({ preventScroll: true })
  }, [section, visit, isThere])

  const button = (what: 'tiers' | 'changes', says: string, hides: string) => (
    <button type="button" onClick={() => setOpened(opened === what ? null : what)} aria-expanded={opened === what} className={OPENS}>
      {opened === what ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
      {opened === what ? hides : says}
    </button>
  )

  return (
    <section aria-labelledby="rewards-title" className="card p-4 sm:p-6 space-y-6">
      <div ref={tierPart} tabIndex={-1} className="space-y-4 scroll-mt-20 outline-none">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <h2 id="rewards-title" className="text-lg sm:text-xl font-bold">Rewards</h2>
          {tier && (
            <p className="text-sm text-gray-400">
              {counted(tier.completed_orders, 'completed order')}{tier.completed_orders > 0 && `, worth ${formatGold(tier.total_gold_spent)}`}
            </p>
          )}
        </div>
        {whatCounts && (
          <p className="text-sm text-gray-400">
            {whatCounts}{tier && tier.orders_that_count < tier.completed_orders && ` You have ${tier.orders_that_count || 'none'} of them.`}
          </p>
        )}

        {tierQuery.isLoadingError ? <FailedQuery query={tierQuery} what="your loyalty tier" />
          : !tier ? <div className="h-16 bg-wow-accent rounded-lg animate-pulse" aria-hidden="true" /> : (
            <>
              <div className="flex flex-col md:flex-row md:items-center gap-4">
                <div className="flex items-center gap-4 shrink-0">
                  <TierBadge tier={tier.current_tier_display} color={tier.current_color} size="lg" animate={isNew} />
                  <span className="text-lg font-bold text-white">
                    {tier.current_discount > 0 ? `${formatPercent(tier.current_discount)} discount` : 'No discount yet'}
                  </span>
                </div>
                {tier.next_tier ? (
                  <div className="flex-1 space-y-2">
                    <p className="text-sm text-gray-300 md:text-right">{counted(tier.orders_left ?? 0, 'more completed order')} to {tier.next_tier_display}</p>
                    <div
                      role="meter" aria-label="Progress to the next tier" aria-valuenow={Math.round(tier.orders_progress_pct)} aria-valuemin={0} aria-valuemax={100}
                      className="h-3 bg-midnight-deep/80 rounded-full overflow-hidden"
                    >
                      <div className="h-full rounded-full transition-all duration-500" style={{ width: `${tier.orders_progress_pct}%`, backgroundColor: tier.current_color }} />
                    </div>
                  </div>
                ) : <p className="flex-1 text-sm text-gray-300 md:text-right">You have the highest tier.</p>}
              </div>
              <div className="flex flex-wrap gap-x-6">
                {button('tiers', 'View all tiers', 'Hide all tiers')}
                {button('changes', 'Tier changes', 'Hide tier changes')}
              </div>
              {opened === 'tiers' && <AllTiers tier={tier} />}
              {opened === 'changes' && <TierChanges tiers={tier.tier_benefits} />}
            </>
          )}
      </div>

      <div ref={milestonesPart} tabIndex={-1} className="space-y-4 scroll-mt-20 outline-none">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <h3 className="font-bold text-white">Milestones</h3>
          <p className="flex flex-wrap gap-x-4 text-sm text-gray-400">
            {balance && <span>Balance: <span className="text-wow-gold font-medium">{formatGold(balance.data.balance)}</span></span>}
            {milestones && <span>{milestones.available_milestones.filter((one) => one.is_achieved).length}/{milestones.available_milestones.length} achieved</span>}
          </p>
        </div>
        {milestonesQuery.isLoadingError ? <FailedQuery query={milestonesQuery} what="your milestones" />
          : !milestones ? <div className="h-24 bg-wow-accent rounded-lg animate-pulse" aria-hidden="true" /> : (
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
              {milestones.available_milestones.map((m) => (
                <MilestoneItem key={m.milestone} milestone={m} completedOrders={milestones.orders_that_count} />
              ))}
            </div>
          )}
      </div>
    </section>
  )
}
