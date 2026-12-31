import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronUp } from 'lucide-react'
import { advertiserApi } from '../../services/api'
import { useWhatCounts } from '../../hooks/useConfig'
import { formatPercent } from '../../utils/format'
import Meter from '../ui/Meter'
import { FailedQuery } from '../ui/QueryError'
import TierBadge from './TierBadge'

/** A part of one, with the decimals that an admin can write in the rule. */
const percentage = (part: number) => formatPercent(Math.round(part * 10_000) / 100)

/** What the next tier asks for, and how much of it there is. */
function Goal({ name, says, percent, color }: { name: string; says: string; percent: number; color: string }) {
  return (
    <div className="space-y-1.5">
      <div className="flex justify-between gap-3 text-sm">
        <span className="text-gray-400">{name}</span>
        <span className="text-gray-300 font-medium shrink-0 whitespace-nowrap">{says}</span>
      </div>
      <Meter label={name} percent={percent} color={color} />
    </div>
  )
}

function TierCardSkeleton() {
  return (
    <div className="card p-4 sm:p-6 animate-pulse space-y-4">
      <div className="flex items-center gap-4">
        <div className="h-10 w-28 bg-wow-accent rounded-lg" />
        <div className="h-6 w-20 bg-wow-accent rounded" />
      </div>
      <div className="space-y-3">
        <div className="h-3 bg-wow-accent rounded-full" />
        <div className="h-3 bg-wow-accent rounded-full" />
      </div>
    </div>
  )
}

/** How far they are from the next tier. Only in Tier Progress: the other pages have the line of AdvertiserStatsBar, which reads it again. */
function TierCard() {
  const [showBenefits, setShowBenefits] = useState(false)
  const whatCounts = useWhatCounts()

  const query = useQuery({
    queryKey: ['advertiser-tier'],
    queryFn: () => advertiserApi.getTierProgress(),
  })

  const tier = query.data?.data

  if (query.isLoading) return <TierCardSkeleton />

  if (query.isLoadingError) return <FailedQuery query={query} what="your tier" />
  if (!tier) return null

  const isMaxTier = tier.next_tier === null
  const benefits = tier.tier_benefits ?? []
  const isHighest = benefits[benefits.length - 1]?.is_current

  return (
    <div role="region" aria-label="Your tier status" className="card p-4 sm:p-6 space-y-4">
      {/* Header. The menu of the panel leaves no room for both on a tablet */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        {/* Left: Badge + Rate */}
        <div className="flex items-center gap-4">
          <TierBadge tier={tier.current_tier_display} color={tier.current_color} size="lg" />
          <p className="text-lg font-bold">{tier.current_rate_display} of the gold paid</p>
        </div>

        {/* Right: Progress bars, if orders lead to another tier */}
        {!isMaxTier && (
          <div className="flex-1 lg:max-w-md space-y-3">
            <p className="text-sm text-gray-400">Next tier: <span className="text-white font-medium">{tier.next_tier_display}</span></p>
            <Goal
              name="Completed orders in 30 days" says={`${tier.orders_30d} of ${tier.next_tier_orders_required ?? 0}`}
              percent={tier.orders_progress_pct} color={tier.current_color}
            />
            {!!tier.next_tier_completion_required && (
              <Goal // "87.5% of 85%" would be a part of it
                name="Completion rate" percent={tier.completion_progress_pct} color={tier.current_color}
                says={`${tier.completion_rate === null ? '—' : percentage(tier.completion_rate)} (${percentage(tier.next_tier_completion_required)} needed)`}
              />
            )}
          </div>
        )}
      </div>

      {isMaxTier ? (
        <p className="text-gray-400 text-sm">
          {isHighest ? 'You have the highest tier.' : 'You have the highest tier that orders lead to. An admin gives the ones above.'}
        </p>
      ) : whatCounts && <p className="text-sm text-gray-400">{whatCounts}</p>}

      {/* View all tiers */}
      <button
        type="button"
        onClick={() => setShowBenefits((prev) => !prev)}
        aria-expanded={showBenefits}
        className="inline-flex items-center gap-1 min-h-[44px] text-sm text-wow-gold hover:text-wow-gold/80 transition-colors"
      >
        {showBenefits ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        {showBenefits ? 'Hide All Tiers' : 'View All Tiers'}
      </button>

      {showBenefits && (
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3">
          {benefits.map((b) => (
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
              <div className="text-gray-300 text-sm mt-1">{b.commission_rate_display}</div>
              <div className="text-xs text-gray-500 mt-1">{b.how_to_reach}</div>
              {b.is_current && <div className="text-xs text-gray-400 mt-1">Current</div>}
              {b.is_next && <div className="text-xs text-gray-400 mt-1">Next</div>}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export default TierCard
