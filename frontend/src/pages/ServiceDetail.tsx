import { formatDuration, formatGold, formatPercent } from '../utils/format'
import { useParams, Link, useNavigate, useSearchParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { useState, useEffect, useMemo } from 'react'
import { servicesApi, marketingApi, ordersApi, categoryName, Service, ServiceOption, ChoiceItem, FlashSale, Order, API_URL } from '../services/api'
import { customerApi } from '../services/api/customer'
import { customerExperienceApi, type OrderFavorite } from '../services/api/customer-experience'
import { useAuth } from '../context/AuthContext'
import { useRegion } from '../hooks/useRegion'
import InfinityLoader from '../components/InfinityLoader'
import OrderModal, { type ReorderData } from '../components/OrderModal'
import RegionSelector from '../components/RegionSelector'
import CountdownTimer from '../components/CountdownTimer'
import TeamNotice from '../components/TeamNotice'
import { Shield, Zap, MessageCircle, Clock } from 'lucide-react'
import { SEO } from '../components/SEO'
import { FailedQuery } from '../components/ui/QueryError'
import { getRegionPrice } from '../types/region'
import { isBundleOrder } from '../utils/bundle'
import { afterLoyalty, modifierLabel, salePrice } from '../utils/price'
import { isNotThere } from '../utils/apiError'
import { loginAndGoTo } from '../utils/discordLogin'
import NotFound from './NotFound'
import { ROUTES } from '../constants/routes'

function getSelectChoices(choices: ServiceOption['choices']): ChoiceItem[] {
  if (!choices) return []
  if (Array.isArray(choices)) return choices
  if ('items' in choices && Array.isArray(choices.items)) return choices.items
  return []
}

function ServiceDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const [region, setRegion, saidRegion] = useRegion()
  const [isOrderModalOpen, setIsOrderModalOpen] = useState(false)
  const [imgFailed, setImgFailed] = useState(false)
  const { isAuthenticated, isUnread } = useAuth()

  const reorderId = searchParams.get('reorder')
  const [savedReorderOrder, setSavedReorderOrder] = useState<Order | undefined>()

  // Fetch original order for reorder pre-fill
  const { data: reorderOrderData } = useQuery({
    queryKey: ['order-detail', reorderId],
    queryFn: () => ordersApi.get(reorderId!),
    enabled: !!reorderId && isAuthenticated,
  })

  const fetchedReorderOrder: Order | undefined = reorderOrderData?.data

  // A bundle is ordered again on its own page: here it would be one of its services, with the notes of them all.
  const reorderBundle = fetchedReorderOrder && isBundleOrder(fetchedReorderOrder) ? fetchedReorderOrder : undefined
  useEffect(() => {
    if (!reorderBundle) return
    navigate(reorderBundle.bundle_id ? `/bundle/${reorderBundle.bundle_id}?region=${reorderBundle.region}` : ROUTES.bundles(), { replace: true })
  }, [reorderBundle, navigate])

  // Persist reorder order in state so it survives the search param being cleared
  useEffect(() => {
    if (fetchedReorderOrder && !reorderBundle && !savedReorderOrder) {
      setSavedReorderOrder(fetchedReorderOrder)
    }
  }, [fetchedReorderOrder, reorderBundle, savedReorderOrder])

  const reorderOrder = reorderBundle ? undefined : savedReorderOrder || fetchedReorderOrder

  // A favorite fills in the window as an order does, and stays when the address does not say it any more
  const favoriteId = searchParams.get('favorite')
  const { data: favoritesData } = useQuery({
    queryKey: ['favorites'],
    queryFn: () => customerExperienceApi.getFavorites(),
    enabled: !!favoriteId && isAuthenticated,
  })
  const [favorite, setFavorite] = useState<OrderFavorite | undefined>()
  useEffect(() => {
    if (favoriteId) setFavorite(favoritesData?.data.find(({ id }) => id === favoriteId))
  }, [favoriteId, favoritesData])

  // Auto-open order modal when returning from auth with ?order=true, once: not again when the page is loaded again, or back from the order
  useEffect(() => {
    if (searchParams.get('order') !== 'true' || !isAuthenticated) return
    setIsOrderModalOpen(true)
    const next = new URLSearchParams(searchParams)
    next.delete('order')
    setSearchParams(next, { replace: true })
  }, [searchParams, setSearchParams, isAuthenticated])

  const handleOrderClick = () => {
    if (isAuthenticated) return setIsOrderModalOpen(true)
    const here = new URLSearchParams(searchParams)
    here.set('order', 'true')
    loginAndGoTo(`/service/${id}?${here}`)
  }

  const query = useQuery({
    queryKey: ['service', id],
    queryFn: () => servicesApi.get(id!),
    enabled: !!id,
  })

  const service: Service | undefined = query.data?.data

  // Auto-open order modal when reorder data is loaded (for active services)
  useEffect(() => {
    if ((reorderOrder || favorite) && service && service.is_active && !isOrderModalOpen) {
      setIsOrderModalOpen(true)
      // Clear the params to prevent re-triggering on refresh
      const next = new URLSearchParams(searchParams)
      next.delete('reorder')
      next.delete('favorite')
      setSearchParams(next, { replace: true })
    }
  }, [reorderOrder, favorite, service]) // eslint-disable-line react-hooks/exhaustive-deps

  // Build reorder pre-fill data for OrderModal. The same one until it is of something else: a new one writes over what they are typing
  const reorderData = useMemo<ReorderData | undefined>(() => reorderOrder ? {
    character_name: reorderOrder.character_name,
    character_realm: reorderOrder.character_realm,
    character_class: reorderOrder.character_class,
    faction: reorderOrder.faction,
    region: reorderOrder.region,
    selected_options: reorderOrder.selected_options,
    notes: reorderOrder.notes,
    reorder_from_id: reorderOrder.id,
    from: `order ${reorderOrder.order_number}`,
  } : favorite ? {
    character_name: favorite.character_name,
    character_realm: favorite.character_realm,
    character_class: favorite.character_class,
    faction: favorite.faction as ReorderData['faction'],
    region: favorite.region as ReorderData['region'],
    selected_options: favorite.selected_options,
    notes: null,
    favorite_id: favorite.id,
    from: `your favorite “${favorite.name}”`,
  } : undefined, [reorderOrder, favorite])

  const { data: flashSaleData } = useQuery({
    queryKey: ['flashSale', id, service?.category],
    queryFn: () => marketingApi.getFlashSaleForService(id!, service?.category),
    enabled: !!id && !!service,
  })

  const flashSale: FlashSale | null = flashSaleData?.data?.has_sale ? flashSaleData.data.sale : null

  // Fetch customer discount preview (only when authenticated)
  const { data: discountPreviewData } = useQuery({
    queryKey: ['customer-discount-preview'],
    queryFn: () => customerApi.getDiscountPreview(),
    staleTime: 5 * 60 * 1000,
    enabled: isAuthenticated,
  })
  const loyaltyDiscount = discountPreviewData?.data?.discount_percentage || 0
  const loyaltyTierDisplay = discountPreviewData?.data?.tier_display || ''
  const loyaltyTierColor = discountPreviewData?.data?.color || ''

  const backParams = new URLSearchParams()
  const gameParam = searchParams.get('game') ?? service?.game_id
  const categoryParam = searchParams.get('category')
  if (gameParam) backParams.set('game', gameParam)
  if (categoryParam) backParams.set('category', categoryParam)
  const backUrl = backParams.toString() ? `/services?${backParams.toString()}` : '/services'

  if (query.isLoading) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4">
          <div className="text-center flex flex-col items-center gap-4">
            <InfinityLoader size="lg" color="gold" />
            <p className="text-gray-400">Loading service...</p>
          </div>
        </div>
      </div>
    )
  }

  if (!service) {
    if (!isNotThere(query.error)) return <div className="container mx-auto max-w-xl px-4 py-12"><FailedQuery query={query} what="this service" /></div>
    return (
      <NotFound what="Service" others={{ to: backUrl, label: 'Browse services' }}>
        {reorderId ? 'The original service no longer exists.' : 'It may have been removed.'}
      </NotFound>
    )
  }

  if (!service.is_active) {
    return (
      <main className="py-12">
        <SEO
          title={`${service.name} | Infinity Boost`}
          description="This service is currently unavailable."
          keywords="WoW boost, World of Warcraft"
          noIndex
        />
        <div className="container mx-auto px-4">
          <nav className="mb-6" aria-label="Breadcrumb">
            <Link to={backUrl} className="text-gray-400 hover:text-wow-gold transition-colors min-h-[44px] inline-flex items-center">
              ← Back to Services
            </Link>
          </nav>
          <div className="text-center">
            <div className="text-6xl mb-4">🚫</div>
            <h1 className="text-xl font-bold mb-2">Service Unavailable</h1>
            <p className="text-gray-400 mb-4">
              <strong>{service.name}</strong> is no longer available.
              {reorderId && ' The service from your original order has been discontinued.'}
              {favoriteId && ' The service of your favorite has been discontinued.'}
            </p>
            <Link
              to={`/services?category=${service.category}${gameParam ? `&game=${gameParam}` : ''}`}
              className="btn-primary"
            >
              Browse {categoryName(service.category)} Services
            </Link>
          </div>
        </div>
      </main>
    )
  }

  const originalPrice = getRegionPrice(service, region)
  const discountedPrice = flashSale ? salePrice(originalPrice, flashSale) : originalPrice
  const customerPrice = afterLoyalty(discountedPrice, loyaltyDiscount)
  const tierSaving = loyaltyDiscount > 0 && (
    <div className="text-sm font-semibold" style={{ color: loyaltyTierColor || '#4ade80' }}>
      Your {loyaltyTierDisplay} tier saves you {formatGold(discountedPrice - customerPrice)} on this service
    </div>
  )
  const category = categoryName(service.category)
  const duration = service.estimated_minutes == null ? null : formatDuration(service.estimated_minutes)
  // A raid is only sold in its runs: this page says what a seat is and what it costs, and leads there
  const isRaid = !!service.raid_max_players
  const soldHere = (service.raid_prices ?? []).filter((price) => price.is_active && getRegionPrice(price, region) > 0)

  const serviceJsonLd: Record<string, unknown> = {
    "@context": "https://schema.org",
    "@type": "Product",
    "name": service.name,
    "description": service.plain_description || service.description?.slice(0, 300) || `${service.name} boost service from Infinity Boost.`,
    "category": category,
    "brand": { "@type": "Organization", "name": "Infinity Boost" },
    // Without a price it is not sold in this region, and it would be offered for nothing
    ...(originalPrice > 0 ? {
      "offers": {
        ...(isRaid
          ? { "@type": "AggregateOffer", "lowPrice": String(discountedPrice) }
          : { "@type": "Offer", "price": String(discountedPrice) }),
        "priceCurrency": "XAU",
        "availability": "https://schema.org/InStock",
      },
    } : {}),
    ...(service.image_url ? { "image": `${API_URL}${service.image_url}` } : {}),
  }

  return (
    <main className="py-8 sm:py-12">
      <SEO
        title={`${service.name} | Infinity Boost`}
        description={service.plain_description || service.description?.slice(0, 160) || `${service.name} boost service from Infinity Boost.`}
        keywords={`WoW boost, ${category}, World of Warcraft, ${service.name}`}
        canonical={`https://infinityboost.me/service/${service.id}`}
        ogImage={service.image_url ? `${API_URL}${service.image_url}` : undefined}
        jsonLd={serviceJsonLd}
      />
      <div className="container mx-auto px-4">
        <nav className="mb-6" aria-label="Breadcrumb">
          <Link to={backUrl} className="text-gray-400 hover:text-wow-gold transition-colors min-h-[44px] inline-flex items-center">
            ← Back to Services
          </Link>
        </nav>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
          {/* Left Column: Image & Description */}
          <article>
            {/* Image */}
            <div className="relative h-64 sm:h-80 mb-6 rounded-xl overflow-hidden">
              {service.image_url && !imgFailed ? (
                <img
                  src={`${API_URL}${service.image_url}`}
                  alt={service.name}
                  className="w-full h-full object-cover"
                  loading="lazy"
                  onError={() => setImgFailed(true)}
                />
              ) : (
                <div className="w-full h-full bg-gradient-to-br from-purple-600 to-blue-600 flex items-center justify-center">
                  <span className="text-8xl">🎮</span>
                </div>
              )}
              <div className="absolute top-4 left-4 bg-wow-gold text-black text-sm font-bold px-3 py-1 rounded-full">
                {category}
              </div>
              {service.game && (
                <div className="absolute top-4 right-4 bg-black/70 text-white text-sm px-3 py-1 rounded-full backdrop-blur-sm">
                  {service.game.name}
                </div>
              )}
            </div>

            {/* Description Card */}
            <section className="card p-6">
              <h1 className="text-2xl sm:text-3xl font-bold mb-4">{service.name}</h1>

              {service.plain_description && (
                <p className="text-gray-300 text-lg mb-4">{service.plain_description}</p>
              )}

              <p className="text-gray-400 mb-6">{service.description}</p>

              {/* Service Info Badges */}
              <div className="flex flex-wrap gap-3">
                {duration && (
                  <div className="flex items-center gap-2 bg-blue-500/10 border border-blue-500/30 rounded-lg px-3 py-2">
                    <Clock className="w-4 h-4 text-blue-400" />
                    <span className="text-sm text-blue-400 font-medium">{duration}</span>
                  </div>
                )}
                {originalPrice > 0 && (
                  <TeamNotice
                    boosters={service.default_boosters_required}
                    roles={service.role_template}
                    className="text-sm bg-purple-500/10 border border-purple-500/30 rounded-lg px-3 py-2"
                  />
                )}
              </div>
            </section>
          </article>

          {/* Right Column: Pricing & Options */}
          <div>
            {/* Pricing Card */}
            <section className="card p-6 mb-6">
              <h2 className="font-bold text-lg mb-4">Pricing</h2>
              <div className="text-center mb-4">
                <div className="text-gray-500 text-sm mb-1">{region.toUpperCase()} Server Price{isRaid && originalPrice > 0 && ', from'}</div>
                {isRaid && originalPrice === 0 ? (
                  <p className="text-gray-400">No seat is listed for {region.toUpperCase()}. A run there can have its own price.</p>
                ) : flashSale ? (
                  <div className="space-y-2">
                    <div className="flex items-center justify-center gap-3">
                      <span className="text-gray-400 line-through text-2xl">{formatGold(originalPrice)}</span>
                      <span className="text-red-500 font-bold text-4xl">{formatGold(customerPrice)}</span>
                    </div>
                    <span className="inline-block bg-red-600 text-white text-sm px-3 py-1 rounded-full font-bold">
                      {flashSale.discount_type === 'percentage'
                        ? `${formatPercent(flashSale.discount_value)} OFF`
                        : `${formatGold(flashSale.discount_value)} OFF`}
                    </span>
                    {tierSaving}
                    <div className="flex flex-col items-center mt-2">
                      <span className="text-gray-400 text-xs mb-1">Sale ends in:</span>
                      <CountdownTimer endTime={flashSale.ends_at} className="text-sm" />
                    </div>
                  </div>
                ) : loyaltyDiscount > 0 ? (
                  <div className="space-y-2">
                    <div className="flex items-center justify-center gap-3">
                      <span className="text-gray-400 line-through text-2xl">{formatGold(originalPrice)}</span>
                      <span className="text-green-400 font-bold text-4xl">{formatGold(customerPrice)}</span>
                    </div>
                    {tierSaving}
                  </div>
                ) : (
                  <div className="text-wow-gold font-bold text-4xl">{formatGold(originalPrice)}</div>
                )}
              </div>
            </section>

            {/* Region Selector */}
            <section className="card p-6 mb-6">
              <label className="block text-sm font-semibold mb-2" id="region-label">Select Region</label>
              <RegionSelector value={region} onChange={setRegion} />
            </section>

            {isRaid && soldHere.length > 0 && (
              <section className="card p-6 mb-6" aria-label="What is sold in its runs">
                <h2 className="font-bold text-lg mb-1">In Its Runs</h2>
                <p className="text-sm text-gray-400 mb-4">Each run says which of these it sells, and can have another price.</p>
                <ul className="space-y-3">
                  {soldHere.map((price) => (
                    <li key={price.id} className="p-3 bg-gray-800/50 rounded-lg">
                      <div className="flex items-baseline justify-between gap-3">
                        <span className="font-semibold min-w-0 break-words">{price.name}</span>
                        <span className="text-wow-gold whitespace-nowrap">
                          {price.kind === 'item' && '+ '}
                          {formatGold(price.kind === 'seat' && flashSale ? salePrice(getRegionPrice(price, region), flashSale) : getRegionPrice(price, region))}
                        </span>
                      </div>
                      {price.description && <p className="text-xs text-gray-400 mt-1 whitespace-pre-line break-words">{price.description}</p>}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {/* Service Options */}
            {service.options.length > 0 && (
              <section className="card p-6 mb-6">
                <h2 className="font-bold text-lg mb-4">Service Options</h2>
                <ul className="space-y-3">
                  {service.options
                    .sort((a, b) => a.sort_order - b.sort_order)
                    .map((option) => {
                      const selectChoices = option.option_type === 'select' ? getSelectChoices(option.choices) : []
                      return (
                      <li key={option.id} className="p-3 bg-gray-800/50 rounded-lg">
                        <div className="flex items-center justify-between mb-1">
                          <span className="font-semibold">{option.name}</span>
                          <span className="text-xs text-gray-400 capitalize">{option.option_type}</span>
                        </div>
                        {option.is_required && (
                          <span className="text-xs text-red-400">Required</span>
                        )}
                        {selectChoices.length > 0 && (
                          <div className="mt-2 flex flex-wrap gap-2">
                            {selectChoices.map((choice) => (
                              <span
                                key={choice.value}
                                className="text-xs bg-wow-accent px-2 py-1 rounded text-gray-300"
                              >
                                {choice.label}
                                {modifierLabel(choice.price_modifier) && (
                                  <span className="text-wow-gold ml-1"> {modifierLabel(choice.price_modifier)}</span>
                                )}
                              </span>
                            ))}
                          </div>
                        )}
                        {option.option_type === 'number' && option.min_value !== null && option.max_value !== null && (
                          <p className="text-xs text-gray-400 mt-1">
                            Range: {option.min_value} - {option.max_value}
                            {option.price_per_unit !== null && (
                              <span className="text-wow-gold ml-1">({formatGold(option.price_per_unit)} per unit)</span>
                            )}
                          </p>
                        )}
                        {option.option_type === 'boolean' && option.boolean_price !== null && (
                          <p className="text-xs text-gray-400 mt-1">
                            Additional: <span className="text-wow-gold">{formatGold(option.boolean_price)}</span>
                          </p>
                        )}
                      </li>
                      )
                    })}
                </ul>
              </section>
            )}

            {/* Order Button */}
            {isRaid ? (
              <Link to={ROUTES.raidRuns(service.id)} className="block w-full text-center btn-primary py-4 text-lg font-bold min-h-[44px]">
                See the Runs
              </Link>
            ) : originalPrice === 0 ? (
              <div className="w-full text-center py-4 bg-gray-800 rounded-lg text-gray-400">
                This service is not available in the {region.toUpperCase()} region
              </div>
            ) : (
              <button
                onClick={handleOrderClick}
                disabled={isUnread}
                className="w-full btn-primary py-4 text-lg font-bold min-h-[44px] disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {isAuthenticated || isUnread ? 'Order Now' : 'Login with Discord to Order'}
              </button>
            )}

            {/* Trust Badges */}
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

      {/* Order Modal */}
      {!isRaid && (
        <OrderModal
          service={service}
          region={region}
          saidRegion={saidRegion}
          isOpen={isOrderModalOpen}
          onClose={() => {
            setIsOrderModalOpen(false)
            setSavedReorderOrder(undefined)
            setFavorite(undefined)
          }}
          reorderData={reorderData}
        />
      )}
    </main>
  )
}

export default ServiceDetail
