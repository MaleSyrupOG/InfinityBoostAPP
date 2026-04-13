import type { Service } from '../services/api'

interface OrderPricingSectionProps {
  service: Service
  region: string
  basePrice: number
  finalPrice: number
  formatGold: (amount: number) => string
  // Affiliate
  hasAffiliateBalance: boolean
  isAuthenticated: boolean
  affiliateBalance: number
  useAffiliateBalance: boolean
  onToggleAffiliateBalance: () => void
  discountAmount: number
  // Loyalty balance
  hasLoyaltyBalance: boolean
  loyaltyBalance: number
  useLoyaltyBalance: boolean
  onToggleLoyaltyBalance: () => void
  loyaltyBalanceDiscount: number
  // Loyalty tier discount
  loyaltyDiscount: number
  loyaltyTierDisplay: string
  loyaltyDiscountGold: number
}

export default function OrderPricingSection({
  service,
  region,
  basePrice,
  finalPrice,
  formatGold,
  hasAffiliateBalance,
  isAuthenticated,
  affiliateBalance,
  useAffiliateBalance,
  onToggleAffiliateBalance,
  discountAmount,
  hasLoyaltyBalance,
  loyaltyBalance,
  useLoyaltyBalance,
  onToggleLoyaltyBalance,
  loyaltyBalanceDiscount,
  loyaltyDiscount,
  loyaltyTierDisplay,
  loyaltyDiscountGold,
}: OrderPricingSectionProps) {
  return (
    <>
      {/* Service Summary */}
      <div className="bg-wow-accent rounded p-3 sm:p-4 mb-4 sm:mb-6">
        <h3 className="font-bold text-sm sm:text-base">{service.name}</h3>
        <p className="text-xs sm:text-sm text-gray-400">{service.description}</p>
        <div className="mt-2">
          {(discountAmount > 0 || loyaltyBalanceDiscount > 0 || loyaltyDiscountGold > 0) ? (
            <div className="flex items-center gap-2">
              <span className="text-gray-500 line-through text-sm">{formatGold(basePrice)}g</span>
              <span className="text-wow-gold text-lg sm:text-xl font-bold">{formatGold(finalPrice)}g</span>
            </div>
          ) : (
            <div className="text-wow-gold text-lg sm:text-xl font-bold">
              {formatGold(basePrice)}g ({region.toUpperCase()})
            </div>
          )}
        </div>
      </div>

      {/* Affiliate Balance Discount Option */}
      {hasAffiliateBalance && isAuthenticated && (
        <div className="bg-green-500/10 border border-green-500/30 rounded-lg p-3 sm:p-4 mb-4">
          <div className="flex items-center justify-between gap-3">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="text-green-400 font-medium text-sm sm:text-base">Use Affiliate Balance</span>
                <span className="text-xs bg-green-500/20 text-green-400 px-2 py-0.5 rounded whitespace-nowrap">
                  {formatGold(affiliateBalance)}g available
                </span>
              </div>
              <p className="text-xs text-gray-400 mt-1">
                Apply your affiliate earnings as a discount
              </p>
            </div>
            <button
              type="button"
              onClick={onToggleAffiliateBalance}
              role="switch"
              aria-checked={useAffiliateBalance}
              aria-label="Toggle affiliate balance discount"
              className={`relative w-11 h-6 rounded-full transition-colors duration-200 flex-shrink-0 ${
                useAffiliateBalance ? 'bg-green-500' : 'bg-gray-700'
              }`}
            >
              <span
                className={`pointer-events-none absolute top-1 w-4 h-4 rounded-full bg-white shadow-md transition-transform duration-200 ${
                  useAffiliateBalance ? 'translate-x-5' : 'translate-x-1'
                }`}
              />
            </button>
          </div>
          {useAffiliateBalance && discountAmount > 0 && (
            <div className="mt-2 pt-2 border-t border-green-500/20 text-sm">
              <div className="flex justify-between text-gray-400">
                <span>Original price:</span>
                <span>{formatGold(basePrice)}g</span>
              </div>
              <div className="flex justify-between text-green-400">
                <span>Affiliate credit:</span>
                <span>-{formatGold(discountAmount)}g</span>
              </div>
              {loyaltyBalanceDiscount > 0 && (
                <div className="flex justify-between text-purple-400">
                  <span>Milestone balance:</span>
                  <span>-{formatGold(loyaltyBalanceDiscount)}g</span>
                </div>
              )}
              {loyaltyDiscountGold > 0 && (
                <div className="flex justify-between text-green-400">
                  <span>{loyaltyTierDisplay} discount ({loyaltyDiscount}%):</span>
                  <span>-{formatGold(loyaltyDiscountGold)}g</span>
                </div>
              )}
              <div className="flex justify-between font-bold text-wow-gold mt-1">
                <span>You pay:</span>
                <span>{formatGold(finalPrice)}g</span>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Loyalty Balance (Milestone Bonus Gold) */}
      {hasLoyaltyBalance && isAuthenticated && (
        <div className="bg-purple-500/10 border border-purple-500/30 rounded-lg p-3 sm:p-4 mb-4">
          <div className="flex items-center justify-between gap-3">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="text-purple-400 font-medium text-sm sm:text-base">Use Milestone Balance</span>
                <span className="text-xs bg-purple-500/20 text-purple-400 px-2 py-0.5 rounded whitespace-nowrap">
                  {formatGold(loyaltyBalance)}g available
                </span>
              </div>
              <p className="text-xs text-gray-400 mt-1">
                Apply your milestone gold bonuses as a discount
              </p>
            </div>
            <button
              type="button"
              onClick={onToggleLoyaltyBalance}
              role="switch"
              aria-checked={useLoyaltyBalance}
              aria-label="Toggle milestone balance discount"
              className={`relative w-11 h-6 rounded-full transition-colors duration-200 flex-shrink-0 ${
                useLoyaltyBalance ? 'bg-purple-500' : 'bg-gray-700'
              }`}
            >
              <span
                className={`pointer-events-none absolute top-1 w-4 h-4 rounded-full bg-white shadow-md transition-transform duration-200 ${
                  useLoyaltyBalance ? 'translate-x-5' : 'translate-x-1'
                }`}
              />
            </button>
          </div>
        </div>
      )}

      {/* Price Breakdown (shown when any discount is active and affiliate toggle is off) */}
      {(loyaltyBalanceDiscount > 0 || loyaltyDiscountGold > 0) && !useAffiliateBalance && (
        <div className="bg-green-500/10 border border-green-500/30 rounded-lg p-3 mb-4 text-sm">
          <div className="flex justify-between text-gray-400">
            <span>Service price:</span>
            <span>{formatGold(basePrice)}g</span>
          </div>
          {loyaltyBalanceDiscount > 0 && (
            <div className="flex justify-between text-purple-400">
              <span>Milestone balance:</span>
              <span>-{formatGold(loyaltyBalanceDiscount)}g</span>
            </div>
          )}
          {loyaltyDiscountGold > 0 && (
            <div className="flex justify-between text-green-400">
              <span>{loyaltyTierDisplay} discount ({loyaltyDiscount}%):</span>
              <span>-{formatGold(loyaltyDiscountGold)}g</span>
            </div>
          )}
          <div className="flex justify-between font-bold text-wow-gold mt-1">
            <span>You pay:</span>
            <span>{formatGold(finalPrice)}g</span>
          </div>
        </div>
      )}
    </>
  )
}
