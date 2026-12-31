import { counted, formatGold, formatPercent } from '../utils/format'
import { Check } from 'lucide-react'
import { Bundle } from '../services/api'
import CatalogPicture from './CatalogPicture'
import DiscountPill from './DiscountPill'
import TeamNotice from './TeamNotice'
import { Link } from 'react-router'
import { ROUTES } from '../constants/routes'
import { bundleSaving, savingText } from '../utils/bundlePrice'
import { afterLoyalty } from '../utils/price'

interface BundleCardProps {
  bundle: Bundle
  /** Of the tier of whoever looks, in percent. */
  loyaltyDiscount?: number
  loyaltyTierDisplay?: string
  loyaltyTierColor?: string
}

/** A bundle that is sold in the region of its price. */
function BundleCard({ bundle, loyaltyDiscount = 0, loyaltyTierDisplay, loyaltyTierColor }: BundleCardProps) {
  const saving = bundleSaving(bundle)
  const toPay = afterLoyalty(bundle.price, loyaltyDiscount)
  const before = saving?.regular ?? bundle.price

  return (
    <div className="card card-interactive p-4 hover:border-wow-gold/50 hover:-translate-y-1 hover:shadow-[0_0_20px_rgba(255,215,0,0.15)] transition-all duration-300 group flex flex-col min-h-[420px]">
      <CatalogPicture src={bundle.image_url} alt={bundle.name} category="bundles" className="h-32 mb-4 rounded-lg">
        <div className="absolute inset-0 bg-gradient-to-t from-black/60 to-transparent" />
      </CatalogPicture>

      {/* Bundle Info */}
      <h3 className="font-bold text-lg mb-2 group-hover:text-wow-gold transition-colors">
        {bundle.name}
      </h3>
      <p className="text-gray-400 text-sm mb-3 line-clamp-2">
        {bundle.description}
      </p>

      {/* Included Services */}
      <div className="mb-4 flex-1">
        <span className="text-xs text-gray-400 uppercase tracking-wide">Includes:</span>
        <ul className="mt-1 space-y-1">
          {bundle.items.slice(0, 3).map((item) => (
            <li key={item.id} className="flex items-center gap-2 text-sm">
              <Check size={14} className="shrink-0 text-green-400" aria-hidden="true" />
              <span className="text-gray-300">
                {item.quantity > 1 && <span className="text-wow-gold">{item.quantity}x </span>}
                {item.service_name}
              </span>
            </li>
          ))}
          {bundle.items.length > 3 && (
            <li className="text-xs text-gray-400">
              +{counted(bundle.items.length - 3, 'more service')}
            </li>
          )}
        </ul>
      </div>

      {/* Pricing */}
      <div className="border-t border-gray-700 pt-3 mt-auto">
        <TeamNotice boosters={bundle.required_boosters} className="text-xs mb-2" />
        <div className="flex items-center justify-between gap-2 mb-2">
          <div>
            {before !== toPay && <span className="text-gray-400 line-through text-sm mr-2">{formatGold(before)}</span>}
            <span className="text-wow-gold font-bold text-xl">{formatGold(toPay)}</span>
            {loyaltyDiscount > 0 && (
              <div className="text-xs font-semibold" style={{ color: loyaltyTierColor || '#4ade80' }}>{loyaltyTierDisplay} -{formatPercent(loyaltyDiscount)}</div>
            )}
          </div>
          {saving && <DiscountPill>{savingText(saving)}</DiscountPill>}
        </div>

        {/* Limited availability */}
        {bundle.max_purchases && (
          <div className="text-xs text-gray-400 mb-2">
            {Math.max(0, bundle.max_purchases - bundle.times_purchased)} of {bundle.max_purchases} left
          </div>
        )}

        {/* CTA */}
        <Link to={ROUTES.bundleDetail(bundle.id)} className="block w-full btn-primary py-2 mt-2">View Bundle</Link>
      </div>
    </div>
  )
}

export default BundleCard
