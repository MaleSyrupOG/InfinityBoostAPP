import { formatGold } from '../utils/format'
import { Link } from 'react-router'
import { Service, FlashSale } from '../services/api'

interface ServiceCardProps {
  service: Service
  categoryName?: string
  categoryIcon?: string
  formattedPrice: string
  regionLabel: string
  onOrder: (service: Service) => void
  isAuthenticated: boolean
  apiUrl?: string
  flashSale?: FlashSale | null
  discountedPrice?: string
  loyaltyDiscount?: number
  loyaltyTierDisplay?: string
  loyaltyTierColor?: string
  loyaltyPrice?: string
}

type RarityTier = 'common' | 'rare' | 'epic' | 'legendary'

function getRarityTier(priceEu: number): RarityTier {
  if (priceEu >= 1000000) return 'legendary'
  if (priceEu >= 500000) return 'epic'
  if (priceEu >= 200000) return 'rare'
  return 'common'
}

function getCategoryGlow(category: string): string {
  switch (category) {
    case 'MYTHIC_PLUS': return 'glow-mythicplus'
    case 'RAID': return 'glow-raid'
    case 'PVP': return 'glow-pvp'
    case 'LEVELING': return 'glow-leveling'
    default: return ''
  }
}

function getScarcityBadge(id: number | string) {
  const hash = String(id).charCodeAt(0) % 10;
  if (hash === 1 || hash === 2) return { text: "Trending 🔥", color: "bg-orange-500/90 text-white shadow-orange-500/50" };
  if (hash === 3) return { text: "Only 2 spots left! ⏳", color: "bg-red-500/90 text-white shadow-red-500/50" };
  if (hash === 4) return { text: "Best Seller 💎", color: "bg-blue-500/90 text-white shadow-blue-500/50" };
  return null;
}

export default function ServiceCard({
  service,
  categoryName,
  categoryIcon,
  formattedPrice,
  regionLabel,
  onOrder,
  isAuthenticated,
  apiUrl,
  flashSale,
  discountedPrice,
  loyaltyDiscount,
  loyaltyTierDisplay,
  loyaltyTierColor,
  loyaltyPrice,
}: ServiceCardProps) {
  const rarity = getRarityTier(service.price_eu)
  const glowClass = getCategoryGlow(service.category)
  const scarcityBadge = getScarcityBadge(service.id)

  return (
    <article
      className={`card service-card-glow card-interactive border transition-all duration-300 p-4 sm:p-6 hover:-translate-y-1 hover:shadow-[0_0_15px_rgba(255,215,0,0.2)] rarity-${rarity} ${glowClass} relative overflow-hidden`}
      aria-label={`${service.name} - ${formattedPrice}`}
    >
      <Link to={`/service/${service.id}`} className="block">
        {/* Service Image */}
        {service.image_url ? (
          <div className="relative -mx-4 sm:-mx-6 -mt-4 sm:-mt-6 mb-4">
            <img
              src={`${apiUrl || 'http://localhost:8000'}${service.image_url}`}
              alt={service.name}
              className="w-full h-32 sm:h-40 object-cover"
              onError={(e) => {
                const img = e.currentTarget
                img.style.display = 'none'
                const fallback = img.nextElementSibling as HTMLElement | null
                if (fallback) fallback.style.display = 'flex'
              }}
            />
            <div
              className="items-center justify-center w-full h-32 sm:h-40 bg-gradient-to-br from-wow-accent to-wow-card"
              style={{ display: 'none' }}
            >
              <span className="text-3xl">{categoryIcon || '🎮'}</span>
            </div>
            <div className="absolute inset-0 bg-gradient-to-t from-wow-card to-transparent" />
            <div className="absolute top-2 right-2 flex flex-col gap-1 items-end">
              <span className="text-xs bg-wow-accent/90 px-2 py-1 rounded shadow-lg backdrop-blur-sm">
                {categoryName}
              </span>
              {scarcityBadge && (
                <span className={`text-xs px-2 py-1 rounded shadow-lg font-bold ${scarcityBadge.color} animate-pulse`}>
                  {scarcityBadge.text}
                </span>
              )}
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-between mb-3 sm:mb-4">
            <span className="text-xl sm:text-2xl">
              {categoryIcon || '🎮'}
            </span>
            <div className="flex flex-col gap-1 items-end">
              <span className="text-xs bg-wow-accent px-2 py-1 rounded">
                {categoryName}
              </span>
              {scarcityBadge && (
                <span className={`text-xs px-2 py-1 rounded shadow-lg font-bold ${scarcityBadge.color} animate-pulse`}>
                  {scarcityBadge.text}
                </span>
              )}
            </div>
          </div>
        )}

        <h3 className="text-base sm:text-lg font-bold mb-1 sm:mb-2">{service.name}</h3>
        <p className="text-gray-400 text-xs sm:text-sm mb-3 sm:mb-4 line-clamp-2">
          {service.plain_description || service.description}
        </p>
      </Link>

      {flashSale && (
        <div className="mb-2 inline-flex items-center gap-1.5 bg-red-600/90 text-white text-xs font-bold px-2 py-1 rounded-full animate-pulse">
          {flashSale.discount_type === 'percentage'
            ? `${flashSale.discount_value}% OFF`
            : `${formatGold(flashSale.discount_value)} OFF`}
        </div>
      )}

      <div className="flex items-center justify-between mt-auto">
        <div className="flex flex-col">
          <div className="text-xs text-gray-400 uppercase tracking-wider mb-0.5 font-medium">
            {regionLabel}
          </div>
          {flashSale && discountedPrice ? (
            <div className="flex items-center gap-2">
              <span className="text-gray-500 line-through text-sm">{formattedPrice}</span>
              <span className="text-red-400 text-lg sm:text-xl font-black drop-shadow-md">{discountedPrice}</span>
            </div>
          ) : loyaltyDiscount && loyaltyDiscount > 0 && loyaltyPrice ? (
            <div className="flex flex-col">
              <div className="flex items-center gap-2">
                <span className="text-gray-500 line-through text-sm">{formattedPrice}</span>
                <span className="text-green-400 text-lg sm:text-xl font-black drop-shadow-md">{loyaltyPrice}</span>
              </div>
              <span className="text-xs font-semibold" style={{ color: loyaltyTierColor || '#4ade80' }}>
                {loyaltyTierDisplay} -{loyaltyDiscount}%
              </span>
            </div>
          ) : (
            <div className="text-wow-gold text-lg sm:text-xl font-black drop-shadow-md">
              {formattedPrice}
            </div>
          )}
        </div>
        <button
          onClick={() => onOrder(service)}
          className="btn-primary text-sm sm:text-base px-3 sm:px-4 min-h-[44px]"
          disabled={!isAuthenticated}
        >
          {isAuthenticated ? 'Order' : 'Login'}
        </button>
      </div>
    </article>
  )
}
