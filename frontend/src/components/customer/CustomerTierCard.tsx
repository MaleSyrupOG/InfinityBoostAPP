import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { ChevronDown, ChevronUp, Shield } from 'lucide-react'
import { toast } from 'sonner'
import { customerApi } from '../../services/api'
import { QUERY_KEYS } from '../../constants/queryKeys'
import { ROUTES } from '../../constants/routes'
import TierBadge from '../advertiser/TierBadge'
import TierProgressBar from '../advertiser/TierProgressBar'
import { counted, formatPercent } from '../../utils/format'

function CustomerTierCardSkeleton() {
  return (
    <div className="card p-6 animate-pulse space-y-4">
      <div className="flex items-center gap-4">
        <div className="h-10 w-28 bg-wow-accent rounded-lg" />
        <div className="h-6 w-20 bg-wow-accent rounded" />
      </div>
      <div className="space-y-3">
        <div className="h-3 bg-wow-accent rounded-full" />
      </div>
    </div>
  )
}

function CustomerTierCard() {
  const [showBenefits, setShowBenefits] = useState(false)
  const [justPromoted, setJustPromoted] = useState(false)
  const prevTierRef = useRef<string | null>(null)

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: QUERY_KEYS.customerTier,
    queryFn: () => customerApi.getTierProgress(),
    refetchInterval: 30000,
  })

  const tier = data?.data

  useEffect(() => {
    if (!tier) return

    const currentTier = tier.current_tier_display
    const prevTier = prevTierRef.current

    if (prevTier !== null && prevTier !== currentTier) {
      const tierOrder = ['Bronze', 'Silver', 'Gold', 'Platinum', 'Diamond']
      const prevIdx = tierOrder.indexOf(prevTier)
      const currIdx = tierOrder.indexOf(currentTier)

      if (currIdx > prevIdx) {
        setJustPromoted(true)
        toast.success(
          `Congratulations! You've reached ${currentTier} tier! You now get ${formatPercent(tier.current_discount)} off all orders.`,
          {
            icon: <Shield size={20} style={{ color: tier.current_color }} />,
            style: { borderLeft: `4px solid ${tier.current_color}` },
            duration: 6000,
          }
        )
        setTimeout(() => setJustPromoted(false), 3000)
      }
    }

    prevTierRef.current = currentTier
  }, [tier])

  if (isLoading) return <CustomerTierCardSkeleton />

  if (isError) {
    return (
      <div className="card p-6 text-center">
        <div className="text-red-400 mb-2">Failed to load loyalty tier data.</div>
        <button type="button" onClick={() => refetch()} className="text-sm text-wow-gold hover:underline">
          Try again
        </button>
      </div>
    )
  }

  if (!tier) return null

  const isMaxTier = tier.next_tier === null

  return (
    <div role="region" aria-label="Your loyalty tier status" className="card p-6 space-y-4">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        {/* Left: Badge + Discount */}
        <div className="flex items-center gap-4">
          <TierBadge tier={tier.current_tier_display} color={tier.current_color} size="lg" animate={justPromoted} />
          <div>
            <div className="text-lg font-bold text-white">
              {tier.current_discount > 0 ? `${formatPercent(tier.current_discount)} discount` : 'No discount yet'}
            </div>
            <div className="text-sm text-gray-400">Loyalty reward</div>
          </div>
        </div>

        {/* Right: Progress bar, if there is another tier */}
        {!isMaxTier && (
          <div className="flex-1 md:max-w-md space-y-3">
            <TierProgressBar
              label="Orders"
              current={tier.completed_orders}
              target={tier.next_tier_orders_required ?? 0}
              percentage={tier.orders_progress_pct}
              color={tier.current_color}
            />
          </div>
        )}
      </div>

      {/* Next tier info or max tier */}
      {isMaxTier ? (
        <div className="text-center text-gray-400 text-sm py-2">
          You have reached the highest loyalty tier. Thank you for your continued patronage!
        </div>
      ) : (
        <div className="text-sm text-gray-400">
          Next tier: <span className="text-white font-medium">{tier.next_tier_display}</span>
          {' — '}
          {counted(tier.next_tier_orders_required ?? 0, 'completed order')} needed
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
      )}

      {/* Footer links */}
      <div className="flex items-center justify-end">
        <Link to={ROUTES.customerTierHistory} className="text-sm text-wow-gold hover:underline">
          View tier history
        </Link>
      </div>
    </div>
  )
}

export default CustomerTierCard
