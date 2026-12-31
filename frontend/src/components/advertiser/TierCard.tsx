import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronUp } from 'lucide-react'
import { advertiserApi } from '../../services/api'
import { useWhatCounts } from '../../hooks/useConfig'
import TierBadge from './TierBadge'
import TierProgressBar from './TierProgressBar'

/** A part of one as a percentage, with the decimals that an admin can write in the rule. */
const percentage = (part: number) => Math.round(part * 10_000) / 100

function TierCardSkeleton() {
  return (
    <div className="card p-6 animate-pulse space-y-4">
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

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['advertiser-tier'],
    queryFn: () => advertiserApi.getTierProgress(),
  })

  const tier = data?.data

  if (isLoading) return <TierCardSkeleton />

  if (isError) {
    return (
      <div className="card p-6 text-center">
        <div className="text-red-400 mb-2">Failed to load tier data.</div>
        <button type="button" onClick={() => refetch()} className="text-sm text-wow-gold hover:underline">
          Try again
        </button>
      </div>
    )
  }

  if (!tier) return null

  const isMaxTier = tier.next_tier === null
  const benefits = tier.tier_benefits ?? []
  const isHighest = benefits[benefits.length - 1]?.is_current

  return (
    <div role="region" aria-label="Your tier status" className="card p-6 space-y-4">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        {/* Left: Badge + Rate */}
        <div className="flex items-center gap-4">
          <TierBadge tier={tier.current_tier_display} color={tier.current_color} size="lg" />
          <div>
            <div className="text-lg font-bold text-white">{tier.current_rate_display}</div>
            <div className="text-sm text-gray-400">Commission rate</div>
          </div>
        </div>

        {/* Right: Progress bars, if orders lead to another tier */}
        {!isMaxTier && (
          <div className="flex-1 md:max-w-md space-y-3">
            <TierProgressBar
              label="Orders"
              current={tier.orders_30d}
              target={tier.next_tier_orders_required ?? 0}
              percentage={tier.orders_progress_pct}
              color={tier.current_color}
            />
            {!!tier.next_tier_completion_required && (
              <TierProgressBar
                label="Completion rate"
                current={percentage(tier.completion_rate)}
                target={percentage(tier.next_tier_completion_required)}
                percentage={tier.completion_progress_pct}
                color={tier.current_color}
                unit="%"
              />
            )}
          </div>
        )}
      </div>

      {/* Next tier info or max tier */}
      {isMaxTier ? (
        <div className="text-center text-gray-400 text-sm py-2">
          {isHighest
            ? 'You have reached the highest tier. Keep up the great work!'
            : 'You have reached the highest tier that orders lead to. An admin gives the ones above.'}
        </div>
      ) : (
        <div className="text-sm text-gray-400">
          Next tier: <span className="text-white font-medium">{tier.next_tier_display}</span>
          {' — '}
          {benefits.find((b) => b.is_next)?.how_to_reach}. {whatCounts}
        </div>
      )}

      {/* View all tiers */}
      <button
        type="button"
        onClick={() => setShowBenefits((prev) => !prev)}
        className="flex items-center gap-1 text-sm text-wow-gold hover:text-wow-gold/80 transition-colors"
      >
        {showBenefits ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        {showBenefits ? 'Hide all tiers' : 'View all tiers'}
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
