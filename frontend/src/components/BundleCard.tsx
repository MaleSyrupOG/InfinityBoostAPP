import { formatGold } from '../utils/format'
import { Bundle, API_URL } from '../services/api'
import TeamNotice from './TeamNotice'
import { Link } from 'react-router'
import { REGION_LABELS, type Region } from '../types/region'

function resolveImageUrl(url: string | null): string | null {
  if (!url) return null
  if (url.startsWith('http')) return url
  return `${API_URL}${url}`
}

interface BundleCardProps {
  bundle: Bundle
  /** The one that the prices of the bundle were asked for. */
  region: Region
}

function BundleCard({ bundle, region }: BundleCardProps) {
  const getOriginalPrice = () => {
    // Calculate what the bundle would cost without discount
    if (bundle.discount_type === 'percentage') {
      return Math.round(bundle.price / (1 - bundle.discount_value / 100))
    } else {
      return bundle.price + bundle.discount_value
    }
  }

  const originalPrice = getOriginalPrice()
  const savings = originalPrice - bundle.price

  return (
    <div className="card card-interactive p-4 hover:border-wow-gold/50 hover:-translate-y-1 hover:shadow-[0_0_20px_rgba(255,215,0,0.15)] transition-all duration-300 group flex flex-col min-h-[420px]">
      {/* Bundle Image */}
      {bundle.image_url ? (
        <div className="relative h-32 mb-4 rounded-lg overflow-hidden">
          <img
            src={resolveImageUrl(bundle.image_url)!}
            alt={bundle.name}
            className="w-full h-full object-cover group-hover:scale-105 transition-transform"
            onError={(e) => {
              const img = e.currentTarget
              img.style.display = 'none'
              const fallback = img.nextElementSibling as HTMLElement | null
              if (fallback) fallback.style.display = 'flex'
            }}
          />
          <div
            className="items-center justify-center w-full h-full bg-gradient-to-br from-purple-600 to-blue-600"
            style={{ display: 'none' }}
          >
            <span className="text-4xl">📦</span>
          </div>
          <div className="absolute inset-0 bg-gradient-to-t from-black/60 to-transparent" />
          <div className="absolute bottom-2 left-2 bg-gradient-to-r from-wow-gold to-yellow-500 text-black text-xs font-black px-2.5 py-1 rounded shadow-[0_0_10px_rgba(255,215,0,0.5)] tracking-wider">
            BUNDLE DEAL
          </div>
        </div>
      ) : (
        <div className="relative h-32 mb-4 rounded-lg overflow-hidden bg-gradient-to-br from-purple-600 to-blue-600 flex items-center justify-center">
          <span className="text-4xl">📦</span>
          <div className="absolute bottom-2 left-2 bg-gradient-to-r from-wow-gold to-yellow-500 text-black text-xs font-black px-2.5 py-1 rounded shadow-[0_0_10px_rgba(255,215,0,0.5)] tracking-wider">
            BUNDLE DEAL
          </div>
        </div>
      )}

      {/* Bundle Info */}
      <h3 className="font-bold text-lg mb-2 group-hover:text-wow-gold transition-colors">
        {bundle.name}
      </h3>
      <p className="text-gray-400 text-sm mb-3 line-clamp-2">
        {bundle.description}
      </p>

      {/* Included Services */}
      <div className="mb-4 flex-1">
        <span className="text-xs text-gray-500 uppercase tracking-wide">Includes:</span>
        <ul className="mt-1 space-y-1">
          {bundle.items.slice(0, 3).map((item) => (
            <li key={item.id} className="flex items-center gap-2 text-sm">
              <span className="text-green-400">✓</span>
              <span className="text-gray-300">
                {item.quantity > 1 && <span className="text-wow-gold">{item.quantity}x </span>}
                {item.service_name}
              </span>
            </li>
          ))}
          {bundle.items.length > 3 && (
            <li className="text-xs text-gray-500">
              +{bundle.items.length - 3} more services
            </li>
          )}
        </ul>
      </div>

      {/* Pricing */}
      <div className="border-t border-gray-700 pt-3 mt-auto">
        {bundle.price > 0 && <TeamNotice boosters={bundle.required_boosters} className="text-xs mb-2" />}
        {bundle.price > 0 ? (
          <div className="flex items-center justify-between mb-2">
            <div>
              <span className="text-gray-500 line-through text-sm mr-2">
                {formatGold(originalPrice)}
              </span>
              <span className="text-wow-gold font-bold text-xl">
                {formatGold(bundle.price)}
              </span>
            </div>
            <div className="bg-red-500/20 text-red-400 text-xs font-bold px-2 py-1 rounded">
              SAVE {bundle.discount_type === 'percentage' ? `${bundle.discount_value}%` : `${formatGold(savings)}`}
            </div>
          </div>
        ) : (
          <div className="text-gray-400 text-sm mb-2">Not available in {REGION_LABELS[region]}</div>
        )}

        {/* Limited availability */}
        {bundle.max_purchases && (
          <div className="text-xs text-gray-500 mb-2">
            {bundle.max_purchases - bundle.times_purchased} of {bundle.max_purchases} remaining
          </div>
        )}

        {/* CTA */}
        <Link
          to={`/bundle/${bundle.id}`}
          className="block w-full btn-primary text-center py-2 mt-2"
        >
          View Bundle
        </Link>
      </div>
    </div>
  )
}

export default BundleCard
