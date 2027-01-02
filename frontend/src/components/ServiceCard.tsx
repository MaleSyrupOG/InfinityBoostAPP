import { formatPercent } from '../utils/format'
import { saleText } from '../utils/price'
import { Link } from 'react-router'
import { categoryName, Service, FlashSale } from '../services/api'
import CatalogPicture from './CatalogPicture'
import DiscountPill from './DiscountPill'
import TeamNotice from './TeamNotice'
import { ROUTES } from '../constants/routes'
import { REGION_LABELS, type Region } from '../types/region'

interface ServiceCardProps {
  service: Service
  /** The one of the price. */
  region: Region
  formattedPrice: string
  /** Of a raid: when its next run is, or that there is none. Nothing while it is not known. */
  nextRun?: string
  /** It is in the tab of its category, which the way back from its page goes to. */
  isInItsTab: boolean
  /** Also of who is not signed in: they sign in first. */
  onOrder: (service: Service) => void
  isAuthenticated: boolean
  /** It is not known who they are, so they cannot order yet, nor are they asked to sign in. */
  isUnread: boolean
  flashSale?: FlashSale | null
  discountedPrice?: string
  loyaltyDiscount?: number
  loyaltyTierDisplay?: string
  loyaltyTierColor?: string
  loyaltyPrice?: string
}

const BUTTON = 'btn-primary shrink-0 whitespace-nowrap ml-auto text-sm px-2.5 min-h-[44px]'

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

export default function ServiceCard({
  service,
  region,
  formattedPrice,
  nextRun,
  isInItsTab,
  onOrder,
  isAuthenticated,
  isUnread,
  flashSale,
  discountedPrice,
  loyaltyDiscount,
  loyaltyTierDisplay,
  loyaltyTierColor,
  loyaltyPrice,
}: ServiceCardProps) {
  const rarity = getRarityTier(service.price_eu)
  const glowClass = getCategoryGlow(service.category)
  const isRaid = !!service.raid_max_players  // its price is the one of its cheapest seat
  const toPay = discountedPrice ?? loyaltyPrice ?? formattedPrice
  const from = new URLSearchParams()
  if (service.game_id) from.set('game', service.game_id)
  if (isInItsTab) from.set('category', service.category)

  return (
    <article
      className={`card service-card-glow card-interactive flex flex-col border transition-all duration-300 p-4 sm:p-6 hover:-translate-y-1 hover:shadow-[0_0_15px_rgba(255,215,0,0.2)] rarity-${rarity} ${glowClass} relative overflow-hidden`}
      aria-label={`${service.name} - ${isRaid ? 'from ' : ''}${toPay}`}
    >
      <Link to={{ pathname: ROUTES.serviceDetail(service.id), search: from.toString() }} className="block">
        <CatalogPicture src={service.image_url} alt={service.name} category={service.category} className="-mx-4 sm:-mx-6 -mt-4 sm:-mt-6 mb-4 h-32 sm:h-40">
          <div className="absolute inset-0 bg-gradient-to-t from-wow-card to-transparent" />
          <span className="absolute top-2 right-2 text-xs bg-wow-accent/90 px-2 py-1 rounded shadow-lg backdrop-blur-sm">
            {categoryName(service.category)}
          </span>
        </CatalogPicture>

        <h3 className="text-base sm:text-lg font-bold mb-1 sm:mb-2 break-words">{service.name}</h3>
        <p className="text-gray-400 text-xs sm:text-sm mb-3 sm:mb-4 line-clamp-2">
          {service.plain_description || service.description}
        </p>
      </Link>

      <TeamNotice boosters={service.default_boosters_required} className="text-xs mb-2" />
      {isRaid && nextRun && <p className="text-xs sm:text-sm text-midnight-silver mb-2">{nextRun}</p>}

      {flashSale && (
        <div className="mb-2 flex"><DiscountPill>{saleText(flashSale)}</DiscountPill></div>
      )}

      {/* At the end of the card, whatever it has over them. Next to a price of eight figures, the button goes under it */}
      <div className="flex flex-wrap items-end justify-between gap-2 mt-auto">
        <div className="min-w-0">
          <div className="text-xs text-gray-400 mb-0.5 font-medium">Price in {REGION_LABELS[region]}</div>
          {toPay !== formattedPrice && <div className="text-gray-400 line-through text-sm">{formattedPrice}</div>}
          <div className="text-wow-gold text-lg font-black tracking-tight drop-shadow-md">
            {isRaid && <span className="text-sm font-normal text-gray-400">From </span>}{toPay}
          </div>
          {!!loyaltyDiscount && (
            <div className="text-xs font-semibold" style={{ color: loyaltyTierColor || '#4ade80' }}>
              {loyaltyTierDisplay} -{formatPercent(loyaltyDiscount)}
            </div>
          )}
        </div>
        {isRaid ? (
          <Link to={ROUTES.raidRuns(service.id)} className={BUTTON}>See Runs</Link>
        ) : (
          <button type="button" onClick={() => onOrder(service)} disabled={isUnread} className={BUTTON}>
            {isAuthenticated || isUnread ? 'Order' : 'Sign In to Order'}
          </button>
        )}
      </div>
    </article>
  )
}
