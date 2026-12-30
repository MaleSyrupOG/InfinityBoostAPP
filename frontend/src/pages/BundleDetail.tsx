import { formatGold } from '../utils/format'
import { useParams, Link, useSearchParams } from 'react-router'
import { useQuery, useMutation } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { marketingApi, ordersApi, API_URL } from '../services/api'
import { customerApi } from '../services/api/customer'
import { useAuth } from '../context/AuthContext'
import { useGoToOrder } from '../hooks/useGoToOrder'
import { useOrderId } from '../hooks/useOrderId'
import { useRegion } from '../hooks/useRegion'
import { apiReason } from '../utils/apiError'
import { loginAndGoTo } from '../utils/discordLogin'
import InfinityLoader from '../components/InfinityLoader'
import RegionSelector from '../components/RegionSelector'
import TeamNotice from '../components/TeamNotice'
import { Shield, Zap, MessageCircle } from 'lucide-react'
import { SEO } from '../components/SEO'
import { deadline } from './booster/shared/RollCountdown'

function resolveImageUrl(url: string | null): string | null {
  if (!url) return null
  if (url.startsWith('http')) return url
  return `${API_URL}${url}`
}
import type { Region } from '../types/region'

function BundleDetail() {
  const { id } = useParams<{ id: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const { isAuthenticated } = useAuth()
  const [region, setRegion] = useRegion()
  const [characterName, setCharacterName] = useState('')
  const [characterRealm, setCharacterRealm] = useState('')
  const [faction, setFaction] = useState<'horde' | 'alliance'>('horde')
  const [notes, setNotes] = useState('')
  const [showOrderForm, setShowOrderForm] = useState(false)

  // Who signed in to order it goes on where they were, once: not again when the page is loaded again, or back from the order
  useEffect(() => {
    if (searchParams.get('order') !== 'true' || !isAuthenticated) return
    setShowOrderForm(true)
    const next = new URLSearchParams(searchParams)
    next.delete('order')
    setSearchParams(next, { replace: true })
  }, [searchParams, setSearchParams, isAuthenticated])

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['bundle', id, region],
    queryFn: () => marketingApi.getBundle(id!, region),
    enabled: !!id,
  })

  const bundle = data?.data

  const { data: discountPreviewData } = useQuery({
    queryKey: ['customer-discount-preview'],
    queryFn: () => customerApi.getDiscountPreview(),
    staleTime: 5 * 60 * 1000,
    enabled: isAuthenticated,
  })
  const loyaltyDiscount = discountPreviewData?.data?.discount_percentage || 0
  const loyaltyTierDisplay = discountPreviewData?.data?.tier_display || ''
  const loyaltyTierColor = discountPreviewData?.data?.color || ''

  const askFor = useOrderId(`bundle/${id}`)
  const goToOrder = useGoToOrder()
  const createOrderMutation = useMutation({
    mutationFn: (orderData: {
      bundle_id: string
      character_name: string
      character_realm: string
      region: Region
      faction: 'horde' | 'alliance'
      notes?: string
      expected_price: number
    }) => askFor(orderData, (order_id) => ordersApi.create({ ...orderData, order_id })),
    onSuccess: (response) => goToOrder(response.data.order_number),
    onError: (error: any) => {
      toast.error(`Failed to create order: ${apiReason(error, error.message || 'Unknown error')}`)
      // It may have ended, been sold out or changed its price since the page was opened.
      if ([400, 409].includes(error.response?.status)) refetch()
    },
  })

  // Also until the page of the order is there: they do not order twice
  const isOrdering = createOrderMutation.isPending || createOrderMutation.isSuccess

  const getOriginalPrice = () => {
    if (!bundle) return 0
    if (bundle.discount_type === 'percentage') {
      return Math.round(bundle.price / (1 - bundle.discount_value / 100))
    } else {
      return bundle.price + bundle.discount_value
    }
  }

  const openOrderForm = () => {
    if (isAuthenticated) return setShowOrderForm(true)
    const here = new URLSearchParams(searchParams)
    here.set('order', 'true')
    loginAndGoTo(`/bundle/${id}?${here}`)
  }

  const handleOrder = () => {
    if (!bundle) return
    if (!characterName || !characterRealm) {
      toast.error('Please fill in your character details')
      return
    }

    // Create bundle order - backend handles pricing and notes
    createOrderMutation.mutate({
      bundle_id: bundle.id,
      character_name: characterName,
      character_realm: characterRealm,
      region: region,
      faction: faction,
      notes: notes || undefined,
      expected_price: bundle.price,
    })
  }

  if (isLoading) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4">
          <div className="text-center flex flex-col items-center gap-4">
            <InfinityLoader size="lg" color="gold" />
            <p className="text-gray-400">Loading bundle...</p>
          </div>
        </div>
      </div>
    )
  }

  if (error || !bundle) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4">
          <div className="text-center">
            <div className="text-6xl mb-4">😕</div>
            <h2 className="text-xl font-bold mb-2">Bundle Not Found</h2>
            <p className="text-gray-400 mb-4">
              This bundle may have expired or doesn't exist.
            </p>
            <Link to="/bundles" className="btn-primary">
              View All Bundles
            </Link>
          </div>
        </div>
      </div>
    )
  }

  const originalPrice = getOriginalPrice()
  const savings = originalPrice - bundle.price
  const isSoldHere = bundle.price > 0

  const bundleJsonLd: Record<string, unknown> = {
    "@context": "https://schema.org",
    "@type": "Product",
    "name": bundle.name,
    "description": bundle.description || `Save gold with the ${bundle.name} bundle deal.`,
    "brand": { "@type": "Organization", "name": "Infinity Boost" },
    ...(isSoldHere ? {
      "offers": {
        "@type": "Offer",
        "price": String(bundle.price),
        "priceCurrency": "XAU",
        "availability": bundle.is_available ? "https://schema.org/InStock" : "https://schema.org/OutOfStock",
      },
    } : {}),
    ...(bundle.items.length > 0 ? {
      "isRelatedTo": bundle.items.map((item) => ({
        "@type": "Product",
        "name": item.service_name,
      })),
    } : {}),
    ...(bundle.image_url ? { "image": resolveImageUrl(bundle.image_url) } : {}),
  }

  return (
    <div className="py-8 sm:py-12">
      <SEO
        title={`${bundle.name} | Bundle Deal`}
        description={bundle.description || 'Save gold with this bundle deal from Infinity Boost.'}
        keywords="WoW bundle, WoW boost deal, discount boost, World of Warcraft"
        canonical={`https://infinityboost.me/bundle/${bundle.id}`}
        ogImage={bundle.image_url ? resolveImageUrl(bundle.image_url) || undefined : undefined}
        jsonLd={bundleJsonLd}
      />
      <div className="container mx-auto px-4">
        {/* Breadcrumb */}
        <div className="mb-6">
          <Link to="/bundles" className="text-gray-400 hover:text-wow-gold transition-colors">
            ← Back to Bundles
          </Link>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
          {/* Bundle Image & Info */}
          <div>
            {/* Image */}
            <div className="relative h-64 sm:h-80 mb-6 rounded-xl overflow-hidden">
              {bundle.image_url ? (
                <>
                  <img
                    src={resolveImageUrl(bundle.image_url)!}
                    alt={bundle.name}
                    className="w-full h-full object-cover"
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
                    <span className="text-8xl">📦</span>
                  </div>
                </>
              ) : (
                <div className="w-full h-full bg-gradient-to-br from-purple-600 to-blue-600 flex items-center justify-center">
                  <span className="text-8xl">📦</span>
                </div>
              )}
              <div className="absolute top-4 left-4 bg-green-500 text-white text-sm font-bold px-3 py-1 rounded-full">
                BUNDLE DEAL
              </div>
              {isSoldHere && (
                <div className="absolute top-4 right-4 bg-red-500 text-white text-sm font-bold px-3 py-1 rounded-full shimmer-on-hover">
                  SAVE {bundle.discount_type === 'percentage' ? `${bundle.discount_value}%` : `${formatGold(savings)}`}
                </div>
              )}
              {bundle.times_purchased >= 5 && (
                <div className="absolute bottom-4 left-4 bg-wow-gold text-black text-xs font-bold px-3 py-1.5 rounded-full shadow-lg">
                  MOST POPULAR
                </div>
              )}
            </div>

            {/* Description */}
            <div className="card p-6">
              <h1 className="text-2xl sm:text-3xl font-bold mb-4">{bundle.name}</h1>
              <p className="text-gray-400 mb-6">{bundle.description}</p>

              {/* Limited availability */}
              {bundle.max_purchases && (
                <div className="bg-orange-500/10 border border-orange-500/30 rounded-lg p-3 mb-4">
                  <div className="flex items-center gap-2 text-orange-400">
                    <span>⏰</span>
                    <span className="font-semibold">Limited Availability</span>
                  </div>
                  <p className="text-sm text-gray-400 mt-1">
                    Only {Math.max(0, bundle.max_purchases - bundle.times_purchased)} of {bundle.max_purchases} bundles remaining!
                  </p>
                </div>
              )}

              {/* Time-limited */}
              {bundle.ends_at && (
                <div className="bg-blue-500/10 border border-blue-500/30 rounded-lg p-3">
                  <div className="flex items-center gap-2 text-blue-400">
                    <span>📅</span>
                    <span className="font-semibold">Limited Time Offer</span>
                  </div>
                  <p className="text-sm text-gray-400 mt-1">
                    Available until {deadline(bundle.ends_at).toLocaleDateString('en-US')}
                  </p>
                </div>
              )}
            </div>
          </div>

          {/* Order Section */}
          <div>
            {/* Included Services */}
            <div className="card p-6 mb-6">
              <h2 className="font-bold text-lg mb-4 flex items-center gap-2">
                <span className="text-green-400">✓</span>
                What's Included
              </h2>
              <ul className="space-y-3">
                {bundle.items.map((item) => (
                  <li key={item.id} className="flex items-start gap-3 p-3 bg-gray-800/50 rounded-lg">
                    <span className="text-green-400 mt-1">✓</span>
                    <div>
                      <div className="font-semibold">
                        {item.quantity > 1 && <span className="text-wow-gold">{item.quantity}x </span>}
                        {item.service_name}
                      </div>
                      {item.service_description && (
                        <p className="text-sm text-gray-400 mt-1">{item.service_description}</p>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
              {isSoldHere && (
                <TeamNotice boosters={bundle.required_boosters} roles={bundle.role_template} className="text-sm mt-4" />
              )}
            </div>

            {/* Pricing */}
            {isSoldHere && (
              <div className="card p-6 mb-6">
                <div className="flex items-center justify-between mb-4">
                  <div>
                    <div className="text-gray-500 text-sm">Regular Price</div>
                    <div className="text-gray-400 line-through text-xl">{formatGold(originalPrice)}</div>
                  </div>
                  <div className="text-right">
                    <div className="text-gray-500 text-sm">Bundle Price</div>
                    <div className="text-wow-gold font-bold text-3xl">{formatGold(bundle.price)}</div>
                  </div>
                </div>
                <div className="bg-green-500/10 border border-green-500/30 rounded-lg p-3 text-center pulse-glow">
                  <span className="text-green-400 font-bold text-lg">
                    You save {formatGold(savings)}{bundle.discount_type === 'percentage' && ` (${bundle.discount_value}% off)`}!
                  </span>
                </div>
                {loyaltyDiscount > 0 && (
                  <div className="mt-3 text-center text-sm font-semibold" style={{ color: loyaltyTierColor || '#4ade80' }}>
                    Your {loyaltyTierDisplay} tier adds an extra {loyaltyDiscount}% discount at checkout (-{formatGold(Math.floor(bundle.price * loyaltyDiscount / 100))})
                  </div>
                )}

                {/* Live purchase indicator */}
                {bundle.times_purchased > 0 && (
                  <div className="flex items-center justify-center gap-2 mt-3 text-sm text-gray-400">
                    <span className="w-2 h-2 bg-green-400 rounded-full live-dot" />
                    <span>{bundle.times_purchased} players bought this bundle</span>
                  </div>
                )}
              </div>
            )}

            {/* Region Selector */}
            <div className="card p-6 mb-6">
              <label className="block text-sm font-semibold mb-2">Select Region</label>
              <RegionSelector value={region} onChange={setRegion} />
            </div>

            {/* Order Form or Button */}
            {!isSoldHere ? (
              <div className="w-full text-center py-4 bg-gray-800 rounded-lg text-gray-400">
                This bundle is not available in the {region.toUpperCase()} region
              </div>
            ) : !showOrderForm || !isAuthenticated || !bundle.is_available ? (
              <button
                onClick={openOrderForm}
                disabled={!bundle.is_available}
                className="w-full btn-primary py-4 text-lg font-bold disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {!bundle.is_available ? 'Currently Unavailable' : isAuthenticated ? 'Order This Bundle' : 'Login with Discord to Order'}
              </button>
            ) : (
              <div className="card p-6">
                <h3 className="font-bold text-lg mb-4">Complete Your Order</h3>

                <div className="space-y-4">
                  <div>
                    <label className="block text-sm font-semibold mb-1">Character Name</label>
                    <input
                      type="text"
                      value={characterName}
                      onChange={(e) => setCharacterName(e.target.value)}
                      placeholder="Your character name"
                      className="input w-full"
                    />
                  </div>

                  <div>
                    <label className="block text-sm font-semibold mb-1">Realm</label>
                    <input
                      type="text"
                      value={characterRealm}
                      onChange={(e) => setCharacterRealm(e.target.value)}
                      placeholder="e.g., Illidan, Ragnaros"
                      className="input w-full"
                    />
                  </div>

                  <div>
                    <label className="block text-sm font-semibold mb-1">Faction</label>
                    <div className="flex gap-2">
                      <button
                        onClick={() => setFaction('horde')}
                        className={`flex-1 py-2 px-4 rounded-lg font-semibold transition-colors ${
                          faction === 'horde'
                            ? 'bg-red-600 text-white'
                            : 'bg-gray-700 text-gray-300 hover:bg-gray-600'
                        }`}
                      >
                        Horde
                      </button>
                      <button
                        onClick={() => setFaction('alliance')}
                        className={`flex-1 py-2 px-4 rounded-lg font-semibold transition-colors ${
                          faction === 'alliance'
                            ? 'bg-blue-600 text-white'
                            : 'bg-gray-700 text-gray-300 hover:bg-gray-600'
                        }`}
                      >
                        Alliance
                      </button>
                    </div>
                  </div>

                  <div>
                    <label className="block text-sm font-semibold mb-1">Additional Notes (Optional)</label>
                    <textarea
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      placeholder="Any special requests or information..."
                      rows={3}
                      className="input w-full"
                    />
                  </div>

                  <div className="pt-4 space-y-2">
                    <button
                      onClick={handleOrder}
                      disabled={isOrdering || !characterName || !characterRealm}
                      className="w-full btn-primary py-3 font-bold disabled:opacity-50"
                    >
                      {isOrdering ? 'Creating Order...' : `Order for ${formatGold(bundle.price)}`}
                    </button>
                    <button
                      onClick={() => setShowOrderForm(false)}
                      className="w-full py-2 text-gray-400 hover:text-white transition-colors"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* Trust badges */}
            <div className="mt-6 grid grid-cols-3 gap-2 sm:gap-4 text-center">
              <div className="p-3 rounded-lg bg-wow-card/50 border border-midnight-purple/10">
                <Shield className="w-6 h-6 text-green-400 mx-auto mb-1.5" />
                <div className="text-xs text-gray-400">Secure Payment</div>
              </div>
              <div className="p-3 rounded-lg bg-wow-card/50 border border-midnight-purple/10">
                <Zap className="w-6 h-6 text-yellow-400 mx-auto mb-1.5" />
                <div className="text-xs text-gray-400">Fast Delivery</div>
              </div>
              <div className="p-3 rounded-lg bg-wow-card/50 border border-midnight-purple/10">
                <MessageCircle className="w-6 h-6 text-blue-400 mx-auto mb-1.5" />
                <div className="text-xs text-gray-400">Support on Discord</div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default BundleDetail
